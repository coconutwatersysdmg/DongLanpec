# -*- coding: utf-8 -*-
"""
条件输入参数规格 + 校验

和「项目管理录入 Agent」最大的不同：
    项目管理是「一层字段，填完就完」；
    条件输入是「参数名 × 侧位（管程/壳程）× 数值/单位/枚举」，三层结构。

所以这里定死了三件条件输入专有的规则，Agent 不许绕开：

  ① 侧位拆分（shell / tube / both / single）
     数据表里"设计压力 3.2/4"这种写法，必须拆成壳程 3.2、管程 4；
     文档只给一个值时按 both 同值填两列；容器只有一列（库字段仍是壳程数值）。

  ② 派生字段拦截（DERIVED）
     堰板高度 h = 管程公称直径 + 100、外径由 DN 查表…… 这些是程序算的。
     Agent 填了就跟现有逻辑打架，必须跳过。这是设计文档里"不允许模型计算"的落地。

  ③ 值语义四态分离（found / not_applicable / empty / not_found）
     工程表格里 `-` = 该工况不适用、空 = 未知待确认、0 = 确实为零。
     把 `-` 读成 0 会直接导致强度计算输入错误，这是最高危的一类错误。

校验依据全部来自 `产品条件库`（只读），失败的库调用一律降级成"只做格式校验"。
"""
import json
import os
import re

import config

# ---------- 侧位常量 ----------
SHELL = "shell"      # 壳程数值
TUBE = "tube"        # 管程数值
BOTH = "both"        # 单值 → 管壳程同值
NONE = "single"      # 只有一列（容器 / 枚举类）

SIDE_LABEL = {SHELL: "壳程", TUBE: "管程", BOTH: "管/壳同值", NONE: "单值"}

# ---------- 值状态 ----------
ST_FOUND = "found"                  # 抽到了有效值
ST_NOT_APPLICABLE = "not_applicable"  # 原文写 "-" / 不适用
ST_EMPTY = "empty"                  # 原文是空格子，未知
ST_NOT_FOUND = "not_found"          # 原文根本没提

STATUS_LABEL = {
    ST_FOUND: "已取到",
    ST_NOT_APPLICABLE: "不适用（原文 -）",
    ST_EMPTY: "原文留空",
    ST_NOT_FOUND: "未在原文找到",
}

# ---------- 哪些参数天然只有一列 ----------
# 枚举/文本类参数在数据表里是合并在一个格子的（如"超压泄放装置：设置"），
# 库里虽然有两列，但业务上不分侧位。
SINGLE_SIDE_PARAMS = {
    "介质（组分）", "介质（相态）", "介质名称",
    "超压泄放装置", "耐压试验类型*", "耐压试验温度", "耐压试验介质",
    "耐压试验介质密度", "泄漏试验类型", "绝热类型", "绝热材料",
    "绝热材料密度", "液柱静压力",
    "介质特性（毒性危害程度）", "介质特性（爆炸危险程度）",
    "介质特性（是否液化气体）",
    "是否以外径为基准*", "外径系列*", "外径*",
    "容器壳体长度基准*", "容器壳体长度*", "装量系数",
    "使用年限", "地震设防烈度", "地震加速度", "地震分组",
    "基本风压", "场地土类别", "地面粗糙度", "雪压值",
    "焊后热处理", "硬度试验标准", "硬度试验合格指标",
    "表面处理位置", "表面处理标准", "表面处理合格级别",
    "设计使用年限*", "管束防腐要求",
}

# 以下参数在数据表里有管程/壳程两列，但库里两列都有：
#   公称直径*   → "壳体内径 500/900" 就是壳程/管程
#   设计压力*   → 库里两列
#   绝热材料厚度 → 真实数据表确实是"保温厚度 40 | 40"两列（曾是 single，实测改回）
# 这些保留 BOTH（可拆），不放进 SINGLE_SIDE_PARAMS。
MULTI_SIDE_PARAMS = {"公称直径*", "设计压力*", "设计温度（最高）*", "腐蚀裕量*",
                     "焊接接头系数*", "介质密度", "介质入口流速", "工作压力",
                     "绝热材料厚度"}

# 登记为"单值"、但数据表里其实是**壳程/管程两格**的参数。
# 典型：数据表第 5 行「流体名称 Liquid name」下面是「丙烷 | CO2气」两格，
# 抽取时被拼成 "丙烷/CO2气"，如果按单值处理，界面上就只显示一行
# "介质（组分）= 丙烷/CO2气"，用户看不出壳程、管程各是什么（2026-11-05 反馈）。
# 所以这类参数只要原文值里带 "/" 且两段都非空，就拆成壳程/管程两行。
TWO_COL_TEXT_PARAMS = {"介质（组分）", "介质（相态）", "介质名称"}

# ---------- 派生字段：程序算的，Agent 不许填 ----------
# 依据 `_doc_flow_extract/sheet4_特殊参数逻辑.txt` 里明确写了"派生/自动写入"的条目。
DERIVED_PARAMS = {
    "堰板高度h": "由管程公称直径 + 100 自动计算（且不超过壳程公称直径）",
    "外径": "由公称直径按外径系列查表得出",
    "外径*": "由公称直径按外径系列查表得出",
    "液柱静压力": "由介质密度与液柱高度算出",
    "试验压力": "按设计压力 × 系数（耐压试验类型）算出",
    "管板设计压差": "由管程/壳程设计压力组合算出",
}

# ---------- 原文取值的"不适用"写法 ----------
_NA_TOKENS = {"-", "—", "–", "－", "/", "不适用", "N/A", "NA", "n/a", "无", "--"}


# ---------- 外径系列：允许值（2026-11-18 用户要求加校验） ----------
# 原版这块根本不是自由填写，是**下拉框**（editable=False），只有固定几个值：
#   换热器 → 通用数据页签
#       funcs_cdt_input.fetch_general_dropdown_config:7272 特判
#       options = ["英制系列", "公制系列"]（「通用数据选项模板」表里也是这两个）
#   容器   → 设计数据页签
#       _merge_container_design_dropdowns:7188 用
#       CONTAINER_OD_SERIES_OPTIONS = ("欧标系列", "美标系列", "-")
# "-" 是公式态（该 DN 不在映射表里，外径按公式算），原版允许，这里也放行。
# 产品类型字符串与 std_table.FORM_EXCH / FORM_VESSEL 同值：param_spec 被
# std_table import，反过来 import 会循环，所以这里只做字符串判断。
OD_SERIES_EXCH = ("英制系列", "公制系列")
OD_SERIES_VESSEL = ("欧标系列", "美标系列", "-")
OD_SERIES_PARAMS = ("外径系列", "外径系列*")
_FORM_EXCH = "管壳式热交换器"
_FORM_VESSEL = "卧式容器"


def od_series_options(form=None):
    """外径系列的可选值。

    form 拿不到（抽取阶段还不知道产品类型）→ 返回两套的并集：
    宁可这一层少报错，也别把容器的「欧标系列」冤成非法值；
    真正的强校验在确认弹窗里，那里已经知道产品类型。
    """
    f = str(form or "")
    if f == _FORM_VESSEL or ("容器" in f and "换热" not in f and "热交换" not in f):
        return OD_SERIES_VESSEL
    if f == _FORM_EXCH or "换热" in f or "热交换" in f:
        return OD_SERIES_EXCH
    return tuple(OD_SERIES_EXCH + OD_SERIES_VESSEL)


def check_od_series(value, form=None):
    """外径系列值是否合法。返回 (ok, reason, options)。

    「/」「—」「-」= 不适用 / 公式态，一律放行（口径同 validate 步骤 1.5）：
    这几个值是联动和模板自己写的，不是用户乱填。
    """
    opts = od_series_options(form)
    raw = (value or "").strip()
    if not raw:
        return True, "", opts
    if raw in ("—", "-") or unify_value_state(raw)[0] == ST_NOT_APPLICABLE:
        return True, "", opts
    if raw in opts:
        return True, "", opts
    # 填的是另一类产品才用的系列（换热器填了欧标、容器填了公制）：
    # 这时候按编辑距离给「是否想填 英制系列」是误导，直接把话说清楚。
    other = (OD_SERIES_VESSEL if opts == OD_SERIES_EXCH
             else OD_SERIES_EXCH if opts == OD_SERIES_VESSEL else ())
    if raw in other:
        return False, ("外径系列只能选「%s」；「%s」是%s用的系列，不适用于本产品类型"
                       % ("」「".join(opts), raw,
                          "容器" if other == OD_SERIES_VESSEL else "换热器")), opts
    near = _nearest(raw, list(opts))
    reason = "外径系列只能选「%s」，当前「%s」不在其中" % ("」「".join(opts), raw)
    if near:
        reason += "；是否想填「%s」？" % near
    return False, reason, opts


# ---------- 「是/否」开关：允许值（2026-11-18 用户要求限制输入） ----------
# 原版同样是**下拉框**（editable=False），不是自由填写：
#   funcs_cdt_input._merge_container_design_dropdowns:7183
#       {"type": "single", "editable": False, "options": ["是", "否"]}
# 换热器在通用数据页签、容器在设计数据页签，配置是同一份。
# 字典里这条没有「选项」列，所以通用枚举校验（步骤 3）兜不住，
# 界面层还配了下拉框（confirm_dialog._ComboDelegate），这里兜抽取/接口的值。
YES_NO_OPTIONS = ("是", "否")
YES_NO_PARAMS = ("是否以外径为基准*", "是否已外径为基准")


def check_yes_no(value):
    """开关值是否合法。返回 (ok, reason, options)。

    「/」「—」「-」一律放行（模板和联动会写这些，口径同 validate 步骤 1.5）。
    英文 yes/no、true/false 不当合法值 —— 原版下拉只有中文两个选项，
    但提示里直说"应为是/否"，比只说"不在选项内"好懂。
    """
    opts = YES_NO_OPTIONS
    raw = (value or "").strip()
    if not raw:
        return True, "", opts
    if raw in ("—", "-") or unify_value_state(raw)[0] == ST_NOT_APPLICABLE:
        return True, "", opts
    if raw in opts:
        return True, "", opts
    low = raw.lower()
    if low in ("yes", "y", "true", "t", "1"):
        return False, "「%s」应写成「是」；本参数只接受「是」或「否」" % raw, opts
    if low in ("no", "n", "false", "f", "0"):
        return False, "「%s」应写成「否」；本参数只接受「是」或「否」" % raw, opts
    near = _nearest(raw, list(opts))
    reason = "本参数只接受「是」或「否」，当前是「%s」" % raw
    if near:
        reason += "；是否想填「%s」？" % near
    return False, reason, opts


# ---------- 多选 / 固定选项参数（原版 CheckableComboBox，type=multi） ----------
# 「通用数据选项模板」表里登记的 multi 项，值用**全角分号「；」**连接
# （原版 CheckableComboBox.setModelData: "；".join(checkedItems)）。
# 用户 2026-11-18 截图纠正：焊后热处理在换热器通用数据页签里不是「是/否/程序推荐」，
# 而是多选「管程 / 壳程 / 换热管与管板的焊接接头」。
MULTI_OPTIONS = {
    "焊后热处理": ("管程", "壳程", "换热管与管板的焊接接头"),
    "管束防腐要求": ("管内", "管外"),
    "表面处理位置": ("内表面", "外表面"),
}
MULTI_SEP = "；"
# 但**容器设计数据**页签里，原版 _merge_container_design_dropdowns:7199 把
# 「焊后热处理」改写成单选 是/否/程序推荐。两套并存，只能按产品类型分开判。
POST_WELD_HEAT = "焊后热处理"
POST_WELD_HEAT_VESSEL = ("是", "否", "程序推荐")
# 绝热类型：单选（设计数据选项模板 type=single）
INSULATION_PARAMS = ("绝热类型",)
INSULATION_OPTIONS = ("保温", "保冷", "无")


def _is_vessel(form):
    f = str(form or "")
    return f == _FORM_VESSEL or ("容器" in f and "换热" not in f and "热交换" not in f)


def option_spec(param, form=None):
    """固定选项参数的 (可选值, 是否多选)；不受约束的参数返回 None。

    界面层的下拉编辑器、校验层、接口层都从这里取口径，避免三处各写一套。
    form 拿不到（抽取阶段）时给**两套并集**，宁可这一层少报错。
    """
    name = (param or "").strip()
    if name == POST_WELD_HEAT:
        if _is_vessel(form):
            return POST_WELD_HEAT_VESSEL, False
        if str(form or "") == _FORM_EXCH or "换热" in str(form or "") \
                or "热交换" in str(form or ""):
            return MULTI_OPTIONS[name], True
        return tuple(POST_WELD_HEAT_VESSEL) + MULTI_OPTIONS[name], True
    if name in MULTI_OPTIONS:
        return MULTI_OPTIONS[name], True
    if name in INSULATION_PARAMS:
        return INSULATION_OPTIONS, False
    if name in YES_NO_PARAMS:
        return YES_NO_OPTIONS, False
    if name in OD_SERIES_PARAMS:
        return od_series_options(form), False
    return None


def split_multi(value):
    """多选值拆成列表。半角分号/顿号/逗号都当分隔符，全角「；」是标准写法。"""
    raw = (value or "").strip()
    if not raw:
        return []
    for sep in (";", "、", ",", "，"):
        raw = raw.replace(sep, MULTI_SEP)
    return [p.strip() for p in raw.split(MULTI_SEP) if p.strip()]


def check_options(value, param, form=None):
    """固定选项参数取值是否合法。返回 (ok, reason, options)。

    「/」「—」「-」和空串一律放行（联动、模板、未提及都走这些，口径同步骤 1.5）。
    单选要求整串命中；多选逐项检查，报错时把错的那几项点名并给出示例写法。
    """
    spec = option_spec(param, form)
    if not spec:
        return True, "", ()
    opts, multi = spec
    raw = (value or "").strip()
    if not raw:
        return True, "", opts
    if raw in ("—", "-") or unify_value_state(raw)[0] == ST_NOT_APPLICABLE:
        return True, "", opts
    if not multi:
        if raw in opts:
            return True, "", opts
        near = _nearest(raw, list(opts))
        reason = "「%s」只能选「%s」" % ((param or "").strip(), "」「".join(opts))
        if near:
            reason += "；是否想填「%s」？" % near
        else:
            reason += "，当前是「%s」" % raw
        return False, reason, opts
    parts = split_multi(raw)
    bad = [p for p in parts if p not in opts]
    if not bad:
        return True, "", opts
    reason = "「%s」可多选，只能在「%s」里选，多个用「%s」隔开；确实不需要就留空" % (
        (param or "").strip(), "」「".join(opts), MULTI_SEP)
    reasons = []
    for b in bad:
        near = _nearest(b, list(opts))
        reasons.append("「%s」不在其中%s" % (b, "，是否想填「%s」" % near if near else ""))
    return False, reason + "；" + "；".join(reasons), opts


# ---------- 选项归一：把抽取到的各种写法收拢成登记值（2026-11-18 用户要求） ----------
# 用户原话：「做成下拉框，也要保证大语言模型抽取到的信息是在下拉框选项里的」。
# 光靠校验报错是「抽错了让人改」，这里再加一层：能从原文写法无歧义推到标准值的，
# 抽取阶段就改写并留下依据说明，表格里直接落在下拉选项内。
_ALIAS_YES = ("是", "yes", "y", "true", "t", "1", "√", "✓", "有", "需要", "需", "是（基准）")
_ALIAS_NO = ("否", "no", "n", "false", "f", "0", "×", "✗", "无", "不需要", "不需", "否（不适用）")

_OPTION_ALIASES = {
    "是": _ALIAS_YES,
    "否": _ALIAS_NO,
    "英制系列": ("英制", "英制系列", "英标", "英制管"),
    "公制系列": ("公制", "公制系列", "公标", "公制管"),
    "欧标系列": ("欧标", "欧标系列", "欧标管"),
    "美标系列": ("美标", "美标系列", "美标管"),
    "管程": ("管程", "管侧", "管内", "管程侧"),
    "壳程": ("壳程", "壳侧", "管外", "壳程侧"),
    "换热管与管板的焊接接头": ("换热管与管板的焊接接头", "换热管与管板", "管子与管板",
                              "管板焊接接头", "换热管-管板", "管板接头"),
    "管内": ("管内", "管内侧", "管内壁"),
    "管外": ("管外", "管外侧", "管外壁"),
    "内表面": ("内表面", "内壁", "内侧"),
    "外表面": ("外表面", "外壁", "外侧"),
    "保温": ("保温", "保温层", "热保温", "保热"),
    "保冷": ("保冷", "保冷层", "冷保温"),
    "无": ("无", "不保温", "不保冷", "不需要", "没有"),
    "程序推荐": ("程序推荐", "软件推荐", "程序建议", "推荐"),
}
# 末尾这些词在工程表格里常跟着选项一起写（「英制系列」写成「英制」）
_OPTION_TAILS = ("系列", "层", "类型")

# 按参数单独加的映射：原文写的不是选项本身，而是「另一种等价表达」。
# 绝热类型最典型：数据表里常写**材料**（聚氨酯泡沫塑料 / 岩棉），
# 下拉里要的是**保温还是保冷**。这两种材料分别属于保冷/保温，
# 属于工程常识而非猜测，可以直接判定并留下依据（2026-11-18）。
_OPTION_ALIASES_BY_PARAM = {
    "绝热类型": {
        "保冷": ("聚氨酯", "聚氨酯泡沫", "聚氨酯泡沫塑料", "泡沫塑料", "聚异氰脲酸酯",
                 "泡沫玻璃", "酚醛泡沫", "橡塑"),
        "保温": ("岩棉", "硅酸铝", "玻璃棉", "矿棉", "硅酸钙", "珍珠岩",
                 "复合硅酸盐", "微孔硅酸钙", "陶瓷纤维"),
        "无": ("不保温", "不保冷", "无保温", "不设保温"),
    },
}

# 多选参数在原文里常只写「需要 / 不需要」，没写是哪个部位。
# 「需要」→ 按**全部部位**预填（工程上「整体做焊后热处理」就是这个意思），
# 但这是推断，说明里要写清楚、档位降成「需确认」让人核一眼（2026-11-18）。
_MULTI_WHOLE_TOKENS = {
    "焊后热处理": ("需要", "是", "要", "需", "√", "✓", "有", "需要焊后热处理",
                   "要求焊后热处理", "整体焊后热处理", "焊后热处理：需要"),
}

# 提示词里要列出来的固定选项参数（顺序固定，便于人工核对）
_PROMPT_OPTION_PARAMS = (
    "是否以外径为基准*", "外径系列", "绝热类型",
    "焊后热处理", "管束防腐要求", "表面处理位置",
)


def option_prompt_lines(form=None):
    """给大模型看的「参数 → 可选值」清单（写进 system prompt）。

    提示词里不写选项，模型就会照原文随便抄（如「管侧」「Yes」），
    落到下拉框里就是非法值。这里把口径直接告诉它（2026-11-18 用户要求）。
    """
    lines = []
    for name in _PROMPT_OPTION_PARAMS:
        spec = option_spec(name, form)
        if not spec:
            continue
        opts, multi = spec
        lines.append("%s：%s%s" % (name, " / ".join(opts),
                                   "（可多选，多个用「%s」隔开）" % MULTI_SEP if multi else ""))
    return lines


def _match_option(raw, opts, fuzzy=True, param=None):
    """把一个原始写法映射成 opts 里的某个值；推不出来返回 None。

    顺序：原样命中 → 别名表（通用 + 该参数专属）→ 去掉「系列/层/类型」尾巴 → 严格近似。
    近似这里刻意比 _nearest 严：宁可不归一，也不要「保温」被推成「保冷」。
    多选调用时传 fuzzy=False —— 「内外表面」这种把两个选项挤在一起的写法
    做近似会被削成「内表面」，等于把外表面悄悄丢掉，必须留给人工确认。
    """
    v = (raw or "").strip()
    if not v:
        return None
    if v in opts:
        return v
    low = v.lower()
    per_param = _OPTION_ALIASES_BY_PARAM.get((param or "").strip()) or {}
    for canon in opts:
        for alias in tuple(_OPTION_ALIASES.get(canon, ())) + tuple(per_param.get(canon, ())):
            if v == alias or low == alias.lower():
                return canon
    for tail in _OPTION_TAILS:
        if v.endswith(tail) and v[:-len(tail)] in opts:
            return v[:-len(tail)]
    if not fuzzy:
        return None
    best, best_d = None, 10 ** 9
    for c in opts:
        d = _levenshtein(v, c)
        ratio = float(d) / max(len(v), len(c))
        if d <= (1 if max(len(v), len(c)) <= 4 else 2) and ratio < 0.34 and d < best_d:
            best, best_d = c, d
    return best


def normalize_option_value(value, param, form=None):
    """把抽取到的写法归一成登记选项。返回 (新值, 说明)。

    推不出来就原样返回（说明为空串），交给 validate 报错让用户从下拉里选 ——
    不能瞎猜：把「是」硬塞进多选、把「管侧」当「壳程」都会悄悄算错。
    """
    spec = option_spec(param, form)
    if not spec:
        return value, ""
    opts, multi = spec
    raw = (value or "").strip()
    if not raw or raw in ("—", "-") or unify_value_state(raw)[0] == ST_NOT_APPLICABLE:
        return value, ""

    if not multi:
        hit = _match_option(raw, opts, param=param)
        if hit and hit != raw:
            per = _OPTION_ALIASES_BY_PARAM.get((param or "").strip()) or {}
            is_material = any(raw == a or raw.lower() == a.lower()
                              for aliases in per.values() for a in aliases)
            if is_material:
                # 绝热类型这类：原文写的是材料名，归到「保温/保冷」要说清楚依据
                return hit, "原文写「%s」（材料名），按材料归类为「%s」" % (raw, hit)
            return hit, "原文写「%s」，已归一为「%s」" % (raw, hit)
        return value, ""

    # 多选但原文只写「需要/是」——没写部位，按全部部位预填并标成推断
    whole = _MULTI_WHOLE_TOKENS.get((param or "").strip()) or ()
    if raw in whole or raw.lower() in {t.lower() for t in whole}:
        return (MULTI_SEP.join(opts),
                "推断：原文只写「%s」，没指明部位，已按全部部位预填，请核对" % raw)

    out, notes = [], []
    for part in split_multi(raw):
        hit = _match_option(part, opts, fuzzy=False, param=param)
        if not hit:
            return value, ""          # 有一项认不出就整体不动，免得改出半个对值
        if hit != part:
            notes.append("「%s」→「%s」" % (part, hit))
        if hit not in out:
            out.append(hit)
    if not out:
        return value, ""
    return (MULTI_SEP.join(out),
            ("多选项按选项归一：%s" % "；".join(notes)) if notes else "")


def normalize_option_rows(rows, form=None):
    """把一批行的值归一成登记选项（就地改）。返回改了几行。

    只动「值不在登记选项里」的行，原串留在 row["raw"]、说明接到 reason，
    用户点依据能看出「原文写 XX，已归一为 YY」。
    模板默认值、联动写的「/」「—」不动（normalize_option_value 内部放行）。
    """
    n = 0
    for r in rows or []:
        name = (r.get("param") or "").strip()
        if not option_spec(name, form):
            continue
        old = r.get("value") or ""
        new, note = normalize_option_value(old, name, form)
        if new != old:
            r["raw"] = r.get("raw") or old
            r["value"] = new
            n += 1
        if note:
            r["reason"] = ("%s；%s" % (r.get("reason"), note)
                           if r.get("reason") else note)
            # 「原文只写需要 → 按全部部位预填」是推断，不能挂「已解析」，
            # 标成需确认（std_table.SRC_CONFLICT 的字面值，这里不 import 免循环）
            if note.startswith("推断") and r.get("source") == "pdf":
                r["source"] = "conflict"
    return n


# ------------------------------------------------------------------
# 字典加载
# ------------------------------------------------------------------
_dict_cache = {}


def load_dict():
    """加载 param_dict.json。返回 (params_by_name, raw)。失败返回 ({}, {})。"""
    if "d" in _dict_cache:
        return _dict_cache["d"]
    params = {}
    raw = {}
    try:
        with open(config.DICT_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        for item in (raw.get("data") or {}).get("设计数据") or []:
            name = (item.get("参数名称") or "").strip()
            if not name:
                continue
            params[name] = {
                "参数名称": name,
                "参数单位": (item.get("参数单位") or "").strip(),
                "所属类型": item.get("所属类型") or ["all"],
                "选项": item.get("选项") or [],
                "单选": item.get("单选", True),
                "side": NONE if name in SINGLE_SIDE_PARAMS else BOTH,
                "derived": name in DERIVED_PARAMS or name.rstrip("*") in DERIVED_PARAMS,
                "derived_reason": DERIVED_PARAMS.get(name) or DERIVED_PARAMS.get(name.rstrip("*"), ""),
                "required": name.endswith("*"),
            }
    except Exception as e:
        raw = {"error": "%s: %s" % (type(e).__name__, e)}
    _dict_cache["d"] = (params, raw)
    return _dict_cache["d"]


def dict_status():
    """给界面显示字典来源。"""
    params, raw = load_dict()
    return {
        "n": len(params),
        "source": raw.get("source") or "未加载",
        "error": raw.get("error"),
        "path": config.DICT_PATH,
    }


def params_for_type(product_type):
    """按产品类型过滤可用参数。"""
    params, _ = load_dict()
    out = {}
    for name, spec in params.items():
        types = spec["所属类型"]
        if "all" in types or not product_type or product_type in types:
            out[name] = spec
    return out


# ------------------------------------------------------------------
# 侧位拆分
# ------------------------------------------------------------------

def split_side(raw_value, side_hint=BOTH):
    """
    把一个原文值拆成 (壳程值, 管程值)。

    三种形态：
      "3.2"            → (3.2, 3.2)     单值，管壳程同值（side_hint=both）
      "3.2/4"          → (3.2, 4)       壳程/管程（数据表表格列序就是先壳后管）
      "管程 4，壳程 3.2" → 按标签取

    ⚠ 单值到底该填一侧还是两侧，由 side_hint 决定，不在这里猜。
      容器（single）传给 split_side 时调用方直接取第一个返回值。
    """
    v = (raw_value or "").strip()
    if not v:
        return "", ""

    # 1) 带明确标签的
    m_shell = re.search(r"壳程[^0-9\-]{0,4}([-+]?\d+(?:\.\d+)?)", v)
    m_tube = re.search(r"管程[^0-9\-]{0,4}([-+]?\d+(?:\.\d+)?)", v)
    if m_shell or m_tube:
        sh = m_shell.group(1) if m_shell else ""
        tu = m_tube.group(1) if m_tube else ""
        return sh, tu

    # 2) 斜杠/斜线分隔，且两侧都是数字：先壳后管
    m = re.match(r"^\s*([-+]?\d+(?:\.\d+)?)\s*[/／]\s*([-+]?\d+(?:\.\d+)?)\s*$", v)
    if m:
        return m.group(1), m.group(2)

    # 3) 纯数字（可能带单位）：单值
    m = re.match(r"^\s*([-+]?\d+(?:\.\d+)?)\s*([^\d\s].*)?$", v)
    if m:
        num = m.group(1)
        if side_hint == TUBE:
            return "", num
        if side_hint == SHELL:
            return num, ""
        return num, num

    # 4) 非数字（枚举/文本）：两侧同值，交给校验层判断是否合法枚举
    return v, v


def unify_value_state(raw_value):
    """
    判断原文值属于哪一态。这是防「- 被读成 0」的唯一入口。

      返回 (status, cleaned)
        "-"        → (not_applicable, "")
        ""         → (empty, "")
        "0"        → (found, "0")        ← 真的就是零
        "3.2"      → (found, "3.2")
    """
    v = (raw_value or "").strip()
    if not v:
        return ST_EMPTY, ""
    if v in _NA_TOKENS:
        return ST_NOT_APPLICABLE, ""
    # 全角横线、长破折号统一
    if re.fullmatch(r"[-—–－_/\\~≈\s]+", v):
        return ST_NOT_APPLICABLE, ""
    return ST_FOUND, v


# ------------------------------------------------------------------
# 数值归一
# ------------------------------------------------------------------

_CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
           "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def to_number(text):
    """
    宽松转数字。工程文件里常见 "3.2 MPa" "100%" "1.0" "～60ppm"。
    转不了返回 None —— 调用方据此判定"不是数值"，不要硬转成 0。
    """
    if text is None:
        return None
    s = str(text).strip()
    if not s:
        return None
    s = s.replace("，", ".").replace("。", ".").replace("Ｏ", "0")
    m = re.search(r"[-+]?\d+(?:\.\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def format_num(x):
    """3.20 → '3.2'，500.0 → '500'。写库前统一格式。"""
    if x is None:
        return ""
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return ("%.4f" % x).rstrip("0").rstrip(".")


# ------------------------------------------------------------------
# 校验
# ------------------------------------------------------------------

def validate(items, form=None):
    """
    items: [{"param","side","value","unit","status"}]  侧位已展开后的行
    form:  产品类型（管壳式热交换器 / 卧式容器）。只影响外径系列的允许值；
           拿不到就给两套并集。
    返回 (errors, warnings)，两条列表，元素形如
        {"row": idx, "param","side","value","reason","suggest_value"}
    """
    errors, warnings = [], []
    params, _ = load_dict()

    # 先建参数名 → 各侧数值 的索引，供跨参数联动校验用
    by_param = {}
    for it in items:
        if it.get("status") != ST_FOUND:
            continue
        by_param.setdefault(it["param"], {})[it["side"]] = it.get("value") or ""

    for idx, it in enumerate(items):
        pname = it.get("param") or ""
        side = it.get("side") or NONE
        raw = (it.get("value") or "").strip()
        status = it.get("status") or ST_FOUND
        spec = params.get(pname)

        # 1) 原文不适用 / 留空：不算错，但必填项要提醒
        if status == ST_NOT_APPLICABLE:
            if spec and spec["required"]:
                warnings.append(_mk(idx, it, "原文标注为「-」（不适用），必填项请人工确认是否真的不适用"))
            continue
        # 1.5) 「不适用」写法一律放行：模板默认「—」、联动填的「/」都是
        #      合法值（原条件输入界面就允许直接带它们落库），不能当非法数值报错。
        #      2026-11-10 用户反馈「—」被标红；2026-11-16 外径/外径系列联动填「/」
        #      同理会误报，这里统一按 unify_value_state 的判定放行。
        if raw in ("—", "-") or unify_value_state(raw)[0] == ST_NOT_APPLICABLE:
            continue
        if status == ST_EMPTY or not raw:
            if spec and spec["required"]:
                warnings.append(_mk(idx, it, "必填参数原文未给出"))
            continue

        # 2) 派生字段：Agent 填了就是越界
        if pname in DERIVED_PARAMS:
            errors.append(_mk(idx, it, "该参数由程序派生（%s），不应由 Agent 填值"
                              % DERIVED_PARAMS[pname], suggest_value=""))
            continue

        # 2.5) 外径系列：原版是下拉框，只有登记的几个值能选（2026-11-18 用户要求）
        #      字典里这条没有「选项」列，所以不能靠步骤 3 的通用枚举校验兜住。
        if pname in OD_SERIES_PARAMS:
            ok, why, od_opts = check_od_series(raw, form)
            if not ok:
                err = _mk(idx, it, why)
                err["options"] = list(od_opts)
                errors.append(err)
            continue

        # 2.6) 「是/否」开关：原版是下拉框（editable=False），只能选「是」或「否」
        #      （2026-11-18 用户要求限制输入；界面层另有下拉编辑器，这里兜底）
        if pname in YES_NO_PARAMS:
            ok, yn_why, yn_opts = check_yes_no(raw)
            if not ok:
                err = _mk(idx, it, yn_why)
                err["options"] = list(yn_opts)
                errors.append(err)
            continue

        # 2.7) 多选 / 固定选项（焊后热处理、管束防腐要求、表面处理位置、绝热类型）
        #      原版是 CheckableComboBox（type=multi）和 editable=False 的下拉，
        #      填法不对就是硬错误。多选值以「；」分隔，逐项校验（2026-11-18）。
        if pname in MULTI_OPTIONS or pname in INSULATION_PARAMS \
                or pname == POST_WELD_HEAT:
            ok, why, opts = check_options(raw, pname, form)
            if not ok:
                err = _mk(idx, it, why)
                err["options"] = list(opts)
                errors.append(err)
            continue

        # 3) 枚举类：必须在库里登记的选项内
        #
        # 注意数值等价：库里选项是 "1.0"，原文写的是 "1"，
        # 这两者是同一个值，不该报错（实测焊接接头系数就踩到）。
        opts = (spec or {}).get("选项") or []
        if opts:
            if raw not in opts and _num_equals_some(raw, opts) is None:
                near = _nearest(raw, opts)
                err = _mk(idx, it, "「%s」不在系统登记的选项内" % raw
                          + ("；是否想填「%s」？" % near if near else ""))
                err["suggest_value"] = near or ""
                err["options"] = opts
                errors.append(err)
            continue

        # 4) 数值类：单位已知的都是数值参数
        unit = (it.get("unit") or (spec or {}).get("参数单位") or "").strip()
        if unit and unit not in ("", "年", "度", "°", "g", "级"):
            num = to_number(raw)
            if num is None:
                errors.append(_mk(idx, it, "「%s」不是合法数值（单位 %s）" % (raw, unit),
                                  suggest_value=_strip_unit(raw)))
                continue
            # 4.1 特定参数的取值范围（对齐 funcs_def_check.py 的判定口径）
            _check_range(idx, it, pname, num, by_param, errors, warnings)
        elif unit in ("年", "度", "°", "g"):
            if to_number(raw) is None and raw not in opts:
                warnings.append(_mk(idx, it, "看起来不是数值，请核对"))

        # 5) 单位与库里登记的单位是否一致（提示级，不阻断）
        dict_unit = (spec or {}).get("参数单位") or ""
        if dict_unit and it.get("unit") and it["unit"] != dict_unit:
            warnings.append(_mk(idx, it, "单位「%s」与系统登记的单位「%s」不同，建议换算"
                              % (it["unit"], dict_unit)))

    # 6) 跨参数联动：焊接接头系数只能 0<x<=1
    for idx, it in enumerate(items):
        if it.get("param") == "焊接接头系数*" and it.get("status") == ST_FOUND:
            n = to_number(it.get("value"))
            if n is not None and not (0 < n <= 1):
                errors.append(_mk(idx, it, "焊接接头系数取值应在 (0, 1] 之间，当前 %s" % it["value"]))

    # 7) 跨参数联动：设计温度 必须 >= 最低设计温度
    dmax = _first_num(by_param.get("设计温度（最高）*"))
    dmin = _first_num(by_param.get("最低设计温度"))
    if dmax is not None and dmin is not None and dmin > dmax:
        for idx, it in enumerate(items):
            if it.get("param") == "最低设计温度":
                errors.append(_mk(idx, it, "最低设计温度(%s) 高于 设计温度最高值(%s)"
                                  % (it.get("value"), format_num(dmax))))
    return errors, warnings


def _check_range(idx, it, pname, num, by_param, errors, warnings):
    """特定参数的取值约束。规则口径直接对齐 funcs_def_check.py。"""
    if "设计压力*" in pname or pname.startswith("设计压力"):
        if num <= 0:
            errors.append(_mk(idx, it, "设计压力必须大于 0"))
        elif num > 35:
            warnings.append(_mk(idx, it, "设计压力 %s MPa 超过 35 MPa，属超高压范围，请确认"
                                % format_num(num)))
    elif pname == "工作压力":
        # check_work_pressure：必须 < 35
        if num < 0:
            errors.append(_mk(idx, it, "工作压力不能为负"))
        elif num >= 35:
            errors.append(_mk(idx, it, "工作压力必须小于 35 MPa"))
        dp = _first_num(by_param.get("设计压力*"))
        if dp is not None and num > dp:
            errors.append(_mk(idx, it, "工作压力(%s) 不应大于设计压力(%s)"
                              % (format_num(num), format_num(dp))))
    elif pname == "公称直径*":
        if num <= 0:
            errors.append(_mk(idx, it, "公称直径必须大于 0"))
        elif abs(num - round(num)) > 1e-9:
            errors.append(_mk(idx, it, "公称直径必须是整数（mm）"))
    elif pname == "腐蚀裕量*":
        if num < 0:
            errors.append(_mk(idx, it, "腐蚀裕量不能为负"))
        elif num > 10:
            warnings.append(_mk(idx, it, "腐蚀裕量 %s mm 偏大，请确认" % format_num(num)))
    elif pname.startswith("设计温度") or pname == "最低设计温度":
        # check_design_temp_max/min：低于 -269℃ 判不合理
        if num < -269:
            errors.append(_mk(idx, it, "低于 -269℃，超出介质工作温度界限，不合理"))
        elif num > 700:
            warnings.append(_mk(idx, it, "设计温度 %s ℃ 偏高，请确认材料适用性" % format_num(num)))
    elif "工作温度" in pname or pname == "最高（低）工作温度":
        if num < -269:
            errors.append(_mk(idx, it, "工作温度低于 -269℃，不合理"))
    elif pname == "介质密度" or pname == "介质密度*":
        if num <= 0:
            errors.append(_mk(idx, it, "介质密度必须大于 0"))
    elif pname == "隔板两侧压力差值*（可取隔板两侧计算压降2倍）":
        if num < 0:
            errors.append(_mk(idx, it, "隔板两侧压力差值不能为负"))
    elif pname == "外径*":
        if num <= 0:
            errors.append(_mk(idx, it, "外径必须大于 0"))
    elif pname == "容器壳体长度*":
        if num <= 0:
            errors.append(_mk(idx, it, "容器壳体长度必须大于 0"))
    elif pname == "基本风压":
        if num < 0:
            errors.append(_mk(idx, it, "基本风压不能为负"))


def _mk(idx, it, reason, suggest_value=None):
    d = {"row": idx, "param": it.get("param"), "side": it.get("side"),
         "value": it.get("value"), "reason": reason}
    if suggest_value is not None:
        d["suggest_value"] = suggest_value
    return d


def _first_num(side_map):
    if not side_map:
        return None
    for v in side_map.values():
        n = to_number(v)
        if n is not None:
            return n
    return None


def _strip_unit(raw):
    m = re.search(r"[-+]?\d+(?:\.\d+)?", str(raw or ""))
    return m.group(0) if m else ""


def _num_equals_some(raw, opts):
    """
    raw 是否与 opts 里某个选项数值等价。等价则返回那个选项，否则 None。

    为什么需要：
        库里「焊接接头系数*」的选项登记成 "1.0"/"0.9"/"0.85"/"0.8"，
        但数据表原文写的是 "1"。字符串比对会判成"不在选项内"，
        用户看到红杠其实是被冤枉的。
    """
    a = to_number(raw)
    if a is None:
        return None
    for o in opts:
        b = to_number(o)
        if b is not None and abs(a - b) < 1e-9:
            return o
    return None


def _nearest(word, candidates):
    """编辑距离找最接近的选项，给「是否想填 X」提示。"""
    if not word or not candidates:
        return None
    word = str(word).strip()
    best, best_d = None, 10 ** 9
    for c in candidates:
        d = _levenshtein(word, c)
        limit = max(1, int(max(len(word), len(c)) * 0.5))
        if d <= limit and d < best_d:
            best, best_d = c, d
    return best


def _levenshtein(a, b):
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# ------------------------------------------------------------------
# 别名词典：文档里的写法 → 库里的参数名
# 这张表是「抽取准确率」的关键，必须手工维护
# ------------------------------------------------------------------

ALIASES = {
    "设计压力*": ["设计压力", "设计压力—内压/外压", "设计压力—内压", "设计压力(内压/外压)",
              "Design press", "Design pressure", "设计压力内压外压"],
    "设计温度（最高）*": ["设计温度", "设计温度（最高）", "Design temp", "最高设计温度"],
    "最低设计温度": ["最低设计温度", "设计温度（最低）"],
    "工作压力": ["工作压力", "操作压力", "最高操作压力", "Max. operating press"],
    "最高允许工作压力": ["最高允许工作压力", "MAWP", "最高允许工作压力(MAWP)"],
    "设计温度（最高）": ["设计温度最高"],
    "工作温度（入口）": ["工作温度入口", "进口温度", "入口温度", "温度: 进口"],
    "工作温度（出口）": ["工作温度出口", "出口温度", "温度: 出口"],
    "公称直径*": ["公称直径", "DN", "壳体内径", "Shell I. D", "Shell ID", "内径"],
    "腐蚀裕量*": ["腐蚀裕量", "腐蚀裕量/衬里/复合层", "Corrosion allowance",
              "Corrosion allowance/lining/composite layer", "腐蚀裕度"],
    "焊接接头系数*": ["焊接接头系数", "焊缝系数", "Welded splice coefficient", "接头系数"],
    "介质（组分）": ["介质", "介质组分", "流体名称", "Liquid name", "介质名称"],
    "介质（相态）": ["相态", "介质相态", "介质状态"],
    "介质密度": ["介质密度", "密度", "Density"],
    "介质密度*": ["介质密度", "密度"],
    "介质入口流速": ["介质入口流速", "流速", "Flow rate", "入口流速"],
    "超压泄放装置": ["超压泄放装置", "泄放装置", "安全阀"],
    "耐压试验类型*": ["耐压试验类型", "压力试验—液压/气压", "压力试验-液压/气压",
                "耐压试验方式", "Press. test-hydraulic/penumatic"],
    "耐压试验温度": ["耐压试验温度", "试验温度"],
    "耐压试验介质": ["耐压试验介质", "试验介质"],
    "耐压试验介质密度": ["耐压试验介质密度", "试验介质密度"],
    "自定义耐压试验压力（卧）": ["自定义耐压试验压力（卧）", "自定义耐压试验压力(卧)", "耐压试验压力(卧)"],
    "自定义耐压试验压力（立）": ["自定义耐压试验压力（立）", "自定义耐压试验压力(立)", "耐压试验压力(立)"],
    # 注意：不要收 "气密试验压力"/"Penumatic test press"
    # —— 数据表里那是「气密试验压力 4 MPa」这个独立数值参数，
    #    拿它填「泄漏试验类型」会得到 "4"，语义完全错位。
    "泄漏试验类型": ["泄漏试验类型", "泄漏试验方式", "气密试验", "气密性试验",
               "Leak test type"],
    "绝热类型": ["绝热类型", "保温/保冷", "保温（保冷）", "Heat/cold insulation"],
    "绝热材料": ["绝热材料", "保温材料", "保温（保冷）材料", "Heat/cold insulation material"],
    "绝热材料厚度": ["绝热材料厚度", "保温厚度", "保温（保冷）厚度", "保冷厚度",
               "Heat/cold insulation thickness", "保温/保冷厚度",
               "保温（保冷）材料厚度"],
    "绝热材料密度": ["绝热材料密度", "保温材料密度"],
    "液柱静压力": ["液柱静压力", "静压力"],
    "管板设计压差": ["管板设计压差", "管板压差"],
    "隔板两侧压力差值*（可取隔板两侧计算压降2倍）": [
        "隔板两侧压力差值", "隔板两侧压力差", "隔板压差", "两侧压力差值"],
    "沿长度平均的换热管金属温度*": ["沿长度平均的换热管金属温度", "换热管金属温度", "平均管壁温度"],
    "沿长度平均的壳程圆筒金属温度*": ["沿长度平均的壳程圆筒金属温度", "壳程圆筒金属温度",
                          "平均壳壁温度"],
    "是否以外径为基准*": ["是否以外径为基准", "以外径为基准"],
    "外径系列*": ["外径系列"],
    "外径*": ["外径", "外径（mm）"],
    "容器壳体长度基准*": ["容器壳体长度基准", "壳体长度基准"],
    "容器壳体长度*": ["容器壳体长度", "壳体长度", "筒体长度"],
    "最高（低）工作温度": ["最高工作温度", "最低工作温度", "最高/最低工作温度"],
    "装量系数": ["装量系数", "充装系数"],
    "使用年限": ["使用年限", "设计使用年限"],
    "地震设防烈度": ["地震设防烈度", "抗震设防烈度", "Seismic fortification intensity"],
    "地震加速度": ["地震加速度"],
    "地震分组": ["地震分组"],
    "基本风压": ["基本风压", "单位基本风压", "Fundamental wind press"],
    "场地土类别": ["场地土类别", "场地土地类别", "Site soil type"],
    "地面粗糙度": ["地面粗糙度"],
    "雪压值": ["雪压值", "雪载荷"],
    "焊后热处理": ["焊后热处理", "PWHT", "焊后热处理 PWHT"],
    "硬度试验标准": ["硬度试验标准"],
    "硬度试验合格指标": ["硬度试验合格指标"],
    "表面处理位置": ["表面处理位置"],
    "表面处理标准": ["表面处理标准"],
    "表面处理合格级别": ["表面处理合格级别"],
    "介质特性（毒性危害程度）": ["介质特性（毒性危害程度）", "毒性危害程度", "毒性程度"],
    "介质特性（爆炸危险程度）": ["介质特性（爆炸危险程度）", "爆炸危险程度", "爆炸危险"],
    "介质特性（是否液化气体）": ["介质特性（是否液化气体）", "是否液化气体"],
}

# 反查：别名 → 标准参数名
ALIAS_INDEX = {}
for _std, _als in ALIASES.items():
    ALIAS_INDEX[_std] = _std
    for _a in _als:
        _a2 = _a.replace(" ", "").lower()
        # 短别名容易误伤（如"密度"会命中"介质密度"以外的东西），只登记不主动用
        ALIAS_INDEX.setdefault(_a2, _std)


def match_param_name(text):
    """
    把文档里的一个标签（可能带英文对照、星号、空格）对到标准参数名。
    对不上返回 None —— 宁可漏抽，也不抽错。
    """
    if not text:
        return None
    params, _ = load_dict()
    t = re.sub(r"[\s　]+", "", str(text)).rstrip(":：")
    t = t.replace("＊", "*")
    if t in params:
        return t
    # 精确别名
    if t.lower() in ALIAS_INDEX:
        return ALIAS_INDEX[t.lower()]
    # 去星号再试
    t2 = t.rstrip("*")
    for name in params:
        if name.rstrip("*") == t2:
            return name
    return None

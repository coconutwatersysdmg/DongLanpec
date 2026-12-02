# -*- coding: utf-8 -*-
"""
把读出来的管口行，打包成一份**能往下游递的 JSON**。

为什么要单独一层：PDF 表格的列名是排版产物（「序号」列里装的其实是管口代号），
下游要的是项目管口表的列名、固定顺序、以及"哪列现在还空着"这类元信息。
两者混在一起，改一个显示顺序就可能把下游弄崩。

这里只做"结构"上的转换，不做取值转换：
- PDF 表头原文 -> 项目表字段名（管口功能、公称尺寸、压力等级 …），原样照抄值。
  映射表是 `FIELD_MAP`，左边与 PDF 表头一字不差，右边是最终叫法
- 输出固定 17 列（`NOZZLE_FIELDS`），顺序与项目管口表一致；
  图纸上还没有的列先给 ""，并集中列在 `empty_fields` 里
- 公称尺寸 / 压力等级输出成 {"值", "单位"} 两个键：值只留数字，单位取自表头代号
  （DN / PN）。其余字段仍是字符串
- 空单元格写成 ""，不省略键：下游不用 `.get()`，也不会因为某行缺字段而错位

字段一旦定下来就不要再改语义（要改就升 schema 版本号）。

用法：
    from agent.export import build, dumps, save
    payload = build(rows, file=..., path=..., page=4)
    save(payload, "out.json")
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

# 结构版本：字段增删/语义变化时 +1，下游据此判断兼容性
SCHEMA = "dlp.nozzle-list/7"   # /7：管口所属元件/轴向定位基准/轴向定位距离改由主视图判定

# 输出字段：顺序即 JSON 里的顺序，与项目管口表的列顺序完全一致。
# 改顺序 = 改下游，别随手动；要动先升 SCHEMA。
NOZZLE_FIELDS = [
    "序号",            # 结果行号，程序生成
    "管口代号",        # PDF「序号」列原文
    "管口功能",        # PDF「名称」列原文
    "管口用途",        # 暂空
    "公称尺寸",        # PDF「公称直径」列原文
    "法兰标准",
    "压力等级",        # PDF「公称压力」列原文
    "法兰型式",        # 暂空
    "密封面型式",      # PDF「法兰密封面型式」列原文
    "焊端规格",        # 暂空
    "管口所属元件",    # 主视图：管箱圆筒 / 壳体圆筒
    "轴向定位基准",    # 主视图：左基准线 / 右基准线
    "轴向定位距离",    # 主视图：居中 / 程序推荐
    "轴向夹角",        # 暂空
    "周向方位",        # 左视图判的朝向：0/90/180/-90；不知道填 null，不是 0
    "偏心距",          # 暂空
    "外伸高度",        # PDF「开口外伸高度」列原文
]

# 图纸上读不到、先占位的字段。占位值是空串，不省略键——
# 下游按列取值时不会错位，也一眼能看出"这列还没接"。
# 图纸上**永远**没有对应信息的列。管口所属元件 / 轴向定位基准 / 轴向定位距离
# 以前也在这张清单里，现在改由主视图判（agent/axial.py）：判得出来就有值，
# 判不出来仍给 ""，但那是"这次没认出来"，不是"图纸上没这项"，所以不再列进这里——
# 下游不该把这两件事混成一个判断。
EMPTY_FIELDS = frozenset({
    "管口用途", "法兰型式", "焊端规格", "轴向夹角", "偏心距",
})

# 带单位的两个字段：值 + 代号，输出成 {"值": …, "单位": …}。
# 单位**不写死**：国内图纸表头是「公称压力 PN（MPa）」「公称直径 DN（mm）」，
# 美标图纸是「NPS」「Class」。判定顺序见 doc_import.detect_units：
#   表头文字 -> 单元格自带的代号 -> 都没有就留空并提示人工确认
# 不记括号里的 MPa / mm：那是量的量纲，Class150 用不上，记进去会误导下游换算。
UNIT_FIELDS = {"公称尺寸": "", "压力等级": ""}

# 单位体系的写法（小写比对）。只收代号，不收物理单位。
UNIT_WORDS = {
    "DN": ("dn", "公称通径"),
    "NPS": ("nps", "英寸", "inch"),
    "PN": ("pn",),
    "Class": ("class", "磅级"),
}

# 单元格自带代号的写法：DN300 / NPS 2 / PN16 / Class150 / CL150
_UNIT_PREFIX = re.compile(r"^\s*(NPS|DN|PN|CLASS|CL)\s*[:：]?\s*", re.I)


def split_unit(text: str) -> tuple:
    """把「PN16」拆成 ("PN", "16")。没有代号前缀时返回 ("", 原文)。

    代号跟着值一起出现在单元格里的情况不少（尤其美标表），这时候
    以单元格为准更靠谱——一行一个管口，同一列里混着写也认得出。
    """
    raw = (text or "").strip()
    m = _UNIT_PREFIX.match(raw)
    if not m:
        return "", raw
    token = m.group(1).upper()
    unit = "Class" if token in ("CL", "CLASS") else token
    return unit, raw[m.end():].strip()


def with_unit(text: str, default_unit: str = "") -> Dict[str, str]:
    """「200」+ DN -> {"值": "200", "单位": "DN"}。

    单元格里带代号就按它（DN300 → 值 300、单位 DN），否则用表头判出来的单位。
    两个都没有时单位是空串——**不知道就空着**，别拿 DN 冒充美标表。
    """
    unit, value = split_unit(text)
    return {"值": value, "单位": unit or default_unit}

# PDF 表头原文 -> 输出字段。
# 左边必须与 PDF 表格里的表头一字不差（读单元格靠它），右边是最终对外叫法。
# 没列进来的 PDF 列（接管等级等）目前不输出。
FIELD_MAP = [
    ("序号",           "管口代号"),
    ("名称",           "管口功能"),
    ("公称直径",       "公称尺寸"),
    ("法兰标准",       "法兰标准"),
    ("公称压力",       "压力等级"),
    ("法兰密封面型式", "密封面型式"),
    ("开口外伸高度",   "外伸高度"),
]

VALUE_NOTE = ("表格里的取值均为 PDF 单元格原文，未做单位换算、未做别名映射、未按项目取值体系校验；"
              "公称尺寸 / 压力等级的「单位」取自表头代号（DN / PN / NPS / Class），不是物理单位；"
              "周向方位与「管口所属元件 / 轴向定位基准 / 轴向定位距离」是从图纸上判出来的，"
              "判定依据和待人工确认项见 azimuth / axial 两节")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = os.path.join(ROOT, "output")


# ---------------------------------------------------------------- 结构
def nozzle_item(row: Dict[str, str], index: int,
                azimuth: Optional[Dict[str, float]] = None,
                units: Optional[Dict[str, str]] = None,
                axial: Optional[Dict[str, Dict[str, str]]] = None) -> Dict[str, Any]:
    """一行原始数据 -> nozzles 里的一项。17 个键全给，暂空的是 ""。

    row 的键是 PDF 表头原文（见 FIELD_MAP 左边），输出键是项目管口表的列名。
    公称尺寸 / 压力等级是 {"值", "单位"}，其余是字符串。
    units 是这一列判出来的单位（DN / NPS / PN / Class）；不给就只认单元格里自带的代号。
    azimuth 是 {管口代号: 周向方位}，来自左视图（agent/azimuth.py）。图上没标、
    或没认出来的管口这里是 None——不是 0，别把"不知道"当成"正上方"。
    axial 是 {管口代号: {管口所属元件, 轴向定位基准, 轴向定位距离}}，来自主视图
    （agent/axial.py）。没认出来的管口不给键，这三列保持 ""——同样是"不知道"，
    不拿默认值填空。
    """
    item: Dict[str, Any] = dict.fromkeys(NOZZLE_FIELDS, "")
    item["序号"] = index
    for pdf_name, out_key in FIELD_MAP:
        item[out_key] = str(row.get(pdf_name, "") or "").strip()
    for out_key in UNIT_FIELDS:
        item[out_key] = with_unit(item[out_key], (units or {}).get(out_key, ""))
    item["周向方位"] = (azimuth or {}).get(item["管口代号"])
    for key, value in ((axial or {}).get(item["管口代号"]) or {}).items():
        if key in item:
            item[key] = value
    # 按 NOZZLE_FIELDS 重建，确保顺序与项目表一致（Python 3.7+ dict 有序）
    return {key: item[key] for key in NOZZLE_FIELDS}


def build(rows: List[Dict[str, str]],
          *,
          file: str = "",
          path: str = "",
          page: Optional[int] = None,
          sheet: Optional[int] = None,
          sheet_total: Optional[int] = None,
          raw_rows: int = 0,
          notes: Optional[List[str]] = None,
          expanded: bool = True,
          azimuth: Optional[Dict[str, Any]] = None,
          units: Optional[Dict[str, str]] = None,
          axial: Optional[Dict[str, Any]] = None,
          created_at: Optional[str] = None) -> Dict[str, Any]:
    """打包成完整 JSON 结构（dict）。rows 为已展开、已去「数量」列的行。

    units: {"公称尺寸": "DN"|"NPS"|"", "压力等级": "PN"|"Class"|""}，
           由 doc_import 从表头/单元格判出来。空串表示没判出体系。
    """
    source: Dict[str, Any] = {
        "file": file or "",
        "path": os.path.abspath(path) if path else "",
        # page 是这份 PDF 的第几页；sheet 是图纸页号（页脚「第8页 共46页」里的 8）。
        # 数据表常从几十页里截几页给过来，两者不等，回原件查要用 sheet。
        "page": page,
        "sheet": sheet,
        "sheet_total": sheet_total,
        "raw_rows": raw_rows or len(rows),
        "count": len(rows),
        "expanded": bool(expanded),
        "extractor": "pdfplumber",
    }

    return {
        "schema": SCHEMA,
        "created_at": created_at or datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": source,
        "note": VALUE_NOTE,
        # 出处：只列"输出字段名与 PDF 表头不一致"的那几个（管口功能 <- 名称……），
        # 两边同名的（法兰标准）不占地方。回原件核对时按这张表翻列名。
        "field_sources": {out_key: pdf_name for pdf_name, out_key in FIELD_MAP
                          if pdf_name != out_key},
        # 暂空字段：图纸上还没有对应信息，先占位。下游看见这个列表就知道
        # 哪几列现在一定是空的，不用逐行判断是自己读丢了还是本来没有
        "empty_fields": [key for key in NOZZLE_FIELDS if key in EMPTY_FIELDS],
        # 这两列的单位是**判出来的**，不是固定的：国内图纸 DN/PN、美标 NPS/Class。
        # 放在根部让下游一眼看到"这份表按哪套体系读的"，空串表示表头没写、需人工确认
        "units": {key: (units or {}).get(key, "") for key in UNIT_FIELDS},
        "nozzles": [nozzle_item(r, i, (azimuth or {}).get("by_code"), units,
                                (axial or {}).get("by_code"))
                    for i, r in enumerate(rows, 1)],
        # 左视图上按**管口朝向**判出的周向方位，只有四个值：0 / 90 / 180 / -90
        # （正上 / 正右 / 正下 / 正左）。detail 里带判定方法与置信度，
        # needs_review 是程序不肯猜、必须人工补的那些
        "azimuth": azimuth,
        # 主视图上按轴向位置判的元件归属与定位基准（agent/axial.py）：
        # 管箱圆筒 / 壳体圆筒 + 左基准线 / 右基准线 + 居中 / 程序推荐。
        # 没认出主视图时 ok=false 并带 error，三列保持 ""，不拿默认值填
        "axial": axial,
        # 进表前还得人的确认的地方（没做换算、名称对不上项目词表等）
        "pending": list(notes or []),
    }


def dumps(payload: Dict[str, Any]) -> str:
    """固定格式：中文不转义、两空格缩进、结尾带换行（对 git diff 友好）。"""
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def default_filename(pdf_path: str) -> str:
    stem = os.path.splitext(os.path.basename(pdf_path or ""))[0] or "nozzles"
    stem = re.sub(r'[\\/:*?"<>|\s]+', "_", stem).strip("_") or "nozzles"
    return f"{stem}_nozzles.json"


def save(payload: Dict[str, Any],
         path: Optional[str] = None,
         out_dir: Optional[str] = None) -> str:
    """写盘，返回实际路径。默认写到 output/<PDF 名>_nozzles.json。

    被其他程序占用时抛 PermissionError，由调用方转成一句人话。
    """
    if not path:
        src = (payload.get("source") or {}).get("file") or ""
        path = os.path.join(out_dir or OUTPUT_DIR, default_filename(src))
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dumps(payload))
    return path


def build_from_result(res) -> Dict[str, Any]:
    """DocResult -> payload（doc_import 里用，避免两处各拼一遍元信息）。"""
    return build(
        getattr(res, "rows", []) or [],
        file=getattr(res, "name", ""),
        path=getattr(res, "path", ""),
        page=getattr(res, "page", None),
        sheet=getattr(res, "sheet", None),
        sheet_total=getattr(res, "sheet_total", None),
        raw_rows=getattr(res, "raw_count", 0),
        notes=getattr(res, "notes", []),
        azimuth=getattr(res, "azimuth_json", None),
        units=getattr(res, "units", None),
        axial=getattr(res, "axial_json", None),
    )

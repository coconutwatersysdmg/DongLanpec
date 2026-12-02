# -*- coding: utf-8 -*-
"""
接口契约：版本号、错误码、字段字典。

为什么单独一个文件：这套东西要交给别人对接，文档和代码必须**同一个事实来源**。
`/v1/schema` 和 OpenAPI 描述都从这里生成，改一处两边同步，不会出现
"文档写 422、代码返 400" 这种事。

改字段语义 -> 升 `agent.export.SCHEMA`；改请求/响应外壳 -> 升 `API_VERSION`。
"""
from __future__ import annotations

from typing import Any, Dict, List

from agent import export as exporter

SERVICE = "dlp-nozzle-agent"
API_VERSION = "1.0"
AGENT_VERSION = "0.11.1"

# 与 agent/export.py 的 SCHEMA 保持一致：接口外壳可以变，载荷结构由它管
SCHEMA = exporter.SCHEMA
# 取值口径：文档里反复要引用这句话，跟着 export 走，别各写一版
VALUE_NOTE = exporter.VALUE_NOTE

# ------------------------------------------------------------------ 错误码
# code -> (HTTP 状态, 一句话, 对方该怎么办)
# 约定：code 是稳定的机器可读值，message 是给人看的，hint 是可选的下一步。
ERRORS: Dict[str, tuple] = {
    "BAD_REQUEST":       (400, "请求格式不对",
                          "JSON 体需为合法 JSON，multipart 需带 file 字段"),
    "UNAUTHORIZED":      (401, "缺少或错误的访问令牌",
                          "请求头加 Authorization: Bearer <token>"),
    "NOT_FOUND":         (404, "接口不存在",
                          "GET /v1/schema 可以列出全部可用接口"),
    "METHOD_NOT_ALLOWED": (405, "该路径不支持这个方法", "看接口文档里的 Method"),
    "FILE_TOO_LARGE":    (413, "文件超过大小上限",
                          "压缩后重传，或让服务端调大 --max-file-mb"),
    "UNSUPPORTED_TYPE":  (415, "文件类型不支持",
                          "目前只接受 PDF（.pdf）；扫描件需先做 OCR"),
    "NO_TABLE":          (422, "没找到管口表",
                          "确认这份 PDF 里有「管口说明/接管表/Nozzle schedule」；"
                          "一份文件装着多台设备时用 page 指定页码"),
    "PARSE_FAILED":      (422, "文件能打开，但表读不出来",
                          "常见于扫描件、加密 PDF、表头被拆成两层文字"),
    "ENGINE_UNAVAILABLE": (503, "解析引擎不可用",
                           "服务端缺依赖，执行 pip install -r requirements.txt"),
    "BUSY":              (429, "服务繁忙", "稍后重试；或调大 --workers"),
    "TIMEOUT":           (504, "处理超时", "换页数少的文件，或只传管口表那几页"),
    "INTERNAL":          (500, "服务内部错误", "带上 request_id 找开发看日志"),
}


def err(code: str, message: str = "", hint: str = "") -> Dict[str, Any]:
    """组装错误对象；没给 message/hint 就用契约里的默认描述。"""
    status, default_msg, default_hint = ERRORS.get(code, ERRORS["INTERNAL"])
    return {
        "code": code,
        "message": message or default_msg,
        "hint": hint or default_hint,
        "status": status,
    }


# ------------------------------------------------------------------ 字段字典
# 字段名 -> (类型, 说明, 示例)
# 字段名就是 JSON 里的键，顺序取自 agent.export.NOZZLE_FIELDS（项目管口表的列序）。
# 加了「暂空」标记的，图纸上没有对应信息，值一定是空串，别当成"读失败了"。
FIELD_DOC: Dict[str, tuple] = {
    "序号": ("int",
             "结果里的行号，程序生成，从 1 起。与图纸上的管口代号无关，别混用", 1),
    "管口代号": ("string",
                 "代号原文（PDF 表头写的是「序号」，装的是 L1 / 1 / N2 这类代号）", "L1"),
    "管口功能": ("string",
                 "功能原文（PDF 表头写的是「名称」），中英混排时原样保留",
                 "管程入口 Tube inlet"),
    "管口用途": ("string", "暂空。项目表里有这一列，图纸数据表没有对应信息", ""),
    "公称尺寸": ("object",
                 "{\"值\": \"200\", \"单位\": \"DN\"}。值是 PDF「公称直径」单元格原文"
                 "（已摘掉 DN / NPS 前缀，只留数字）；单位是**读出来的**："
                 "表头写 DN 就是 DN，写 NPS（美标）就是 NPS，判不出是空串",
                 {"值": "200", "单位": "DN"}),
    "法兰标准": ("string", "原文照抄，可能缺年份", "SH/T 3406-2022"),
    "压力等级": ("object",
                 "{\"值\": \"5.0\", \"单位\": \"PN\"} 或 {\"值\": \"150\", \"单位\": \"Class\"}。"
                 "值是 PDF「公称压力」单元格原文，**未换算**；单位随图纸口径走"
                 "（PN / Class），判不出是空串。别拿单位去推物理单位——PN 不等于 MPa",
                 {"值": "5.0", "单位": "PN"}),
    "法兰型式": ("string", "暂空。原文通常只给代号 WN / SO，需按项目关系表推", ""),
    "密封面型式": ("string",
                   "原文照抄（PDF 表头写的是「法兰密封面型式」），通常是 RF / MFM / RJ", "RF"),
    "焊端规格": ("string", "暂空。图纸未给，需按壁厚/管线号另定", ""),
    "管口所属元件": ("string",
                     "从主视图判：管箱圆筒 / 壳体圆筒。按管口落在分界（锥形变径段或设备法兰）"
                     "的哪一侧定；图上没找到该代号的气泡时是空串，需人工补", "管箱圆筒"),
    "轴向定位基准": ("string",
                     "从主视图判：管口在所在这段圆筒轴向中点的左边 → 左基准线；在右边 → 右基准线；"
                     "居中 → 左基准线（居中时取哪端都一样，按项目习惯写左边）", "左基准线"),
    "轴向定位距离": ("string",
                     "从主视图判：居中（距中点 ±3% 筒长以内）或 程序推荐（偏左 / 偏右，"
                     "具体数值由下游按基准线量）。**不是数字**，别当长度去算", "程序推荐"),
    "轴向夹角": ("string", "暂空。同上", ""),
    "周向方位": ("float|null",
                 "左视图上按管口朝向判的方位，只有四个值：0 正上、90 正右、"
                 "180 正下、-90 正左。**不是连续角度**，左用 -90 不用 270。"
                 "null = 图上没标或程序没认出来，不要当成 0", 90.0),
    "偏心距": ("string", "暂空。图纸未给", ""),
    "外伸高度": ("string",
                 "原文照抄（PDF 表头写的是「开口外伸高度」），单位按图纸标注（多为 mm），"
                 "未归一。图纸没填时为空串", "150"),
}

# 字段表在 export（顺序）和 contract（说明）两处维护，跑偏了在这里就炸，
# 不要等到线上某个字段没说明才被发现。
_missing_doc = [k for k in exporter.NOZZLE_FIELDS if k not in FIELD_DOC]
_extra_doc = [k for k in FIELD_DOC if k not in exporter.NOZZLE_FIELDS]
if _missing_doc or _extra_doc:
    raise RuntimeError(
        f"字段字典与 export.NOZZLE_FIELDS 不一致：缺说明 {_missing_doc}，多余 {_extra_doc}")

# 请求参数说明（给 /v1/schema 和文档用）
PARAMS_DOC: List[Dict[str, Any]] = [
    {
        "name": "file",
        "in": "multipart",
        "type": "file",
        "required": True,
        "desc": "数据表 PDF。字段名固定为 file；支持一次传多个（走 batch 语义）",
    },
    {
        "name": "path",
        "in": "json",
        "type": "string",
        "required": False,
        "desc": "服务端本机路径。默认关闭，需启动时加 --allow-local-path，"
                "且只能读 --allow-root 目录下的文件",
    },
    {
        "name": "page",
        "in": "query",
        "type": "int",
        "required": False,
        "desc": "1 起的页码。一份 PDF 装着多台设备时用来指定是哪一张管口表；"
                "不传则自动找（先认标题再认表头结构）",
    },
    {
        "name": "with_azimuth",
        "in": "query",
        "type": "bool",
        "required": False,
        "default": True,
        "desc": "是否顺手识别图纸（左视图判周向方位、主视图判轴向定位）。"
                "关掉会跳过两处识图，能快 40%~60%，但周向方位为 null、"
                "「管口所属元件 / 轴向定位基准 / 轴向定位距离」三列为空",
    },
    {
        "name": "persist",
        "in": "query",
        "type": "bool",
        "required": False,
        "default": False,
        "desc": "是否在服务端 output/ 下落一份 JSON。接口默认不落盘，内容直接返回",
    },
]


def field_dictionary() -> List[Dict[str, Any]]:
    """字段字典，按 JSON 里的键顺序输出（nozzles[i] 的结构）。"""
    out: List[Dict[str, Any]] = []
    for key in exporter.NOZZLE_FIELDS:
        typ, desc, example = FIELD_DOC[key]
        out.append({
            "key": key,
            "label": key,                       # 键本身就是中文名，不再另立一套
            "type": typ,
            "desc": desc,
            "example": example,
            "empty": key in exporter.EMPTY_FIELDS,   # 暂空列：值恒为 ""
        })
    return out


def schema_doc() -> Dict[str, Any]:
    """GET /v1/schema 的返回体：字段、参数、错误码、端点一览。"""
    return {
        "service": SERVICE,
        "api_version": API_VERSION,
        "agent_version": AGENT_VERSION,
        "payload_schema": SCHEMA,
        "field_note": exporter.VALUE_NOTE,
        "endpoints": [
            {"method": "GET", "path": "/health", "desc": "健康检查与依赖状态"},
            {"method": "GET", "path": "/v1/schema", "desc": "本文件：字段字典与错误码"},
            {"method": "POST", "path": "/v1/nozzles/parse",
             "desc": "解析一份数据表，返回管口清单"},
            {"method": "POST", "path": "/v1/nozzles/parse-batch",
             "desc": "一次解析多份，单份失败不影响其余"},
            {"method": "POST", "path": "/v1/azimuth",
             "desc": "只做左视图方位识别，不读表"},
            {"method": "GET", "path": "/openapi.json", "desc": "OpenAPI 3.0 描述"},
            {"method": "GET", "path": "/docs", "desc": "可直接点着调用的页面"},
        ],
        "fields": field_dictionary(),
        # 口径体系：不是字段，但下游要把「公称尺寸/压力等级」落进自己的表就得靠它。
        # 放在这里，对接方只看 /v1/schema 一份就够，不用再问我们「到底 DN 还是 NPS」。
        "units": {
            "desc": "这份表的口径体系，从表头 / 单元格代号 / 法兰标准依次判定；"
                    "空串表示没判出，该列「单位」也会是空串，需人工确认",
            "keys": {
                "公称尺寸": {"values": ["DN", "NPS", ""], "by": "表头「公称直径 DN/NPS」→ 单元格 DN300/NPS 2 → 法兰标准"},
                "压力等级": {"values": ["PN", "Class", ""], "by": "表头「公称压力 PN/Class」→ 单元格 PN16/Class150 → 法兰标准"},
            },
        },
        # 轴向定位的三个值也是判出来的，口径固定但"判不出"很常见：
        # 一份 PDF 可能只有表格没有主视图，这时 ok=false、三列全空
        "axial": {
            "desc": "主视图（沿轴向）上判出的三个定位字段的取值口径。没认出主视图时 "
                    "axial.ok=false 并带 error，这三列一律为空串，别当默认值",
            "keys": {
                "管口所属元件": {
                    "values": ["管箱圆筒", "壳体圆筒", ""],
                    "by": "管口在分界（锥形变径段 / 设备法兰）左侧 → 管箱圆筒，右侧 → 壳体圆筒"},
                "轴向定位基准": {
                    "values": ["左基准线", "右基准线", ""],
                    "by": "管口在该圆筒轴向中点左侧 → 左基准线；右侧 → 右基准线；居中 → 左基准线"},
                "轴向定位距离": {
                    "values": ["居中", "程序推荐", ""],
                    "by": "距轴向中点 ±3% 筒长以内 → 居中；否则 → 程序推荐"},
            },
        },
        "params": PARAMS_DOC,
        "error_codes": [
            {"code": code, "status": st, "message": msg, "hint": hint}
            for code, (st, msg, hint) in ERRORS.items()
        ],
    }

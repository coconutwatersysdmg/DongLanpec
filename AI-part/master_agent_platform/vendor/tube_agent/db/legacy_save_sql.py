"""照抄正式程序 ``My_Piping.py`` 四个 Tab 的保存 SQL，纯函数化。

正式程序入口 -> 本模块函数对应关系：

    build_sql_for_tube_form             -> tube_form_sql            (Tab 0 管板形式)
    build_sql_for_tube_sheet_connection -> tube_sheet_connection_sql(Tab 2 管板连接)
    actual_save_operation(page_index=1) -> tube_bundle_sql          (Tab 1 布管)
    actual_save_operation(page_index=3) -> axial_sql                (Tab 3 轴向设计/折流板)
    save_layout_input / save_layout_result -> layout_io_sql

设计原则：**表名、列名、列顺序、状态位、参数名规范化、跳过规则全部照抄正式程序**。
只把正式程序里 ``self.<GUI 状态>`` 的取值改成调用方传入的 payload 数据，
SQL 本身不再靠字符串拼接，而是用 %s 占位（值完全一致，避免 SQL 注入）。

返回值统一为 ``list[tuple[str, tuple]]``，可直接喂给 ProductionRepository 的执行器。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

# 平台 bundle/static 根（与 stages.STATIC 一致）；落库路径都基于它生成。
STATIC_ROOT = Path(__file__).resolve().parents[1] / "bundle" / "static"


def plate_form_image_path(plate_type: str, static_root: Path | str | None = None) -> str:
    """管板形式示意图落库路径，照抄正式程序 My_Piping.py:20652-20664。

    正式程序：
        cleaned = plate_type.replace("型管板", "")
        image_name = f"{cleaned}.png"
        first_char = image_name[0]
        image_path = os.path.abspath(
            os.path.join(current_dir, "static", "管板与壳体、管箱的连接", first_char, image_name)
        )
    正式程序用原生 os.path.abspath（Windows 上反斜杠、不 replace），这里保持一致。
    """
    cleaned = str(plate_type or "").replace("型管板", "").strip()
    if not cleaned:
        return ""
    image_name = f"{cleaned}.png"
    first_char = image_name[0]
    root = Path(static_root) if static_root is not None else STATIC_ROOT
    return os.path.abspath(str(root / "管板与壳体、管箱的连接" / first_char / image_name))


def tube_sheet_image_path(mode: str, plate_image_name: str,
                          static_root: Path | str | None = None) -> str:
    """管板连接示意图落库路径，照抄 My_Piping.py:20201-20208。

    正式程序取选中 label.image_path = os.path.abspath(path).replace("\\\\", "/")，
    路径形如 static/{连接方式}/{图片}.png。平台无 GUI label，按连接方式 + 管板类型推断。
    """
    name = str(plate_image_name or "")
    if not name:
        return ""
    root = Path(static_root) if static_root is not None else STATIC_ROOT
    return os.path.abspath(str(root / str(mode or "") / name)).replace("\\", "/")

# ---------------------------------------------------------------------------
# 正式程序 tube_sheet_connection.py:41 _TUBE_CONN_PARAM_NAME_ALIASES
# 老产品活动库可能仍存「坡口」旧名；统一显示/写回为「倒角」（带空格）
# ---------------------------------------------------------------------------
TUBE_CONN_PARAM_NAME_ALIASES = {
    "壳程侧坡口深度 H": "壳程侧倒角深度 H",
    "壳程侧坡口深度H": "壳程侧倒角深度 H",
    "壳程侧坡口角度 K": "壳程侧倒角角度 K",
    "壳程侧坡口角度K": "壳程侧倒角角度 K",
}


def normalize_tube_conn_param_name(name) -> str:
    """照抄正式程序 normalize_tube_conn_param_name。"""
    if name is None:
        return ""
    text = str(name).strip()
    return TUBE_CONN_PARAM_NAME_ALIASES.get(text, text)


def _text(value) -> str:
    """正式程序 str() 语义：None -> ''，其余 str()。"""
    if value is None:
        return ""
    return str(value)


def _delete(table: str, product_id: str) -> tuple[str, tuple]:
    return (f"DELETE FROM `{table}` WHERE `产品ID` = %s", (product_id,))


# ---------------------------------------------------------------------------
# Tab 0 管板形式（正式程序 build_sql_for_tube_form, 20627）
#   DELETE 本产品全部 -> INSERT 每个参数符号（跳过"管板类型"行）
#   列：产品ID, 管板形式示意图, 管板类型, 参数符号, 管板形式更改状态='1', 默认值
#   管板类型 = plate_type.replace("型管板", "")
# ---------------------------------------------------------------------------
def tube_form_sql(product_id: str, rows: Iterable, image: str = "",
                  plate_type: str = "") -> list[tuple[str, tuple]]:
    pairs = [(_text(r[0]), _text(r[1])) for r in (rows or []) if len(r) >= 2]
    plate_type_raw = ""
    for name, value in pairs:
        if name == "管板类型":
            plate_type_raw = value
            break
    # 正式程序以参数表里的"管板类型"为准；平台 payload 可能只给干净的字母
    cleaned = (plate_type_raw or _text(plate_type)).replace("型管板", "").strip()
    if not cleaned:
        return []

    plan = [_delete("产品设计活动表_管板形式表", product_id)]
    for name, value in pairs:
        if name == "管板类型":
            continue  # 正式程序跳过管板类型参数行
        plan.append((
            "INSERT INTO `产品设计活动表_管板形式表` "
            "(`产品ID`, `管板形式示意图`, `管板类型`, `参数符号`, `管板形式更改状态`, `默认值`) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (product_id, _text(image), cleaned, name, "1", value),
        ))
    return plan


# ---------------------------------------------------------------------------
# Tab 2 管-板连接（正式程序 build_sql_for_tube_sheet_connection, 20183）
#   page_data 是 [(参数名, 参数值), ...]，前两个是连接方式与管板类型 -> 跳过
#   列：产品ID, 参数名, 参数值, 管板连接示意图, 管板连接方式, 管板类型, 管板连接更改状态='1'
#   参数名经 normalize（坡口 -> 倒角）
# ---------------------------------------------------------------------------
def tube_sheet_connection_sql(product_id: str, page_data: Iterable, image: str = "",
                              connection_type: str = "", plate_type: str = "") -> list[tuple[str, tuple]]:
    pairs = [(_text(r[0]), _text(r[1])) for r in (page_data or []) if len(r) >= 2]
    link_type = _text(connection_type)
    sheet_type = _text(plate_type)
    for name, value in pairs:
        if name == "换热管与管板连接方式" or name == "管板连接方式":
            link_type = link_type or value
        elif name == "管板类型":
            sheet_type = sheet_type or value
    if not link_type or not sheet_type:
        return []  # 正式程序：关键参数为空则返回 None，不写库

    # 正式程序 filtered_params = page_data[2:]，即丢掉前两个选择项
    filtered = pairs[2:] if len(pairs) >= 2 else []
    if not filtered:
        return []

    plan = [_delete("产品设计活动表_管板连接表", product_id)]
    for name, value in filtered:
        plan.append((
            "INSERT INTO `产品设计活动表_管板连接表` "
            "(`产品ID`, `参数名`, `参数值`, `管板连接示意图`, `管板连接方式`, `管板类型`, `管板连接更改状态`) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (product_id, normalize_tube_conn_param_name(name), value,
             _text(image), link_type, sheet_type, "1"),
        ))
    return plan


# ---------------------------------------------------------------------------
# Tab 3 轴向设计 / 折流板（正式程序 actual_save_operation page_index=3, 21144）
#   两张表都是先删后插，让自增 id 自己生成：
#     产品设计活动表_布管换热管信息表 (产品ID, 参数名, 参数值, 单位)
#     产品设计活动表_布管元件信息表   (产品ID, 序号, `距前一个元件的距离/mm`,
#                                    `元件厚度/mm`, 元件类型)
#   正式程序只有 tube_data 与 component_data 都为空才直接 return。
# ---------------------------------------------------------------------------
def axial_sql(product_id: str, tube_rows: Iterable | None = None,
              component_rows: Iterable | None = None) -> list[tuple[str, tuple]]:
    tube_rows = list(tube_rows or [])
    component_rows = list(component_rows or [])
    if not tube_rows and not component_rows:
        return []

    plan = [
        _delete("产品设计活动表_布管换热管信息表", product_id),
        _delete("产品设计活动表_布管元件信息表", product_id),
    ]
    for row in tube_rows:
        plan.append((
            "INSERT INTO `产品设计活动表_布管换热管信息表` "
            "(`产品ID`, `参数名`, `参数值`, `单位`) VALUES (%s,%s,%s,%s)",
            (product_id, _text(row.get("参数名", "")), _text(row.get("参数值", "")),
             _text(row.get("单位", ""))),
        ))
    for row in component_rows:
        plan.append((
            "INSERT INTO `产品设计活动表_布管元件信息表` "
            "(`产品ID`, `序号`, `距前一个元件的距离/mm`, `元件厚度/mm`, `元件类型`) "
            "VALUES (%s,%s,%s,%s,%s)",
            (product_id, _text(row.get("序号", "")),
             _text(row.get("距前一个元件的距离/mm", "")),
             _text(row.get("元件厚度/mm", "")), _text(row.get("元件类型", ""))),
        ))
    return plan


# ---------------------------------------------------------------------------
# Tab 1 布管：输入表 / 结果表（正式程序 save_layout_input 9234 /
#   save_layout_result 9286）
#   输入表：(dict 值再展开一层) 先删后插 (产品ID, `key`, `value`)
#   结果表：只展开 "raw" 这一层，先删后插
# ---------------------------------------------------------------------------
def layout_io_sql(product_id: str, input_json: dict | None = None,
                  result: dict | None = None) -> list[tuple[str, tuple]]:
    plan: list[tuple[str, tuple]] = []
    if input_json:
        plan.append(_delete("产品设计活动表_布管输入表", product_id))
        for key, value in input_json.items():
            if isinstance(value, dict):
                for sub_key, sub_value in value.items():
                    plan.append((
                        "INSERT INTO `产品设计活动表_布管输入表` (`产品ID`, `key`, `value`) "
                        "VALUES (%s,%s,%s)",
                        (product_id, _text(sub_key), _text(sub_value)),
                    ))
            else:
                plan.append((
                    "INSERT INTO `产品设计活动表_布管输入表` (`产品ID`, `key`, `value`) "
                    "VALUES (%s,%s,%s)",
                    (product_id, _text(key), _text(value)),
                ))
    if result:
        plan.append(_delete("产品设计活动表_布管结果表", product_id))
        for key, value in result.items():
            if key == "raw" and isinstance(value, dict):
                for sub_key, sub_value in value.items():
                    plan.append((
                        "INSERT INTO `产品设计活动表_布管结果表` (`产品ID`, `key`, `value`) "
                        "VALUES (%s,%s,%s)",
                        (product_id, _text(sub_key), _text(sub_value)),
                    ))
            else:
                plan.append((
                    "INSERT INTO `产品设计活动表_布管结果表` (`产品ID`, `key`, `value`) "
                    "VALUES (%s,%s,%s)",
                    (product_id, _text(key), _text(value)),
                ))
    return plan


# ---------------------------------------------------------------------------
# Tab 1 布管：布管元件表（正式程序 build_sql_for_component, 30688）
#   component_mappings（30751）类型编号：
#     0 拉杆  1 自由拉杆/最左最右拉杆  2 中间挡管  3 旁路挡板  4 中间挡板
#     5 平板式防冲板  6 圆弧形防冲板  7 删除的圆心  8 滑道干涉删管
#     9 挡管转拉杆（另：吊环螺钉也以 9 存一条空坐标记录）
#     10 滑道真正几何干涉的换热管
#   平台没有的原程序 GUI 状态（各类挡板详情字典）以空表清理处理，
#   有数据时照抄各详情表的列与状态位。
# ---------------------------------------------------------------------------
COMPONENT_KIND_NAMES = {
    0: "拉杆", 1: "自由拉杆", 2: "中间挡管", 3: "旁路挡板", 4: "中间挡板",
    5: "平板式防冲板", 6: "圆弧形防冲板", 7: "删除的管孔",
    8: "滑道", 9: "挡管转拉杆", 10: "滑道干涉管孔",
}


def _component_count(kind: int, coords: list, extra_counts: dict | None = None) -> str:
    """照抄正式程序 component_mappings 的数量规则。"""
    extra_counts = extra_counts or {}
    if kind in extra_counts:
        return _text(extra_counts[kind])
    count = len(coords)
    if kind == 1:            # len_x2（最左最右拉杆按坐标数）
        return _text(count)
    if kind == 7:            # del_centers 用 global - current - lagan，平台已算好
        return _text(count)
    return _text(count)


def tube_components_sql(product_id: str, components: dict | None = None,
                        slide_installed: bool = False,
                        screw_count: int = 0,
                        extra_counts: dict | None = None,
                        detail_tables: dict | None = None) -> list[tuple[str, tuple]]:
    components = components or {}
    detail_tables = detail_tables or {}
    plan = [_delete("产品设计活动表_布管元件表", product_id)]
    slide_status = "1" if slide_installed else "0"

    for kind in sorted(int(k) for k in components.keys()):
        coords = list(components[kind] or [])
        plan.append((
            "INSERT INTO `产品设计活动表_布管元件表` "
            "(`产品ID`, `坐标`, `元件类型`, `是否布置滑道`, `元件数量`) "
            "VALUES (%s,%s,%s,%s,%s)",
            (product_id, str(coords), str(kind), slide_status,
             _component_count(kind, coords, extra_counts)),
        ))

    # 正式程序 30911：吊环螺钉单独一条，类型 9、坐标置空、数量取实时计数
    plan.append((
        "INSERT INTO `产品设计活动表_布管元件表` "
        "(`产品ID`, `坐标`, `元件类型`, `是否布置滑道`, `元件数量`) VALUES (%s,%s,%s,%s,%s)",
        (product_id, "", "9", slide_status, _text(screw_count)),
    ))

    # 正式程序 30961~ 各类挡板/防冲板详情表：无数据只清空，有数据先清后插
    detail_specs = {
        "bypass": ("产品设计活动表_布管旁路挡板表",
                   "INSERT INTO `产品设计活动表_布管旁路挡板表` "
                   "(`产品ID`, `坐标`, `宽度`, `操作顺序`) VALUES (%s,%s,%s,%s)",
                   ("coord", "width", "order")),
        "center_baffle": ("产品设计活动表_布管中间挡板表",
                          "INSERT INTO `产品设计活动表_布管中间挡板表` "
                          "(`产品ID`, `坐标`, `宽度`, `操作顺序`) VALUES (%s,%s,%s,%s)",
                          ("coord", "width", "order")),
        "impingement": ("产品设计活动表_布管防冲板表",
                        "INSERT INTO `产品设计活动表_布管防冲板表` "
                        "(`产品ID`, `坐标`, `宽度`, `操作顺序`, `防冲板类型`, `放置位置`) "
                        "VALUES (%s,%s,%s,%s,%s,%s)",
                        ("coord", "width", "order", "type", "position")),
    }
    for name, (table, insert_sql, fields) in detail_specs.items():
        rows = list(detail_tables.get(name) or [])
        plan.append(_delete(table, product_id))
        for row in rows:
            values = []
            for field in fields:
                value = row.get(field, "")
                if field == "width":
                    try:
                        value = f"{float(value):.2f}"
                    except (TypeError, ValueError):
                        value = _text(value)
                elif field == "coord":
                    value = str(value)
                values.append(_text(value))
            plan.append((insert_sql, (product_id, *values)))
    return plan


# ---------------------------------------------------------------------------
# Tab 1 布管：交叉布管表（正式程序 build_sql_for_cross_pipes, 20015）
#   列：产品ID, 第一排, 第二排, 第三排, 第一/二/三排交叉类型, x轴或y轴,
#       第一/二/三排绝对坐标对
#   空数据 -> "0"，绝对坐标对用 json.dumps
# ---------------------------------------------------------------------------
def cross_pipes_sql(product_id: str, rows: dict | None = None) -> list[tuple[str, tuple]]:
    rows = rows or {}
    if not product_id:
        return []
    table = "产品设计活动表_布管交叉布管表"
    plan = [_delete(table, product_id)]

    def fmt_coords(value) -> str:
        if not value:
            return "0"
        return str(value)

    def fmt_abs(value) -> str:
        if not value:
            return "0"
        import json
        try:
            return json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            return "0"

    plan.append((
        "INSERT INTO `产品设计活动表_布管交叉布管表` "
        "(`产品ID`, `第一排`, `第二排`, `第三排`, `第一排交叉类型`, `第二排交叉类型`, "
        "`第三排交叉类型`, `x轴或y轴`, `第一排绝对坐标对`, `第二排绝对坐标对`, `第三排绝对坐标对`) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (product_id,
         fmt_coords(rows.get("第一排")), fmt_coords(rows.get("第二排")),
         fmt_coords(rows.get("第三排")),
         str(rows.get("第一排交叉类型", 0)), str(rows.get("第二排交叉类型", 0)),
         str(rows.get("第三排交叉类型", 0)), _text(rows.get("x轴或y轴", "")),
         fmt_abs(rows.get("第一排绝对坐标对")), fmt_abs(rows.get("第二排绝对坐标对")),
         fmt_abs(rows.get("第三排绝对坐标对"))),
    ))
    return plan


# ---------------------------------------------------------------------------
# Tab 1 布管：U 型管计算结果表（正式程序 build_sql_for_u_tube_calculation_results,
#   19757/19979），产品类型固定 '2'，按 (产品ID, 产品类型) 删除后逐项插入。
# ---------------------------------------------------------------------------
def u_tube_calc_sql(product_id: str, calc_results: dict | None = None) -> list[tuple[str, tuple]]:
    if not product_id:
        return []
    table = "产品设计活动表_布管计算结果表"
    plan = [(
        f"DELETE FROM `{table}` WHERE `产品ID` = %s AND `产品类型` = '2'",
        (product_id,),
    )]
    for name, value in (calc_results or {}).items():
        plan.append((
            f"INSERT INTO `{table}` (`产品ID`, `计算值名称`, `计算值`, `产品类型`) "
            "VALUES (%s,%s,%s,'2')",
            (product_id, _text(name), _text(value)),
        ))
    return plan


# ---------------------------------------------------------------------------
# Tab 1 布管：元件附加参数表 + 布管操作记录表同步
#   （正式程序 build_sql_for_tube 的 cross_map 30485 / 操作记录 30268）
#   正式程序只 UPDATE 已有行，缺行不裸 INSERT（避免孤儿行污染模板）。
# ---------------------------------------------------------------------------
CROSS_PARAM_MAP = {
    "换热管外径 do": "换热管外径",
    "中间挡板厚度": "中间挡板厚度",
    "中间挡板宽度": "中间挡板宽度",
    "中间挡板安装方式": "中间挡板安装方式",
    "中间挡管安装方式": "中间挡管安装方式",
    "拉杆形式": "拉杆型式",
    "拉杆直径": "拉杆规格",
    "旁路挡板厚度": "旁路挡板厚度",
    "旁路挡板宽度": "旁路挡板宽度",
    "防冲板折边角度": "防冲板折边角度",
    "防冲板形式": "防冲板形式",
    "放置位置": "放置位置",
    "防冲板厚度": "防冲板厚度",
    "防冲板宽度": "防冲板宽度",
    "滑道定位": "滑道定位",
    "滑道高度": "滑道高度",
    "滑道厚度": "滑道厚度",
    "滑道切边长度": "滑道切边长度",
    "滑道切边高度": "滑道切边高度",
    "滑道与竖直中心线夹角": "滑道与竖直中心线夹角",
    "切边长度 L1": "切边长度 L1",
    "切边高度 h": "切边高度 h",
}


def component_param_sync_sql(product_id: str, params: dict | None = None,
                             base_on_outer: str = "") -> list[tuple[str, tuple]]:
    params = params or {}
    plan: list[tuple[str, tuple]] = []
    component_table = "`产品设计活动表_元件附加参数表`"
    operation_table = "`产品设计活动表_布管操作记录表`"

    values = {}
    for tube_name, comp_name in CROSS_PARAM_MAP.items():
        val = params.get(tube_name)
        if val is not None and _text(val).strip():
            values[comp_name] = _text(val)

    for comp_name, val in values.items():
        plan.append((
            f"UPDATE {component_table} SET `参数值` = %s "
            "WHERE `产品ID` = %s AND `参数名称` = %s",
            (val, product_id, comp_name),
        ))

    if base_on_outer in ("是", "否"):
        flag = "1" if base_on_outer == "是" else "0"
        plan.append((
            f"UPDATE {operation_table} SET `是否调过接口` = %s WHERE `产品ID` = %s",
            (flag, product_id),
        ))
        plan.append((
            f"INSERT INTO {operation_table} (`产品ID`, `是否调过接口`) "
            "SELECT %s, %s WHERE NOT EXISTS "
            f"(SELECT 1 FROM {operation_table} WHERE `产品ID` = %s)",
            (product_id, flag, product_id),
        ))
    return plan


# ---------------------------------------------------------------------------
# Tab 1 布管：管口表（正式程序 build_sql_for_radial_holes, 20579）
#   无数据也返回 DELETE，清空旧记录
# ---------------------------------------------------------------------------
def radial_holes_sql(product_id: str, holes: dict | None = None) -> list[tuple[str, tuple]]:
    plan = [_delete("产品设计活动表_布管管口表", product_id)]
    for code, info in (holes or {}).items():
        if not isinstance(info, dict):
            continue
        coord = info.get("换热管坐标")
        if coord is None:
            coord_str = ""
        else:
            try:
                coord_str = f"({float(coord[0])}, {float(coord[1])})"
            except (TypeError, ValueError, IndexError):
                coord_str = str(coord)
        plan.append((
            "INSERT INTO `产品设计活动表_布管管口表` "
            "(`产品ID`, `管口号`, `连通方向`, `坐标`) VALUES (%s,%s,%s,%s)",
            (product_id, _text(code),
             _text(info.get("连通方向", "壳程") or "壳程"), coord_str),
        ))
    return plan

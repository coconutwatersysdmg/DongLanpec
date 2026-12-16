import json
import re
import pymysql
from functools import partial
from typing import Optional

from PyQt5 import QtWidgets, QtCore
from PyQt5.QtCore import Qt, QTimer, QEvent
from PyQt5.QtGui import QBrush, QColor, QDoubleValidator
from PyQt5.QtWidgets import QTableWidgetItem, QTableWidget, QComboBox, QDoubleSpinBox, QMessageBox, QLineEdit, QLabel, \
    QAbstractItemView, QStyledItemDelegate, QDialog, QVBoxLayout, QPushButton, QWidget, QMenu 

from modules.cailiaodingyi.controllers.add_tab import PlusTabManager
from modules.cailiaodingyi.controllers.table import (
    setup_param_detail_table,
    install_param_detail_selection_highlight,
)
from modules.cailiaodingyi.controllers.checkcombo import CheckComboDelegate
from modules.cailiaodingyi.controllers.combo import ComboDelegate, MaterialInstantDelegate
from modules.cailiaodingyi.controllers.style import (
    exec_message_box,
    show_information,
    show_warning,
)
from modules.cailiaodingyi.db_cnt import get_connection
from modules.cailiaodingyi.demo import NoWheelComboBoxFilter
from modules.cailiaodingyi.funcs.funcs_pdf_change import (
    load_guankou_define_data,
    load_guankou_para_data,
    insert_or_update_element_data,
    insert_or_update_guankou_para_data,
    insert_or_update_element_para_data,
    update_param_table_data,
    update_left_table_db_from_param_table,
    toggle_covering_fields,
    update_cladding_groove_depth_visibility,
    load_element_data_by_product_id,
    load_element_additional_data_by_product,
    update_guankou_define_data,
    load_updated_guankou_define_data,
    update_guankou_param,
    load_guankou_para_data_leibie, refresh_guankou_define_status,
    get_filtered_material_options,
    get_allowed_material_types, parse_component_names_cell,
    get_structural_steel_material_options, uses_structural_steel_material, save_image,
    get_flange_linkage_dependent_options,
    query_image_from_database, get_dependency_mapping_from_db,
    query_param_by_component_id, get_gasket_param_from_db,
    get_design_params_from_db, get_gasket_contact_dims_from_db, query_template_id, query_guankou_image_from_database,
    update_element_para_data,  get_corrosion_allowance_from_db,
    get_shell_nominal_diameter_mm, get_yanban_height_auto_fill_context,
    update_guankou_category_for_tab, save_guankou_codes_for_tab, query_template_codes,
    update_guankou_params_bulk, get_numeric_rules, load_update_guankou_para_data,
    clear_guankou_category, evaluate_visibility_rules_from_db, query_guankou_codes, fetch_product_element_materials,
    fetch_template_element_materials, diff_product_vs_template, query_tube_specs_by_level_and_od,
    map_gasket_name_code, map_gasket_type_code_from_db,
    query_gasket_D_d_d1_from_size, get_dn_for_gasket, get_pn_for_gasket, resolve_gasket_dimensions,
    query_extra_param_value, query_buguan_param_value, query_gasket_material_options_by_type_std, db_config_1, db_config_2, sync_baffle_thickness_to_db,
    update_spacer_tube_status_to_undefined, restore_spacer_tube_status_to_defined,load_updated_fastener_define_data,
    update_element_name_data,
    resolve_to_standard_name, resolve_element_name_candidates, find_product_element_ids_by_name,
    default_cladding_thickness_by_material_type,
    cladding_thickness_default_if_needed,
    DEBUG_VERBOSE_DEFINE_UI,
)
from modules.cailiaodingyi.funcs.funcs_pdf_input import (
    load_elementoriginal_data,
    move_guankou_to_first,
    move_guankou_attachment_to_second,
    load_guankou_material_detail,
    query_template_guankou_para_data,
    query_template_element_para_data,
    load_material_dropdown_values, query_guankou_define_data_by_category, query_all_guankou_categories,
    query_all_guankou_categories_with_tab_id, update_template_input_editable_state,
    load_guankou_material_detail_template, get_options_for_param, get_all_param_name,
    is_flatcover_trim_param_applicable, query_unassigned_codes, load_tab_assigned_codes, query_guankou_default,
    insert_guankou_info,
    get_fastener_param_structure_from_db
)
from modules.cailiaodingyi.controllers.check_dianpian import mark_pn_user_input, clear_pn_user_input, mark_dim_user_input, clear_dim_user_input
from modules.cailiaodingyi.funcs.funcs_pdf_render import render_guankou_param_to_ui, FreezeUI,render_fastener_param_to_ui
from modules.cailiaodingyi.funcs.funcs_pdf_change import compute_pn_for_gasket
from modules.cailiaodingyi.controllers.tooltip_utils import ensure_table_tooltip_updater
from modules.condition_input.funcs.funcs_cdt_input import (
    sync_design_params_to_element_params,
    sync_corrosion_to_guankou_param,
    sync_opening_weld_joint_coeff_to_guankou_param,
    set_manual_flag as set_opening_manual_flag,
)


def apply_combobox_to_table(table: QTableWidget, column_data_map: dict, viewer_instance, category_label: str):
    """
    设置“管口材料分类”表格的四字段联动下拉框（列式结构），绑定保存 + 联动逻辑
    """
    col_to_field = {1: '材料类型', 2: '材料牌号', 3: '材料标准', 4: '供货状态'}
    field_to_col = {v: k for k, v in col_to_field.items()}

    for row in range(table.rowCount()):
        for col, options in column_data_map.items():
            current_text = table.item(row, col).text().strip() if table.item(row, col) else ""

            combo = QComboBox()
            combo.setEditable(True)
            combo.addItem("")
            combo.addItems(options)
            combo.lineEdit().setAlignment(Qt.AlignCenter)
            combo.setStyleSheet("""
                QComboBox {
                    border: none;
                    background-color: transparent;
                    font-size: 9pt;
                    font-family: "Microsoft YaHei";
                    padding-left: 2px;
                }
            """)
            combo.full_options = options.copy()

            combo.blockSignals(True)
            combo.installEventFilter(NoWheelComboBoxFilter(combo))
            index = combo.findText(current_text.strip(), Qt.MatchFixedString)
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.blockSignals(False)

            table.setItem(row, col, None)
            table.setCellWidget(row, col, combo)

            # ✨设置 tooltip
            for i in range(combo.count()):
                combo.setItemData(i, combo.itemText(i), Qt.ToolTipRole)

            # ✅ 设置下拉框宽度适配最长项
            max_text_width = max([combo.fontMetrics().width(text) for text in combo.full_options] + [0])
            combo.view().setMinimumWidth(max_text_width + 40)  # 加40避免贴边

            # ✅ 保存逻辑
            combo.currentIndexChanged.connect(partial(
                on_combo_changed, viewer_instance, table, col, category_label
            ))

            # ✅ 联动逻辑（行联动，点击或选值均触发）
            if col in col_to_field:
                combo.currentTextChanged.connect(partial(
                    on_material_field_changed_row, table, row
                ))

    # ✅ 初始化完成后延迟触发一次联动（防止加载时闪跳）
    def delayed_init():
        for row in range(table.rowCount()):
            on_material_field_changed_row(table, row)

    QTimer.singleShot(0, delayed_init)


def on_material_field_changed_row(table: QTableWidget, row: int):
    material_fields = {
        '材料类型': 1,
        '材料牌号': 2,
        '材料标准': 3,
        '供货状态': 4
    }
    col_to_field = {v: k for k, v in material_fields.items()}
    field_to_col = {v: k for k, v in col_to_field.items()}
    selected = {}
    combo_map = {}
    cleared_fields = set()  # ⬅️ 新增：记录哪些字段被清空

    sender = table.sender()
    sender_field = ""

    # 读取当前行所有字段值 & 控件
    for col, field in col_to_field.items():
        combo = table.cellWidget(row, col)
        if isinstance(combo, QComboBox):
            combo_map[field] = combo
            val = combo.currentText().strip()
            if val:
                selected[field] = val
            if combo is sender:
                sender_field = field

    # 强制清空材料类型变更时的后三项（无论值合不合法）
    if sender_field == "材料类型":
        for field in ["材料牌号", "材料标准", "供货状态"]:
            for r in range(table.rowCount()):
                param_item = table.item(r, 0)
                if param_item and param_item.text().strip() == field:
                    combo = table.cellWidget(r, 1)
                    if isinstance(combo, QComboBox):
                        combo.blockSignals(True)
                        combo.clear()
                        combo.addItem("")
                        combo.setCurrentIndex(0)
                        combo.lineEdit().clear()  # ✅ 关键：清除 lineEdit 显示内容
                        combo.blockSignals(False)
                    table.setItem(r, 1, QTableWidgetItem(""))  # 确保 TableItem 也清空
                    break

    # ✅ 材料牌号改动 → 若不兼容 → 清空标准、供货状态
    if sender_field == "材料牌号" and all(k in selected for k in material_fields.keys()):
        filter_basis = {
            "材料类型": selected["材料类型"],
            "材料牌号": selected["材料牌号"]
        }
        valid = get_filtered_material_options(filter_basis)
        for field in ['材料标准', '供货状态']:
            current_val = selected.get(field, "")
            if current_val not in valid.get(field, []):
                combo = combo_map[field]
                combo.blockSignals(True)
                combo.clear()
                combo.addItem("")
                table.setItem(row, field_to_col[field], QTableWidgetItem(""))  # 清除文本
                combo.blockSignals(False)
                cleared_fields.add(field)  # ⬅️ 标记为清空
                selected.pop(field, None)

    # ✅ 联动刷新
    for field, combo in combo_map.items():
        current_val = combo.currentText().strip()
        all_options = getattr(combo, "full_options", [])

        # 生成筛选条件
        if field == "材料类型":
            valid_options = all_options  # 不限制
        elif field == "材料牌号":
            filter_basis = {
                "材料类型": selected.get("材料类型", "")
            }
            valid_options = get_filtered_material_options(filter_basis).get(field, [])
        elif field == "材料标准":
            filter_basis = {
                "材料类型": selected.get("材料类型", ""),
                "材料牌号": selected.get("材料牌号", "")
            }
            valid_options = get_filtered_material_options(filter_basis).get(field, [])
        elif field == "供货状态":
            filter_basis = {
                "材料类型": selected.get("材料类型", ""),
                "材料牌号": selected.get("材料牌号", ""),
                "材料标准": selected.get("材料标准", "")
            }
            valid_options = get_filtered_material_options(filter_basis).get(field, [])
        else:
            valid_options = []

        combo.blockSignals(True)
        combo.clear()
        combo.addItem("")
        combo.addItems(valid_options)

        # ✅ 每次材料类型变更后，强制清空后三项；其余字段则根据选项数量决定是否自动填入
        if sender_field == "材料类型" and field in ["材料牌号", "材料标准", "供货状态"]:
            if len(valid_options) == 1:
                combo.blockSignals(True)
                combo.setCurrentText(valid_options[0])
                combo.blockSignals(False)
            else:
                combo.setCurrentIndex(0)
                combo.lineEdit().clear()
                table.setItem(row, field_to_col[field], QTableWidgetItem(""))
        elif field not in cleared_fields:
            # 非材料类型发起时：若旧值合法 → 保留；否则清空
            if current_val in valid_options:
                combo.setCurrentText(current_val)
            elif len(valid_options) == 1:
                combo.setCurrentText(valid_options[0])
            else:
                combo.setCurrentIndex(0)
                combo.lineEdit().clear()
                table.setItem(row, field_to_col[field], QTableWidgetItem(""))

        combo.blockSignals(False)


def on_clear_param_update(viewer_instance):
    """
    清空参数数值列，写库并刷新界面（不清空“元件名称”）
    """
    param_table = viewer_instance.tableWidget_detail
    row_count = param_table.rowCount()
    param_value_col = 1
    param_name_col  = 0

    preserved_params = {"管程侧是否添加覆层", "壳程侧是否添加覆层", "是否添加覆层"}
    skip_params_ui_db = {"元件名称"}   # ✅ UI 与 DB 都保留

    # 信息样式确认弹窗
    box = QtWidgets.QMessageBox(
        QtWidgets.QMessageBox.Information,
        "清空确认",
        "清空后不可撤销，是否继续？",
        QtWidgets.QMessageBox.NoButton,
        param_table
    )
    btn_ok = box.addButton("确认", QtWidgets.QMessageBox.YesRole)
    btn_cancel = box.addButton("取消", QtWidgets.QMessageBox.NoRole)
    box.setDefaultButton(btn_cancel)
    exec_message_box(box)
    if box.clickedButton() is not btn_ok:
        print("[清空] 用户取消操作")
        return

    # 清空参数数值列（处理文本和控件）
    for row in range(row_count):
        name_item = param_table.item(row, param_name_col)
        param_name = name_item.text().strip() if name_item else ""

        # ✅ 跳过“元件名称”
        if param_name in skip_params_ui_db:
            continue

        cell_widget = param_table.cellWidget(row, param_value_col)
        if cell_widget:
            if isinstance(cell_widget, QtWidgets.QComboBox):
                if param_name in preserved_params:
                    idx = cell_widget.findText("否")
                    cell_widget.setCurrentIndex(idx if idx >= 0 else 0)
                else:
                    cell_widget.setCurrentIndex(0)
            elif isinstance(cell_widget, QtWidgets.QLineEdit):
                if param_name in preserved_params:
                    cell_widget.setText("否")
                else:
                    cell_widget.clear()
            elif isinstance(cell_widget, QtWidgets.QSpinBox):
                # 统一清 0，若要最小值可改回 minimum()
                cell_widget.setValue(0 if param_name not in preserved_params else 0)
            else:
                pass
        else:
            item = param_table.item(row, param_value_col)
            if not item:
                item = QtWidgets.QTableWidgetItem("")
                param_table.setItem(row, param_value_col, item)
            item.setText("否" if param_name in preserved_params else "")

    # 写库
    selected_ids = getattr(viewer_instance, "selected_element_ids", [])
    if len(selected_ids) > 1:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[多选] 批量清空元件ID: {selected_ids}")
        for eid in selected_ids:
            update_param_table_data(param_table, viewer_instance.product_id, eid)
            part_info = next((it for it in viewer_instance.element_data if it["元件ID"] == eid), {})
            update_left_table_db_from_param_table(param_table, viewer_instance.product_id, eid, part_info.get("零件名称", ""))
    else:
        clicked = viewer_instance.clicked_element_data
        element_id = clicked.get("元件ID")
        part_name  = clicked.get("零件名称")
        update_param_table_data(param_table, viewer_instance.product_id, element_id)
        update_left_table_db_from_param_table(param_table, viewer_instance.product_id, element_id, part_name)

    # 刷新左表：管口放第一行，管口附件放第二行
    updated = load_element_data_by_product_id(viewer_instance.product_id)
    updated = move_guankou_to_first(updated)
    updated = move_guankou_attachment_to_second(updated)
    viewer_instance.element_data = updated
    viewer_instance.render_data_to_table(updated)

    # 恢复点击绑定
    try:
        viewer_instance.tableWidget_parts.itemClicked.disconnect()
    except Exception:
        pass
    try:
        viewer_instance.tableWidget_parts.itemClicked.connect(
            lambda item: handle_table_click(viewer_instance, item.row(), item.column())
        )
    except Exception:
        pass




def on_clear_guankou_param_update(viewer_instance):
    """
    安全清空管口参数表格，并同步数据库（使用与保存相同的映射/展开规则）
    """
    # 1) 询问确认 —— 使用标准信息样式的确认框（与“完成”外观一致）
    table = getattr(viewer_instance, "tableWidget_guankou", None)
    if table is None:
        return

    box = QMessageBox(QMessageBox.Information, "清空确认",
                      "清空后不可撤销，是否继续？",
                      QMessageBox.NoButton, table)
    btn_ok = box.addButton("确认", QMessageBox.YesRole)
    btn_cancel = box.addButton("取消", QMessageBox.NoRole)
    box.setDefaultButton(btn_cancel)  # 默认光标在“取消”，更安全
    exec_message_box(box)
    if box.clickedButton() is not btn_ok:
        print("[清空] 用户取消操作")
        return

    # 2) 当前 Tab / 表
    tw = getattr(viewer_instance, "guankou_tabWidget", None)
    if tw is None or tw.currentIndex() < 0:
        print("[清空] 无法定位当前管口Tab")
        return
    cur_idx = tw.currentIndex()
    tab_name = tw.tabText(cur_idx).strip()
    table_param = _get_tab_table(viewer_instance, cur_idx)
    if table_param is None:
        box = QMessageBox(QMessageBox.Warning, "错误", f"未找到 {tab_name} 的参数表", QMessageBox.NoButton, viewer_instance)
        box.addButton("确认", QMessageBox.AcceptRole)
        exec_message_box(box)
        return

    # 3) UI 清空（不销毁委托/控件，只清文本；两条覆层开关置“否”）
    preserved_params = {"接管是否添加覆层", "接管法兰是否添加覆层"}
    table_param.blockSignals(True)
    try:
        for r in range(table_param.rowCount()):
            it0 = table_param.item(r, 0)
            label_ui = it0.text().strip() if it0 else ""
            if not label_ui:
                continue

            if _is_multi_col_row(table_param, r):
                # 多列行：1/2/3 列全部置空
                for c in (1, 2, 3):
                    it = table_param.item(r, c)
                    if it:
                        it.setText("")
                    else:
                        table_param.setItem(r, c, QTableWidgetItem(""))
            else:
                # 单值行：覆层开关置“否”，其余置空
                v = "否" if label_ui in preserved_params else ""
                it = table_param.item(r, 1)
                if it:
                    it.setText(v)
                else:
                    table_param.setItem(r, 1, QTableWidgetItem(v))
    finally:
        table_param.blockSignals(False)

    # 4) DB 批量清空（与“确定”存库同路径：_ui2db_name + 多列展开）
    try:
        _clear_other_params_for_tab_mapped(
            viewer_instance, table_param,
            viewer_instance.product_id, tab_name,
            preserved_params=preserved_params
        )
    except Exception as e:
        print("[数据库错误] 清空管口参数失败：", e)

    # 5) 同时清空管口占用（管口号）
    try:
        clear_guankou_category(viewer_instance.product_id, tab_name)
    except Exception as e:
        print("[数据库错误] 当前材料清空管口分类失败：", e)

    # 6) 清空后按附加参数表重算左侧「是否定义」
    try:
        refresh_guankou_define_status(viewer_instance.product_id, viewer_instance)
    except Exception as e:
        print(f"[管口定义] 清空后刷新定义状态失败: {e}")


def _clear_other_params_for_tab_mapped(viewer_instance, table_param, product_id, tab_name,
                                       preserved_params: set):
    """
    与 save_other_params_for_tab 同样的映射/展开规则来清空：
      - 单值行 -> (product_id, tab_name, label_db, value='')
      - 多列行 -> (product_id, tab_name, f'{label_db}{i}', value_i='')  i=1..3
      - 覆层开关（preserved_params）写入 '否'
    实际落库时使用 update_guankou_params_bulk(..., treat_empty_as_null=True)，
    让空串写成 NULL（开关除外）。
    """
    rows_to_save = []

    for r in range(table_param.rowCount()):
        it0 = table_param.item(r, 0)
        label_ui = it0.text().strip() if it0 else ""
        if not label_ui or label_ui == "管口号":
            continue

        label_db_base = _ui2db_name(label_ui, viewer_instance)

        if _is_multi_col_row(table_param, r):
            # 多列行：展开 label1/label2/label3 -> 全置空
            value_cols = [1, 2, 3] if table_param.columnCount() >= 4 else [1, 2]
            for i, _c in enumerate(value_cols, start=1):
                rows_to_save.append((product_id, tab_name, f"{label_db_base}{i}", ""))
        else:
            # 单值行：覆层开关=“否”，其它=空
            v1 = "否" if label_ui in preserved_params else ""
            rows_to_save.append((product_id, tab_name, label_db_base, v1))

    # 批量更新为 NULL（空串）或“否”
    ret = update_guankou_params_bulk(rows_to_save, treat_empty_as_null=True)
    print(f"[清空-调试] Tab={tab_name} 更新 {ret['updated']} 行, 未命中 {len(ret['missing'])} 行")






def on_combo_changed(viewer_instance, table, col, category_label):

    combo = table.sender()
    if not isinstance(combo, QComboBox):
        return

    for row in range(table.rowCount()):
        if table.cellWidget(row, col) == combo:
            break
    else:
        print("未找到 combo 所在行，跳过")
        return

    new_value = combo.currentText().strip()
    combo.setToolTip(new_value)
    combo.lineEdit().setToolTip(new_value)
    combo.currentTextChanged.connect(lambda text, c=combo: (
        c.setToolTip(text),
        c.lineEdit().setToolTip(text)
    ))

    # print(f"更新的数据: {new_value}")
    # print(f"找到行号: {row}")
    # print(f"{viewer_instance.guankou_define_info}")

    try:
        clicked_guankou_define_data = viewer_instance.guankou_define_info[row]
        # print(f"当前行数据: {clicked_guankou_define_data}")
    except Exception as e:
        print(f"[错误] 获取行数据失败: {e}")
        return

    try:
        guankou_id = clicked_guankou_define_data.get("管口零件ID", None)
        # print(f"获取到的管口零件ID: {guankou_id}")
    except Exception as e:
        print(f"[错误] 获取管口零件ID失败: {e}")
        return

    column_map = {1: '材料类型', 2: '材料牌号', 3: '材料标准', 4: '供货状态'}
    field_name = column_map.get(col, "未知字段")
    # print(f"更新的字段: {field_name}")

    # guankou_additional_info = load_guankou_para_data(guankou_id)
    update_guankou_define_data(viewer_instance.product_id, new_value, field_name, guankou_id, category_label)

    # 管口是否定义：按附加参数表重算（与当前材料分类 Tab 结构一致）
    refresh_guankou_define_status(viewer_instance.product_id, viewer_instance)
    # 存为模板
    # update_template_input_editable_state(viewer_instance)



def set_table_tooltips(table: QTableWidget):
    """
    为 QTableWidget 所有单元格设置 tooltip（悬浮提示），包含普通单元格和下拉框。
    """
    def combo_formatter(combo: QComboBox, row: int, col: int):
        text = combo.currentText().strip()
        return text

    def item_formatter(item: QTableWidgetItem, row: int, col: int):
        return (item.text() or "").strip()

    ensure_table_tooltip_updater(
        table,
        combo_formatter=combo_formatter,
        item_formatter=item_formatter,
    )


_IMAGE_PATH_CACHE = {}  # key = (template_name, element_id, has_covering, mode) → path

def _query_image_cached(template_name, element_id, has_covering, mode="global"):
    key = (template_name or "", str(element_id or ""), bool(has_covering), mode)
    if key in _IMAGE_PATH_CACHE:
        return _IMAGE_PATH_CACHE[key]
    p = query_image_from_database(template_name, element_id, has_covering)
    _IMAGE_PATH_CACHE[key] = p
    return p

def _set_pixmap_if_changed(viewer_instance, image_path: str, *, clear_when_empty: bool = True):
    """仅当路径变化时才刷新，避免卡顿；空路径时可选是否清空。"""
    cur = getattr(viewer_instance, "current_image_path", None)
    if not image_path:
        if clear_when_empty:
            viewer_instance.label_part_image.clear()
            viewer_instance.current_image_path = None
        return
    if cur == image_path:
        return
    viewer_instance.display_image(image_path)
    viewer_instance.current_image_path = image_path


# ✅ 模块级缓存（记住每行的状态）
# 全局缓存
# 全局缓存（推荐用 comp_name 作为 key，而不是 row_index）
_flange_state_cache = {}
_head_state_cache = {}
_fangchongban_state_cache = {}
_fenchenggeban_state_cache ={}
_jiedizhuangzhi_state_cache = {}
_zhizuo_state_cache = {}


def _read_flange_seal_params_from_table(table, param_col: int = 0, value_col: int = 1):
    """从参数表读取法兰示意图查询所需的密封面与覆层状态。"""
    seal_face = ""
    covering = "否"
    if table is None:
        return seal_face, covering
    for row in range(table.rowCount()):
        pitem = table.item(row, param_col)
        if not pitem:
            continue
        pname = (pitem.text() or "").strip()
        val = ""
        w = table.cellWidget(row, value_col)
        if isinstance(w, QComboBox):
            val = (w.currentText() or "").strip()
        else:
            vitem = table.item(row, value_col)
            val = (vitem.text() if vitem else "").strip()
        if pname == "法兰密封面":
            seal_face = val
        elif pname in ("是否添加覆层", "是否覆层", "覆层"):
            covering = "是" if val == "是" else "否"
    return seal_face, covering


def _refresh_flange_schematic_image(viewer_instance, table=None, param_col: int = 0, value_col: int = 1, comp_name: str = ""):
    """按当前参数表中的法兰密封面/覆层刷新法兰示意图（查材料库.法兰示意图表）。"""
    if not viewer_instance:
        return
    if not comp_name:
        ci = getattr(viewer_instance, "clicked_element_data", {}) or {}
        comp_name = (ci.get("零件名称") or ci.get("元件名称") or "").strip()
    if "法兰" not in comp_name:
        return
    tbl = table
    if tbl is None:
        tbl = getattr(viewer_instance, "tableWidget_para_define", None) or getattr(viewer_instance, "tableWidget_detail", None)
    seal_face, covering = _read_flange_seal_params_from_table(tbl, param_col, value_col)
    if not seal_face:
        return
    cache = _flange_state_cache.setdefault(comp_name, {"seal_face": "", "covering": "否"})
    cache["seal_face"] = seal_face
    cache["covering"] = covering
    image_path = _query_flange_image(seal_face, covering, comp_name)
    if image_path:
        _set_pixmap_if_changed(viewer_instance, image_path, clear_when_empty=False)


def make_on_head_type_changed(component_info_copy, viewer_instance_copy, row_index):
    """封头类型代号 → 图片刷新（缓存 head_type_code）"""

    def handler(value, pname):
        def _do():
            try:
                comp_name = resolve_to_standard_name((component_info_copy.get("零件名称") or "").strip())
                if comp_name not in ("壳体封头", "管箱封头", "外头盖封头"):
                    return

                # 初始化/更新缓存
                state = _head_state_cache.setdefault(comp_name, {
                    "head_type": "",
                    "covering": "否"
                })

                if pname == "封头类型代号":
                    state["head_type"] = (value or "").strip()
                elif pname in ("是否添加覆层", "是否覆层", "覆层"):
                    state["covering"] = "是" if (value or "").strip() == "是" else "否"
                # 使用缓存里的值
                head_type_code = state["head_type"]
                covering_flag = state["covering"]

                if not head_type_code or not viewer_instance_copy:
                    return

                image_path = _query_head_image(head_type_code, covering_flag, comp_name)
                print("head_type_code:", head_type_code)
                print("comp_name:", comp_name)
                _set_pixmap_if_changed(viewer_instance_copy, image_path)

            except Exception as e:
                print(f"[错误] 第{row_index}行处理封头类型图片失败: {e}")

        QTimer.singleShot(60, _do)

    return handler


def _query_head_image(head_type_code, covering_flag, component_name):
    """材料库：封头示意图表 → 匹配封头类型代号 + 元件名称"""
    component_name = resolve_to_standard_name(component_name)
    connection = None
    try:
        connection = get_connection(**db_config_2)
        with connection.cursor() as cursor:
            sql = """
                SELECT 示意图 FROM 封头示意图表
                WHERE 封头类型代号=%s AND 有无覆层=%s AND 元件名称=%s
                LIMIT 1
            """
            cursor.execute(sql, (head_type_code, covering_flag, component_name))
            row = cursor.fetchone()
            print(row)
        if not row:
            return None
        if isinstance(row, dict):
            return row.get("示意图")
        return row[0] if len(row) > 0 else None

    except Exception as e:
        print(f"[错误] 封头示意图查询失败: {e}")
        return None
    finally:
        if connection:
            try:
                connection.close()
            except Exception:
                pass

def make_on_flange_face_changed(component_info_copy, viewer_instance_copy, row_index):
    """法兰密封面 → 图片刷新（缓存 seal_face_name + covering_flag）"""

    def handler(value, pname):
        def _do():
            try:
                comp_name = (component_info_copy.get("零件名称") or "").strip()
                if "法兰" not in comp_name:
                    return

                # 取/初始化缓存
                state = _flange_state_cache.setdefault(comp_name, {
                    "seal_face": "",
                    "covering": "否"
                })

                # 根据当前行更新状态
                if pname == "法兰密封面":
                    state["seal_face"] = (value or "").strip()
                elif pname in ("是否添加覆层", "是否覆层", "覆层") or pname is None:
                    v = (value or "").strip()
                    if v in ("是", "否"):
                        state["covering"] = "是" if v == "是" else "否"

                # 使用缓存里的值；缓存不完整时从参数表补读（初次进入页面时常见）
                seal_face_name = state["seal_face"]
                covering_flag = state["covering"]
                if not seal_face_name:
                    tbl = getattr(viewer_instance_copy, "tableWidget_para_define", None) or getattr(viewer_instance_copy, "tableWidget_detail", None)
                    seal_face_name, covering_flag = _read_flange_seal_params_from_table(tbl)
                    if seal_face_name:
                        state["seal_face"] = seal_face_name
                        state["covering"] = covering_flag

                if not seal_face_name or not viewer_instance_copy:
                    return

                std_name = resolve_to_standard_name(comp_name)
                image_path = _query_flange_image(seal_face_name, covering_flag, comp_name)
                print("seal_face_name:", seal_face_name)
                print("covering_flag:", covering_flag)
                print("comp_name:", comp_name)
                print("std_name:", std_name)
                print("image_path:", image_path)
                if image_path:
                    _set_pixmap_if_changed(viewer_instance_copy, image_path)
                else:
                    print(f"[法兰示意图] 未命中: 元件={comp_name}(标准={std_name}), "
                          f"密封面={seal_face_name}, 覆层={covering_flag}")

            except Exception as e:
                print(f"[错误] 第{row_index}行处理法兰密封面图片失败: {e}")

        QTimer.singleShot(60, _do)

    return handler




def _query_flange_image(seal_face_name, covering_flag, component_name):
    """材料库：法兰示意图表 → 匹配密封面名称 + 有无覆层 + 元件名称"""
    component_name = resolve_to_standard_name(component_name)
    connection = None
    try:
        connection = get_connection(**db_config_2)
        with connection.cursor() as cursor:
            sql = """
                SELECT 示意图 FROM 法兰示意图表
                WHERE 密封面名称=%s AND 有无覆层=%s AND 元件名称=%s
                LIMIT 1
            """
            # 先尝试使用完整名称查询
            cursor.execute(sql, (seal_face_name, covering_flag, component_name))
            row = cursor.fetchone()
            
            # 如果查询失败，尝试去除"前端"或"后端"前缀后再查询
            if not row:
                # 去除"前端"或"后端"前缀
                normalized_name = component_name
                if normalized_name.startswith("前端"):
                    normalized_name = normalized_name[2:]  # 去除"前端"两个字符
                elif normalized_name.startswith("后端"):
                    normalized_name = normalized_name[2:]  # 去除"后端"两个字符
                
                # 如果名称发生了变化，再次尝试查询
                if normalized_name != component_name:
                    cursor.execute(sql, (seal_face_name, covering_flag, normalized_name))
                    row = cursor.fetchone()
                    
                    # 如果还是没找到，且是"管箱头盖法兰"，尝试使用"头盖法兰"查询
                    if not row and "管箱头盖法兰" in normalized_name:
                        simplified_name = "头盖法兰"
                        cursor.execute(sql, (seal_face_name, covering_flag, simplified_name))
                        row = cursor.fetchone()
                    
        if not row:
            return None
        if isinstance(row, dict):
            return row.get("示意图")
        return row[0] if len(row) > 0 else None

    except Exception as e:
        print(f"[错误] 法兰示意图查询失败: {e}")
        return None
    finally:
        if connection:
            try:
                connection.close()
            except Exception:
                pass
def make_on_fenchenggeban_changed(component_info_copy, viewer_instance_copy, row_index):
    """法兰密封面 → 图片刷新（缓存 seal_face_name + covering_flag）"""

    def handler(value, pname):
        def _do():
            try:
                comp_name = (component_info_copy.get("零件名称") or "").strip()
                if "分程隔板" not in comp_name:
                    return

                # 取/初始化缓存
                state = _fenchenggeban_state_cache.setdefault(comp_name, {
                    "seal_face": "",
                })

                # 根据当前行更新状态
                if pname == "排净孔型式":
                    state["seal_face"] = (value or "").strip()



                # 使用缓存里的值
                seal_face_name = state["seal_face"]

                if not seal_face_name or not viewer_instance_copy:
                    return

                image_path = _query_fenchenggeban_image(seal_face_name, comp_name)

                _set_pixmap_if_changed(viewer_instance_copy, image_path)

            except Exception as e:
                print(f"[错误] 第{row_index}行处理法兰密封面图片失败: {e}")

        QTimer.singleShot(60, _do)

    return handler




def _query_fenchenggeban_image(seal_face_name, component_name):
    """材料库：法兰示意图表 → 匹配密封面名称 + 有无覆层 + 元件名称"""
    connection = None
    try:
        connection = get_connection(**db_config_2)
        with connection.cursor() as cursor:
            sql = """
                SELECT 示意图 FROM 分程隔板示意图表
                WHERE 排净孔型式=%s AND 元件名称=%s
                LIMIT 1
            """
            # 先尝试使用完整名称查询
            cursor.execute(sql, (seal_face_name, component_name))
            row = cursor.fetchone()
            
            # 如果查询失败，尝试去除"前端"或"后端"前缀后再查询
            if not row:
                # 去除"前端"或"后端"前缀
                normalized_name = component_name
                if normalized_name.startswith("前端"):
                    normalized_name = normalized_name[2:]  # 去除"前端"两个字符
                elif normalized_name.startswith("后端"):
                    normalized_name = normalized_name[2:]  # 去除"后端"两个字符
                
                # 如果名称发生了变化，再次尝试查询
                if normalized_name != component_name:
                    cursor.execute(sql, (seal_face_name, normalized_name))
                    row = cursor.fetchone()
                    
        if not row:
            return None
        if isinstance(row, dict):
            return row.get("示意图")
        return row[0] if len(row) > 0 else None

    except Exception as e:
        print(f"[错误] 法兰示意图查询失败: {e}")
        return None
    finally:
        if connection:
            try:
                connection.close()
            except Exception:
                pass
def make_on_fangchongban_face_changed(component_info_copy, viewer_instance_copy, row_index):
    """法兰密封面 → 图片刷新（缓存 seal_face_name + covering_flag）"""

    def handler(value, pname):
        def _do():
            try:
                comp_name = (component_info_copy.get("零件名称") or "").strip()
                if "防冲板" not in comp_name:
                    return

                # 取/初始化缓存
                state = _fangchongban_state_cache.setdefault(comp_name, {
                    "seal_face": "",
                })

                # 根据当前行更新状态
                if pname == "防冲板形式":
                    state["seal_face"] = (value or "").strip()



                # 使用缓存里的值
                seal_face_name = state["seal_face"]

                if not seal_face_name or not viewer_instance_copy:
                    return

                image_path = _query_fangchongban_image(seal_face_name, comp_name)

                _set_pixmap_if_changed(viewer_instance_copy, image_path)

            except Exception as e:
                print(f"[错误] 第{row_index}行处理法兰密封面图片失败: {e}")

        QTimer.singleShot(60, _do)

    return handler




def _query_fangchongban_image(seal_face_name, component_name):
    """材料库：法兰示意图表 → 匹配密封面名称 + 有无覆层 + 元件名称"""
    connection = None
    try:
        connection = get_connection(**db_config_2)
        with connection.cursor() as cursor:
            sql = """
                SELECT 示意图 FROM 防冲板示意图表
                WHERE 防冲板形式=%s AND 元件名称=%s
                LIMIT 1
            """
            cursor.execute(sql, (seal_face_name, component_name))
            row = cursor.fetchone()
        if not row:
            return None
        if isinstance(row, dict):
            return row.get("示意图")
        return row[0] if len(row) > 0 else None

    except Exception as e:
        print(f"[错误] 法兰示意图查询失败: {e}")
        return None
    finally:
        if connection:
            try:
                connection.close()
            except Exception:
                pass
def make_on_jiedizhuangzhi_type_changed(component_info_copy, viewer_instance_copy, row_index):

    def handler(value, pname):
        def _do():
            try:
                comp_name = (component_info_copy.get("零件名称") or "").strip()
                if "接地装置" not in comp_name:
                    return

                state = _jiedizhuangzhi_state_cache.setdefault(comp_name, {
                    "device_type": "",
                })

                if pname == "装置类型":
                    state["device_type"] = (value or "").strip()

                device_type_name = state["device_type"]

                if not device_type_name or not viewer_instance_copy:
                    return

                image_path = _query_jiedizhuangzhi_image(device_type_name, comp_name)

                _set_pixmap_if_changed(viewer_instance_copy, image_path)

            except Exception as e:
                print(f"[错误] 第{row_index}行处理接地装置图片失败: {e}")

        QTimer.singleShot(60, _do)

    return handler

def _query_jiedizhuangzhi_image(device_type_name, component_name):
    connection = None
    try:
        connection = get_connection(**db_config_2)
        with connection.cursor() as cursor:
            sql = """
                SELECT 示意图 FROM 接地装置示意图表
                WHERE 装置类型=%s AND 元件名称=%s
                LIMIT 1
            """
            cursor.execute(sql, (device_type_name, component_name))
            row = cursor.fetchone()
        if not row:
            return None
        if isinstance(row, dict):
            return row.get("示意图")
        return row[0] if len(row) > 0 else None

    except Exception as e:
        print(f"[错误] 接地装置示意图查询失败: {e}")
        return None
    finally:
        if connection:
            try:
                connection.close()
            except Exception:
                pass
def make_on_zhizuo_type_changed(component_info_copy, viewer_instance_copy, row_index):
    """支座型式 → 图片刷新（缓存 support_type）"""

    def handler(value, pname):
        def _do():
            try:
                comp_name = (component_info_copy.get("零件名称") or "").strip()
                if "支座" not in comp_name:
                    return

                # 取/初始化缓存
                state = _zhizuo_state_cache.setdefault(comp_name, {
                    "support_type": "",
                })

                # 根据当前行更新状态
                if pname == "支座型式":
                    state["support_type"] = (value or "").strip()

                # 使用缓存里的值
                support_type_name = state["support_type"]

                if not support_type_name or not viewer_instance_copy:
                    return

                image_path = _query_zhizuo_image(support_type_name, comp_name)

                _set_pixmap_if_changed(viewer_instance_copy, image_path)

            except Exception as e:
                print(f"[错误] 第{row_index}行处理支座型式图片失败: {e}")

        QTimer.singleShot(60, _do)

    return handler

def _query_zhizuo_image(support_type_name, component_name):
    """材料库：支座示意图表 → 匹配支座型式 + 元件名称"""
    connection = None
    try:
        connection = get_connection(**db_config_2)
        with connection.cursor() as cursor:
            sql = """
                SELECT 示意图 FROM 支座示意图表
                WHERE 支座型式=%s AND 元件名称=%s
                LIMIT 1
            """
            cursor.execute(sql, (support_type_name, component_name))
            row = cursor.fetchone()
        if not row:
            return None
        if isinstance(row, dict):
            return row.get("示意图")
        return row[0] if len(row) > 0 else None

    except Exception as e:
        print(f"[错误] 支座示意图查询失败: {e}")
        return None
    finally:
        if connection:
            try:
                connection.close()
            except Exception:
                pass


_ATTACHMENT_BASE_TYPES = ("接管法兰配对法兰", "接管拉筋", "防冲挡板", "破涡器")


def normalize_attachment_type_from_tab(tab_classification: str) -> str:
    """Tab分类名 → 附件类型（如 接管法兰配对法兰2 → 接管法兰配对法兰）"""
    name = (tab_classification or "").strip()
    if not name:
        return ""
    for base in _ATTACHMENT_BASE_TYPES:
        if name == base or name.startswith(base):
            return base
    return re.sub(r"\d+$", "", name)


def _query_attachment_image(attachment_type: str):
    """材料库：管口附件示意图表 → 按附件类型匹配示意图路径"""
    attachment_type = (attachment_type or "").strip()
    if not attachment_type:
        return None
    connection = None
    try:
        connection = get_connection(**db_config_2)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 示意图 FROM 管口附件示意图表
                WHERE 附件类型=%s
                LIMIT 1
                """,
                (attachment_type,),
            )
            row = cursor.fetchone()
        if not row:
            return None
        if isinstance(row, dict):
            return row.get("示意图")
        return row[0] if len(row) > 0 else None
    except Exception as e:
        print(f"[错误] 管口附件示意图查询失败: {e}")
        return None
    finally:
        if connection:
            try:
                connection.close()
            except Exception:
                pass


def refresh_attachment_schematic_image(viewer_instance, tab_classification: str):
    """根据管口附件 Tab 页刷新元件示意图（由 Tab 分类映射到附件类型后查库）"""
    tab_classification = (tab_classification or "").strip()
    if not tab_classification or tab_classification in {"+", "＋"}:
        return

    def _do():
        try:
            attachment_type = ""
            product_id = getattr(viewer_instance, "product_id", None)
            if product_id:
                try:
                    from modules.cailiaodingyi.funcs.funcs_attachment_render import load_attachment_param_data
                    param_data = load_attachment_param_data(product_id, tab_classification)
                    if param_data:
                        attachment_type = (param_data[0].get("附件类型") or "").strip()
                except Exception:
                    pass
            if not attachment_type:
                attachment_type = normalize_attachment_type_from_tab(tab_classification)
            if not attachment_type:
                return
            image_path = _query_attachment_image(attachment_type)
            _set_pixmap_if_changed(viewer_instance, image_path or "")
            if DEBUG_VERBOSE_DEFINE_UI:
                print(
                    f"[管口附件示意图] tab={tab_classification}, "
                    f"附件类型={attachment_type}, 图片={image_path}"
                )
        except Exception as e:
            print(f"[管口附件示意图刷新] 失败: {e}")

    QTimer.singleShot(60, _do)


# ✅ 封装处理函数：绑定每行独立信息，避免闭包错误
def make_on_covering_changed(component_info_copy, viewer_instance_copy, row_index, table=None):
    """全局‘是否添加覆层’ → 图片刷新（一次性去抖，无连接累积）"""
    def handler(value):
        def _do():
            try:
                if not component_info_copy or not viewer_instance_copy:
                    return
                try:
                    sel_ids = getattr(viewer_instance_copy, "selected_element_ids", []) or []
                    if len(sel_ids) > 1:
                        return
                except Exception:
                    pass

                comp_name = component_info_copy.get("零件名称") or ""
                # 如果零件名称中含有"法兰"，则调用法兰处理逻辑
                if "法兰" in comp_name:
                    # 调用 make_on_flange_face_changed 逻辑
                    make_on_flange_face_changed(component_info_copy, viewer_instance_copy, row_index)(value,None)

                    return  # 法兰处理完后不执行原本覆层逻辑
                if "防冲板" in comp_name:
                    make_on_fangchongban_face_changed(component_info_copy, viewer_instance_copy, row_index)(value,None)
                if "分程隔板" in comp_name:
                    make_on_fenchenggeban_changed(component_info_copy, viewer_instance_copy, row_index)(value,None)
                if "接地装置" in comp_name:
                    make_on_jiedizhuangzhi_type_changed(component_info_copy, viewer_instance_copy, row_index)(value,None)
                # if "支座" in comp_name:
                #     make_on_zhizuo_type_changed(component_info_copy, viewer_instance_copy, row_index)(value,None)

                if resolve_to_standard_name(comp_name) in ("壳体封头", "管箱封头", "外头盖封头"):
                    make_on_head_type_changed(component_info_copy, viewer_instance_copy, row_index)(value,None)
                # 原覆层处理逻辑
                has_covering = (value or "").strip() == "是"

                image_path = (component_info_copy.get("零件示意图覆层") if has_covering
                              else component_info_copy.get("零件示意图"))
                if not image_path:
                    template_name = component_info_copy.get("模板名称")
                    element_id = component_info_copy.get("元件ID")
                    image_path = _query_image_cached(template_name, element_id, has_covering, mode="global")
                _set_pixmap_if_changed(viewer_instance_copy, image_path)

            except Exception as e:
                print(f"[错误] 第{row_index}行处理图片失败: {e}")

        QTimer.singleShot(60, _do)

    return handler




def make_on_fixed_tube_covering_changed_v2(component_info_copy, viewer_instance_copy,
                                           table: QTableWidget, param_col: int, value_col: int):
    """固定管板‘管程侧/壳程侧是否添加覆层’ → 图片刷新（无连接累积、不卡顿）"""

    def _compute():
        g_row = k_row = None
        for r in range(table.rowCount()):
            it = table.item(r, param_col)
            if not it:
                continue
            name = it.text().strip()
            if name == "管程侧是否添加覆层":
                g_row = r
            elif name == "壳程侧是否添加覆层":
                k_row = r
        if g_row is None or k_row is None:
            return None

        def _is_yes(row):
            vitem = table.item(row, value_col)
            return (vitem.text().strip() if vitem else "") == "是"

        g_yes = _is_yes(g_row)
        k_yes = _is_yes(k_row)

        default_img = component_info_copy.get("零件示意图") or _query_image_cached(
            component_info_copy.get("模板名称"), component_info_copy.get("元件ID"),
            False, mode="fixed-default"
        )

        if not g_yes and not k_yes:
            return default_img

        image_covering_str = component_info_copy.get("零件示意图覆层", "")
        if not image_covering_str:
            image_covering_str = _query_image_cached(
                component_info_copy.get("模板名称"), component_info_copy.get("元件ID"),
                True, mode="fixed-covering"
            )

        parts = (image_covering_str or "").split('/')
        guancheng_img = parts[0].strip() if len(parts) > 0 and parts[0] else None
        kecheng_img   = parts[1].strip() if len(parts) > 1 and parts[1] else None
        both_img      = parts[2].strip() if len(parts) > 2 and parts[2] else None

        if g_yes and not k_yes:
            return guancheng_img or default_img
        if not g_yes and k_yes:
            return kecheng_img or default_img
        if g_yes and k_yes:
            return both_img or default_img
        return default_img

    def refresh_image():
        try:
            sel_ids = getattr(viewer_instance_copy, "selected_element_ids", []) or []
            if len(sel_ids) > 1:
                return
        except Exception:
            pass
        QTimer.singleShot(60, lambda: _set_pixmap_if_changed(
            viewer_instance_copy, _compute()
        ))

    return refresh_image


MATERIAL_FIELDS = ("材料类型", "材料牌号", "材料标准", "供货状态")
STRUCTURAL_STEEL_MATERIAL_FIELDS = ("材料类型", "材料牌号", "材料标准", "供货状态")
# 膨胀节：材料四字段参数名非通用名（供货状态对应「波纹管管坯供货状态」；「波纹管供货状态」为其它参数）
EXPANSION_JOINT_MATERIAL_FIELDS = (
    "波纹管材料类型", "波纹管材料牌号", "波纹管材料标准", "波纹管管坯供货状态",
)


def _element_name_for_material_linkage(viewer_instance, table=None, param_col=0, value_col=1) -> str:
    """从 viewer / 参数表读取当前元件名称（用于材料联动路由）。"""
    name = ""
    try:
        ced = getattr(viewer_instance, "clicked_element_data", None) or {}
        for key in ("元件名称", "零件名称"):
            val = str(ced.get(key) or "").strip()
            if val:
                name = val
                break
        if not name and table is not None:
            for key in ("元件名称", "零件名称"):
                r = _find_row_by_param(table, param_col, key)
                if r >= 0:
                    it = table.item(r, value_col)
                    if it and (it.text() or "").strip():
                        name = (it.text() or "").strip()
                        break
    except Exception:
        pass
    if name:
        try:
            name = resolve_to_standard_name(name) or name
        except Exception:
            pass
    return name or ""


# 合并元件父级名：材料类型应按 tab 内「元件名称」子零件过滤，而非父级名
# 注：设备法兰紧固件走独立多列表格，按列「元件类型」(螺柱/螺母)过滤，不在此集合
_MERGED_PARENT_ELEMENT_NAMES = frozenset({"支座", "铭牌", "保温装置"})

# 保温装置：合并表「元件名称」固定三选项；管口附件表以支撑板/支撑环为触发
INSULATION_DEVICE_NAME = "保温装置"
INSULATION_COMPONENT_OPTIONS = ["保温支撑板", "支耳(保温)", "保温支撑环"]
INSULATION_ATTACHMENT_TRIGGER_BASES = frozenset({"保温支撑板", "保温支撑环"})


def _part_names_for_material_type_filter(viewer_instance, table=None, param_col=0, value_col=1):
    """
    供材料类型下拉过滤用的零件名。
    - 普通元件：返回标准元件名（str）
    - 接地装置：看参数「装置类型」（接地片/接地端子），不看元件名称
    - 支座/铭牌/保温装置等：解析参数表「元件名称」为子零件列表（多选时取并集）
    """
    element_name = _element_name_for_material_linkage(viewer_instance, table, param_col, value_col)
    if not element_name:
        return ""
    # 接地装置：实际零件由「装置类型」决定
    if element_name == "接地装置" and table is not None:
        r = _find_row_by_param(table, param_col, "装置类型")
        if r >= 0:
            it = table.item(r, value_col)
            device_type = (it.text() or "").strip() if it else ""
            if device_type:
                return device_type
        return element_name
    if element_name in _MERGED_PARENT_ELEMENT_NAMES and table is not None:
        r = _find_row_by_param(table, param_col, "元件名称")
        if r < 0:
            r = _find_row_by_param(table, param_col, "零件名称")
        raw = ""
        if r >= 0:
            it = table.item(r, value_col)
            raw = (it.text() or "").strip() if it else ""
        parts = parse_component_names_cell(raw)
        if parts:
            return parts
    return element_name


def _find_row_by_param(table, param_col, name: str) -> int:
    for r in range(table.rowCount()):
        it = table.item(r, param_col)
        if it and it.text().strip() == name:
            return r
    return -1


def _bump_material_linkage_epoch(table) -> int:
    """切换元件/卸载联动时递增，使上一元件延迟 on_pick 回调失效。"""
    epoch = int(getattr(table, "_material_linkage_epoch", 0) or 0) + 1
    table._material_linkage_epoch = epoch
    return epoch


def _teardown_structural_steel_material_linkage(table):
    """
    离开结构钢元件或重载参数表前调用：
    断开结构钢 itemChanged、清空行映射，并 bump epoch 防止 QTimer.on_pick 误伤下一元件。
    """
    _bump_material_linkage_epoch(table)
    handler = getattr(table, "_on_structural_steel_material_changed", None)
    if callable(handler):
        try:
            table.itemChanged.disconnect(handler)
        except Exception:
            pass
    table._on_structural_steel_material_changed = None
    table._structural_steel_on_pick = None
    table.setProperty("structural_steel_material_rows", {})
    table.setProperty("structural_steel_linkage_epoch", None)
    try:
        table._structural_steel_type_filter_name = None
        table._structural_steel_bound_element = None
    except Exception:
        pass


def _ensure_editable_item(table, row, col):
    it = table.item(row, col)
    if it is None:
        it = QTableWidgetItem("")
        table.setItem(row, col, it)
    it.setTextAlignment(Qt.AlignCenter)
    it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
    return it


class InstantCommitComboDelegate:
    pass


def _set_row_delegate(table, row, options, keep_current=False, current_text="", on_change=None):
    # 去空去重省略...
    if keep_current and current_text and current_text not in options:
        options = [current_text] + options

    if on_change is not None:
        table.setItemDelegateForRow(row, InstantCommitComboDelegate(options, table, on_change=on_change))
    else:
        table.setItemDelegateForRow(row, ComboDelegate(options, table))


def _apply_quality_grade_visibility(table, param_col, value_col, viewer_instance,
                                    material_std, write_db=True, element_name=None):
    """
    按《法兰参数联动表》控制「质量等级」行显隐与下拉：
      主参数=材料标准、被联动参数=质量等级；有映射则显示并填充选项，无映射则隐藏。
    缺省值取下拉第一项。
    """
    std = (material_std or "").strip()
    options = get_flange_linkage_dependent_options("材料标准", std, "质量等级") if std else []
    show = bool(options)

    r_grade = _find_row_by_param(table, param_col, "质量等级")
    if r_grade < 0:
        return

    table.setRowHidden(r_grade, not show)
    if show:
        default_val = options[0] if options else ""

        _ensure_editable_item(table, r_grade, value_col)
        table.setItemDelegateForRow(r_grade, ComboDelegate(options, table))
        it = table.item(r_grade, value_col)
        cur = (it.text() or "").strip() if it else ""
        if options and (not cur or cur not in options):
            table.blockSignals(True)
            try:
                if it is None:
                    it = QTableWidgetItem(default_val)
                    it.setTextAlignment(Qt.AlignCenter)
                    table.setItem(r_grade, value_col, it)
                else:
                    it.setText(default_val)
            finally:
                table.blockSignals(False)
            if write_db and default_val:
                try:
                    product_id = getattr(viewer_instance, "product_id", "")
                    element_id = getattr(viewer_instance, "clicked_element_data", {}).get("元件ID", "")
                    update_element_para_data(product_id, element_id, "质量等级", default_val)
                except Exception as e:
                    print(f"[质量等级默认值写入失败] {e}")
    else:
        try:
            table.blockSignals(True)
            iv = table.item(r_grade, value_col)
            if iv:
                iv.setText("")
        finally:
            table.blockSignals(False)
        if write_db:
            try:
                product_id = getattr(viewer_instance, "product_id", "")
                element_id = getattr(viewer_instance, "clicked_element_data", {}).get("元件ID", "")
                update_element_para_data(product_id, element_id, "质量等级", "")
            except Exception as e:
                print(f"[清空质量等级失败] {e}")


def install_material_delegate_linkage(table, param_col, value_col, viewer_instance=None):
    """
    渲染完成后调用：
      - 只处理 【材料类型/牌号/标准/供货状态】 和 【垫板材料类型/牌号/标准/供货状态】
      - 膨胀节：【波纹管材料类型/牌号/标准/管坯供货状态】
      - 给上述行安装 MaterialInstantDelegate，四字段级联逻辑统一
      - 结构钢白名单元件（加强圈/膨胀节等）：同逻辑，候选来自材料表并按元件名称列收窄；加强圈额外联动质量等级
      - A 组触发锻件级别显隐（结构钢元件跳过）；B 组不触发
    """
    element_name = _element_name_for_material_linkage(viewer_instance, table, param_col, value_col)
    is_structural = bool(element_name and uses_structural_steel_material(element_name))
    if is_structural:
        _bump_material_linkage_epoch(table)
    else:
        _teardown_structural_steel_material_linkage(table)

    from PyQt5.QtWidgets import QAbstractItemView, QTableWidgetItem
    from PyQt5.QtCore import Qt

    try:
        import modules.chanpinguanli.bianl as _bianl_ro_lm
        _readonly_lm = bool(getattr(_bianl_ro_lm, "product_local_files_missing_readonly", False))
    except Exception:
        _readonly_lm = False
    table.setEditTriggers(
        QAbstractItemView.NoEditTriggers if _readonly_lm else QAbstractItemView.SelectedClicked
    )

    NAMES_ALL = [
        "材料类型", "材料牌号", "材料标准", "供货状态",
        "垫板材料类型", "垫板材料牌号", "垫板材料标准", "垫板材料供货状态",
        "波纹管材料类型", "波纹管材料牌号", "波纹管材料标准", "波纹管管坯供货状态",
    ]
    NAMES_SET = set(NAMES_ALL)
    part_filter = _part_names_for_material_type_filter(viewer_instance, table, param_col, value_col)
    try:
        table._material_type_filter_name = part_filter
    except Exception:
        pass

    def _row(name: str) -> int:
        r = _find_row_by_param(table, param_col, name)
        return r if (r is not None and r >= 0) else -1

    def _ensure_editable(r: int):
        if r < 0:
            return
        if table.cellWidget(r, value_col):
            table.setCellWidget(r, value_col, None)
        _ensure_editable_item(table, r, value_col)

    def _get(r: int):
        it = table.item(r, value_col)
        return (it.text().strip() if it else "")

    def _set(r: int, txt: str):
        if r < 0:
            return
        it = table.item(r, value_col)
        if it is None:
            it = QTableWidgetItem()
            it.setTextAlignment(Qt.AlignCenter)
            table.setItem(r, value_col, it)
        it.setText(txt or "")

    def _mat_opts(selected: dict):
        if is_structural:
            # 白名单：材料表按元件名称列收窄；类型限制仍用 part_filter
            return get_structural_steel_material_options(
                selected, element_name=element_name or part_filter,
            ) or {}
        return get_filtered_material_options(selected, element_name=part_filter) or {}

    def _install_row_delegate(field_name, row_idx, options, on_pick):
        if row_idx < 0:
            return
        if field_name not in NAMES_SET:
            return
        seen, opts = set(), []
        for o in list(options or []):
            s = (o or "").strip()
            if s and s not in seen:
                seen.add(s)
                opts.append(s)
        table.setItemDelegateForRow(row_idx, MaterialInstantDelegate(opts, table, field_name, on_pick))

    def _install_group(name_type, name_brand, name_std, name_status, forge_flag: bool,
                       quality_grade_hook=None):
        r_type = _row(name_type)
        r_brand = _row(name_brand)
        r_std = _row(name_std)
        r_status = _row(name_status)
        rows = [r for r in (r_type, r_brand, r_std, r_status) if r >= 0]
        if not rows:
            return set()

        for r in rows:
            _ensure_editable(r)

        cur_type, cur_brand, cur_std = _get(r_type), _get(r_brand), _get(r_std)

        opts_type = _mat_opts({}).get("材料类型", []) or []
        opts_brand = _mat_opts({"材料类型": cur_type} if cur_type else {}).get("材料牌号", []) or []
        basis_std = {k: v for k, v in {"材料类型": cur_type, "材料牌号": cur_brand}.items() if v}
        opts_std = _mat_opts(basis_std).get("材料标准", []) or []
        basis_stat = {k: v for k, v in {"材料类型": cur_type, "材料牌号": cur_brand, "材料标准": cur_std}.items() if v}
        opts_stat = _mat_opts(basis_stat).get("供货状态", []) or []

        def on_pick(field_name: str, new_text: str, row: int, col: int):
            if field_name not in NAMES_SET:
                return

            cur_t = _get(r_type)
            cur_b = _get(r_brand)
            if field_name == name_type:
                for rr in (r_brand, r_std, r_status):
                    _set(rr, "")
                b = _mat_opts({"材料类型": new_text})
                _install_row_delegate(name_brand, r_brand, b.get("材料牌号", []), on_pick)
                _install_row_delegate(name_std, r_std, [], on_pick)
                _install_row_delegate(name_status, r_status, [], on_pick)
                if quality_grade_hook:
                    quality_grade_hook("", True)
            elif field_name == name_brand:
                _set(r_std, "")
                _set(r_status, "")
                f = _mat_opts({"材料类型": cur_t, "材料牌号": new_text})
                std_opts = f.get("材料标准", []) or []
                stat_opts = f.get("供货状态", []) or []
                _install_row_delegate(name_std, r_std, std_opts, on_pick)
                _install_row_delegate(name_status, r_status, stat_opts, on_pick)
                if (not _get(r_std)) and len(std_opts) == 1:
                    _set(r_std, std_opts[0])
                if (not _get(r_status)) and len(stat_opts) == 1:
                    _set(r_status, stat_opts[0])
                if quality_grade_hook:
                    quality_grade_hook(_get(r_std), True)
            elif field_name == name_std:
                f = _mat_opts({"材料类型": cur_t, "材料牌号": cur_b, "材料标准": new_text})
                stat_opts = f.get("供货状态", []) or []
                _install_row_delegate(name_status, r_status, stat_opts, on_pick)
                if (not _get(r_status)) and len(stat_opts) == 1:
                    _set(r_status, stat_opts[0])
                if quality_grade_hook:
                    quality_grade_hook(new_text, True)

            if forge_flag and field_name == name_type:
                _apply_forging_visibility(table, param_col, value_col, viewer_instance, new_text, write_db=True)

            table.viewport().update()

        _install_row_delegate(name_type, r_type, opts_type, on_pick)
        _install_row_delegate(name_brand, r_brand, opts_brand, on_pick)
        _install_row_delegate(name_std, r_std, opts_std, on_pick)
        _install_row_delegate(name_status, r_status, opts_stat, on_pick)

        if forge_flag:
            _apply_forging_visibility(table, param_col, value_col, viewer_instance, cur_type, write_db=False)

        if quality_grade_hook:
            quality_grade_hook(cur_std, False)

        return set(rows)

    if is_structural:
        def _quality_grade_hook(std_val, write_db):
            _apply_quality_grade_visibility(
                table, param_col, value_col, viewer_instance, std_val,
                write_db=write_db, element_name=element_name,
            )

        if element_name == "膨胀节":
            # 波纹管材料四字段；不联动质量等级/锻件级别
            rows_a = _install_group(
                *EXPANSION_JOINT_MATERIAL_FIELDS,
                forge_flag=False, quality_grade_hook=None,
            )
        else:
            # 加强圈等：通用四字段名 + 质量等级
            rows_a = _install_group(
                *STRUCTURAL_STEEL_MATERIAL_FIELDS,
                forge_flag=False, quality_grade_hook=_quality_grade_hook,
            )
        rows_b = set()
    else:
        rows_a = _install_group("材料类型", "材料牌号", "材料标准", "供货状态", forge_flag=True)
        rows_b = _install_group(
            "垫板材料类型", "垫板材料牌号", "垫板材料标准", "垫板材料供货状态", forge_flag=False,
        )

    target_rows = rows_a.union(rows_b)
    if not getattr(table, "_material_dynamic_hook_installed", False):
        def _on_cell_pressed(r, c):
            if c != value_col or r not in target_rows:
                return
            pname_item = table.item(r, param_col)
            pname = pname_item.text().strip() if pname_item else ""
            if pname not in NAMES_SET:
                return
            install_material_delegate_linkage(table, param_col, value_col, viewer_instance)

        table.cellPressed.connect(_on_cell_pressed)
        table._material_dynamic_hook_installed = True

    def _on_item_changed_material(item):
        try:
            on_material_delegate_changed(table, item, param_col, value_col, viewer_instance)
        except Exception:
            pass

    _prev_ss = getattr(table, "_on_structural_steel_material_changed", None)
    if callable(_prev_ss):
        try:
            table.itemChanged.disconnect(_prev_ss)
        except Exception:
            pass
    table._on_structural_steel_material_changed = None

    try:
        table.itemChanged.disconnect(_on_item_changed_material)
    except Exception:
        pass
    table.setProperty("structural_steel_material_rows", {})
    table.itemChanged.connect(_on_item_changed_material)


def _apply_forging_visibility(table, param_col, value_col, viewer_instance, material_type_text, write_db=True):
    """材料类型≠钢锻件 → 隐藏‘锻件级别’并清空（可选写库）"""
    show = (material_type_text == "钢锻件")
    for rr in range(table.rowCount()):
        pit = table.item(rr, param_col)
        if pit and pit.text().strip() == "锻件级别":
            table.setRowHidden(rr, not show)
            if not show:
                try:
                    table.blockSignals(True)
                    iv = table.item(rr, value_col)
                    if iv: iv.setText("")
                finally:
                    table.blockSignals(False)
                if write_db:
                    try:
                        product_id = getattr(viewer_instance, "product_id", "")
                        element_id = getattr(viewer_instance, "clicked_element_data", {}).get("元件ID", "")
                        update_element_para_data(product_id, element_id, "锻件级别", "")
                    except Exception as e:
                        print(f"[清空锻件级别失败] {e}")
            break



def on_material_delegate_changed(table, item, param_col, value_col, viewer_instance=None):
    if item.column() != value_col:
        return

    rows_map = table.property("material_rows") or {}
    if not rows_map:
        return

    r_type   = rows_map.get("材料类型",  -1)
    r_brand  = rows_map.get("材料牌号",  -1)
    r_std    = rows_map.get("材料标准",  -1)
    r_status = rows_map.get("供货状态", -1)
    if item.row() not in {r_type, r_brand, r_std, r_status}:
        return

    init_mode = bool(table.property("material_init_mode"))
    getv = lambda rr: (table.item(rr, value_col).text().strip() if rr >= 0 else "")
    cur_type, cur_brand, cur_std, cur_status = getv(r_type), getv(r_brand), getv(r_std), getv(r_status)

    def _reinstall_and_fix(row, options, current_text):
        if row < 0:
            return
        # 重新装代理（非编辑态也能立即生效）
        _set_row_delegate(table, row, options, keep_current=init_mode, current_text=current_text)

        cur = (current_text or "").strip()
        opts = [x for x in (options or []) if str(x).strip()]
        new_val, need_fix = cur, False

        if not init_mode:
            if cur and cur not in opts:
                new_val = (opts[0] if len(opts) == 1 else "")
                need_fix = True
            elif not cur and len(opts) == 1:
                new_val = opts[0]
                need_fix = True
        else:
            if not cur and len(opts) == 1:
                new_val = opts[0]
                need_fix = True

        if need_fix:
            table.blockSignals(True)
            try:
                table.item(row, value_col).setText(new_val)
            finally:
                table.blockSignals(False)

    part_filter = getattr(table, "_material_type_filter_name", None)
    if part_filter is None:
        part_filter = _part_names_for_material_type_filter(viewer_instance, table, param_col, value_col)

    # 1) 类型
    opts_type = get_filtered_material_options({}, element_name=part_filter).get("材料类型", [])
    _reinstall_and_fix(r_type, opts_type, cur_type)

    # 2) 牌号（受类型）
    cur_type = getv(r_type)
    basis_brand = {"材料类型": cur_type} if cur_type else {}
    opts_brand  = get_filtered_material_options(basis_brand, element_name=part_filter).get("材料牌号", [])
    _reinstall_and_fix(r_brand, opts_brand, cur_brand)

    # 3) 标准（受类型+牌号）
    cur_brand = getv(r_brand)
    basis_std = {"材料类型": cur_type, "材料牌号": cur_brand}
    basis_std = {k: v for k, v in basis_std.items() if v}
    opts_std  = get_filtered_material_options(basis_std, element_name=part_filter).get("材料标准", [])
    _reinstall_and_fix(r_std, opts_std, cur_std)

    # 4) 供货状态（受类型+牌号+标准）
    cur_std   = getv(r_std)
    basis_stat = {"材料类型": cur_type, "材料牌号": cur_brand, "材料标准": cur_std}
    basis_stat = {k: v for k, v in basis_stat.items() if v}
    opts_stat  = get_filtered_material_options(basis_stat, element_name=part_filter).get("供货状态", [])
    _reinstall_and_fix(r_status, opts_stat, cur_status)

    # 材料类型变更时的“锻件级别”显隐/清空
    if item.row() == r_type:
        _apply_forging_visibility(table, param_col, value_col, viewer_instance, getv(r_type), write_db=(not init_mode))



def generate_unique_guankou_label(self) -> str:
    """
    基于当前 tab 上的已有标题自动取下一个序号。
    无需全局计数器，切换模板后自然从 2 开始。
    """
    tw = self.guankou_tabWidget
    used = set()
    max_idx = 1

    for i in range(tw.count()):
        text = tw.tabText(i)
        used.add(text)
        # ✅ 直接使用tab名称（不再映射）
        # 匹配数字格式的类别名称（如"管口材料分类3"）
        m = re.match(r"^管口材料分类(\d+)$", text)
        if m:
            try:
                max_idx = max(max_idx, int(m.group(1)))
            except ValueError:
                pass

    # 末尾有 '+' 的话，不影响取号
    next_idx = max_idx + 1
    while True:
        label = f"管口材料分类{next_idx}"
        if label not in used:
            # 你如果维护了 used_labels，可顺手登记一下（可选）
            if hasattr(self, "guankou_used_labels"):
                self.guankou_used_labels.add(label)
            return label
        next_idx += 1


def refresh_guankou_tabs_from_db(viewer_instance):
    """
    读取数据库 → 统一刷新每个tab：
      显示：若该tab在库里有已保存集合 → 按库里为准（保序显示）；
           否则显示为空（或你愿意可显示=当前∩未分配）
      候选：未分配 ∪ 本tab已保存
    同时写 table.property('gk_code_candidates') 给委托读取，不更换委托。
    """
    from PyQt5.QtWidgets import QTableWidgetItem
    from PyQt5.QtCore import Qt

    product_id = getattr(viewer_instance, "product_id", None)
    if not product_id:
        return

    # ① 未分配集合
    try:
        unassigned = set(query_unassigned_codes(product_id) or [])
    except Exception as e:
        print(f"[警告] 查询未分配失败：{e}")
        unassigned = set()

    # ② tab → 已保存集合（你上一条我已给了实现）
    try:
        tab_to_saved = load_tab_assigned_codes(product_id) or {}
        tab_to_saved = {str(k).strip(): set(v or []) for k, v in tab_to_saved.items()}
    except Exception as e:
        print(f"[警告] 读取tab分配映射失败：{e}")
        tab_to_saved = {}

    def _find_row(table, label: str) -> int:
        for r in range(table.rowCount()):
            it = table.item(r, 0)
            if it and it.text().strip() == label:
                return r
        return -1

    def _set_candidates(table, cands):
        table.setProperty("gk_code_candidates", tuple(sorted(set(cands))))
        table.setProperty("gk_code_candidates_ready", True)

    tw = viewer_instance.guankou_tabWidget
    for i in range(tw.count()):
        tab_name = tw.tabText(i).strip()
        if tab_name in {"+", "＋"}:
            continue

        # 取本tab的表
        table = _get_tab_table(viewer_instance, i)
        if table is None:
            print(f"[提示] 第{i}页({tab_name}) 未绑定 param_table")
            continue

        row_idx = _find_row(table, "管口号")
        if row_idx < 0:
            continue

        # 本tab在库里的已保存集合
        saved = tab_to_saved.get(tab_name, set())

        # 显示：以库里为准（换模板后通常为空）
        display_text = "、".join([x for x in saved])

        # 候选：未分配 ∪ 本tab已保存
        candidates = unassigned | saved

        # 写入显示与候选（不触发信号）
        table.blockSignals(True)
        try:
            item_val = table.item(row_idx, 1)
            if item_val:
                item_val.setText(display_text)
            else:
                it = QTableWidgetItem(display_text)
                it.setTextAlignment(Qt.AlignCenter)
                table.setItem(row_idx, 1, it)
        finally:
            table.blockSignals(False)

        _set_candidates(table, candidates)
        table.viewport().update()


def refresh_guankou_corrosion_for_all_tabs(viewer_instance):
    """
    根据当前数据库中的管口附加参数表，重新渲染每个 tab 的参数（特别是腐蚀裕量）。
    不做保存，只做“从库里 → 刷新 UI”。
    """
    product_id = getattr(viewer_instance, "product_id", None)
    if not product_id:
        return

    from modules.cailiaodingyi.funcs.funcs_pdf_input import (
        query_guankou_param_by_product,
        query_all_guankou_categories_with_tab_id,
    )

    # 当前产品下：类别 → Tab_ID
    category_tab_map = query_all_guankou_categories_with_tab_id(product_id) or {}

    tw = viewer_instance.guankou_tabWidget
    for i in range(tw.count()):
        tab_name = tw.tabText(i).strip()
        if tab_name in {"+", "＋"}:
            continue

        table = _get_tab_table(viewer_instance, i)
        if table is None:
            continue

        # 优先使用 Tab_ID 查询
        tab_id = category_tab_map.get(tab_name)
        if tab_id:
            data = query_guankou_param_by_product(product_id, tab_id) or []
        else:
            # 如果没有 Tab_ID，使用类别查询（兼容旧数据）
            data = query_guankou_param_by_product(product_id, tab_name) or []

        old_table = getattr(viewer_instance, "tableWidget_guankou", None)
        viewer_instance.tableWidget_guankou = table  # 临时绑定
        try:
            render_guankou_param_to_ui(viewer_instance, data)
            print(f"[DBG][refresh_all_tabs] 渲染完成 label={tab_name}, data条数={len(data)}")
            # 渲染完再补"管口号"，保持与单 tab 刷新逻辑一致
            viewer_instance.patch_codes_for_current_tab(table, tab_name)
        finally:
            viewer_instance.tableWidget_guankou = old_table


def _show_full_diff_dialog(parent, diffs, template_name):
    dlg = QDialog(parent)
    dlg.setWindowTitle(f"与模板 {template_name} 的差异明细")
    layout = QVBoxLayout(dlg)
    table = QTableWidget(dlg)
    table.setColumnCount(4)
    table.setHorizontalHeaderLabels(["元件名称","字段","当前值","模板值"])
    table.setRowCount(len(diffs))
    for i, d in enumerate(diffs):
        table.setItem(i, 0, QTableWidgetItem(d["name"]))
        table.setItem(i, 1, QTableWidgetItem(d["field"]))
        table.setItem(i, 2, QTableWidgetItem(str(d["old"])))
        table.setItem(i, 3, QTableWidgetItem(str(d["new"])))
    table.resizeColumnsToContents()
    layout.addWidget(table)

    btn = QPushButton("关闭", dlg)
    btn.clicked.connect(dlg.accept)
    layout.addWidget(btn)
    dlg.resize(860, 520)
    exec_message_box(dlg)


def ask_before_switch_template_against_current(parent, product_id: str,
                                               base_template_name: str,
                                               target_template_name: str) -> bool:
    """
    切换之前提示：比较 “产品当前数据” vs “当前模板(base_template_name) 的模板基准”
    显示差异后问是否继续切换到 target_template_name
    """
    # 读库（结构树中不显示的元件不参与差异对比）
    prod_map = fetch_product_element_materials(product_id, only_visible=True)
    tpl_map  = fetch_template_element_materials(base_template_name)

    diffs = diff_product_vs_template(prod_map, tpl_map)

    if not diffs:
        # 没差异，直接允许切换
        return True

    preview = diffs[:8]
    lines = [f"• {d['name']}：{d['field']}：当前“{d['old']}” → 模板“{d['new']}”" for d in preview]
    more  = "" if len(diffs) <= 8 else f"<br>…… 还有 {len(diffs)-8} 处差异"

    base_norm = (base_template_name or "").strip()
    target_norm = (target_template_name or "").strip()
    reload_same_template = bool(base_norm and target_norm and base_norm == target_norm)

    msg = QMessageBox(parent)
    msg.setIcon(QMessageBox.Information)
    msg.setWindowTitle("重新应用模板" if reload_same_template else "模板切换差异提示")
    msg.setTextFormat(Qt.RichText)
    if reload_same_template:
        intro = (
            f"将按模板 <b>{target_template_name}</b> 重新加载，"
            f"当前产品中与该模板基准不一致的材料将被覆盖。<br><br>"
            f"检测到如下差异：<br><br>"
        )
        continue_label = "重新加载"
    else:
        intro = (
            f"将切换到模板 <b>{target_template_name}</b>。<br>"
            f"在切换前，基于“当前模板 <b>{base_template_name or '（空）'}</b>”的模板基准，"
            f"检测到与当前产品数据存在如下差异：<br><br>"
        )
        continue_label = "继续切换"
    msg.setText(
        intro + "<br>".join(lines) + more +
        ("<br><br><i>确认后将按模板恢复默认材料。</i>" if reload_same_template
         else "<br><br><i>此提示仅用于告知差异，不会修改你的现有数据。</i>")
    )
    btn_continue = msg.addButton(continue_label, QMessageBox.AcceptRole)
    btn_detail   = msg.addButton("查看全部", QMessageBox.ActionRole)
    msg.addButton("取消", QMessageBox.RejectRole)
    exec_message_box(msg)

    if msg.clickedButton() == btn_detail:
        _show_full_diff_dialog(parent, diffs, base_template_name)  # 这里展示“和当前模板”的全部差异
        # 再问一次
        msg2 = QMessageBox(parent)
        msg2.setIcon(QMessageBox.Question)
        msg2.setWindowTitle("确认重新应用模板" if reload_same_template else "确认切换")
        if reload_same_template:
            confirm_text = f"是否按模板 “{target_template_name}” 重新加载并覆盖当前修改？"
            ok2_label = "重新加载"
        else:
            confirm_text = f"是否继续切换到模板 “{target_template_name}”？"
            ok2_label = "继续切换"
        msg2.setText(confirm_text)
        ok2 = msg2.addButton(ok2_label, QMessageBox.AcceptRole)
        msg2.addButton("取消", QMessageBox.RejectRole)
        exec_message_box(msg2)
        return msg2.clickedButton() == ok2

    return msg.clickedButton() == btn_continue





def load_data_by_template(viewer_instance, template_name):

    # 切换模板前记录结构树里「不显示」的元件（按名称，跨模板保留）
    product_id = viewer_instance.product_id
    hidden_element_names = set()
    if product_id:
        try:
            from modules.cailiaodingyi.controllers.structure_tree import fetch_hidden_element_names
            hidden_element_names = fetch_hidden_element_names(product_id)
        except Exception as e:
            print(f"[切换模板] 读取结构树隐藏元件失败: {e}")

    # 切换模板时清掉用户动态加的 tab 页；最终 tab 以模板写入后的附加参数表为准
    has_plus = (viewer_instance.guankou_tabWidget.count() > 0 and
                viewer_instance.guankou_tabWidget.tabText(viewer_instance.guankou_tabWidget.count() - 1).strip() in {"+", "＋"})
    while viewer_instance.guankou_tabWidget.count() > (1 + (1 if has_plus else 0)):
        index_to_remove = viewer_instance.guankou_tabWidget.count() - (2 if has_plus else 1)
        if index_to_remove >= 1:
            viewer_instance.guankou_tabWidget.removeTab(index_to_remove)

    # 删除动态添加的 tab
    for tab in viewer_instance.dynamic_guankou_tabs:
        index = viewer_instance.guankou_tabWidget.indexOf(tab)
        if index != -1:
            viewer_instance.guankou_tabWidget.removeTab(index)
    viewer_instance.dynamic_guankou_tabs.clear()

    viewer_instance.dynamic_guankou_param_tabs.clear()
    if viewer_instance.guankou_tabWidget.count() >= 1:
        title0 = viewer_instance.guankou_tabWidget.tabText(0).strip()
        if title0 and title0 not in {"+", "＋"}:
            viewer_instance.dynamic_guankou_param_tabs[title0] = viewer_instance.tableWidget_guankou

    if hasattr(viewer_instance, "plus_mgr") and viewer_instance.plus_mgr:
        viewer_instance.plus_mgr.refresh_after_model_change()
        #11.29切换模板管口+异位
        try:
            QTimer.singleShot(80, viewer_instance.plus_mgr.ensure_plus_tab_mode)
        except Exception:
            pass

    if not template_name:
        template_name = "None"

    # print(f"模板名称{template_name}")

    product_type = viewer_instance.product_type
    product_form = viewer_instance.product_form
    product_id = viewer_instance.product_id
    # print(f"产品ID{product_id}")

    if product_type and product_form:
        element_original_info = load_elementoriginal_data(template_name, product_type, product_form)
        viewer_instance.element_data = element_original_info  # 存储到实例变量

        # 管口类别表的读取插入（材料分类依赖附加参数表中的可用分类）
        guankou_info = query_template_codes(product_id)
        from_default_table = False

        if not guankou_info:
            guankou_info = query_guankou_default(viewer_instance.product_type, viewer_instance.product_form)
            from_default_table = True

        if element_original_info:
            element_original_info = move_guankou_to_first(element_original_info)
            element_original_info = move_guankou_attachment_to_second(element_original_info)
            # print(f"选择模板后的元件列表{element_original_info}")
            viewer_instance.element_original_info_template = element_original_info
            # print(f"传入模板的元件列表{viewer_instance.element_original_info_template}")
            insert_or_update_element_data(
                element_original_info, product_id, template_name, force_reload=True
            )

            # 获取更新模板后的对应的模板ID
            first_template_id = element_original_info[0].get('模板ID', None)
            print(f"[调试] 模板ID: {first_template_id}")

            # 获取当前模板ID对应的元件附加参数信息
            element_para_info = query_template_element_para_data(first_template_id)
            # 更新产品活动库中的元件附加参数表
            insert_or_update_element_para_data(product_id, element_para_info, template_name)
            sync_design_params_to_element_params(product_id)

            # 获取当前模板ID对应的管口参数信息
            guankou_para_info = query_template_guankou_para_data(first_template_id)
            from modules.cailiaodingyi.funcs.funcs_pdf_input import collect_ordered_guankou_categories
            available_categories = collect_ordered_guankou_categories(guankou_para_info)

            # 先写附加参数表，再写管口类别（按库中分类归属）
            insert_or_update_guankou_para_data(product_id, guankou_para_info, template_name, template_id=first_template_id)
            insert_guankou_info(
                product_id,
                guankou_info,
                product_form=viewer_instance.product_form,
                product_type=viewer_instance.product_type,
                available_categories=available_categories,
            )

            # ✅ 新增：批量处理所有有附加参数合并表的元件
            batch_insert_element_merged_para_data(product_id, first_template_id, template_name)

            # 切换模板后恢复结构树：此前不显示的元件保持隐藏且不做模板数据替换
            if hidden_element_names:
                try:
                    from modules.cailiaodingyi.controllers.structure_tree import (
                        restore_structure_tree_visibility_after_template_switch,
                    )
                    restore_structure_tree_visibility_after_template_switch(
                        product_id, element_original_info, hidden_element_names
                    )
                except Exception as e:
                    print(f"[切换模板] 恢复结构树显示状态失败: {e}")
                    import traceback
                    traceback.print_exc()

            # 左侧列表仅渲染可见元件
            try:
                from modules.cailiaodingyi.funcs.funcs_pdf_input import load_element_info
                visible_rows = load_element_info(product_id, only_visible=True) or []
                visible_rows = move_guankou_to_first(visible_rows)
                visible_rows = move_guankou_attachment_to_second(visible_rows)
                viewer_instance.element_data = visible_rows
                viewer_instance.image_paths = [item.get('零件示意图', '') for item in visible_rows]
                viewer_instance.render_data_to_table(visible_rows)
                keyword = ""
                if hasattr(viewer_instance, "lineEdit_filter"):
                    keyword = viewer_instance.lineEdit_filter.text().strip()
                elif hasattr(viewer_instance, "filterLineEdit"):
                    keyword = viewer_instance.filterLineEdit.text().strip()
                if keyword:
                    viewer_instance.filter_table_globally(keyword)
                if visible_rows:
                    viewer_instance.display_image(visible_rows[0].get('零件示意图', ''))
                    viewer_instance.first_element_id = visible_rows[0].get('元件ID', None)
                else:
                    print(f"警告：模板 {template_name} 没有可见元件")
            except Exception as e:
                print(f"[切换模板] 刷新可见元件列表失败: {e}")
                import traceback
                traceback.print_exc()

            # 将管口附件附加参数表也同步一次（按模板结构写入产品活动库，切换模板时强制重新加载）
            try:
                from modules.cailiaodingyi.paradefine_view import load_pipe_attachment_from_template
                load_pipe_attachment_from_template(product_id, template_name, force_reload=True)
            except Exception as e:
                print(f"[管口附件] 切换模板时同步失败: {e}")
                import traceback
                traceback.print_exc()

            # sync_corrosion_to_guankou_param(product_id)
            from modules.cailiaodingyi.funcs.funcs_pdf_input import (
                query_all_guankou_categories,
                query_all_guankou_categories_with_tab_id,
                query_guankou_param_by_product,
                infer_guankou_base_tab_count,
            )
            db_labels = query_all_guankou_categories(product_id) or list(available_categories)
            if viewer_instance.guankou_tabWidget.count() > 0:
                current_index = viewer_instance.guankou_tabWidget.currentIndex()
                category_label = viewer_instance.guankou_tabWidget.tabText(current_index)
            else:
                category_label = db_labels[0] if db_labels else "管口材料分类1"

            print(f"[调试] 当前的分类标签是: {category_label}")

            # 模板切换后，按库中全部管口材料分类同步腐蚀裕量/焊接接头系数
            try:
                from modules.condition_input.funcs.funcs_cdt_input import (
                    sync_corrosion_to_guankou_param,
                    sync_opening_weld_joint_coeff_to_guankou_param,
                )
                all_labels = db_labels or []
                seen_labels = set()
                norm_labels = []
                for lb in all_labels:
                    if lb and lb not in seen_labels:
                        seen_labels.add(lb)
                        norm_labels.append(lb)

                for lb in norm_labels:
                    guankou_codes = query_guankou_codes(product_id, lb) or []
                    print(f"[调试] 产品 {product_id}, 分类 {lb} 的管口号: {guankou_codes}")
                    sync_opening_weld_joint_coeff_to_guankou_param(product_id, guankou_codes, lb)
                    sync_corrosion_to_guankou_param(product_id, guankou_codes, lb)
            except Exception as e:
                print(f"[警告] 模板切换后同步腐蚀裕量失败: {e}")

            # 管口「是否定义」不照搬元件材料模板表：按附加参数表（含条件输入同步的开孔焊接接头系数）重算
            try:
                refresh_guankou_define_status(product_id, viewer_instance)
            except Exception as e:
                print(f"[管口定义] 切换模板后刷新定义状态失败: {e}")

            # 切换模板后按库中分类刷新 tab（不再写死管程/壳程）
            category_tab_map = query_all_guankou_categories_with_tab_id(product_id) or {}
            if not hasattr(viewer_instance, "guankou_tab_id_map"):
                viewer_instance.guankou_tab_id_map = {}
            viewer_instance.guankou_tab_id_map.update(category_tab_map)
            viewer_instance._guankou_base_tab_count = infer_guankou_base_tab_count(
                db_labels, getattr(viewer_instance, "product_type", None)
            )

            labels = list(db_labels)
            param_map = {}
            for label in labels:
                tab_id = viewer_instance.guankou_tab_id_map.get(label)
                if tab_id:
                    rows = query_guankou_param_by_product(product_id, tab_id) or []
                else:
                    rows = query_guankou_param_by_product(product_id, label) or []
                param_map[label] = rows
                print(f"[切换模板] param_map[{repr(label)}] Tab_ID={tab_id} 条数={len(rows)}")

            viewer_instance.build_or_refresh_guankou_tabs_from_db(param_map, reset_base_count=True)

            refresh_guankou_tabs_from_db(viewer_instance)
            guankou_define_info = load_guankou_define_data(product_id)

            viewer_instance.guankou_define_info = guankou_define_info
            # 批量加上模板名称
            for item in viewer_instance.guankou_define_info:
                item['模板ID'] = first_template_id

            print("更新模板后管口定义信息：", viewer_instance.guankou_define_info)

            if guankou_define_info:
                # 管口参数 UI 已由 build_or_refresh_guankou_tabs_from_db 按分类分别渲染完成。
                # 不再用合并数据重绘，避免不同分类数值串页。
                pass

            else:
                print("没有查到管口定义数据")

        else:
            viewer_instance.show_error_message("数据加载错误", f"模板 {template_name} 未找到元件数据")
    else:
        viewer_instance.show_error_message("输入错误", "产品类型或形式未找到")


    #1127切换模板自动点击管口元件
    def _auto_select_guankou():
        tbl = getattr(viewer_instance, "tableWidget_parts", None)
        if not tbl or tbl.rowCount() <= 0:
            return
        setattr(viewer_instance, "_auto_selecting", True)
        try:
            tbl.blockSignals(True)
            for r in range(tbl.rowCount()):
                it = tbl.item(r, 1)
                if it and (it.text() or "").strip() == "管口":
                    tbl.setCurrentCell(r, 0)
                    try:
                        viewer_instance.handle_table_click_guankou(r, 0)
                    except Exception:
                        pass
                    def _trigger_right():
                        try:
                            tw = getattr(viewer_instance, "guankou_tabWidget", None)
                            cur_tab = (tw.tabText(tw.currentIndex()).strip()
                                       if tw and tw.currentIndex() >= 0
                                       else (query_all_guankou_categories(viewer_instance.product_id) or ["管口材料分类1"])[0])
                            data = getattr(viewer_instance, "guankou_define_info", None)
                            if data:
                                viewer_instance.on_define_table_clicked(
                                    0,
                                    data,
                                    viewer_instance.tableWidget_guankou_param,
                                    cur_tab
                                )
                        except Exception:
                            pass
                        finally:
                            setattr(viewer_instance, "_auto_selecting", False)
                    QTimer.singleShot(50, _trigger_right)
                    break
        finally:
            try:
                tbl.blockSignals(False)
            except Exception:
                pass
    QTimer.singleShot(50, _auto_select_guankou)
    # #11.29切换模板管口+异位
    try:
        pm = getattr(viewer_instance, "plus_mgr", None)
        if pm:
            QTimer.singleShot(120, pm.ensure_plus_tab_mode)
    except Exception:
        pass

def _normalize_guankou_material_field_name(param_name: str) -> str:
    """
    将管口相关的材料四字段统一映射为“逻辑名称”，用于和普通元件做共同项比对。
    例如：
    - 接管材料类型1/2/3、接管法兰材料类型1/2/3、补强圈材料类型1/2/3 -> 材料类型
    - 接管材料牌号1/2/3、接管法兰材料牌号1/2/3、补强圈材料牌号1/2/3 -> 材料牌号
    - 接管材料标准1/2/3、接管法兰材料标准1/2/3、补强圈材料标准1/2/3 -> 材料标准
    - 接管供货状态1/2/3、接管法兰供货状态1/2/3、补强圈供货状态1/2/3 -> 供货状态
    """
    if not param_name:
        return ""
    prefixes_type = ("接管材料类型", "接管法兰材料类型", "补强圈材料类型")
    prefixes_brand = ("接管材料牌号", "接管法兰材料牌号", "补强圈材料牌号")
    prefixes_std = ("接管材料标准", "接管法兰材料标准", "补强圈材料标准")
    prefixes_status = ("接管供货状态", "接管法兰供货状态", "补强圈供货状态")

    if param_name.startswith(prefixes_type):
        return "材料类型"
    if param_name.startswith(prefixes_brand):
        return "材料牌号"
    if param_name.startswith(prefixes_std):
        return "材料标准"
    if param_name.startswith(prefixes_status):
        return "供货状态"
    return ""


def _normalize_fastener_material_field_name(param_name: str) -> str:
    """
    将设备法兰紧固件中带编号的材料四字段统一映射为逻辑名称：
    - 材料类型1/2 -> 材料类型
    - 材料牌号1/2 -> 材料牌号
    - 材料标准1/2 -> 材料标准
    - 供货状态1/2 -> 供货状态
    - 锻件级别1/2 -> 锻件级别
    便于与其他元件的材料四字段做共同项比对。
    """
    if not param_name:
        return ""
    if param_name.startswith("材料类型"):
        return "材料类型"
    if param_name.startswith("材料牌号"):
        return "材料牌号"
    if param_name.startswith("材料标准"):
        return "材料标准"
    if param_name.startswith("供货状态"):
        return "供货状态"
    if param_name.startswith("锻件级别"):
        return "锻件级别"
    return ""


def _load_additional_params_for_common_editor(product_id, element_id, element_name):
    """
    根据元件名称，为多选“共同参数项”编辑器加载附加参数数据。
    统一返回包含 参数名称/参数值/参数单位 的列表，屏蔽底层表结构差异：
    - 普通元件/垫片等：产品设计活动表_元件附加参数表
    - 管口：产品设计活动表_管口附加参数表（按产品ID汇总）
    - 支座/铭牌/保温装置/设备法兰紧固件：产品设计活动表_元件附加参数合并表（所有Tab）
    """
    from modules.cailiaodingyi.funcs.funcs_pdf_change import (
        load_element_additional_data_by_product,
        load_guankou_define_data,
    )

    # 普通元件/垫片：走现有“元件附加参数表”逻辑
    base_rows = []
    try:
        if element_name in ["管口"]:
            # 管口：从“管口附加参数表”取数，统一视为附加参数
            # 这里不区分 Tab，只按参数名称聚合；多 Tab/多列在后续保存阶段统一同步。
            all_rows = load_guankou_define_data(product_id, None) or []
            # 先按“逻辑名称”合并材料四字段，使之可以和普通元件共同比对
            merged_by_name = {}
            for r in all_rows:
                raw_name = str(r.get("参数名称") or "").strip()
                raw_val = str(r.get("参数值") or "").strip()
                raw_unit = str(r.get("参数单位") or "").strip()

                logical = _normalize_guankou_material_field_name(raw_name)
                if logical:
                    # 对于材料四字段：多个列/Tab 只要有一个非空即可认为该逻辑字段存在
                    if logical not in merged_by_name:
                        merged_by_name[logical] = {"参数名称": logical, "参数值": raw_val, "参数单位": raw_unit}
                    else:
                        # 如果之前为空而这次有值，则更新展示值；否则保持已有
                        if not merged_by_name[logical]["参数值"] and raw_val:
                            merged_by_name[logical]["参数值"] = raw_val
                            merged_by_name[logical]["参数单位"] = raw_unit
                else:
                    # 其他非材料四字段，按原名保留
                    if raw_name and (raw_name not in merged_by_name):
                        merged_by_name[raw_name] = {
                            "参数名称": raw_name,
                            "参数值": raw_val,
                            "参数单位": raw_unit,
                        }

            base_rows.extend(merged_by_name.values())
        elif element_name in ["支座", "铭牌", "保温装置", "设备法兰紧固件"]:
            # 支座/铭牌/保温装置/设备法兰紧固件：使用元件附加参数合并表（所有Tab）
            merged_rows = load_element_merged_para_product_data(product_id, element_id) or []

            if element_name == "设备法兰紧固件":
                # 对设备法兰紧固件做“材料字段逻辑名”汇总（去掉1/2编号）
                logical_map = {}
                for r in merged_rows:
                    raw_name = str(r.get("参数名称") or "").strip()
                    raw_val = str(r.get("参数值") or "").strip()
                    raw_unit = str(r.get("参数单位") or "").strip()

                    logical = _normalize_fastener_material_field_name(raw_name)
                    if logical:
                        if logical not in logical_map:
                            logical_map[logical] = {"参数名称": logical, "参数值": raw_val, "参数单位": raw_unit}
                        else:
                            # 若已有为空而当前有值，则更新展示值
                            if not logical_map[logical]["参数值"] and raw_val:
                                logical_map[logical]["参数值"] = raw_val
                                logical_map[logical]["参数单位"] = raw_unit
                    else:
                        # 非材料字段保持原名
                        if raw_name and (raw_name not in logical_map):
                            logical_map[raw_name] = {
                                "参数名称": raw_name,
                                "参数值": raw_val,
                                "参数单位": raw_unit,
                            }
                base_rows.extend(logical_map.values())
            else:
                # 其他合并元件直接按原字段名返回
                for r in merged_rows:
                    base_rows.append(
                        {
                            "参数名称": str(r.get("参数名称") or "").strip(),
                            "参数值": str(r.get("参数值") or "").strip(),
                            "参数单位": str(r.get("参数单位") or "").strip(),
                        }
                    )
        elif element_name == "管口附件":
            # 管口附件：从“产品设计活动表_管口附件附加参数表”中读取所有Tab的参数
            # 这里和普通多选逻辑一致，重点是让材料四字段等参与共同项比对
            from modules.cailiaodingyi.funcs.funcs_pdf_change import get_connection, db_config_1

            conn = get_connection(**db_config_1)
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT 参数名称, 参数数值, 参数单位
                        FROM 产品设计活动表_管口附件附加参数表
                        WHERE 产品ID = %s
                        """,
                        (product_id,),
                    )
                    rows = cursor.fetchall() or []
            finally:
                conn.close()

            for r in rows:
                base_rows.append(
                    {
                        "参数名称": str(r[0] if not isinstance(r, dict) else r.get("参数名称") or "").strip(),
                        "参数值": str(r[1] if not isinstance(r, dict) else r.get("参数数值") or "").strip(),
                        "参数单位": str(r[2] if not isinstance(r, dict) else r.get("参数单位") or "").strip(),
                    }
                )
        else:
            # 默认：元件附加参数表
            base_rows = load_element_additional_data_by_product(product_id, element_id) or []
    except Exception as e:
        print(f"[多选] 附加参数加载失败: {e}")
        base_rows = []

    return base_rows


def apply_common_params_aggregated_visibility(viewer_instance, param_table, fields, selected_rows, selected_ids, product_id, param_col, value_col):
    try:
        id2name = {}
        for r in selected_rows:
            eid = viewer_instance.element_data[r].get("元件ID")
            nm = viewer_instance.element_data[r].get("零件名称") or viewer_instance.element_data[r].get("元件名称") or ""
            if eid:
                id2name[eid] = str(nm).strip()

        per_effects = {}
        for r in selected_rows:
            eid = viewer_instance.element_data[r].get("元件ID")
            nm = viewer_instance.element_data[r].get("零件名称") or viewer_instance.element_data[r].get("元件名称") or ""
            if eid:
                id2name[eid] = str(nm).strip()

        for eid in selected_ids:
            vals = {}
            ele_name = id2name.get(eid, "")
            # 使用统一入口，根据元件类型加载对应的附加参数
            rows = _load_additional_params_for_common_editor(product_id, eid, ele_name) or []
            for row in rows:
                pn = str(row.get("参数名称") or "").strip()
                pv = str(row.get("参数值") or "").strip()
                if pn:
                    vals[pn] = pv
            try:
                eff = evaluate_visibility_rules_from_db(ele_name, table=None, param_col=param_col, value_col=value_col, values=vals, viewer_instance=viewer_instance) or {}
            except Exception:
                eff = {}
            per_effects[eid] = eff

        with FreezeUI(param_table):
            for fld in fields:
                rr = find_row_by_param_name(param_table, fld, param_col)
                if rr is None:
                    continue
                any_rule = False
                hide_any = False
                for eid in selected_ids:
                    eff = per_effects.get(eid, {})
                    act = eff.get(fld)
                    if act is None:
                        continue
                    any_rule = True
                    if str(act).upper() == "HIDE":
                        hide_any = True
                param_table.setRowHidden(rr, bool(any_rule and hide_any))

        try:
            class _Fake:
                def __init__(self, t): self._t = t
                def currentText(self): return self._t
            for ctrl in ("是否添加覆层", "管程侧是否添加覆层", "壳程侧是否添加覆层"):
                rr = find_row_by_param_name(param_table, ctrl, param_col)
                if rr is None:
                    continue
                itv = param_table.item(rr, value_col)
                val = (itv.text().strip() if itv else "")
                with FreezeUI(param_table):
                    toggle_covering_fields(param_table, _Fake(val or "否"), ctrl)
        except Exception:
            pass

        try:
            r_forging = find_row_by_param_name(param_table, "锻件级别", param_col)
            if r_forging is not None:
                mats = []
                for eid in selected_ids:
                    try:
                        rows = load_element_additional_data_by_product(product_id, eid) or []
                    except Exception:
                        rows = []
                    got = ""
                    for row in rows:
                        n = str(row.get("参数名称") or "").strip()
                        if n == "材料类型":
                            got = str(row.get("参数值") or "").strip()
                            break
                    mats.append(got)
                show_all = (len(mats) > 0) and all(v == "钢锻件" for v in mats)
                with FreezeUI(param_table):
                    param_table.setRowHidden(r_forging, not show_all)
        except Exception:
            pass

        try:
            r_treatment = find_row_by_param_name(param_table, "表面处理工艺", param_col)
            if r_treatment is not None:
                mats = []
                for eid in selected_ids:
                    try:
                        rows = load_element_additional_data_by_product(product_id, eid) or []
                    except Exception:
                        rows = []
                    got = ""
                    for row in rows:
                        n = str(row.get("参数名称") or "").strip()
                        if n == "材料类型":
                            got = str(row.get("参数值") or "").strip()
                            break
                    mats.append(got)
                show_all = (len(mats) > 0) and all(v == "钢棒" for v in mats)
                with FreezeUI(param_table):
                    param_table.setRowHidden(r_treatment, not show_all)
        except Exception:
            pass

        vis, hid = [], []
        for r in range(param_table.rowCount()):
            it = param_table.item(r, param_col)
            nm = (it.text().strip() if it else "")
            if not nm:
                continue
            if param_table.isRowHidden(r):
                hid.append(nm)
            else:
                vis.append(nm)
        page_idx = getattr(viewer_instance, "stackedWidget", None).currentIndex() if getattr(viewer_instance, "stackedWidget", None) else "?"
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[DBG][multi] rowCount={param_table.rowCount()} visible={vis} hidden={hid} page={page_idx}")
    except Exception as e:
        print(f"[DBG][multi] 聚合显隐失败: {e}")


def render_common_material_editor(viewer_instance):
    parts_table = viewer_instance.tableWidget_parts
    param_table = viewer_instance.tableWidget_para_define

    selected_indexes = parts_table.selectedIndexes()
    selected_rows = list(sorted(set(index.row() for index in selected_indexes)))

    if not selected_rows:
        return

    viewer_instance.selected_elements_data = [
        viewer_instance.element_data[r] for r in selected_rows
    ]

    product_id = getattr(viewer_instance, "product_id", None)
    selected_ids = list(getattr(viewer_instance, "selected_element_ids", []) or [])
    if not selected_ids:
        for r in selected_rows:
            eid = viewer_instance.element_data[r].get("元件ID")
            if eid:
                selected_ids.append(eid)

    selected_names = []
    for r in selected_rows:
        nm = viewer_instance.element_data[r].get("零件名称") or viewer_instance.element_data[r].get("元件名称") or ""
        selected_names.append(str(nm).strip())
    if DEBUG_VERBOSE_DEFINE_UI:
        try:
            print(f"[DBG][multi] product_id={product_id} selected_ids={selected_ids} selected_names={selected_names}")
        except Exception:
            pass

    # 为每个元件构造“逻辑参数名称”集合，底层来源根据元件类型自动路由
    name_sets = []
    order_maps = []
    id2name = {}
    for r in selected_rows:
        eid = viewer_instance.element_data[r].get("元件ID")
        nm = viewer_instance.element_data[r].get("零件名称") or viewer_instance.element_data[r].get("元件名称") or ""
        if eid:
            id2name[eid] = str(nm).strip()

    for eid in selected_ids:
        ele_name = id2name.get(eid, "")
        names = set()
        try:
            rows = _load_additional_params_for_common_editor(product_id, eid, ele_name) or []
        except Exception:
            rows = []
        om = {}
        for row in rows:
            try:
                n = str(row.get("参数名称") or "").strip()
            except Exception:
                n = ""
            if n:
                names.add(n)
        for idx, row in enumerate(rows):
            try:
                nn = str(row.get("参数名称") or "").strip()
            except Exception:
                nn = ""
            if nn and (nn not in om):
                om[nn] = idx
        name_sets.append(names)
        order_maps.append(om)
        if DEBUG_VERBOSE_DEFINE_UI:
            try:
                preview = sorted(list(names))
                if len(preview) > 30:
                    preview = preview[:30]
                print(f"[DBG][multi] eid={eid} names_count={len(names)} names={preview}")
            except Exception:
                pass

    common_names = set(name_sets[0]) if name_sets else set()
    for s in name_sets[1:]:
        common_names &= s

    readonly_names = {"元件名称", "零件名称"}
    def _avg_rank(nm: str) -> float:
        if not order_maps:
            return 0.0
        s = 0.0
        c = 0
        for om in order_maps:
            if nm in om:
                s += float(om.get(nm, 0))
                c += 1
        if c == 0:
            return 0.0
        return s / float(c)
    fields = [x for x in list(common_names) if x not in readonly_names]

    # 如果没有任何共同可编辑字段：回退为“最后点击的单个元件”，并给出提示信息
    if not fields:
        from PyQt5.QtCore import QTimer

        # 组合提示：选中的元件名称列表
        try:
            names_str = "、".join(selected_names)
            # 提示中点名“最后点击的元件”
            last_name = ""
            try:
                last_row_tmp = getattr(viewer_instance, "_last_clicked_row", None)
                if last_row_tmp is not None and 0 <= last_row_tmp < len(getattr(viewer_instance, "element_data", [])):
                    last_name = (
                        viewer_instance.element_data[last_row_tmp].get("零件名称")
                        or viewer_instance.element_data[last_row_tmp].get("元件名称")
                        or ""
                    )
                    last_name = str(last_name).strip()
            except Exception:
                last_name = ""

            target = last_name or "最后点击的元件"
            msg = f"选中的元件（{names_str}）没有共同可编辑的参数项，已回退为{target}元件。"
        except Exception:
            msg = "选中的元件没有共同可编辑的参数项，已回退为最后点击的元件。"

        # 先根据最后点击的元件类型决定“先提示还是先回退 UI”
        try:
            last_row = getattr(viewer_instance, "_last_clicked_row", None)
        except Exception:
            last_row = None

        # 获取最后点击元件名称（用于判断是否是垫片）
        last_part_name = ""
        try:
            if last_row is not None and 0 <= last_row < len(getattr(viewer_instance, "element_data", [])):
                last_part_name = (
                    viewer_instance.element_data[last_row].get("零件名称")
                    or viewer_instance.element_data[last_row].get("元件名称")
                    or ""
                )
                last_part_name = str(last_part_name).strip()
        except Exception:
            last_part_name = ""

        tip = getattr(viewer_instance, "line_tip", None)

        # 情况1：最后点击的是垫片 → 先显示“无共同参数”提示一段时间，再进入垫片自己的页面逻辑
        if "垫片" in last_part_name and last_row is not None and parts_table is not None and tip:
            # 立即显示我们的提示
            try:
                tip.setText(msg)
                tip.setStyleSheet("color: orange;")
            except Exception:
                pass

            # 先在 UI 上选中最后一行（但暂不触发单元件页面逻辑）
            try:
                parts_table.clearSelection()
                parts_table.selectRow(last_row)
                try:
                    eid = viewer_instance.element_data[last_row].get("元件ID")
                except Exception:
                    eid = None
                viewer_instance.selected_element_ids = [eid] if eid else []
            except Exception:
                pass

            # 若一段时间后 line_tip 仍显示我们的提示，则清空并再调用一次 handle_table_click 进入垫片页面
            def _enter_gasket_after_tip():
                try:
                    if tip.text() == msg:
                        tip.setText("")
                    handle_table_click(viewer_instance, last_row, 0)
                except Exception as e:
                    print(f"[多选][fallback-gasket] 延迟进入垫片页面失败: {e}")

            # 适当缩短等待时间，让垫片提示更快出现
            QTimer.singleShot(1500, _enter_gasket_after_tip)

        else:
            # 情况2：普通元件等 → 先回退到单元件 UI，再异步覆盖提示
            try:
                if last_row is not None and parts_table is not None:
                    parts_table.clearSelection()
                    parts_table.selectRow(last_row)

                    try:
                        eid = viewer_instance.element_data[last_row].get("元件ID")
                    except Exception:
                        eid = None
                    viewer_instance.selected_element_ids = [eid] if eid else []

                    try:
                        handle_table_click(viewer_instance, last_row, 0)
                    except Exception as e:
                        print(f"[多选][fallback] 回退单元件编辑失败: {e}")
            except Exception:
                pass

            # 使用定时器在事件循环尾部设置提示，并在一段时间后自动清空
            try:
                if tip:
                    QTimer.singleShot(
                        0,
                        lambda: (
                            tip.setText(msg),
                            tip.setStyleSheet("color: orange;"),
                            QTimer.singleShot(5000, lambda: tip.setText(""))
                        ),
                    )
            except Exception:
                pass
        return

    # 优先保证“材料四字段 + 锻件级别”等关键字段的固定顺序，其余字段按原有规则排序在后面
    preferred_order = [
        "材料类型",
        "材料牌号",
        "材料标准",
        "供货状态",
        "锻件级别",
        "预设厚度1",
        "预设厚度2",
        "预设厚度3",
        "是否添加覆层",
        "覆层材料类型",
        "覆层材料牌号",
        "覆层材料级别",
        "覆层材料标准",
        "覆层成型工艺",
        "覆层使用状态",
        "覆层厚度",
        "存在覆层时的焊接凹槽深度",
    ]
    preferred_index = {name: idx for idx, name in enumerate(preferred_order)}

    def _sort_key(n: str):
        # 在优先列表中的字段，按预设顺序排在最前面；其余字段按原平均位置 + 名称排序
        if n in preferred_index:
            return (0, preferred_index[n])
        return (1, _avg_rank(n), n)

    fields.sort(key=_sort_key)

    if DEBUG_VERBOSE_DEFINE_UI:
        try:
            print(f"[DBG][multi] common_count={len(common_names)} common={sorted(list(common_names))}")
            print(f"[DBG][multi] final_fields={fields}")
        except Exception:
            pass

    param_table.clear()
    param_table.setColumnCount(3)
    param_table.setRowCount(len(fields))
    param_table.setHorizontalHeaderLabels(["参数名称", "参数值", "参数单位"])

    param_col = 0
    value_col = 1
    unit_col = 2

    # 聚合各字段的共同值：仅当所有选中元件该字段的值完全一致时保留，否则置空
    values_maps = {}
    units_maps = {}
    id2name_for_values = {}
    for r in selected_rows:
        eid = viewer_instance.element_data[r].get("元件ID")
        nm = viewer_instance.element_data[r].get("零件名称") or viewer_instance.element_data[r].get("元件名称") or ""
        if eid:
            id2name_for_values[eid] = str(nm).strip()

    for eid in selected_ids:
        ele_name = id2name_for_values.get(eid, "")
        rows = []
        try:
            rows = _load_additional_params_for_common_editor(product_id, eid, ele_name) or []
        except Exception:
            rows = []
        mv = {}
        mu = {}
        for row in rows:
            nm = str(row.get("参数名称") or "").strip()
            if nm:
                mv[nm] = str(row.get("参数值") or "").strip()
                mu[nm] = str(row.get("参数单位") or "").strip()
        values_maps[eid] = mv
        units_maps[eid] = mu

    for i, field in enumerate(fields):
        name_item = QTableWidgetItem(field)
        name_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        name_item.setTextAlignment(Qt.AlignCenter)
        param_table.setItem(i, param_col, name_item)

        agg_vals = []
        for eid in selected_ids:
            agg_vals.append(values_maps.get(eid, {}).get(field, ""))
        uniq = set(agg_vals)
        val_text = next(iter(uniq)) if len(uniq) == 1 else ""

        val_item = QTableWidgetItem(val_text)
        val_item.setTextAlignment(Qt.AlignCenter)
        val_item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
        param_table.setItem(i, value_col, val_item)

        agg_units = []
        for eid in selected_ids:
            agg_units.append(units_maps.get(eid, {}).get(field, ""))
        uniq_u = set(agg_units)
        unit_text = next(iter(uniq_u)) if len(uniq_u) == 1 else ""
        unit_item = QTableWidgetItem(unit_text)
        unit_item.setFlags(Qt.ItemIsEnabled)
        unit_item.setTextAlignment(Qt.AlignCenter)
        param_table.setItem(i, unit_col, unit_item)

    try:
        import modules.chanpinguanli.bianl as _bianl_ro_lm
        _ro_lm = bool(getattr(_bianl_ro_lm, "product_local_files_missing_readonly", False))
    except Exception:
        _ro_lm = False
    param_table.setEditTriggers(
        QTableWidget.NoEditTriggers if _ro_lm else QTableWidget.SelectedClicked
    )

    install_material_delegate_linkage(
        table=param_table,
        param_col=param_col,
        value_col=value_col,
        viewer_instance=viewer_instance,
    )

    apply_paramname_combobox(
        table=param_table,
        param_col=param_col,
        value_col=value_col,
        viewer_instance=viewer_instance,
    )

    mapping = get_dependency_mapping_from_db()
    apply_linked_param_combobox(
        param_table,
        param_col=param_col,
        value_col=value_col,
        mapping=mapping,
        viewer_instance=viewer_instance,
    )
    set_table_tooltips(param_table)

    apply_common_params_aggregated_visibility(
        viewer_instance=viewer_instance,
        param_table=param_table,
        fields=fields,
        selected_rows=selected_rows,
        selected_ids=selected_ids,
        product_id=product_id,
        param_col=param_col,
        value_col=value_col,
    )


def _handle_table_click_impl(viewer_instance, row, col):
    """处理点击零件列表的逻辑（支持包含管口/垫片/支座/铭牌/保温装置/设备法兰紧固件在内的多选）"""
    # 记录最后一次点击的行号，便于多选无共同项时回退
    try:
        viewer_instance._last_clicked_row = row
    except Exception:
        pass

    # 1127切换模板自动点击管口元件
    if getattr(viewer_instance, "_auto_selecting", False):
        return

    # ✅ 统计当前选中的所有“行”索引（支持 Ctrl / Shift 多选）
    selected_indexes = viewer_instance.tableWidget_parts.selectedIndexes()
    selected_rows = list(set(index.row() for index in selected_indexes))  # 去重得到选中行号列表

    # 统一的行 → 数据映射（支持排序/过滤后行号变化）
    get_row_data = getattr(viewer_instance, "_get_element_data_by_row", None)

    def _row_data(idx: int):
        if callable(get_row_data):
            data = get_row_data(idx)
            if data:
                return data
        if 0 <= idx < len(getattr(viewer_instance, "element_data", [])):
            return viewer_instance.element_data[idx]
        return {}

    # ✅ 重新读取选中元件 ID 列表（不再对管口/垫片/支座/铭牌/保温装置/设备法兰紧固件做排除）
    viewer_instance.selected_element_ids = []
    for index in selected_rows:
        element_id = _row_data(index).get("元件ID")
        if element_id:
            viewer_instance.selected_element_ids.append(element_id)

    # ✅ 多选：进入“共同参数项”统一编辑模式
    if len(selected_rows) > 1:
        _names = []
        for _r in selected_rows:
            _d = _row_data(_r)
            _nm = (_d.get("零件名称") or _d.get("元件名称") or "").strip()
            if _nm:
                _names.append(_nm)
        print(f"[multi] 多选共同编辑模式 | 已选 {len(selected_rows)} 个元件 | 元件名称: {_names}")
        if DEBUG_VERBOSE_DEFINE_UI:
            print("[多选模式] 渲染共同字段（包含管口/垫片/支座/铭牌/保温装置/设备法兰紧固件等元件）")
        viewer_instance.label_part_image.clear()
        if hasattr(viewer_instance, "stackedWidget"):
            viewer_instance.stackedWidget.setCurrentIndex(1)
        render_common_material_editor(viewer_instance)
        return

    # 获取当前点击行的数据
    clicked_element_data = _row_data(row)  # 获取已经存储的行数据
    print(f"零件表格点击的行数据: {clicked_element_data}")
    viewer_instance.clicked_element_data = clicked_element_data

    # ✅ 设置当前激活元件ID（用于图片逻辑判断）
    viewer_instance.current_component_id = clicked_element_data.get("元件ID")
    viewer_instance.current_image_path = None  # ✅ 清除上一个图路径

    product_type = viewer_instance.product_type
    product_form = viewer_instance.product_form


    # 获取元件ID和模板ID
    element_id = clicked_element_data.get("元件ID", None)
    template_id = clicked_element_data.get("模板ID", None)
    element_name = clicked_element_data.get("零件名称", "")
    # print(f"元件ID{element_id}")

    # 保温装置：无附件且无合并表结构时不进专用页；曾定义后管口删光则允许进空白 Tab
    if element_name == "保温装置":
        product_id = getattr(viewer_instance, "product_id", None)
        has_attach = has_insulation_device_from_attachment(product_id)
        has_merged = _count_element_merged_para_rows(product_id, element_id) > 0
        if not has_attach and not has_merged:
            tip = getattr(viewer_instance, "line_tip", None)
            if tip is not None:
                tip.setText("无保温装置，保持当前元件")
                tip.setStyleSheet("color: orange;")
            print("[保温装置] 附件表无保温支撑板/环且无合并表，保持当前元件界面")
            return
        try:
            reconcile_insulation_merged_para_with_attachment(product_id)
        except Exception as e:
            print(f"[保温装置] 点击时合并表对齐失败: {e}")
        if hasattr(viewer_instance, "stackedWidget"):
            viewer_instance.stackedWidget.setCurrentIndex(2)
            if DEBUG_VERBOSE_DEFINE_UI:
                print("[保温装置] 切换到页面: page_3")
        try:
            saddle_data = load_element_merged_para_product_data(product_id, element_id)
            if not saddle_data:
                clear_element_merged_para_ui(viewer_instance)
                tip = getattr(viewer_instance, "line_tip", None)
                if tip is not None:
                    tip.setText("保温装置参数尚未生成，请重试或检查模板")
                    tip.setStyleSheet("color: orange;")
                print("[保温装置] 合并表仍无数据，已清空残留UI")
                return
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[保温装置] 加载数据: {len(saddle_data)} 条")
            render_element_merged_para_data_to_ui(viewer_instance, saddle_data, element_name)
        except Exception as e:
            print(f"[保温装置] 数据加载失败: {e}")
            import traceback
            traceback.print_exc()
        return

    # 判断是否为支座/铭牌（使用同一套UI和逻辑）
    if element_name in ["支座", "铭牌"]:
        # ✅ 切换到支座/铭牌页面 (page_3)
        if hasattr(viewer_instance, 'stackedWidget'):
            viewer_instance.stackedWidget.setCurrentIndex(2)
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[{element_name}] 切换到页面: page_3")
        
        # 加载元件附加参数合并表数据
        try:
            saddle_data = load_element_merged_para_product_data(viewer_instance.product_id, element_id)
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[{element_name}] 加载数据: {len(saddle_data)} 条")
            
            # 渲染数据到UI（支座和铭牌支架使用同一套UI）
            render_element_merged_para_data_to_ui(viewer_instance, saddle_data, element_name)
            
        except Exception as e:
            print(f"[{element_name}] 数据加载失败: {e}")
            import traceback
            traceback.print_exc()
        
        return

    if element_name == "设备法兰紧固件":
        if hasattr(viewer_instance, 'stackedWidget'):
            viewer_instance.stackedWidget.setCurrentIndex(3)
            print(f"[设备法兰紧固件] 切换到页面: page_4")
        try:
            viewer_instance.current_element_id = element_id
            viewer_instance.current_fastener_element_id = element_id
            updated_fastener_define_info = load_updated_fastener_define_data(viewer_instance.product_id, element_id)
            render_fastener_param_to_ui(viewer_instance, updated_fastener_define_info)
        except Exception as e:
            print(f"[设备法兰紧固件] 数据加载失败: {e}")
            import traceback
            traceback.print_exc()
        return

    # 判断是否为管口
    if element_name == "管口":
        # ✅ 切换到管口页面 (page)
        if hasattr(viewer_instance, 'stackedWidget'):
            viewer_instance.stackedWidget.setCurrentIndex(0)
            print(f"[管口] 切换到页面: page")
        # guankou_define_info = load_guankou_define_data(template_id, "1")
        # print(f"管口{guankou_define_info}")
        updated_guankou_define_info = load_updated_guankou_define_data(
            viewer_instance.product_id,
            (viewer_instance.guankou_tabWidget.tabText(viewer_instance.guankou_tabWidget.currentIndex()).strip()
             if getattr(viewer_instance, "guankou_tabWidget", None)
             and viewer_instance.guankou_tabWidget.count() > 0
             and viewer_instance.guankou_tabWidget.currentIndex() >= 0
             else (query_all_guankou_categories(viewer_instance.product_id) or ["管口材料分类1"])[0])
        )
        print(f"更新{updated_guankou_define_info}")
        render_guankou_param_to_ui(viewer_instance, updated_guankou_define_info)
        viewer_instance.guankou_define_info = updated_guankou_define_info

        # ✅ 关键：首次点击时也刷新“管口号”的显示值与候选
        tw = getattr(viewer_instance, "guankou_tabWidget", None)
        cur_tab = (tw.tabText(tw.currentIndex()).strip()
                   if tw and tw.currentIndex() >= 0 else
                   (query_all_guankou_categories(viewer_instance.product_id) or ["管口材料分类1"])[0])

        try:
            viewer_instance.patch_codes_for_current_tab(viewer_instance.tableWidget_guankou, cur_tab)
        except Exception as e:
            print(f"[GUANKOU] 首次补刷失败：{e}")

        # 再用 0ms 兜底刷一次，确保在所有委托安装完成后也生效
        QTimer.singleShot(0, lambda:
        viewer_instance.patch_codes_for_current_tab(viewer_instance.tableWidget_guankou, cur_tab)
                          )
        
        # ✅ 关键修复：刷新右侧附加参数表（管口右侧参数表）
        # 当从其他元件通过键盘导航到管口时，需要刷新右侧附加参数表
        try:
            # 获取当前Tab的类别标签
            category_label = cur_tab
            
            # 方法1：尝试从管口表格的第一行获取管口代号，然后查询管口零件ID
            guankou_id = None
            table = viewer_instance.tableWidget_guankou
            if table and table.rowCount() > 0:
                # 尝试从表格第一行获取管口代号（通常在某一列中）
                # 假设管口代号在某一列中，需要根据实际表格结构调整
                # 这里我们尝试从数据库直接查询第一个管口零件ID
                pass
            
            # 方法2：直接从数据库查询该类别下的第一个管口零件ID
            if not guankou_id:
                try:
                    connection = get_connection(**db_config_1)
                    try:
                        with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                            sql = """
                                SELECT 管口零件ID
                                FROM 产品设计活动表_管口零件材料表
                                WHERE 产品ID = %s AND 类别 = %s
                                LIMIT 1
                            """
                            cursor.execute(sql, (viewer_instance.product_id, category_label))
                            result = cursor.fetchone()
                            if result:
                                guankou_id = result.get('管口零件ID')
                    finally:
                        connection.close()
                except Exception as e:
                    print(f"[管口] 查询管口零件ID失败: {e}")
            
            # 如果找到了管口零件ID，加载并刷新右侧附加参数表
            if guankou_id:
                from modules.cailiaodingyi.funcs.funcs_pdf_change import load_guankou_para_data_leibie
                guankou_additional_info = load_guankou_para_data_leibie(guankou_id, category_label)
                
                if guankou_additional_info:
                    # 刷新右侧附加参数表
                    render_guankou_info_table(viewer_instance, guankou_additional_info)
                    print(f"[管口] 右侧附加参数表已刷新，数据条数: {len(guankou_additional_info)}")
                else:
                    # 如果没有数据，清空右侧表格
                    if hasattr(viewer_instance, 'tableWidget_guankou_param'):
                        viewer_instance.tableWidget_guankou_param.setRowCount(0)
                        viewer_instance.tableWidget_guankou_param.clearContents()
                        print(f"[管口] 右侧附加参数表已清空（无数据）")
            else:
                # 如果没有找到管口零件ID，清空右侧表格
                if hasattr(viewer_instance, 'tableWidget_guankou_param'):
                    viewer_instance.tableWidget_guankou_param.setRowCount(0)
                    viewer_instance.tableWidget_guankou_param.clearContents()
                    print(f"[管口] 未找到管口零件ID，右侧附加参数表已清空")
        except Exception as e:
            print(f"[管口] 刷新右侧附加参数表失败: {e}")
            import traceback
            traceback.print_exc()
        return

    # 管口附件：键盘/鼠标切换时也要刷新右侧附件参数表
    if element_name == "管口附件":
        product_id = getattr(viewer_instance, "product_id", None)
        has_data = False
        if product_id:
            try:
                connection = get_connection(**db_config_1)
                try:
                    with connection.cursor() as cursor:
                        cursor.execute(
                            """
                            SELECT COUNT(*) as cnt
                            FROM 产品设计活动表_管口附件附加参数表
                            WHERE 产品ID = %s
                            """,
                            (product_id,),
                        )
                        result = cursor.fetchone()
                        if result:
                            cnt = result[0] if isinstance(result, tuple) else result.get("cnt", 0)
                            has_data = cnt > 0
                finally:
                    connection.close()
            except Exception as e:
                print(f"[管口附件] 检查附件数据失败: {e}")

        # 和 paradefine_view 中点击逻辑保持一致：无数据时不进入附件专用页面，保持当前元件界面
        if not has_data:
            try:
                tip = getattr(viewer_instance, "line_tip", None)
                if tip:
                    tip.setText("无管口附件，保持当前元件")
                    tip.setStyleSheet("color: orange;")
            except Exception:
                pass

            print("[管口附件] 产品活动库中无管口附件数据（键盘/鼠标切换），保持当前元件界面，不切换页面")
            return

        # 有数据：切到附件专用页面 page_5，并渲染附件参数
        if hasattr(viewer_instance, "stackedWidget"):
            viewer_instance.stackedWidget.setCurrentIndex(4)
            print("[管口附件] 切换到页面: page_5（键盘/鼠标切换）")

        try:
            viewer_instance.current_element_id = element_id
            viewer_instance.current_attachment_element_id = element_id
            from modules.cailiaodingyi.funcs.funcs_attachment_render import render_attachment_param_to_ui

            render_attachment_param_to_ui(viewer_instance, element_id)
        except Exception as e:
            print(f"[管口附件] 数据加载失败（键盘/鼠标切换）: {e}")
            import traceback
            traceback.print_exc()

        return

    if not element_id:
        print("没有找到有效的元件ID，跳过查询！")
        return

    # ✅ 切换到普通元件页面 (page_2)
    if hasattr(viewer_instance, 'stackedWidget'):
        viewer_instance.stackedWidget.setCurrentIndex(1)
        print(f"[普通元件] 切换到页面: page_2")

    additional_info = load_element_additional_data_by_product(viewer_instance.product_id, element_id)

    # 切换元件前卸载结构钢联动，避免延迟 on_pick / 旧行号误改下一元件参数
    _teardown_structural_steel_material_linkage(viewer_instance.tableWidget_para_define)

    render_additional_info_table(viewer_instance, additional_info)

    install_material_delegate_linkage(
        table=viewer_instance.tableWidget_para_define,
        param_col=0,
        value_col=1,
        viewer_instance=viewer_instance,  # 用于“锻件级别”清库时的 product_id / element_id
    )
    apply_paramname_combobox(
        viewer_instance.tableWidget_para_define,
        param_col=0,
        value_col=1,
        viewer_instance=viewer_instance
    )

    mapping = get_dependency_mapping_from_db()
    apply_linked_param_combobox(
        viewer_instance.tableWidget_para_define,
        param_col=0,
        value_col=1,
        mapping=mapping,
        viewer_instance=viewer_instance,
    )
    set_table_tooltips(viewer_instance.tableWidget_para_define)


def handle_table_click(viewer_instance, row, col):
    """包装：渲染右侧表格后会重装委托，需在之后再次套用本地未恢复时的只读。"""
    try:
        _handle_table_click_impl(viewer_instance, row, col)
    finally:
        try:
            from modules.chanpinguanli.local_product_folder import (
                schedule_readonly_for_element_define_viewer,
            )

            schedule_readonly_for_element_define_viewer(viewer_instance)
        except Exception as _e_ro:
            print(f"[handle_table_click] schedule readonly: {_e_ro}")


def refresh_open_paradefine_after_outer_base_inner(product_id):
    """
    条件输入将基准改为「否」并已同步库后，若元件定义界面已打开且为同一产品，
    按当前选中行重载右侧参数表，避免仍显示 HG 法兰类型/密封面。
    """
    try:
        from PyQt5.QtWidgets import QApplication
        from modules.cailiaodingyi.paradefine_view import DesignParameterDefineInputerViewer
    except Exception:
        return
    pid = str(product_id or "").strip()
    if not pid:
        return
    app = QApplication.instance()
    if not app:
        return
    try:
        for top in app.topLevelWidgets():
            for viewer in top.findChildren(DesignParameterDefineInputerViewer):
                vp = str(getattr(viewer, "product_id", "") or "").strip()
                if vp != pid:
                    continue
                tw = getattr(viewer, "tableWidget_parts", None)
                if tw is None:
                    continue
                row = tw.currentRow()
                if row < 0:
                    continue
                handle_table_click(viewer, row, 0)
                try:
                    if hasattr(viewer, "handle_table_click_guankou"):
                        viewer.handle_table_click_guankou(row, 0)
                except Exception:
                    pass
    except Exception as e:
        print(f"[refresh_open_paradefine_after_outer_base_inner] {e}")


def _trigger_gasket_standard_update_on_type_change(table):
    """垫片类型变化时主动触发垫片标准的更新"""
    try:
        from modules.cailiaodingyi.funcs.funcs_pdf_change import get_dependency_mapping_from_db

        # 获取依赖映射
        mapping = get_dependency_mapping_from_db()

        # 字符规范化的简化版本
        def _canon_simple(text):
            return (text or "").strip().replace(" ", "").replace("　", "")

        # 找到垫片标准行
        def _row_of(param):
            for i in range(table.rowCount()):
                it = table.item(i, 0)
                if it and _canon_simple(it.text()) == _canon_simple(param):
                    return i
            return -1

        def _get(row):
            it = table.item(row, 1)
            return (it.text() if it else "").strip()

        def _set(row, val):
            it = table.item(row, 1)
            if it:
                it.setText(val)

        # 获取当前垫片类型
        current_type = _get(_row_of("垫片类型")) or _get(_row_of("垫片型式"))
        if not current_type:
            return

        print(f"[DBG] 垫片标准主动更新: 垫片类型变化为'{current_type}'，触发垫片标准默认值更新")

        # 获取当前垫片类型对应的垫片标准选项
        type_map = mapping.get("垫片类型", {})
        type_deps = type_map.get(current_type, {})
        standard_opts = type_deps.get("垫片标准", [])

        # 获取垫片标准行
        r_standard = _row_of("垫片标准")
        if r_standard >= 0 and standard_opts:
            # 清空当前垫片标准并设置为第一个默认选项
            _set(r_standard, "")  # 先清空
            _set(r_standard, standard_opts[0] if standard_opts else "")  # 设置为第一个选项
            print(f"[DBG] 垫片标准主动更新: 已设置为默认值'{standard_opts[0] if standard_opts else ''}'")

    except Exception as e:
        print(f"[DBG] 垫片标准主动更新失败: {e}")

def on_confirm_param_update(viewer_instance):
    # 普通元件的确定按钮
    table = viewer_instance.tableWidget_detail

    # === 新增：成对联动配置 & 小工具 ===
    PAIR_MAP = {"管箱垫片": "管箱侧垫片", "管箱侧垫片": "管箱垫片"}
    SKIP_PARAMS = {"元件名称", "零件名称"}  # 不允许改名

    def _find_element_id_by_name(name: str):
        """在当前内存的 element_data 里按 元件/零件名称 找到 元件ID"""
        for candidate in resolve_element_name_candidates(name):
            for it in getattr(viewer_instance, "element_data", []) or []:
                if (it.get("零件名称") or "").strip() == candidate or (it.get("元件名称") or "").strip() == candidate:
                    return it.get("元件ID")
        return None

    # 放在 on_confirm_param_update 内，替换你原来的 _sync_pair_if_needed
    def _col_index_by_header(tbl, candidates, default=0):
        # 通过表头名找列号，避免把列号写死
        for i in range(tbl.columnCount()):
            it = tbl.horizontalHeaderItem(i)
            if it and (it.text() or "").strip() in candidates:
                return i
        return default

    def _sync_pair_if_needed(src_part_name: str):
        """
        若当前元件是 管箱垫片/管箱侧垫片：
        - 从当前明细表逐行读取（参数名称 → 参数值）
        - 写入到“对应的另一个元件”
        - 跳过名称类字段（不改对方的名称）
        - 不从数据库读取
        """
        target_name = PAIR_MAP.get(resolve_to_standard_name(src_part_name))
        if not target_name:
            return
        target_eid = _find_element_id_by_name(target_name)
        if not target_eid:
            print(f"[管箱垫片联动] 未找到对应元件：{target_name}")
            return

        # 找到 “参数名称/参数值” 两列
        param_col = _col_index_by_header(table, {"参数名称", "参数名", "名称"}, default=0)
        value_col = _col_index_by_header(table, {"参数值", "值", "当前值"}, default=1)

        wrote = 0
        for r in range(table.rowCount()):
            pitem = table.item(r, param_col)
            vitem = table.item(r, value_col)
            pname = (pitem.text() if pitem else "").strip()
            if not pname or pname in SKIP_PARAMS:
                continue  # ★ 跳过“元件名称/零件名称”，不改名
            pval = (vitem.text() if vitem else "")
            try:
                update_element_para_data(viewer_instance.product_id, target_eid, pname, pval)
                wrote += 1
            except Exception as e:
                print(f"[管箱垫片联动] 写入失败 {target_name}::{pname} = {pval} -> {e}")

        print(f"[管箱垫片联动] {src_part_name} → {target_name} 已同步 {wrote} 项（已排除名称字段）。")

    # 🚩 提交正在编辑的单元格
    if table.state() == QAbstractItemView.EditingState:
        table.closePersistentEditor(table.currentItem())
        table.setFocus()

    # 🚩 保存前检查：是否有滑道角度需要确认
    if hasattr(table, "_angle_needs_confirm") and table._angle_needs_confirm:
        r, c = table._angle_needs_confirm
        item = table.item(r, c)
        txt = item.text().strip() if item else ""
        if txt:
            try:
                val = float(txt)
            except ValueError:
                val = None
            if val is not None and (val < 15 or val > 25):
                box = QMessageBox(table)
                box.setIcon(QMessageBox.Question)
                box.setWindowTitle("提示")
                box.setText("[滑道-滑道与竖直中心线夹角]\n标准推荐值在15°至25°之间，是否继续？")

                btn_yes = box.addButton("是", QMessageBox.YesRole)
                btn_no = box.addButton("否", QMessageBox.NoRole)
                box.setDefaultButton(btn_no)

                exec_message_box(box)

                if box.clickedButton() == btn_no:
                    # 用户拒绝 → 清空输入，数据库保存空
                    item.setText("")

        # 清理标记
        table._angle_needs_confirm = None

    # 🚩 保存前检查：覆层材料是否完整定义（只检查，不显示提示，提示放在保存成功后）
    def _get_cell_value(table, row, col):
        """读取单元格的值，支持 QComboBox 和 QTableWidgetItem"""
        widget = table.cellWidget(row, col)
        if widget and isinstance(widget, QComboBox):
            return (widget.currentText() or "").strip()
        item = table.item(row, col)
        return (item.text() or "").strip() if item else ""
    
    param_col = _col_index_by_header(table, {"参数名称", "参数名", "名称"}, default=0)
    value_col = _col_index_by_header(table, {"参数值", "值", "当前值", "参数数值"}, default=1)
    
    # 初始化覆层材料检查标志
    has_cladding_missing = False
    
    # 查找"是否添加覆层"这一行
    add_overlay_row = find_row_by_param_name(table, "是否添加覆层", param_col)
    if add_overlay_row is not None:
        add_overlay_value = _get_cell_value(table, add_overlay_row, value_col)
        # 检查是否选择了添加覆层（值为"是"）
        if add_overlay_value and add_overlay_value.strip() == "是":
            # 需要检查的四个字段
            check_fields = [
                "覆层材料类型",
                "覆层材料牌号",
                "覆层材料级别",
                "覆层材料标准"
            ]
            
            # 检查任意一个字段是否为空
            for field_name in check_fields:
                field_row = find_row_by_param_name(table, field_name, param_col)
                if field_row is not None:
                    field_value = _get_cell_value(table, field_row, value_col)
                    if not field_value:
                        has_cladding_missing = True
                        break
    
    # 🚩 到这里统一进入保存流程（不再中断）
    table._saving_now = True
    save_ok = False
    try:
        image_path = getattr(viewer_instance, "current_image_path", None)
        selected_ids = getattr(viewer_instance, "selected_element_ids", [])

        if len(selected_ids) > 1:
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[多选] 批量处理元件ID: {selected_ids}")

            # 从“共同参数编辑表”中获取材料四字段等逻辑字段的新值
            common_table = getattr(viewer_instance, "tableWidget_para_define", None)
            logical_values = {}
            if common_table is not None:
                try:
                    for r in range(common_table.rowCount()):
                        name_item = common_table.item(r, 0)
                        value_item = common_table.item(r, 1)
                        nm = (name_item.text().strip() if name_item else "")
                        if not nm:
                            continue
                        val = (value_item.text().strip() if value_item else "")
                        logical_values[nm] = val
                except Exception as e:
                    print(f"[多选] 读取共同参数编辑表失败: {e}")

            # 额外标记：多选集合中是否包含“管口附件”一类（其在附件表中无元件ID）
            selected_names_map = {}
            for it in getattr(viewer_instance, "element_data", []):
                try:
                    eid = it.get("元件ID")
                except Exception:
                    eid = None
                nm = (it.get("零件名称") or it.get("元件名称") or "").strip()
                if eid:
                    selected_names_map[eid] = nm
            has_attachment = False
            for r in getattr(viewer_instance, "tableWidget_parts", []).selectedIndexes() or []:
                try:
                    row_idx = r.row()
                    nm = (viewer_instance.element_data[row_idx].get("零件名称")
                          or viewer_instance.element_data[row_idx].get("元件名称") or "").strip()
                    if nm == "管口附件":
                        has_attachment = True
                except Exception:
                    continue

            # 针对每个选中元件，按类型写回对应表
            for eid in selected_ids:
                part_info = next((item for item in viewer_instance.element_data if item["元件ID"] == eid), {})
                part_name = part_info.get("零件名称", "") or part_info.get("元件名称", "")

                # 1) 默认元件：仍然走“元件附加参数表 + 左表同步”的老逻辑
                #    👉 普通元件需要同步左侧材料表，但以下情况除外：
                #       - 管口 / 合并元件 / 管口附件 / 接地装置
                #       - 含“垫片”的元件（如各类垫片元件）
                if (
                    part_name not in ["管口", "支座", "铭牌", "保温装置", "设备法兰紧固件", "管口附件", "接地装置"]
                    and "垫片" not in part_name
                ):
                    update_param_table_data(
                        viewer_instance.tableWidget_detail,
                        viewer_instance.product_id,
                        eid
                    )
                    update_left_table_db_from_param_table(
                        viewer_instance.tableWidget_detail,
                        viewer_instance.product_id,
                        eid,
                        part_name
                    )
                    _sync_pair_if_needed(part_name)
                    continue

                # 1.1) 接地装置：仅更新右侧附加参数表，不同步左侧材料表
                if part_name == "接地装置":
                    try:
                        update_param_table_data(
                            viewer_instance.tableWidget_detail,
                            viewer_instance.product_id,
                            eid
                        )
                    except Exception as e:
                        print(f"[多选][接地装置] 更新附加参数失败: {e}")
                    continue

                # 2) 管口：将逻辑材料四字段写回到所有 Tab / 所有列的实际字段
                if part_name == "管口":
                    try:
                        from modules.cailiaodingyi.funcs.funcs_pdf_change import (
                            sync_guankou_materials_by_logical_values,
                        )
                        sync_guankou_materials_by_logical_values(
                            viewer_instance.product_id,
                            logical_values or {},
                        )

                        # ★ 管口特殊：材料字段写库后，刷新管口所有Tab（管程/壳程）的UI
                        try:
                            from modules.cailiaodingyi.funcs.funcs_pdf_input import (
                                query_all_guankou_categories_with_tab_id,
                                query_guankou_param_by_product,
                            )
                            # 多选批量写库后：按数据库现有“全部类别”刷新（包含用户新增的 管口材料分类1/2...）
                            category_tab_map = query_all_guankou_categories_with_tab_id(viewer_instance.product_id)
                            if not hasattr(viewer_instance, "guankou_tab_id_map"):
                                viewer_instance.guankou_tab_id_map = {}
                            viewer_instance.guankou_tab_id_map.update(category_tab_map or {})

                            labels = list((category_tab_map or {}).keys())
                            param_map = {}
                            for label in labels:
                                tab_id = viewer_instance.guankou_tab_id_map.get(label)
                                if tab_id:
                                    rows = query_guankou_param_by_product(viewer_instance.product_id, tab_id) or []
                                else:
                                    rows = query_guankou_param_by_product(viewer_instance.product_id, label) or []
                                param_map[label] = rows

                            if hasattr(viewer_instance, "build_or_refresh_guankou_tabs_from_db"):
                                viewer_instance.build_or_refresh_guankou_tabs_from_db(param_map, preserve_all_tabs=True)
                        except Exception as e:
                            print(f"[多选][管口] 刷新所有Tab失败: {e}")
                    except Exception as e:
                        print(f"[多选][管口] 批量同步材料字段失败: {e}")
                    continue

                # 3) 支座/铭牌/保温装置/设备法兰紧固件：同步到“元件附加参数合并表”，不再同步左侧材料表
                try:
                    # 先按旧逻辑更新“元件附加参数表”（如果有的话）
                    update_param_table_data(
                        viewer_instance.tableWidget_detail,
                        viewer_instance.product_id,
                        eid
                    )

                    # 再将统一编辑面板中的材料四字段/锻件级别，同步到元件附加参数合并表的所有 Tab
                    try:
                        from modules.cailiaodingyi.funcs.funcs_pdf_change import (
                            sync_merged_materials_by_logical_values,
                        )
                        sync_merged_materials_by_logical_values(
                            product_id=viewer_instance.product_id,
                            element_id=eid,
                            element_name=part_name,
                            logical_values=logical_values or {},
                        )
                    except Exception as e:
                        print(f"[多选][合并元件] 合并表材料字段同步失败: {e}")

                    # 👉 合并元件：不再调用 update_left_table_db_from_param_table，保持左侧材料表“见参数定义”等显示
                except Exception as e:
                    print(f"[多选][合并元件] 默认更新失败: {e}")

            # 4) 管口附件：在所有循环完成后，根据统一编辑面板的材料值，批量更新“管口附件附加参数表”
            if has_attachment:
                try:
                    from modules.cailiaodingyi.funcs.funcs_pdf_change import (
                        sync_attachment_materials_by_logical_values,
                    )
                    sync_attachment_materials_by_logical_values(
                        product_id=viewer_instance.product_id,
                        logical_values=logical_values or {},
                    )
                except Exception as e:
                    print(f"[多选][管口附件] 材料字段批量同步失败: {e}")

        else:
            clicked_data = viewer_instance.clicked_element_data
            print(f"当前元件信息{clicked_data}")
            element_id = clicked_data.get("元件ID")
            part_name = clicked_data.get("零件名称")
            # 兜底：避免 current_image_path 为空时把库里的示意图覆盖成空
            image_path = (str(image_path).strip() if image_path is not None else "")
            if not image_path:
                image_path = (
                    (clicked_data.get("零件示意图") or clicked_data.get("元件示意图") or "")
                ).strip()
            if image_path:
                save_image(element_id, image_path, viewer_instance.product_id)
            else:
                print(f"[保存图片] 跳过空路径写库，元件ID={element_id}, 零件名称={part_name}")
            update_param_table_data(
                viewer_instance.tableWidget_detail,
                viewer_instance.product_id,
                element_id
            )
            update_left_table_db_from_param_table(
                viewer_instance.tableWidget_detail,
                viewer_instance.product_id,
                element_id,
                part_name
            )

            # ★ 新增：单选场景的成对联动（在刷新左表之前做，这样等会儿刷新能一起反映出来）
            _sync_pair_if_needed(part_name)

        # 刷新左表（放在所有写库动作之后，这样一次刷新拿到两边的最新值）
        updated_element_info = load_element_data_by_product_id(viewer_instance.product_id)
        updated_element_info = move_guankou_to_first(updated_element_info)
        updated_element_info = move_guankou_attachment_to_second(updated_element_info)
        viewer_instance.element_data = updated_element_info
        viewer_instance.render_data_to_table(updated_element_info)

        try:
            _n_multi = len(getattr(viewer_instance, "selected_element_ids", []) or [])
        except Exception:
            _n_multi = 0
        if _n_multi > 1:
            print(f"[multi] 多选更新同步成功（共 {_n_multi} 个元件）")

        save_ok = True

        # 联动布管参数表
        sync_component_params_to_buguan(viewer_instance.tableWidget_detail, viewer_instance.product_id)

    finally:
        table._saving_now = False

    # 定义显示覆层材料警告的辅助函数
    def _show_cladding_warning(tip_widget):
        """显示覆层材料缺失警告"""
        if tip_widget:
            tip_widget.setStyleSheet("color: #FFA500;")  # 橘色提示
            tip_widget.setText("用户未定义覆层材料，请添加")
            QTimer.singleShot(5000, lambda: tip_widget.setText("") if tip_widget else None)

    # ★★★ 新增：统一在这里给底部提示栏写"保存成功"
    try:
        tip = getattr(viewer_instance, "line_tip", None)
        if tip:
            if save_ok:
                n = len(getattr(viewer_instance, "selected_element_ids", []))
                if n <= 1:
                    msg = "保存成功"
                else:
                    ids = list(getattr(viewer_instance, "selected_element_ids", []) or [])
                    names = []
                    try:
                        for eid in ids:
                            info = next((it for it in getattr(viewer_instance, "element_data", []) or [] if str(it.get("元件ID", "")) == str(eid)), {})
                            nm = (info.get("零件名称") or info.get("元件名称") or "").strip()
                            if nm:
                                names.append(nm)
                    except Exception:
                        pass
                    preview = names[:8]
                    msg = f"保存成功（批量 {n} 项：{'、'.join(preview)}{'' if len(names) <= 8 else '…'}）"
                tip.setStyleSheet("color:black;")
                tip.setText(msg)
                # 如果存在覆层材料缺失，延迟显示覆层材料提示（覆盖保存成功提示）
                if has_cladding_missing:
                    # 保存成功后延迟2秒显示覆层材料提示
                    QTimer.singleShot(2000, lambda: _show_cladding_warning(tip))
                else:
                    # 5秒后自动清空（如果你不想自动清空，删掉这三行）
                    QTimer.singleShot(5000, lambda: tip.setText("") if tip else None)
            else:
                # 若刷新左表中途失败，可给红色错误提示（可选）
                tip.setStyleSheet("color:red;")
                tip.setText("保存失败：左表刷新未完成")
                QTimer.singleShot(5000, lambda: tip.setText(""))
    except Exception as e:
        print(f"[提示栏写入失败] {e}")

    # 恢复点击绑定（保持你的原逻辑不变）
    try:
        viewer_instance.tableWidget_parts.itemClicked.disconnect()
    except Exception as e:
        print(f"[调试] 点击事件解绑失败: {e}")
    try:
        viewer_instance.tableWidget_parts.itemClicked.connect(
            lambda item: handle_table_click(viewer_instance, item.row(), item.column())
        )
    except Exception as e:
        print(f"[调试] 点击事件绑定失败: {e}")


def _get_tab_table(viewer_instance, i: int):
    tw = getattr(viewer_instance, "guankou_tabWidget", None)
    if tw is None or i < 0 or i >= tw.count():
        return None
    page = tw.widget(i)
    t = page.property('param_table') if page else None
    if t is None and i == 0:
        t = getattr(viewer_instance, "tableWidget_guankou", None)  # 首 tab 兜底
    return t


def refresh_all_tabs_after_save(viewer_instance, current_tab_index: int, current_selected_codes: set):
    """
    规则：
      - 显示：优先以“库里已保存集合”为准；若该tab尚未保存，则显示=当前显示∩未分配（并剔除他tab新占用）
      - 候选：所有tab统一为 未分配 ∪ 本tab已保存
    不更换委托，只更新单元格文本与表属性 gk_code_candidates。
    """
    from PyQt5.QtWidgets import QTableWidgetItem
    from PyQt5.QtCore import Qt
    import re

    product_id = getattr(viewer_instance, "product_id", None)
    if not product_id:
        return

    # ① 库里未分配集合
    try:
        unassigned = set(query_unassigned_codes(product_id) or [])
    except Exception as e:
        print(f"[警告] 查询未分配失败：{e}")
        unassigned = set()

    # ② 库里“tab → 已分配集合”映射（需要你实现：返回 dict[str, set[str]]）
    #    要求：键使用【tab页当前标题】保存和读取保持一致。
    try:
        tab_to_saved = load_tab_assigned_codes(product_id) or {}   # e.g. {"管口材料分类1": {"N1","N2"}, ...}
        # 规范成 set
        tab_to_saved = {str(k).strip(): set(v or []) for k, v in tab_to_saved.items()}
    except Exception as e:
        print(f"[警告] 读取tab分配映射失败：{e}")
        tab_to_saved = {}

    def parse_codes(s: str):
        return [x for x in re.split(r"[、，,\s]+", (s or "").strip()) if x]

    def merge_in_display_order(cur_list, keep_set):
        head = [x for x in cur_list if x in keep_set]
        tail = [x for x in keep_set if x not in cur_list]
        return head + tail

    def _set_candidates_property(table, cands):
        table.setProperty("gk_code_candidates", tuple(sorted(set(cands))))
        table.setProperty("gk_code_candidates_ready", True)

    tw = viewer_instance.guankou_tabWidget
    for i in range(tw.count()):
        name = tw.tabText(i).strip()
        if name in {"+", "＋"}:
            continue

        table = _get_tab_table(viewer_instance, i)
        if table is None:
            print(f"[提示] 第{i}页({name}) 未绑定 param_table")
            continue

        # 找“管口号”行
        row_idx = -1
        for r in range(table.rowCount()):
            it0 = table.item(r, 0)
            if it0 and it0.text().strip() == "管口号":
                row_idx = r
                break
        if row_idx < 0:
            continue

        item_val = table.item(row_idx, 1)
        cur_text = item_val.text().strip() if (item_val and item_val.text()) else ""
        cur_list = parse_codes(cur_text)

        # 本tab在库里的已保存集合
        saved_set = set(tab_to_saved.get(name, set()))

        if saved_set:
            # ✅ 已经保存过：显示=库里为准（按原顺序保序）
            keep_list = merge_in_display_order(cur_list, saved_set)
        else:
            # ⬜ 尚未保存：显示=当前显示 ∩ 未分配（并剔除本次新占用）
            #   （当次保存发生在 current_tab_index，已被写入库的其它tab会走上面的分支）
            tmp = [x for x in cur_list if x not in (current_selected_codes or set())]
            keep_list = [x for x in tmp if x in unassigned]

        new_text = "、".join(keep_list)

        # 候选 = 未分配 ∪ 本tab已保存（无论是否当前tab，都一样）
        cand = unassigned | saved_set

        table.blockSignals(True)
        try:
            if item_val:
                item_val.setText(new_text)
            else:
                it = QTableWidgetItem(new_text)
                it.setTextAlignment(Qt.AlignCenter)
                table.setItem(row_idx, 1, it)
        finally:
            table.blockSignals(False)

        _set_candidates_property(table, cand)
        table.viewport().update()



SEP = "、"

def _cell_text(table, r: int, c: int) -> str:
    w = table.cellWidget(r, c)
    if isinstance(w, QComboBox):
        return (w.currentText() or "").strip()
    it = table.item(r, c)
    return (it.text() or "").strip() if isinstance(it, QTableWidgetItem) else ""

def _is_multi_col_row(table, r: int) -> bool:
    """
    更稳妥的多列判定：如果第1个值单元格 (col=1) 没有被横向合并（span==1），
    且总列数>=4，则认为是 3 列值的“多列行”。
    —— 你的两列行是把 (r,1) 跨 3 列合并的；多列行则不会合并。
    """
    try:
        return table.columnCount() >= 4 and table.columnSpan(r, 1) == 1
    except Exception:
        # 某些版本没有 columnSpan 或异常时退回到旧判定
        return table.columnCount() > 2 and any(_cell_text(table, r, c) != "" for c in range(2, table.columnCount()))



_BRACKETS = [('（','）'), ('(',')'), ('[',']')]

def _strip_units_from_label(label: str) -> str:
    """
    去掉 UI 字段名尾部的单位标注：
    - 壁厚（mm） -> 壁厚
    - 温度(℃) -> 温度
    - 流量 kg/s -> 流量
    - 压力 MPa -> 压力
    """
    s = (label or "").strip()

    # 1) 末尾括号单位： 名称（mm） / 名称(mm) / 名称[mm]
    for L, R in _BRACKETS:
        m = re.match(rf"^(.*?){re.escape(L)}\s*[^ {re.escape(L+R)}]*\s*{re.escape(R)}\s*$", s)
        if m:
            return m.group(1).rstrip(" ：:")

    # 2) 尾部空格+单位（无括号）： 名称 kg/s、名称 MPa、名称 ℃
    m = re.match(r"^(.*?)(?:\s|[：:])+[a-zA-Zμµ%°℃℉/·\-\*\^0-9]+$", s)
    if m and m.group(1).strip():
        return m.group(1).strip()

    return s

def _ui2db_name(label: str, viewer_instance=None) -> str:
    """
    UI → DB 基础名：
    1) 先剥单位
    2) 再查可选的自定义映射 name_map_ui2db（如需特殊保留/改名）
    """
    base = _strip_units_from_label(label)
    name_map = getattr(viewer_instance, "name_map_ui2db", None) or {}
    return name_map.get(base, base)

def save_other_params_for_tab(viewer_instance, table_param, product_id, tab_name):
    """
    把“除管口号外”的参数行写库：
    - 单列行： (product_id, tab_name, label, value)
    - 多列行： (product_id, tab_name, f"{label}{i}", value_i)  i=1..3
    """
    rows_to_save = []

    for r in range(table_param.rowCount()):
        it0 = table_param.item(r, 0)
        if not it0:
            continue
        label_ui = it0.text().strip()
        if not label_ui:
            continue
        if label_ui == "管口号":
            # “管口号”另有 save_guankou_codes_for_tab 处理，这里跳过
            continue

        label_db_base = _ui2db_name(label_ui, viewer_instance)

        if _is_multi_col_row(table_param, r):
            # —— 多列行：展开 label1/label2/label3 —— #
            # 列序：值列通常是 1、2、3；保证最多取 3 个
            value_cols = [1, 2, 3] if table_param.columnCount() >= 4 else [1, 2]
            for i, c in enumerate(value_cols, start=1):
                v = _cell_text(table_param, r, c)
                # 这里如果你想“空值不写库”，可改成：if v != "": 再 append
                rows_to_save.append((product_id, tab_name, f"{label_db_base}{i}", v))
        else:
            # —— 两列行（(r,1) 跨 3 列）或普通单值行 —— #
            v1 = _cell_text(table_param, r, 1)
            rows_to_save.append((product_id, tab_name, label_db_base, v1))

    # 批量更新
    ret = update_guankou_params_bulk(rows_to_save, treat_empty_as_null=True)
    print(f"[调试] Tab={tab_name} 更新参数 {ret['updated']} 行, 未命中 {len(ret['missing'])} 行")


def on_confirm_guankouparam(viewer_instance):  # 已修改
    print("点击了管口确定按钮")


    tw = getattr(viewer_instance, "guankou_tabWidget", None)
    if tw is None:
        return

    cur_idx = tw.currentIndex()
    tab_name = tw.tabText(cur_idx).strip()

    table_param = _get_tab_table(viewer_instance, cur_idx)  # 统一用按索引取表
    if table_param is None:
        box = QMessageBox(QMessageBox.Warning, "错误", f"未找到 {tab_name} 的参数表", QMessageBox.NoButton, viewer_instance)
        box.addButton("确认", QMessageBox.AcceptRole)
        exec_message_box(box)
        return

    # 读“管口号”
    selected_text = ""
    for r in range(table_param.rowCount()):
        it0 = table_param.item(r, 0)
        if it0 and it0.text().strip() == "管口号":
            it1 = table_param.item(r, 1)
            selected_text = (it1.text().strip() if (it1 and it1.text()) else "")
            break

    import re
    def parse_codes(s: str):
        return [x for x in re.split(r"[、，,\s]+", s.strip()) if x]

    selected_codes = parse_codes(selected_text)
    # print(f"[DBG] 当前 tab={tab_name}, UI 选中的管口号={selected_codes}")  # 【新增1】

    product_id = getattr(viewer_instance, "product_id", None)
    # 1) 保存占用（确保 commit）
    try:
        save_guankou_codes_for_tab(getattr(viewer_instance, "product_id", None), tab_name, selected_codes)
        # print(f"[DBG] 已保存管口号到DB: {selected_codes}")  # 【新增2】
        if hasattr(viewer_instance, "force_commit"):
            viewer_instance.force_commit()  # 如有这个方法就调用；没有就忽略
            # print("[DBG] 已执行 force_commit()")  # 【新增3】

        save_other_params_for_tab(viewer_instance, table_param, viewer_instance.product_id, tab_name)
        # print("[DBG] 已保存其他参数")  # 【新增5】

        # 【新增】将当前 tab 中“所属元件开孔处焊接接头系数”的【用户修改值】同步到管口类别表（逐管口号）
        # 仅当该参数在本 tab 上被实际编辑过时才执行；模板切换后首次保存/仅改变管口号分配时不会覆盖默认值
        try:
            edited_opening_k = bool(table_param.property("user_edited_opening_weld_joint_coeff"))
            if edited_opening_k:
                from modules.cailiaodingyi.funcs.funcs_pdf_change import (
                    update_guankou_opening_weld_joint_coeff_to_category_table,
                )

                # 在当前参数表中找到该行
                user_val = None
                for r in range(table_param.rowCount()):
                    it0 = table_param.item(r, 0)
                    if it0 and it0.text().strip() == "所属元件开孔处焊接接头系数":
                        it1 = table_param.item(r, 1)
                        txt = (it1.text().strip() if (it1 and it1.text()) else "")
                        if txt != "":
                            user_val = txt
                        break

                if user_val is not None and product_id and selected_codes:
                    code_to_value = {code: user_val for code in selected_codes}
                    ret_sync = update_guankou_opening_weld_joint_coeff_to_category_table(product_id, code_to_value)
                    print(
                        f"[DBG] 用户值同步到管口类别表: tab={tab_name}, val={user_val}, "
                        f"updated={ret_sync.get('updated', 0)}/{ret_sync.get('requested', 0)}"
                    )
                    # 记录内存中的“手动标志”：当前产品 + 当前类别 已被用户手动修改
                    set_opening_manual_flag(product_id, tab_name, True)
        except Exception as e:
            print(f"[警告] 将用户输入的所属元件开孔处焊接接头系数同步到管口类别表失败: {e}")

        # 【修改】紧接着同步焊接接头系数* 与腐蚀裕量（依赖管口号）
        try:
            edited_flag = bool(table_param.property("user_edited_corrosion"))
            edited_opening_k = bool(table_param.property("user_edited_opening_weld_joint_coeff"))
            override_tabs = getattr(viewer_instance, "_corrosion_user_override_tabs", set())
            edited_ever = tab_name in override_tabs
            edited = edited_flag or edited_ever

            # 若当前 Tab 曾经或本次手动修改过“接管腐蚀裕量1/2/3”，
            # 则把当前附加参数表中的 1/2/3 三列值，同步到本 Tab 选中的所有管口代号对应的类别表记录
            # （包括像 N5 这种后来重新勾选进来的管口）
            if (edited_flag or edited_ever) and product_id and selected_codes:
                try:
                    from modules.cailiaodingyi.funcs.funcs_pdf_change import (
                        update_guankou_corrosion_to_category_table,
                    )
                    from modules.cailiaodingyi.funcs.funcs_pdf_input import (
                        query_guankou_param_by_product,
                        query_all_guankou_categories_with_tab_id,
                    )

                    # 为避免从 UI 读取为空，这里直接从刚刚保存过的“元件附加参数合并表”里取最新值
                    category_tab_map = query_all_guankou_categories_with_tab_id(product_id)
                    tab_id = category_tab_map.get(tab_name, tab_name)
                    data_rows = query_guankou_param_by_product(product_id, tab_id) or []

                    ca1 = ca2 = ca3 = ""
                    for row in data_rows:
                        name = (row.get("参数名称") or "").strip()
                        if not name:
                            continue
                        val = (row.get("参数值") or "").strip()
                        if name == "接管腐蚀裕量1":
                            ca1 = val
                        elif name == "接管腐蚀裕量2":
                            ca2 = val
                        elif name == "接管腐蚀裕量3":
                            ca3 = val

                    code_to_values = {}
                    for code in selected_codes:
                        c = (code or "").strip()
                        if not c:
                            continue
                        code_to_values[c] = (ca1, ca2, ca3)

                    if code_to_values:
                        ret_ca = update_guankou_corrosion_to_category_table(product_id, code_to_values)
                        print(
                            f"[DBG] 用户接管腐蚀裕量同步到管口类别表: tab={tab_name}, "
                            f"updated={ret_ca.get('updated', 0)}/{ret_ca.get('requested', 0)}, "
                            f"vals=({ca1},{ca2},{ca3})"
                        )
                except Exception as ee:
                    print(f"[警告] 将用户输入的接管腐蚀裕量1/2/3 同步到管口类别表失败: {ee}")
            if not edited:
                print(f"[DBG] 同步焊接接头系数/腐蚀裕量: product={product_id}, tab={tab_name}, codes={selected_codes}")
                # 先同步所属元件开孔处焊接接头系数
                # 若本 tab 的“所属元件开孔处焊接接头系数”被用户编辑过，则跳过类别表覆盖（skip_category_sync=True），
                # 只做“附加参数表 + 默认值下限”逻辑，避免把用户刚写回的 0.8 又被 0.85 覆盖。
                sync_opening_weld_joint_coeff_to_guankou_param(
                    product_id, selected_codes, tab_name, skip_category_sync=edited_opening_k
                )
                # 再同步接管腐蚀裕量
                sync_corrosion_to_guankou_param(product_id, selected_codes, tab_name)
            else:
                print("[DBG] 保留用户腐蚀裕量，跳过同步")

            # === 只刷新当前 tab ===
            from modules.cailiaodingyi.funcs.funcs_pdf_input import query_guankou_param_by_product, query_all_guankou_categories_with_tab_id
            # 优先使用 Tab_ID 查询
            category_tab_map = query_all_guankou_categories_with_tab_id(product_id)
            tab_id = category_tab_map.get(tab_name)
            if tab_id:
                data = query_guankou_param_by_product(product_id, tab_id) or []
            else:
                # 如果没有 Tab_ID，使用类别查询（兼容旧数据）
                data = query_guankou_param_by_product(product_id, tab_name) or []

            old_table = getattr(viewer_instance, "tableWidget_guankou", None)
            viewer_instance.tableWidget_guankou = table_param  # 临时绑定
            try:
                render_guankou_param_to_ui(viewer_instance, data)
                print(f"[DBG][refresh] 渲染完成 label={tab_name}, data条数={len(data)}")
                viewer_instance.patch_codes_for_current_tab(table_param, tab_name)
            finally:
                viewer_instance.tableWidget_guankou = old_table

        except Exception as e:
            print(f"[错误] 腐蚀裕量同步失败：{e}")
    except Exception as e:
        print(f"[错误] 保存占用失败：{e}")

    # 2) 刷新（把“本次真正分配集合”传进去）
    refresh_all_tabs_after_save(viewer_instance, cur_idx, set(selected_codes))

    # 3) ★★ 关键新增：如果当前 tab 在放大窗口中，点击“确定”后自动关闭放大窗口 ★★
    win = getattr(table_param, "_dock_float_win", None)
    if win and win.isVisible():
        print(f"[DBG] 点击确定，关闭 {tab_name} 的放大窗口")
        # 注意：不要改 _dock_abandoned，保持 False，让 restore 走“正常还原”逻辑
        try:
            win.close()  # 触发 show_floating_table 里的 restore()
        except Exception as e:
            print(f"[警告] 关闭放大窗口失败: {e}")

    # 保存后按附加参数表重算左侧「是否定义」（所有 Tab 必填项齐才算已定义）
    try:
        refresh_guankou_define_status(viewer_instance.product_id, viewer_instance)
    except Exception as e:
        print(f"[管口定义] 确定后刷新定义状态失败: {e}")

    box = QMessageBox(QMessageBox.Information, "提示", f"{tab_name} 已保存管口号：{selected_text or '无'}", QMessageBox.NoButton, viewer_instance)
    box.addButton("确认", QMessageBox.AcceptRole)
    exec_message_box(box)
    # 生成压力等级提示
    if selected_codes:
        try:
            pressure_tips = generate_pressure_level_tips_for_guankou_codes(
                viewer_instance.product_id,
                selected_codes
            )
            if pressure_tips:
                show_pressure_level_tips_dialog(viewer_instance, pressure_tips)
        except Exception as e:
            print(f"[警告] 生成压力等级提示失败: {e}")



def generate_pressure_level_tips_for_guankou_codes(product_id: str, guankou_codes: list) -> dict:
    """
    为多个管口代号生成压力等级提示

    Args:
        product_id: 产品ID
        guankou_codes: 管口代号列表，如 ['N1', 'N2', 'N3']

    Returns:
        dict: 管口代号到提示信息的映射，格式：
              {
                  'N1': '提示信息1',
                  'N2': '提示信息2',
                  'error': '错误信息（如果有）'
              }
    """
    from modules.guankoudingyi.funcs.pipe_get_units_types import get_unit_types_from_db
    from modules.cailiaodingyi.funcs.funcs_pdf_change import query_guankou_affiliation
    from modules.guankoudingyi.funcs.funcs_pipe_comboBox_value import generate_pressure_level_tips

    tips_result = {}

    try:
        # 1. 获取公称压力类型
        unit_types = get_unit_types_from_db(product_id)
        if not unit_types:
            #     tips_result['error'] = "无法获取产品的公称尺寸类型信息"
            #     return tips_result
            # pressure_type = unit_types.get('公称压力类型', 'Class')
            # 无法获取单位类型信息时，使用默认的公称压力类型
            pressure_type = 'Class'
        else:
            pressure_type = unit_types.get('公称压力类型', 'Class')

        # 2. 为每个管口代号生成提示
        for guankou_code in guankou_codes:
            try:
                # 获取管口ID
                pipe_id = get_guankou_id_by_product_and_code(product_id, guankou_code)
                if not pipe_id:
                    tips_result[guankou_code] = f"管口代号 {guankou_code} 未找到对应的管口ID"
                    continue

                # 获取管口所属元件
                pipe_belong = query_guankou_affiliation(product_id, guankou_code)
                if not pipe_belong:
                    tips_result[guankou_code] = f"管口代号 {guankou_code} 未找到所属元件信息"
                    continue

                # 映射到管口所属元件格式（适配原有方法）
                if pipe_belong == "管程":
                    pipe_belong_mapped = "管箱圆筒"
                elif pipe_belong == "壳程":
                    pipe_belong_mapped = "壳体圆筒"
                else:
                    pipe_belong_mapped = pipe_belong

                # 生成压力等级提示
                tip_message = generate_pressure_level_tips(
                    product_id,
                    pipe_belong_mapped,
                    pressure_type,
                    pipe_id,
                    guankou_code
                )

                tips_result[guankou_code] = tip_message

            except Exception as e:
                tips_result[guankou_code] = f"管口代号 {guankou_code} 提示生成失败: {str(e)}"
                print(f"[错误] 管口 {guankou_code} 提示生成失败: {e}")

        return tips_result

    except Exception as e:
        tips_result['error'] = f"生成压力等级提示时发生错误: {str(e)}"
        print(f"[错误] 生成压力等级提示失败: {e}")
        return tips_result


def show_pressure_level_tips_dialog(parent, tips_dict: dict):
    """
    将压力等级提示信息显示到line_tip组件中

    Args:
        parent: 父窗口（viewer_instance）
        tips_dict: 提示信息字典，格式同 generate_pressure_level_tips_for_guankou_codes 返回值
    """
    from PyQt5.QtCore import Qt

    if not hasattr(parent, 'line_tip'):
        print("[警告] parent 没有 line_tip 组件")
        return

    # 处理错误信息
    if 'error' in tips_dict:
        error_message = f"压力等级提示错误: {tips_dict['error']}"

        # 使用 QFontMetrics 动态计算截断
        metrics = parent.line_tip.fontMetrics()
        available_width = parent.line_tip.width() - 30  # 给两边留点间距
        elided_text = metrics.elidedText(error_message.replace("\n", " | "), Qt.ElideRight, available_width)

        # 如果被省略了，加上提示
        if elided_text != error_message:
            elided_text += "(鼠标悬停查看完整内容)"

        # 设置显示和悬浮提示
        parent.line_tip.setText(elided_text)
        parent.line_tip.setToolTip(error_message)  # 鼠标悬停完整信息
        parent.line_tip.setStatusTip(error_message)  # 状态栏完整信息
        parent.line_tip.setStyleSheet("color: red;")
        return

    # 合并所有管口的提示信息
    tip_messages = []
    for guankou_code, tip_message in tips_dict.items():
        if guankou_code == 'error':
            continue
        # 为每个管口添加标识，便于区分
        formatted_message = f"【{guankou_code}】{tip_message}"
        tip_messages.append(formatted_message)

    if not tip_messages:
        parent.line_tip.setText("未获取到管口压力等级提示信息")
        parent.line_tip.setToolTip("未获取到管口压力等级提示信息")
        parent.line_tip.setStatusTip("未获取到管口压力等级提示信息")
        parent.line_tip.setStyleSheet("color: orange;")
        return

    # 合并所有提示信息
    full_message = "\n".join(tip_messages)

    try:
        # 使用 QFontMetrics 动态计算文字长度
        metrics = parent.line_tip.fontMetrics()
        available_width = parent.line_tip.width() - 30  # 给左右留点空隙
        elided_text = metrics.elidedText(full_message.replace("\n", " | "), Qt.ElideRight, available_width)

        # 如果被省略了，加上提示
        if elided_text != full_message:
            elided_text += "(鼠标悬停查看完整内容)"

        # 设置显示与悬浮完整提示
        parent.line_tip.setText(elided_text)
        parent.line_tip.setToolTip(full_message)  # 鼠标悬停显示完整内容
        parent.line_tip.setStatusTip(full_message)  # 状态栏也显示完整内容
        parent.line_tip.setStyleSheet("color: orange;")

    except Exception as e:
        error_message = f"显示压力等级提示失败: {str(e)}"

        # 使用 QFontMetrics 动态计算截断
        metrics = parent.line_tip.fontMetrics()
        available_width = parent.line_tip.width() - 30  # 给两边留点间距
        elided_text = metrics.elidedText(error_message.replace("\n", " | "), Qt.ElideRight, available_width)

        # 如果被省略了，加上提示
        if elided_text != error_message:
            elided_text += "(鼠标悬停查看完整内容)"

        # 设置显示和悬浮提示
        parent.line_tip.setText(elided_text)
        parent.line_tip.setToolTip(error_message)  # 鼠标悬停完整信息
        parent.line_tip.setStatusTip(error_message)  # 状态栏完整信息
        parent.line_tip.setStyleSheet("color: red;")


# ===压力等级提示新增方法:获取管口ID==
def get_guankou_id_by_product_and_code(product_id: str, guankou_code: str) -> str:
    """
    根据产品ID和管口代号从产品设计活动表_管口类别表中获取对应的管口ID

    Args:
        product_id: 产品ID
        guankou_code: 管口代号（如 N1, N2 等）

    Returns:
        str: 管口ID，如果未找到则返回空字符串
    """
    import pymysql
    from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_1

    try:
        # 使用产品设计活动库连接
        connection = pymysql.connect(**db_config_1)
        try:
            with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                # 查询产品设计活动表_管口类别表
                sql = """
                    SELECT 管口ID 
                    FROM 产品设计活动表_管口类别表 
                    WHERE 产品ID = %s AND 管口代号 = %s
                """

                cursor.execute(sql, (product_id, guankou_code))
                result = cursor.fetchone()

                if result:
                    return str(result['管口ID'])
                else:
                    print(f"[提示] 未找到匹配记录 - 产品ID: {product_id}, 管口代号: {guankou_code}")
                    return ""

        finally:
            connection.close()

    except Exception as e:
        print(f"[错误] 查询管口ID失败 - 产品ID: {product_id}, 管口代号: {guankou_code}, 错误: {e}")
        return ""








def render_additional_info_table(viewer_instance, additional_info):
    details_table = viewer_instance.tableWidget_detail
    with FreezeUI(details_table):   # 🚩 批量操作前冻结
        details_table.setRowCount(0)
        details_table.clearContents()
        headers = ["参数名称", "参数值", "参数单位"]
        details_table.setColumnCount(len(headers))
        details_table.setHorizontalHeaderLabels(headers)
        details_table.setRowCount(len(additional_info))
        for row_idx, row_data in enumerate(additional_info):
            for col_idx, header_name in enumerate(headers):
                item = QTableWidgetItem(str(row_data.get(header_name, "")))
                item.setTextAlignment(Qt.AlignCenter)
                if col_idx in [0, 2]:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                details_table.setItem(row_idx, col_idx, item)



def render_guankou_param_table(viewer_instance, guankou_param_info):
    """渲染管口参数定义数据到表格"""

    guankou_define = viewer_instance.tableWidget_guankou_define  # 获取右侧的表格控件

    # 清空现有数据
    guankou_define.clear()  # 清除所有行列和表头
    guankou_define.setRowCount(0)
    guankou_define.setColumnCount(0)

    # 设置列标题
    headers = ["零件名称", "材料类型", "材料牌号", "材料标准", "供货状态"]
    guankou_define.setColumnCount(len(headers))
    guankou_define.setRowCount(len(guankou_param_info))  # 设置行数
    guankou_define.setHorizontalHeaderLabels(headers)

    # 自动调整列宽
    header = guankou_define.horizontalHeader()
    for i in range(guankou_define.columnCount()):
        header.setSectionResizeMode(i, QtWidgets.QHeaderView.Stretch)

    # 填充表格
    for row_idx, row_data in enumerate(guankou_param_info):
        for col_idx, header_name in enumerate(headers):
            item = QTableWidgetItem(str(row_data.get(header_name, "")))
            item.setTextAlignment(QtCore.Qt.AlignCenter)
            guankou_define.setItem(row_idx, col_idx, item)



def render_guankou_info_table(viewer_instance, additional_info):
    """渲染管口零件附加参数信息"""
    print(f"渲染了")
    details_table = viewer_instance.tableWidget_guankou_param
    print(f"当前数据{additional_info}")

    # ✅ 先获取旧行列数
    old_row_count = details_table.rowCount()
    old_col_count = details_table.columnCount()

    # ✅ 清除所有 cellWidgets
    for row in range(old_row_count):
        for col in range(old_col_count):
            widget = details_table.cellWidget(row, col)
            if widget:
                widget.deleteLater()
                details_table.removeCellWidget(row, col)

    # ✅ 再清空所有数据
    details_table.setRowCount(0)
    details_table.clearContents()

    headers = ["参数名称", "参数值", "参数单位"]

    # 隐藏列序号
    details_table.verticalHeader().setVisible(False)

    details_table.setColumnCount(len(headers))
    details_table.setRowCount(len(additional_info))
    details_table.setHorizontalHeaderLabels(headers)
    details_table.verticalHeader().setVisible(False)

    header = details_table.horizontalHeader()
    for i in range(details_table.columnCount()):
        header.setSectionResizeMode(i, QtWidgets.QHeaderView.Stretch)

    for row_idx, row_data in enumerate(additional_info):
        for col_idx, header_name in enumerate(headers):
            item = QTableWidgetItem(str(row_data.get(header_name, "")))
            item.setTextAlignment(QtCore.Qt.AlignCenter)
            # ✅ 设置只读（不可编辑）列：参数名称 和 参数单位
            if col_idx in [0, 2]:  # 参数名称列 和 参数单位列
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            details_table.setItem(row_idx, col_idx, item)
        # print(f"[插入检查] 行 {row_idx} param: {row_data.get('参数名称')} → 值: {row_data.get('参数值')}")
    details_table.viewport().update()
    details_table.repaint()

    # details_table.setStyleSheet("QHeaderView::section { background-color: lightgreen; }")



def find_row_by_param_name(table: QTableWidget, name: str, param_col: int,
                           *, fuzzy: bool = False) -> Optional[int]:
    """
    在参数表中按“参数名称列(param_col)”查找行号。
    - 精确匹配：默认；去掉前后空格后完全相等
    - 模糊匹配：fuzzy=True 时，支持以 name 为前缀（如 '覆层材料级别' 可匹配 '管程侧覆层材料级别'）
    找不到返回 None
    """
    if not table or name is None:
        return None

    target = (str(name)).strip()
    if not target:
        return None

    for r in range(table.rowCount()):
        it = table.item(r, param_col)
        if not it:
            continue
        txt = (it.text() or "").strip()
        if txt == target:
            return r
        if fuzzy and txt.startswith(target):
            return r
    return None

def _apply_cladding_type_logic(table, param_col, value_col, type_field_name: str, type_value: str):
    """
    覆层材料类型联动：
      - = '焊材'  → 隐藏「覆层材料级别」「覆层使用状态」，并把「覆层成型工艺」限定为 ['堆焊'] 且值=堆焊
      - = '板材'  → 显示 上述两项，且「覆层成型工艺」候选 ['轧制复合','爆炸焊接']，默认爆炸焊接
      - 其它/空   → 仅恢复可见，不强制设工艺
    同时支持「管程侧/壳程侧」前缀的同名字段。
    """
    from PyQt5.QtCore import QSignalBlocker
    from PyQt5.QtWidgets import QTableWidgetItem
    # 你项目里已经在本函数中使用过 ComboDelegate，这里直接复用
    # from modules.cailiaodingyi.controllers.combo import ComboDelegate  # 若需要显式导入就解开

    prefix = "管程侧" if type_field_name.startswith("管程侧") else ("壳程侧" if type_field_name.startswith("壳程侧") else "")
    def N(x): return f"{prefix}{x}" if prefix else x

    def _row(label):
        return find_row_by_param_name(table, label, param_col)

    def _set(row, text):
        if row is None: return
        with QSignalBlocker(table):
            it = table.item(row, value_col)
            if it is None:
                it = QTableWidgetItem("")
                table.setItem(row, value_col, it)
            it.setText(text or "")

    level_row = _row(N("覆层材料级别"))
    state_row = _row(N("覆层使用状态"))
    craft_row = _row(N("覆层成型工艺"))
    thickness_row = _row(N("覆层厚度"))  #6.12覆层新增

    v = (type_value or "").strip()
    if v == "焊材":
        if level_row is not None: table.setRowHidden(level_row, True)
        if state_row is not None: table.setRowHidden(state_row, True)
        if craft_row is not None:
            # 只允许“堆焊”
            try:
                table.setItemDelegateForRow(craft_row, ComboDelegate(["堆焊"], table))
            except Exception:
                pass
            _set(craft_row, "堆焊")
    elif v in ("板材", "钢板"):
        # 显示“覆层材料级别/覆层使用状态”
        if level_row is not None: table.setRowHidden(level_row, False)
        if state_row is not None: table.setRowHidden(state_row, False)
        # “覆层成型工艺”可选：爆炸焊接、轧制复合；默认爆炸焊接
        if craft_row is not None:
            try:
                # 注意把“爆炸焊接”放前面，便于默认
                table.setItemDelegateForRow(craft_row, ComboDelegate(["爆炸焊接", "轧制复合"], table))
            except Exception:
                pass
            cur = table.item(craft_row, value_col)
            cur_txt = cur.text().strip() if cur else ""
            # 若当前为空或不在可选范围内，则设为默认“爆炸焊接”
            if cur_txt not in ("爆炸焊接", "轧制复合"):
                _set(craft_row, "爆炸焊接")
    else:
        # 恢复可见，不强制设值
        if level_row is not None: table.setRowHidden(level_row, False)
        if state_row is not None: table.setRowHidden(state_row, False)

    # 6.12覆层新增
    if thickness_row is not None:
        cur_it = table.item(thickness_row, value_col)
        cur_th = cur_it.text().strip() if cur_it else ""
        new_th = cladding_thickness_default_if_needed(
            table, type_field_name, v, cur_th
        )
        if new_th:
            _set(thickness_row, new_th)

    switch_name = "是否添加覆层" if not prefix else f"{prefix}是否添加覆层"
    update_cladding_groove_depth_visibility(table, param_col, value_col, control_field=switch_name)


QIUGUANXING_FENGTOU_ELEMENT_NAME = "球冠形封头"
_CLADDING_PLATE_TYPES = frozenset({"钢板", "板材"})
_CLADDING_WELD_TYPES = frozenset({"焊材"})
_QIUGUAN_SIDED_CLADDING_TYPE_FIELDS = ("管程侧覆层材料类型", "壳程侧覆层材料类型")
_QIUGUAN_OPPOSITE_CLADDING = {
    "管程侧覆层材料类型": ("壳程侧是否添加覆层", "壳程侧覆层材料类型"),
    "壳程侧覆层材料类型": ("管程侧是否添加覆层", "管程侧覆层材料类型"),
}


def _is_qiuguanxing_fengtou_element(element_name: str) -> bool:
    return (element_name or "").strip() == QIUGUANXING_FENGTOU_ELEMENT_NAME


def _filter_sided_cladding_type_options(all_options, opposite_type: str, opposite_covering_on: bool):
    """球冠形封头：对侧覆层=是且材料类型有值时，本侧材料类型与对侧互斥。"""
    opts = [o for o in dict.fromkeys([str(x).strip() for x in (all_options or [])]) if o]
    if not opposite_covering_on:
        return opts
    opp = (opposite_type or "").strip()
    if not opp:
        return opts
    if opp in _CLADDING_PLATE_TYPES:
        return [o for o in opts if o in _CLADDING_WELD_TYPES]
    if opp in _CLADDING_WELD_TYPES:
        return [o for o in opts if o in _CLADDING_PLATE_TYPES]
    return opts


def _sided_cladding_switch_on(table, param_col, value_col, type_field_name: str) -> bool:
    prefix = "管程侧" if type_field_name.startswith("管程侧") else (
        "壳程侧" if type_field_name.startswith("壳程侧") else ""
    )
    if not prefix:
        return False
    r_sw = find_row_by_param_name(table, f"{prefix}是否添加覆层", param_col)
    if r_sw is None:
        return False
    it_sw = table.item(r_sw, value_col)
    return bool(it_sw and it_sw.text().strip() == "是")


def refresh_qiuguan_sided_cladding_type_options(table, param_col: int, value_col: int):
    """
    球冠形封头：管/壳覆层材料类型互斥。
    对侧覆层=是且选了钢板/板材 → 本侧仅焊材；选了焊材 → 本侧仅钢板/板材；
    对侧类型清空或覆层关 → 本侧恢复参数表全量候选。
    """
    ele = getattr(table, "_element_name", "") or ""
    if not _is_qiuguanxing_fengtou_element(ele):
        return

    from PyQt5.QtCore import QSignalBlocker

    def _cell_text(row):
        if row is None:
            return ""
        w = table.cellWidget(row, value_col)
        if isinstance(w, QComboBox):
            return w.currentText().strip()
        it = table.item(row, value_col)
        return (it.text().strip() if it else "")

    try:
        from modules.cailiaodingyi.funcs.funcs_pdf_input import get_options_for_param
    except Exception:
        get_options_for_param = None

    for type_field in _QIUGUAN_SIDED_CLADDING_TYPE_FIELDS:
        r_type = find_row_by_param_name(table, type_field, param_col)
        if r_type is None:
            continue

        opp_sw_name, opp_type_field = _QIUGUAN_OPPOSITE_CLADDING[type_field]
        r_opp_sw = find_row_by_param_name(table, opp_sw_name, param_col)
        r_opp_type = find_row_by_param_name(table, opp_type_field, param_col)
        opp_covering_on = (_cell_text(r_opp_sw) == "是") if r_opp_sw is not None else False
        opp_type = _cell_text(r_opp_type)

        all_opts = []
        if get_options_for_param:
            try:
                all_opts = get_options_for_param(type_field) or []
            except Exception:
                all_opts = []
        if not all_opts:
            all_opts = ["钢板", "焊材"]

        filtered = _filter_sided_cladding_type_options(all_opts, opp_type, opp_covering_on)
        existing = table.itemDelegateForRow(r_type)
        old_opts = []
        if isinstance(existing, ComboDelegate):
            old_opts = [o for o in dict.fromkeys([str(x).strip() for x in (existing.options or [])]) if o]
        if old_opts != filtered:
            table.setItemDelegateForRow(r_type, ComboDelegate(filtered, table))

        cur = _cell_text(r_type)
        if cur and filtered and cur not in filtered:
            with QSignalBlocker(table):
                it = table.item(r_type, value_col)
                if it is None:
                    it = QTableWidgetItem("")
                    it.setTextAlignment(Qt.AlignCenter)
                    table.setItem(r_type, value_col, it)
                it.setText("")
            if _sided_cladding_switch_on(table, param_col, value_col, type_field):
                _apply_cladding_type_logic(table, param_col, value_col, type_field, "")


def defer_qiuguan_sided_cladding_type_refresh(table, param_col: int, value_col: int):
    """等下拉提交并关闭编辑器后再刷新 delegate，避免打断 ComboDelegate 写回。"""
    if not _is_qiuguanxing_fengtou_element(getattr(table, "_element_name", "") or ""):
        return
    QTimer.singleShot(
        0,
        lambda: refresh_qiuguan_sided_cladding_type_options(table, param_col, value_col),
    )


# 锥壳：偏心锥壳与筒体夹角 α1 上限依赖条件输入「设计数据表」中设计压力*的壳程列符号
ZHUIKE_ELEMENT_NAME = "锥壳"
ZHUIKE_PARAM_ALPHA1 = "偏心锥壳与筒体间夹角大值 α1"
ZHUIKE_PARAM_ALPHA2 = "偏心锥壳与筒体间夹角小值 α2"

YANBAN_ELEMENT_NAME = "堰板"
YANBAN_PARAM_HEIGHT_H = "堰板高度h"

GUANXIANG_PINGGAI_ELEMENT_NAME = "管箱平盖"
SLOT_DEPTH_PARAM_NAME = "隔板槽深度"


def _is_guanxiang_pinggai_element(element_name: str) -> bool:
    """管箱平盖及其前后端命名（如 AEM 的「前端管箱平盖」「后端管箱平盖」）；兼容容器别名「平盖」。"""
    n = (element_name or "").strip()
    if not n:
        return False
    if resolve_to_standard_name(n) == GUANXIANG_PINGGAI_ELEMENT_NAME:
        return True
    if n.startswith("前端"):
        n = n[2:]
    elif n.startswith("后端"):
        n = n[2:]
    return resolve_to_standard_name(n) == GUANXIANG_PINGGAI_ELEMENT_NAME


def _is_buguan_tube_pass_count_one(product_id) -> bool:
    """布管参数表管程程数为 1 时，管箱平盖隔板槽深度在元件定义界面只读置灰（写库由管束模块负责）。"""
    if not product_id:
        return False
    try:
        raw = query_buguan_param_value(product_id, "管程程数")
        if raw is None:
            return False
        s = str(raw).strip()
        if s == "1":
            return True
        return int(float(s)) == 1
    except Exception:
        return False


def _parse_shell_design_pressure_mpa(product_id) -> Optional[float]:
    """产品设计活动表_设计数据表：参数名称「设计压力*」的壳程数值；仅供锥壳 α1 规则用。"""
    if not product_id:
        return None
    conn = get_connection(**db_config_1)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT 壳程数值 FROM 产品设计活动表_设计数据表
                WHERE 产品ID = %s AND 参数名称 = %s
                LIMIT 1
                """,
                (product_id, "设计压力*"),
            )
            row = cur.fetchone()
            if not row:
                return None
            v = row.get("壳程数值")
            if v is None:
                return None
            s = str(v).strip()
            if s == "":
                return None
            s = s.replace("，", ",")
            m = re.search(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", s)
            if not m:
                return None
            return float(m.group(0))
    except Exception as e:
        print(f"[锥壳α1] 读取壳程设计压力失败: {e}")
        return None
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _zhuike_alpha1_max_deg(product_id) -> float:
    """壳程设计压力为正或未填→内压上限45°；为负→外压上限60°；为0按内压。"""
    p = _parse_shell_design_pressure_mpa(product_id)
    if p is None:
        return 45.0
    if p > 0:
        return 45.0
    if p < 0:
        return 60.0
    return 45.0


def _setup_gasket_combo_row(
    table, row, value_col, options, new_value=None, *, force_write=False, readonly_if_empty=False
):
    """为垫片下拉字段安装 ComboDelegate，并按需写入默认值。

    readonly_if_empty=True 时（金属/填充材料）：定义表无候选则显示「-」且不可编辑。
    """
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QTableWidgetItem

    if row is None:
        return
    opts = [str(o).strip() for o in (options or []) if str(o).strip()]
    it = table.item(row, value_col)
    if it is None:
        it = QTableWidgetItem("")
        table.setItem(row, value_col, it)
    it.setTextAlignment(Qt.AlignCenter)
    table.setItemDelegateForRow(row, None)

    if not opts:
        if readonly_if_empty:
            it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            it.setText("-")
        else:
            it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
            if force_write:
                it.setText("")
        return

    it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
    table.setItemDelegateForRow(row, ComboDelegate(opts, table))
    if force_write:
        it.setText(str(new_value if new_value is not None else opts[0]))
    elif new_value is not None:
        cur = (it.text() or "").strip()
        if (not cur) or (cur not in opts):
            pick = new_value if new_value in opts else opts[0]
            it.setText(str(pick))


def apply_paramname_combobox(table: QTableWidget, param_col: int, value_col: int, viewer_instance):
    """
    最终版：
      - 普通下拉：使用现有 ComboDelegate(options)
      - 材料四字段：install_material_delegate_linkage() 统一安装代理 + 建立联动
      - 数值字段：QLineEdit + 校验（含腐蚀裕量自动带入）
      - 覆层开关：使用 ComboDelegate(['是','否']) + itemChanged 联动/写库/刷新
      - 其它元件的“显隐联动”：evaluate_visibility_rules_from_db()（查库+计算封装）
    """
    # ===== 必要导入 =====
    from PyQt5.QtCore import Qt, QEvent, QTimer
    from PyQt5.QtWidgets import (
        QStyledItemDelegate, QLineEdit, QTableWidgetItem, QAbstractItemView
    )

    try:
        table._viewer_instance = viewer_instance
    except Exception:
        pass

    try:
        import modules.chanpinguanli.bianl as _bianl_ro_lm
        readonly_local_missing = bool(getattr(_bianl_ro_lm, "product_local_files_missing_readonly", False))
    except Exception:
        readonly_local_missing = False

    # ===== 常量集合 =====
    MATERIAL_FIELDS = {
        "材料类型", "材料牌号", "材料标准", "供货状态",
        "垫板材料类型", "垫板材料牌号", "垫板材料标准", "垫板材料供货状态",
        "波纹管材料类型", "波纹管材料牌号", "波纹管材料标准", "波纹管管坯供货状态",
    }
    COVERING_SWITCH_GLOBAL = {"是否添加覆层"}
    COVERING_SWITCH_SIDED  = {"管程侧是否添加覆层", "壳程侧是否添加覆层"}
    CLADDING_TYPE_FIELDS = {"覆层材料类型", "管程侧覆层材料类型", "壳程侧覆层材料类型"}
    READONLY_PARAMS = {"元件名称", "零件名称"}   # 这里把“零件名称”也列为只读
    SYNC_THICK_PARAMS = {"内折流板厚度", "异形折流板厚度", "弓形折流板厚度", "支持板厚度"}

    # ===== 统一的来源/签名角色 =====
    ROLE_SRC = Qt.UserRole          # "auto"/"manual"
    ROLE_SIG = Qt.UserRole + 1      # “驱动签名”：名称|标准|型式
    AUTO_TAG = "auto"
    MANUAL_TAG = "manual"
    WEAK_VALS = {"", "程序推荐"}     # 可被自动覆盖的弱值
    DIM_PARAMS = {"垫片名义外径D2n","垫片名义内径D1n","环内径d1","垫片外径D","垫片内径d","外径D","内径d","d1"}

    # ---------- 工具：安全获取当前元件名称 ----------
    def _current_element_name() -> str:
        name = ""
        try:
            ced = getattr(viewer_instance, "clicked_element_data", None) or {}
            # ① 先从 clicked_element_data 里拿
            for key in ("元件名称", "零件名称"):
                if key in ced and str(ced.get(key) or "").strip():
                    name = str(ced.get(key)).strip()
                    break
            # ② 拿不到就从表里读“元件名称/零件名称”的值列
            if not name:
                for key in ("元件名称", "零件名称"):
                    r = find_row_by_param_name(table, key, param_col)
                    if r is not None:
                        itv = table.item(r, value_col)
                        txt = (itv.text() if itv else "") if itv else ""
                        if txt and str(txt).strip():
                            name = str(txt).strip()
                            break
        except Exception as e:
            print(f"[显隐规则] 元件名获取异常: {e}")
        if not name:
            print("[显隐规则] 未获取到元件名称（规则将不生效）")
        return resolve_to_standard_name(name) if name else name

    try:
        setattr(table, "_element_name", _current_element_name())
    except Exception:
        pass

    # == 当前垫片签名 ==
    def _current_gasket_signature() -> str:
        """返回当前上下文的垫片驱动签名：名称|标准|型式|公称压力PN（名称缺失时用元件名）"""
        try:
            ele_name = _current_element_name() or ""
            def _val(param):
                r = find_row_by_param_name(table, param, param_col)
                it = table.item(r, value_col) if r is not None else None
                return (it.text() if it else "").strip()
            gasket_name     = _val("垫片名称") or ele_name
            gasket_standard = _val("垫片标准")
            gasket_type     = _val("垫片型式") or _val("垫片类型")
            nominal_pressure = _val("公称压力PN")
            return f"{gasket_name}|{gasket_standard}|{gasket_type}|{nominal_pressure}"
        except Exception:
            return ""

    # == 行级锁容器 & 上次签名缓存 ==
    if not hasattr(table, "_gasket_user_lock"):
        table._gasket_user_lock = {}   # {参数名: 签名}
    if not hasattr(table, "_gasket_last_sig"):
        table._gasket_last_sig = ""

    # ---------- 数值代理 ----------
    class NumericDelegate(QStyledItemDelegate):
        def __init__(self, rule: str, pname_for_tip: str, minmax=None, allowed_texts=None):
            super().__init__(table)
            self.rule = rule
            self.pname = pname_for_tip
            self.minmax = minmax or (None, None, True, True)
            self.allowed_texts = set(allowed_texts or [])

        def createEditor(self, parent, option, index):
            le = QLineEdit(parent)
            le.setAlignment(Qt.AlignCenter)
            le.setAutoFillBackground(True)
            le.setStyleSheet("""
                QLineEdit{
                    border:none;
                    background:palette(base);
                    font-size:9pt;
                    font-family:"Microsoft YaHei";
                    padding-left:2px;
                }
            """)
            le.editingFinished.connect(lambda: self.commitData.emit(le))
            le.returnPressed.connect(lambda: (self.commitData.emit(le),
                                              self.closeEditor.emit(le, QStyledItemDelegate.NoHint)))
            le.installEventFilter(self)
            return le

        def eventFilter(self, editor, ev):
            if isinstance(editor, QLineEdit) and ev.type() == QEvent.FocusOut:
                try:
                    self.commitData.emit(editor)
                except Exception:
                    pass
            return super().eventFilter(editor, ev)

        def setEditorData(self, editor, index):
            editor.setText(index.data() or "")
            editor.selectAll()

        def updateEditorGeometry(self, editor, option, index):
            editor.setGeometry(option.rect)

        def setModelData(self, editor, model, index):
            tip = getattr(viewer_instance, "line_tip", None)
            txt = (editor.text() or "").strip()

            def show_tip(msg: str):
                if not tip: return
                tip.setStyleSheet("color:red;")
                tip.setText(msg)
                QTimer.singleShot(0, lambda: (tip.setStyleSheet("color:red;"), tip.setText(msg)))
                QTimer.singleShot(50, lambda: (tip.setStyleSheet("color:red;"), tip.setText(msg)))

            def clear_tip():
                if tip: tip.setText("")

            if txt == "":
                model.setData(index, "")
                clear_tip()
                return

            #11.28修改 NEN、BEM、AEM 管程侧分程隔板槽深度范围是>=4,=0
            # 注意：必须在检查allowed_texts之前处理，因为"0"在allowed_texts中会提前return
            pf = getattr(viewer_instance, "product_form", "") or ""
            if self.pname == "管程侧分程隔板槽深度" and pf in ("NEN", "BEM","AEM"):
                try:
                    if float(txt) == 0.0:
                        clear_tip()
                        model.setData(index, "0")
                        # 当管程侧分程隔板槽深度为0时，自动将管程分程隔板槽宽设置为0
                        # 先尝试精确匹配，如果找不到再尝试模糊匹配
                        r_width = find_row_by_param_name(table, "管程分程隔板槽宽", param_col)
                        if r_width is None:
                            r_width = find_row_by_param_name(table, "管程分程隔板槽宽", param_col, fuzzy=True)
                        if r_width is not None:
                            table.blockSignals(True)
                            try:
                                # 确保UI也更新
                                it_width = table.item(r_width, value_col)
                                if it_width is None:
                                    it_width = QTableWidgetItem("0")
                                    it_width.setTextAlignment(Qt.AlignCenter)
                                    it_width.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
                                    table.setItem(r_width, value_col, it_width)
                                else:
                                    it_width.setText("0")
                                # 通过model设置值以确保数据同步
                                table_model = table.model()
                                if table_model:
                                    width_index = table_model.index(r_width, value_col)
                                    if width_index.isValid():
                                        table_model.setData(width_index, "0")
                            finally:
                                table.blockSignals(False)
                        else:
                            print(f"[管程侧分程隔板槽深度] 未找到参数'管程分程隔板槽宽'，当前产品型式: {pf}")
                        return
                except Exception as e:
                    print(f"[管程侧分程隔板槽深度] 设置槽宽失败: {e}")
                    import traceback
                    traceback.print_exc()
                    pass
            
            # 当壳程侧分程隔板槽深度为0时，自动将壳程分程隔板槽宽设置为0
            if self.pname == "壳程侧分程隔板槽深度" and pf in ("NEN", "BEM", "AEM", "AEU", "AES", "BEU", "BES", "AKU", "BKU"):
                try:
                    if float(txt) == 0.0:
                        clear_tip()
                        model.setData(index, "0")
                        # 当壳程侧分程隔板槽深度为0时，自动将壳程分程隔板槽宽设置为0
                        # 先尝试精确匹配，如果找不到再尝试模糊匹配
                        r_width = find_row_by_param_name(table, "壳程分程隔板槽宽", param_col)
                        if r_width is None:
                            r_width = find_row_by_param_name(table, "壳程分程隔板槽宽", param_col, fuzzy=True)
                        if r_width is not None:
                            table.blockSignals(True)
                            try:
                                # 确保UI也更新
                                it_width = table.item(r_width, value_col)
                                if it_width is None:
                                    it_width = QTableWidgetItem("0")
                                    it_width.setTextAlignment(Qt.AlignCenter)
                                    it_width.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
                                    table.setItem(r_width, value_col, it_width)
                                else:
                                    it_width.setText("0")
                                # 通过model设置值以确保数据同步
                                table_model = table.model()
                                if table_model:
                                    width_index = table_model.index(r_width, value_col)
                                    if width_index.isValid():
                                        table_model.setData(width_index, "0")
                            finally:
                                table.blockSignals(False)
                        else:
                            print(f"[壳程侧分程隔板槽深度] 未找到参数'壳程分程隔板槽宽'，当前产品型式: {pf}")
                        return
                except Exception as e:
                    print(f"[壳程侧分程隔板槽深度] 设置槽宽失败: {e}")
                    import traceback
                    traceback.print_exc()
                    pass

            # ✅ 放行允许字面值（必须在特殊处理之后检查）
            if txt in self.allowed_texts:
                clear_tip()
                model.setData(index, txt)
                return

            # 锥壳 α1：校验前按当前产品重新读取壳程设计压力，上限随内压(45°)/外压(60°)变化
            if self.pname == ZHUIKE_PARAM_ALPHA1:
                try:
                    if (getattr(table, "_element_name", "") or _current_element_name()) == ZHUIKE_ELEMENT_NAME:
                        pid = getattr(viewer_instance, "product_id", None)
                        hi = _zhuike_alpha1_max_deg(pid)
                        self.minmax = (0.0, hi, True, True)
                except Exception:
                    pass

            # 堰板高度 h：0≤h≤壳程公称直径 a（mm）；无 a 时仅校验 h≥0
            if self.pname == YANBAN_PARAM_HEIGHT_H:
                try:
                    if (getattr(table, "_element_name", "") or _current_element_name()) == YANBAN_ELEMENT_NAME:
                        pid = getattr(viewer_instance, "product_id", None)
                        a = get_shell_nominal_diameter_mm(pid)
                        self.minmax = (
                            (0.0, a, True, True) if a is not None else (0.0, None, True, True)
                        )
                        if self.rule != "range":
                            self.rule = "range"
                except Exception:
                    pass

            try:
                val = float(txt)
                ok = True
                limit_msg = "有效数值"
                if self.rule == "gt0":
                    ok = (val > 0);
                    limit_msg = "大于 0"
                elif self.rule == "ge0":
                    ok = (val >= 0);
                    limit_msg = "大于等于 0"
                elif self.rule == "range":
                    lo, hi, lo_inc, hi_inc = self.minmax;
                    parts = []
                    if lo is not None:
                        ok = ok and (val >= lo if lo_inc else val > lo);
                        parts.append(("≥" if lo_inc else ">") + str(lo))
                    if hi is not None:
                        ok = ok and (val <= hi if hi_inc else val < hi);
                        parts.append(("≤" if hi_inc else "<") + str(hi))
                    limit_msg = " 且 ".join(parts) if parts else "有效范围"

                # 🚩 特殊处理：滑道与竖直中心线夹角
                if self.pname == "滑道与竖直中心线夹角":
                    if val < 15 or val > 25:
                        # 不直接弹窗，交给 on_confirm_param_update 去处理
                        model.setData(index, txt)
                        table._angle_needs_confirm = (index.row(), index.column())
                        return

                if not ok:
                    extra = f"，或输入：{'、'.join(sorted(self.allowed_texts))}" if self.allowed_texts else ""
                    show_tip(f"第 {index.row() + 1} 行参数'{self.pname}'的值应为{limit_msg}的数字{extra}！")
                    model.setData(index, "")
                    return

                clear_tip()
                model.setData(index, txt)
            except Exception:
                extra = f"，或输入：{'、'.join(sorted(self.allowed_texts))}" if self.allowed_texts else ""
                show_tip(f"第 {index.row() + 1} 行参数'{self.pname}'的值应为数字{extra}！")
                model.setData(index, "")

    def _prefix_from(name: str) -> str:
        return "管程侧" if name.startswith("管程侧") else ("壳程侧" if name.startswith("壳程侧") else "")

    def _is_covering_enabled_for(field_name: str) -> bool:
        prefix = _prefix_from(field_name)
        switch = f"{prefix}是否添加覆层" if prefix else "是否添加覆层"
        r_sw = find_row_by_param_name(table, switch, param_col)
        if r_sw is None: return False
        it_sw = table.item(r_sw, value_col)
        return bool(it_sw and it_sw.text().strip() == "是")

    # ---------- 锻件级别显隐：仅当材料类型=钢锻件时显示 ----------
    def _apply_forging_visibility_local():
        try:
            r_mat_type = find_row_by_param_name(table, "材料类型", param_col)
            r_forging = find_row_by_param_name(table, "锻件级别", param_col)
            if r_forging is None:
                return
            mat_txt = ""
            if r_mat_type is not None:
                it = table.item(r_mat_type, value_col)
                mat_txt = (it.text() if it else "").strip()
            show = (mat_txt == "钢锻件")
            table.setRowHidden(r_forging, not show)
        except Exception as e:
            print(f"[锻件级别显隐] 处理失败：{e}")

    def _apply_surface_treatment_visibility_local():
        try:
            r_mat_type = find_row_by_param_name(table, "材料类型", param_col)
            r_treat = find_row_by_param_name(table, "表面处理工艺", param_col)
            if r_treat is None:
                return
            mat_txt = ""
            if r_mat_type is not None:
                it = table.item(r_mat_type, value_col)
                mat_txt = (it.text() if it else "").strip()
            control_surface_treatment_visibility(table, mat_txt, param_col, value_col)
        except Exception as e:
            print(f"[表面处理显隐] 处理失败：{e}")

    # 可能会用到的外部数据
    try:
        param_names = set(get_all_param_name() or [])
    except Exception:
        param_names = set()
    gt0_params, ge0_params, range_params, allowed_map = get_numeric_rules()
    if DEBUG_VERBOSE_DEFINE_UI:
        print("[rules] gt0:", len(gt0_params), " ge0:", len(ge0_params),
              " range:", len(range_params), " allowed_map:", len(allowed_map))


    # 1) 单击进入编辑（本地未恢复时禁止，否则 _edit_on_click 会强制 table.edit 打开下拉）
    if readonly_local_missing:
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    else:
        table.setEditTriggers(QAbstractItemView.SelectedClicked)

    # 2) 清理 value 列 cellWidget
    for r in range(table.rowCount()):
        if table.cellWidget(r, value_col):
            table.setCellWidget(r, value_col, None)

    # 简化的小工具
    def ensure_editable_item(r, c, txt=""):
        it = table.item(r, c)
        if it is None:
            it = QTableWidgetItem(txt); table.setItem(r, c, it)
        it.setTextAlignment(Qt.AlignCenter)
        it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
        return it
    def ensure_readonly_item(r, c, txt=""):
        it = table.item(r, c)
        if it is None:
            it = QTableWidgetItem(txt); table.setItem(r, c, it)
        it.setTextAlignment(Qt.AlignCenter)
        it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
        return it

    def _style_readonly_gray_row(row_idx: int) -> None:
        gray = QBrush(QColor(236, 236, 236))
        dim = QColor(110, 110, 110)
        for c in range(table.columnCount()):
            itc = table.item(row_idx, c)
            if itc is None:
                continue
            itc.setBackground(gray)
            try:
                itc.setForeground(dim)
            except Exception:
                pass

    def _apply_slot_depth_locked_by_tube_pass_one() -> bool:
        """管程程数=1：隔板槽深度只读置灰，显示库中已有值（管束模块负责写 0，此处不写库）。"""
        pid = getattr(viewer_instance, "product_id", None)
        ele = getattr(table, "_element_name", "") or _current_element_name()
        if not _is_guanxiang_pinggai_element(ele) or not _is_buguan_tube_pass_count_one(pid):
            return False
        r_slot = find_row_by_param_name(table, SLOT_DEPTH_PARAM_NAME, param_col)
        if r_slot is None:
            return False
        itv = table.item(r_slot, value_col)
        cur_text = (itv.text().strip() if itv else "") or "0"
        table.setItemDelegateForRow(r_slot, None)
        if table.cellWidget(r_slot, value_col):
            table.setCellWidget(r_slot, value_col, None)
        ensure_readonly_item(r_slot, value_col, cur_text)
        table.item(r_slot, value_col).setText(cur_text)
        _style_readonly_gray_row(r_slot)
        return True

    # 法兰密封面 → 密封面高度（仅 UI；两参同时存在时生效，不区分元件名）
    # 与产品规则一致：平 RF=3；突面 RF=2；FF=0；其余列出的凹凸榫槽/环连接=6（NB 与 HG 字面量均支持）。
    _FLANGESEAL_HEIGHT_THREE_MM = ("平密封面RF",)
    _FLANGESEAL_HEIGHT_TWO_MM = ("突面RF",)
    _FLANGESEAL_HEIGHT_ZERO_MM = ("全平面FF", "全平密封面FF")
    _FLANGESEAL_HEIGHT_SIX_MM = (
        "凸密封面M", "凹密封面FM", "榫密封面T", "槽密封面G",
        "凸面M", "凹面FM", "榫面T", "槽面G", "环连接面RJ", "环连接密封面RJ",
    )

    def _default_seal_height_mm_for_flange_seal_face(face: str) -> Optional[str]:
        f = (face or "").strip()
        if f in _FLANGESEAL_HEIGHT_THREE_MM:
            return "3"
        if f in _FLANGESEAL_HEIGHT_TWO_MM:
            return "2"
        if f in _FLANGESEAL_HEIGHT_ZERO_MM:
            return "0"
        if f in _FLANGESEAL_HEIGHT_SIX_MM:
            return "6"
        return None

    def _apply_flange_seal_face_to_seal_height_ui(*, only_if_height_empty: bool) -> None:
        try:
            r_face = find_row_by_param_name(table, "法兰密封面", param_col)
            r_h = find_row_by_param_name(table, "密封面高度", param_col)
            if r_face is None or r_h is None:
                return
            face_val = _cell_text(table, r_face, value_col)
            d = _default_seal_height_mm_for_flange_seal_face(face_val)
            if d is None:
                return
            if only_if_height_empty:
                cur_h = (table.item(r_h, value_col).text() if table.item(r_h, value_col) else "").strip()
                if cur_h:
                    return
            table.blockSignals(True)
            try:
                ensure_editable_item(r_h, value_col, "")
                table.item(r_h, value_col).setText(d)
                w = table.cellWidget(r_h, value_col)
                if isinstance(w, QLineEdit):
                    w.setText(d)
                elif isinstance(w, QComboBox):
                    i = w.findText(d)
                    if i >= 0:
                        w.setCurrentIndex(i)
                    elif w.isEditable():
                        w.setEditText(d)
                tm = table.model()
                if tm:
                    ix = tm.index(r_h, value_col)
                    if ix.isValid():
                        tm.setData(ix, d)
            finally:
                table.blockSignals(False)
        except Exception as ex:
            print(f"[法兰密封面→密封面高度] 处理失败: {ex}")

    # 3) 初次渲染：用总闸防误触发
    table._loading = True
    table.blockSignals(True)
    try:
        for row in range(table.rowCount()):
            pitem = table.item(row, param_col)
            pname = pitem.text().strip() if pitem else ""

            if pname == "滑道与竖直中心线夹角":
                cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                ensure_editable_item(row, value_col, cur_text)
                table.setItemDelegateForRow(row, NumericDelegate("range", pname, (15, 25, True, True)))
                continue

            if pname in READONLY_PARAMS:
                table.setItemDelegateForRow(row, None)
                if table.cellWidget(row, value_col): table.setCellWidget(row, value_col, None)
                cur = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                ensure_readonly_item(row, value_col, cur); continue

            if pname in MATERIAL_FIELDS:
                cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                ensure_editable_item(row, value_col, cur_text); continue

            _ele = getattr(table, "_element_name", "") or ""
            if _ele == ZHUIKE_ELEMENT_NAME:
                if pname == ZHUIKE_PARAM_ALPHA2:
                    pid = getattr(viewer_instance, "product_id", None)
                    ci = getattr(viewer_instance, "clicked_element_data", {}) or {}
                    eid = ci.get("元件ID", "")
                    cur_a2 = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                    if cur_a2 != "0" and pid and eid:
                        try:
                            update_element_para_data(pid, eid, pname, "0")
                        except Exception as ex:
                            print(f"[锥壳α2] 写库同步为0失败: {ex}")
                    table.setItemDelegateForRow(row, None)
                    if table.cellWidget(row, value_col):
                        table.setCellWidget(row, value_col, None)
                    ensure_readonly_item(row, value_col, "0")
                    gray = QBrush(QColor(236, 236, 236))
                    dim = QColor(110, 110, 110)
                    for c in range(table.columnCount()):
                        itc = table.item(row, c)
                        if itc is None:
                            continue
                        itc.setBackground(gray)
                        try:
                            itc.setForeground(dim)
                        except Exception:
                            pass
                    continue
                if pname == ZHUIKE_PARAM_ALPHA1:
                    cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                    ensure_editable_item(row, value_col, cur_text)
                    pid = getattr(viewer_instance, "product_id", None)
                    hi = _zhuike_alpha1_max_deg(pid)
                    allowed_texts_a1 = set(allowed_map.get(pname, set())) | {"程序推荐"}
                    table.setItemDelegateForRow(
                        row,
                        NumericDelegate("range", pname, (0.0, hi, True, True), allowed_texts=allowed_texts_a1),
                    )
                    continue

            if _ele == YANBAN_ELEMENT_NAME and pname == YANBAN_PARAM_HEIGHT_H:
                cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                ensure_editable_item(row, value_col, cur_text)
                pid = getattr(viewer_instance, "product_id", None)
                yanban_ctx = get_yanban_height_auto_fill_context(pid)
                a = yanban_ctx.get("shell_dn")
                if yanban_ctx.get("overflow"):
                    tip = getattr(viewer_instance, "line_tip", None)
                    if tip:
                        msg = "堰板高度超过壳体内径，请修改。"
                        tip.setStyleSheet("color:#FFA500;")
                        tip.setText(msg)
                        tip.setToolTip(msg)
                        tip.setStatusTip(msg)
                        # 与材料定义常用提示时长一致：显示约5秒后自动清空
                        QTimer.singleShot(
                            5000,
                            lambda t=tip, m=msg: t.setText("") if t.text() == m else None
                        )
                minmax_h = (0.0, a, True, True) if a is not None else (0.0, None, True, True)
                allowed_h = set(allowed_map.get(pname, set()))
                table.setItemDelegateForRow(
                    row, NumericDelegate("range", pname, minmax_h, allowed_texts=allowed_h)
                )
                continue

            if (
                pname == SLOT_DEPTH_PARAM_NAME
                and _is_guanxiang_pinggai_element(_ele)
                and _is_buguan_tube_pass_count_one(getattr(viewer_instance, "product_id", None))
            ):
                cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                if not cur_text:
                    cur_text = "0"
                table.setItemDelegateForRow(row, None)
                if table.cellWidget(row, value_col):
                    table.setCellWidget(row, value_col, None)
                ensure_readonly_item(row, value_col, cur_text)
                table.item(row, value_col).setText(cur_text)
                _style_readonly_gray_row(row)
                continue

            if (pname in gt0_params) or (pname in ge0_params) or (pname in range_params):
                vitem = table.item(row, value_col); cur_text = vitem.text().strip() if vitem else ""
                # 仅空值时从条件输入带入；已有值（含用户手改）不再被条件输入覆盖。
                # 条件输入侧改腐蚀裕量仍由 sync_design_params_to_element_params 主动同步。
                if pname in ["管程侧腐蚀裕量", "壳程侧腐蚀裕量"] and not cur_text:
                    try:
                        ct, cs = get_corrosion_allowance_from_db(viewer_instance.product_id)
                        element_id = viewer_instance.clicked_element_data.get("元件ID", "")
                        if pname == "管程侧腐蚀裕量" and ct is not None:
                            cur_text = str(ct); update_element_para_data(viewer_instance.product_id, element_id, pname, cur_text)
                        if pname == "壳程侧腐蚀裕量" and cs is not None:
                            cur_text = str(cs); update_element_para_data(viewer_instance.product_id, element_id, pname, cur_text)
                    except Exception as e:
                        print(f"[腐蚀裕量带入失败] {e}")
                ensure_editable_item(row, value_col, cur_text)
                if pname in gt0_params: rule, minmax = "gt0", None
                elif pname in ge0_params: rule, minmax = "ge0", None
                else: rule, minmax = "range", range_params.get(pname)
                allowed_texts_this_param = allowed_map.get(pname, set())
                #11.28修改 NEN、BEM、AEM 管程侧分程隔板槽深度范围是>=4,=0（与 setModelData 中联调槽宽的产品型式一致）
                pf = getattr(viewer_instance, "product_form", "") or ""
                if pname == "管程侧分程隔板槽深度" and pf in ("NEN", "BEM", "AEM"):
                    allowed_texts_this_param = set(allowed_texts_this_param) | {"0"}
                table.setItemDelegateForRow(row, NumericDelegate(rule, pname, minmax, allowed_texts=allowed_texts_this_param))
                continue

            if pname in COVERING_SWITCH_GLOBAL or pname in COVERING_SWITCH_SIDED:
                vitem = table.item(row, value_col); cur_text = "是" if (vitem and vitem.text().strip() == "是") else "否"
                ensure_editable_item(row, value_col, cur_text)
                table.setItemDelegateForRow(row, ComboDelegate(["是", "否"], table)); continue

            # 封头类型代号特殊处理：根据"是否以外径为基准*"联动
            if pname == "封头类型代号":
                try:
                    # 查询产品设计活动表_通用数据表中的"是否以外径为基准*"的值
                    product_id = getattr(viewer_instance, "product_id", None)
                    is_outer_base = None
                    if product_id:
                        from modules.cailiaodingyi.db_cnt import get_connection
                        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_1
                        conn = get_connection(**db_config_1)
                        try:
                            with conn.cursor() as cur:
                                sql = """
                                    SELECT 数值 
                                    FROM 产品设计活动表_通用数据表 
                                    WHERE 产品ID = %s AND 参数名称 = %s
                                """
                                cur.execute(sql, (product_id, "是否以外径为基准*"))
                                row_result = cur.fetchone()
                                if row_result and "数值" in row_result:
                                    is_outer_base = str(row_result["数值"]).strip()
                        finally:
                            conn.close()
                    
                    # 根据"是否以外径为基准*"的值，从封头类型代号联动参数表获取选项
                    options = []
                    if is_outer_base:
                        from modules.cailiaodingyi.db_cnt import get_connection
                        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_2
                        conn = get_connection(**db_config_2)
                        try:
                            with conn.cursor() as cur:
                                sql = """
                                    SELECT 联动选项 
                                    FROM 封头类型代号联动参数表 
                                    WHERE 主参数名称 = %s 
                                    AND 主参数值 = %s 
                                    AND 被联动参数名称 = %s
                                """
                                cur.execute(sql, ("是否以外径为基准*", is_outer_base, "封头类型代号"))
                                result = cur.fetchone()
                                if result and result.get("联动选项"):
                                    import json
                                    try:
                                        # 尝试解析JSON格式
                                        options = json.loads(result["联动选项"])
                                    except:
                                        # 如果不是JSON，尝试按分隔符分割
                                        import re
                                        options = re.split(r"[，、,;；\s]+", result["联动选项"])
                                        options = [o.strip() for o in options if o.strip()]
                        finally:
                            conn.close()
                    
                    # 如果从数据库获取不到选项，使用默认选项
                    if not options:
                        if is_outer_base == "是":
                            options = ["EHB（椭圆形封头）", "THB碟形封头", "球（缺）形封头Ⅰ", "球（缺）形封头Ⅱ", "球（缺）形封头Ⅲ"]
                        elif is_outer_base == "否":
                            options = ["EHA（椭圆形封头）", "THA碟形封头", "球（缺）形封头Ⅰ", "球（缺）形封头Ⅱ", "球（缺）形封头Ⅲ"]
                        else:
                            # 默认使用"否"的选项
                            options = ["EHA（椭圆形封头）", "THA碟形封头", "球（缺）形封头Ⅰ", "球（缺）形封头Ⅱ", "球（缺）形封头Ⅲ"]
                    
                    cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                    ensure_editable_item(row, value_col, cur_text)
                    
                    # 如果当前值为空，设置默认值为第一个选项
                    if not cur_text and options:
                        table.blockSignals(True)
                        try:
                            table.item(row, value_col).setText(options[0])
                        finally:
                            table.blockSignals(False)
                    
                    options = [o for o in dict.fromkeys([str(x).strip() for x in options]) if o != ""]
                    if options:
                        table.setItemDelegateForRow(row, ComboDelegate(options, table))
                    else:
                        table.setItemDelegateForRow(row, None)
                    continue
                except Exception as e:
                    print(f"[封头类型代号联动] 处理失败: {e}")
                    # 失败时继续使用普通下拉逻辑
            
            # 普通下拉
            options = []
            try:
                if pname in param_names: options = get_options_for_param(pname) or []
            except Exception: options = []
            cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
            ensure_editable_item(row, value_col, cur_text)
            options = [o for o in dict.fromkeys([str(x).strip() for x in options]) if o != ""]
            if options: table.setItemDelegateForRow(row, ComboDelegate(options, table))
            else:       table.setItemDelegateForRow(row, None)

        # 初次显隐
        try:
            ele_name = _current_element_name()
            if ele_name:
                effects = evaluate_visibility_rules_from_db(
                    ele_name, table=table, param_col=param_col, value_col=value_col, viewer_instance=viewer_instance
                )
                with FreezeUI(table):
                    for tgt_param, act in effects.items():
                        rr = find_row_by_param_name(table, tgt_param, param_col)
                        if rr is not None:
                            table.setRowHidden(rr, act == "HIDE")
        except Exception as e:
            print(f"[显隐规则-初次评估失败] {e}")

    finally:
        table.blockSignals(False)
        table._loading = False

    try:
        # 初始化垫片联动的“上次值/变化状态”，避免首次渲染被误判为变化
        def _v(name):
            rr = find_row_by_param_name(table, name, param_col)
            it0 = table.item(rr, value_col) if rr is not None else None
            return (it0.text() if it0 else "").strip()
        table._last_gasket_type = _v("垫片型式") or _v("垫片类型")
        table._last_gasket_standard = _v("垫片标准")
        table._last_nominal_pressure = _v("公称压力PN")
        table._gasket_type_changing = False
        table._gasket_standard_changing = False
        table._gasket_nominal_pressure_changing = False
        # 装配凸台高度→隔板槽深度：缓存初值，避免加载/装代理后误触发 itemChanged 用凸台高度覆盖库中槽深
        table._last_assembly_boss_height = _v("装配凸台高度")
    except Exception:
        pass

    try:
        pid = getattr(viewer_instance, "product_id", "")
        ci = getattr(viewer_instance, "clicked_element_data", {}) or {}
        ele_name = getattr(table, "_element_name", "") or (ci.get("元件名称", "") or ci.get("零件名称", ""))
        if pid and ele_name:
            from modules.cailiaodingyi.funcs.funcs_pdf_change import query_element_name_param_value
            std_db = (query_element_name_param_value(pid, ele_name, "垫片标准") or "").strip()
            if std_db == "非标垫片":
                table.blockSignals(True)
                try:
                    r_std = find_row_by_param_name(table, "垫片标准", param_col)
                    if r_std is not None:
                        ensure_editable_item(r_std, value_col)
                        table.item(r_std, value_col).setText("非标垫片")
                        table._last_gasket_standard = "非标垫片"
                    for nm in ("垫片名义内径D1n", "垫片名义外径D2n", "环内径d1"):
                        rr = find_row_by_param_name(table, nm, param_col)
                        if rr is not None:
                            val_db = query_element_name_param_value(pid, ele_name, nm)
                            ensure_editable_item(rr, value_col)
                            table.item(rr, value_col).setText("" if val_db is None else str(val_db).strip())
                finally:
                    table.blockSignals(False)
    except Exception:
        pass

    # 初次进入垫片页：安装垫片材料/金属材料/填充材料下拉（保留库中已有值）
    try:
        pid = getattr(viewer_instance, "product_id", "")
        ci = getattr(viewer_instance, "clicked_element_data", {}) or {}
        ele_name = getattr(table, "_element_name", "") or (ci.get("元件名称", "") or ci.get("零件名称", ""))
        if pid and ele_name and ("垫片" in ele_name):
            def _v_init(name):
                rr = find_row_by_param_name(table, name, param_col)
                it0 = table.item(rr, value_col) if rr is not None else None
                return (it0.text() if it0 else "").strip()

            gt = _v_init("垫片型式") or _v_init("垫片类型")
            gs = _v_init("垫片标准")
            gm = _v_init("垫片材料")
            if gs != "非标垫片" and (gt or gs or gm):
                props0 = query_gasket_material_options_by_type_std(gt, gs, gm)
                if props0:
                    table.blockSignals(True)
                    try:
                        r_mat = find_row_by_param_name(table, "垫片材料", param_col)
                        r_metal = find_row_by_param_name(table, "金属材料", param_col)
                        if r_metal is None:
                            r_metal = find_row_by_param_name(table, "金属材料名称", param_col)
                        r_filler = find_row_by_param_name(table, "填充材料", param_col)
                        if r_filler is None:
                            r_filler = find_row_by_param_name(table, "填充材料名称", param_col)
                        mats0 = props0.get("垫片材料候选") or []
                        if r_mat is not None and mats0:
                            _setup_gasket_combo_row(table, r_mat, value_col, mats0, force_write=False)
                        _setup_gasket_combo_row(
                            table, r_metal, value_col,
                            props0.get("金属材料候选") or [],
                            props0.get("金属材料"),
                            force_write=False,
                            readonly_if_empty=True,
                        )
                        _setup_gasket_combo_row(
                            table, r_filler, value_col,
                            props0.get("填充材料候选") or [],
                            props0.get("填充材料"),
                            force_write=False,
                            readonly_if_empty=True,
                        )
                    finally:
                        table.blockSignals(False)
    except Exception as e:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[垫片联动] 初次安装金属/填充下拉失败: {e}")

    _apply_forging_visibility_local()
    _apply_surface_treatment_visibility_local()
    _apply_flange_seal_face_to_seal_height_ui(only_if_height_empty=True)

    # 6.12覆层新增
    try:
        update_cladding_groove_depth_visibility(table, param_col, value_col)
    except Exception:
        pass

    # 初次进入：同步覆层级别/工艺/厚度联动（厚度仅类型变更或为空时写默认，保留库值/手改值）
    try:
        for switch_field, type_field in (
            ("是否添加覆层", "覆层材料类型"),
            ("管程侧是否添加覆层", "管程侧覆层材料类型"),
            ("壳程侧是否添加覆层", "壳程侧覆层材料类型"),
        ):
            r_sw = find_row_by_param_name(table, switch_field, param_col)
            r_ty = find_row_by_param_name(table, type_field, param_col)
            if r_sw is None or r_ty is None:
                continue
            it_sw = table.item(r_sw, value_col)
            if not (it_sw and it_sw.text().strip() == "是"):
                continue
            it_ty = table.item(r_ty, value_col)
            cur_type = (it_ty.text().strip() if it_ty else "")
            if cur_type:
                _apply_cladding_type_logic(table, param_col, value_col, type_field, cur_type)
    except Exception:
        pass

    try:
        refresh_qiuguan_sided_cladding_type_options(table, param_col, value_col)
    except Exception:
        pass

    # 4) itemChanged：覆层联动 + 写库 + 图片刷新 + 再评估显隐
    def _on_item_changed(item: QTableWidgetItem):
        # 总闸
        if getattr(table, "_loading", False):
            return

        if item.column() != value_col:
            return

        r = item.row()
        pitem = table.item(r, param_col)
        if not pitem:
            return
        pname = pitem.text().strip()
        val = (item.text() or "").strip()


        #12.12改垫片系数和比压力加的
        # === 通用小工具（在本回调早期定义，后续分支复用） ===
        def _val(param: str):
            rr = find_row_by_param_name(table, param, param_col)
            it0 = table.item(rr, value_col) if rr is not None else None
            return (it0.text() if it0 else "").strip()

        def _find_any(names):
            for nm in names:
                rr = find_row_by_param_name(table, nm, param_col)
                if rr is not None:
                    return rr
            return None

        def _ensure_editable(rr):
            if rr is None:
                return None
            itx = table.item(rr, value_col)
            if itx is None:
                itx = QTableWidgetItem("")
                table.setItem(rr, value_col, itx)
            itx.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
            itx.setTextAlignment(Qt.AlignCenter)
            return itx

        def _force_write(rr, v):
            if rr is None:
                return
            itx = _ensure_editable(rr)
            txt = "" if v in (None, "") else str(v)
            itx.setText(txt)
            itx.setData(ROLE_SRC, AUTO_TAG)
            itx.setData(ROLE_SIG, None)

        # === 手改 D2n/D1n/d1：标记 MANUAL + 写入锁；空/推荐 → AUTO + 解锁 ===
        if pname in DIM_PARAMS:
            cur_sig = _current_gasket_signature()
            table.blockSignals(True)
            try:
                if val and (val not in WEAK_VALS):
                    item.setData(ROLE_SRC, MANUAL_TAG)
                    item.setData(ROLE_SIG, cur_sig)
                    table._gasket_user_lock[pname] = cur_sig
                else:
                    item.setData(ROLE_SRC, AUTO_TAG)
                    item.setData(ROLE_SIG, None)
                    table._gasket_user_lock.pop(pname, None)
            finally:
                table.blockSignals(False)

            try:
                param_col_local = param_col
                value_col_local = value_col
                def _row(names):
                    for nm in names:
                        rr = find_row_by_param_name(table, nm, param_col_local)
                        if rr is not None:
                            return rr
                    return None
                r_outer = _row(["垫片名义外径D2n", "垫片外径D", "外径D", "垫片外径"]) 
                r_inner = _row(["垫片名义内径D1n", "垫片内径d", "内径d", "垫片内径"]) 
                v_outer = table.item(r_outer, value_col_local).text().strip() if (r_outer is not None and table.item(r_outer, value_col_local)) else ""
                v_inner = table.item(r_inner, value_col_local).text().strip() if (r_inner is not None and table.item(r_inner, value_col_local)) else ""
                if v_outer and v_inner and (v_outer not in WEAK_VALS) and (v_inner not in WEAK_VALS):
                    rr_nm = find_row_by_param_name(table, "垫片名称", param_col_local)
                    gasket_name_val = table.item(rr_nm, value_col_local).text().strip() if (rr_nm is not None and table.item(rr_nm, value_col_local)) else (_current_element_name() or "")
                    rr_type = find_row_by_param_name(table, "垫片型式", param_col_local)
                    rr_type2 = find_row_by_param_name(table, "垫片类型", param_col_local)
                    gasket_type_val = table.item(rr_type, value_col_local).text().strip() if (rr_type is not None and table.item(rr_type, value_col_local)) else (table.item(rr_type2, value_col_local).text().strip() if (rr_type2 is not None and table.item(rr_type2, value_col_local)) else "")
                    rr_pn = find_row_by_param_name(table, "公称压力PN", param_col_local)
                    pn_txt = table.item(rr_pn, value_col_local).text().strip() if (rr_pn is not None and table.item(rr_pn, value_col_local)) else ""
                    def _canon_pn_text(s):
                        ss = (s or "").strip()
                        ss = ss.replace("MPa", "").strip()
                        if ss.upper().startswith("PN"):
                            ss = ss[2:].strip()
                        import re
                        m = re.findall(r"[-\d.]+", ss)
                        return m[0] if m else ""
                    pn_norm = _canon_pn_text(pn_txt)
                    dn_val = get_dn_for_gasket(getattr(viewer_instance, "product_id", ""), gasket_name_val or "")
                    cs_code = map_gasket_name_code(gasket_name_val or "")
                    gp_code = map_gasket_type_code_from_db(gasket_type_val or "")
                    st_val = ""
                    try:
                        conn = get_connection(**db_config_2)
                        with conn.cursor() as cur:
                            sql = """
                            SELECT 标准号ST
                            FROM 垫片尺寸表
                            WHERE 公称直径DN=%s AND 压力等级PN=%s
                              AND 垫片名称CS LIKE %s AND 分类GP LIKE %s
                              AND CAST(外直径D AS DECIMAL)=CAST(%s AS DECIMAL)
                              AND CAST(内直径d AS DECIMAL)=CAST(%s AS DECIMAL)
                            LIMIT 1
                            """
                            cur.execute(sql, (dn_val, pn_norm, f"%{cs_code}%", f"%{gp_code}%", v_outer, v_inner))
                            row = cur.fetchone()
                            st_val = (row.get("标准号ST") or "").strip() if row else ""
                    finally:
                        try:
                            conn.close()
                        except Exception:
                            pass
                    target_standard = st_val if st_val else "非标垫片"
                    r_std = find_row_by_param_name(table, "垫片标准", param_col_local)
                    if r_std is not None:
                        it_std = table.item(r_std, value_col_local)
                        if it_std is None:
                            it_std = QTableWidgetItem("")
                            table.setItem(r_std, value_col_local, it_std)
                        table.blockSignals(True)
                        try:
                            it_std.setText(target_standard)
                            it_std.setData(ROLE_SRC, MANUAL_TAG)
                            it_std.setData(ROLE_SIG, cur_sig)
                        finally:
                            table.blockSignals(False)
            except Exception:
                pass

        # === 垫片材料变更：刷新 y/m、金属材料、填充材料，不动尺寸 ===
        if pname == "垫片材料":
            try:
                gasket_type     = _val("垫片型式") or _val("垫片类型")
                gasket_standard = _val("垫片标准")
                gasket_material = val

                # 查询当前材料对应的 y/m/金属/填充（类型+标准+材料优先）
                props = query_gasket_material_options_by_type_std(
                    gasket_type, gasket_standard, gasket_material
                )
                if (not props.get("垫片比压力y")) and (not props.get("垫片系数m")) and gasket_material:
                    # 兜底：仅按材料查
                    try:
                        from modules.cailiaodingyi.funcs.funcs_pdf_change import get_gasket_param_from_db
                        ym_only = get_gasket_param_from_db(gasket_material) or {}
                        if ym_only:
                            props["垫片比压力y"] = props.get("垫片比压力y") or ym_only.get("垫片比压力y")
                            props["垫片系数m"] = props.get("垫片系数m") or ym_only.get("垫片系数m")
                    except Exception:
                        pass

                row_y = _find_any(["垫片比压力y", "垫片比压y", "比压力y"])
                row_m = _find_any(["垫片系数m", "垫片系数M", "系数m"])
                row_metal = _find_any(["金属材料", "金属材料名称"])
                row_filler = _find_any(["填充材料", "填充材料名称"])

                # 垫片材料变更时强制覆盖 y/m 与金属/填充（不动尺寸/锁）
                _force_write(row_y, props.get("垫片比压力y"))
                _force_write(row_m, props.get("垫片系数m"))
                _setup_gasket_combo_row(
                    table, row_metal, value_col,
                    props.get("金属材料候选") or [],
                    props.get("金属材料"),
                    force_write=True,
                    readonly_if_empty=True,
                )
                _setup_gasket_combo_row(
                    table, row_filler, value_col,
                    props.get("填充材料候选") or [],
                    props.get("填充材料"),
                    force_write=True,
                    readonly_if_empty=True,
                )
            except Exception as e:
                print(f"[垫片材料联动] 刷新y/m/金属/填充失败: {e}")

        if pname == "公称压力PN":
            cur_sig = _current_gasket_signature()
            table.blockSignals(True)
            try:
                from PyQt5.QtWidgets import QAbstractItemView
                if table.state() != QAbstractItemView.EditingState:
                    return
                def _to_float_pn(s: str):
                    try:
                        ss = (s or "").strip()
                        ss = ss.replace("MPa", "").strip()
                        if ss.upper().startswith("PN"):
                            ss = ss[2:].strip()
                        import re
                        m = re.findall(r"[-\d.]+", ss)
                        num = m[0] if m else ""
                        return float(num) if num else None
                    except Exception:
                        return None

                gasket_name_val = ""
                try:
                    rr_nm = find_row_by_param_name(table, "垫片名称", param_col)
                    it_nm = table.item(rr_nm, value_col) if rr_nm is not None else None
                    gasket_name_val = (it_nm.text() if it_nm else "").strip() or (_current_element_name() or "")
                except Exception:
                    gasket_name_val = _current_element_name() or ""

                rec_pn = None
                try:
                    rec_pn = compute_pn_for_gasket(getattr(viewer_instance, "product_id", ""), gasket_name_val or "")
                except Exception:
                    rec_pn = None

                val_num = _to_float_pn(val)
                rec_num = None
                try:
                    rec_num = float(rec_pn) if rec_pn is not None else None
                except Exception:
                    rec_num = None

                tip = getattr(viewer_instance, "line_tip", None)

                if val_num is None:
                    if tip:
                        tip.setStyleSheet("color:red;")
                        tip.setText("公称压力PN需为数字")
                    item.setData(ROLE_SRC, AUTO_TAG)
                    item.setData(ROLE_SIG, None)
                    table.blockSignals(False)
                    return

                if rec_num is not None and not (val_num >= rec_num):
                    if tip:
                        tip.setStyleSheet("color:red;")
                        tip.setText(f"公称压力PN输入值应大于等于程序推荐值 {rec_num}")
                    try:
                        setattr(table, "_pn_validation_tip", f"公称压力PN输入值应大于等于程序推荐值 {rec_num}")
                    except Exception:
                        pass
                    table.blockSignals(True)
                    try:
                        item.setText(str(rec_num))
                        item.setData(ROLE_SRC, AUTO_TAG)
                        item.setData(ROLE_SIG, cur_sig)
                        try:
                            element_id = getattr(viewer_instance, "clicked_element_data", {}).get("元件ID", "")
                            clear_pn_user_input(getattr(viewer_instance, "product_id", ""), element_id)
                        except Exception:
                            pass
                    finally:
                        table.blockSignals(False)
                else:
                    if val and (val not in WEAK_VALS):
                        item.setData(ROLE_SRC, MANUAL_TAG)
                        item.setData(ROLE_SIG, cur_sig)
                        try:
                            element_id = getattr(viewer_instance, "clicked_element_data", {}).get("元件ID", "")
                            mark_pn_user_input(getattr(viewer_instance, "product_id", ""), element_id)
                        except Exception:
                            pass
                    else:
                        item.setData(ROLE_SRC, AUTO_TAG)
                        item.setData(ROLE_SIG, None)
                        try:
                            element_id = getattr(viewer_instance, "clicked_element_data", {}).get("元件ID", "")
                            clear_pn_user_input(getattr(viewer_instance, "product_id", ""), element_id)
                        except Exception:
                            pass
            finally:
                table.blockSignals(False)

        # === 其它联动 ===
        if pname == "材料类型":
            _apply_forging_visibility_local()
            _apply_surface_treatment_visibility_local()
            
        # === 支座参数同步：支座型式、支座标准、支座型号、鞍座高度 ===
        if pname in {"支座型式", "支座标准", "支座型号", "鞍座高度"}:
            try:
                sync_fixed_saddle_param_across_tabs(viewer_instance, pname, val)
            except Exception as e:
                print(f"[支座参数同步] 失败: {e}")

        # === 拉杆型式变化：更新定距管元件的定义状态 ===
        if pname == "拉杆型式":
            try:
                if val == "焊接拉杆":
                    # 焊接拉杆不需要定距管，将相关元件设为未定义
                    update_spacer_tube_status_to_undefined(viewer_instance.product_id)
                elif val == "螺纹拉杆":
                    # 螺纹拉杆需要定距管，将相关元件恢复为已定义
                    restore_spacer_tube_status_to_defined(viewer_instance.product_id)
            except Exception as e:
                print(f"[拉杆型式手动修改-定距管状态更新失败] {e}")

        if pname in CLADDING_TYPE_FIELDS:
            if not _is_covering_enabled_for(pname):
                pass
            else:
                with FreezeUI(table):
                    _apply_cladding_type_logic(table, param_col, value_col, pname, val)
            if pname in _QIUGUAN_SIDED_CLADDING_TYPE_FIELDS:
                defer_qiuguan_sided_cladding_type_refresh(table, param_col, value_col)

        # 是否添加覆层点击后直接写回库问题 10.31
        # if pname in COVERING_SWITCH_GLOBAL or pname in COVERING_SWITCH_SIDED:
        #     try:
        #         product_id = viewer_instance.product_id
        #         element_id = viewer_instance.clicked_element_data.get("元件ID", "")
        #         update_element_para_data(product_id, element_id, pname, val)
        #     except Exception as e:
        #         print(f"[写库失败] {pname}={val}: {e}")

        if pname in COVERING_SWITCH_GLOBAL:
            try:
                sel_ids = getattr(viewer_instance, "selected_element_ids", []) or []
                if len(sel_ids) <= 1:
                    handler = make_on_covering_changed(viewer_instance.clicked_element_data, viewer_instance, r, table=table)
                    handler(val)
                    handler2 = make_on_flange_face_changed(viewer_instance.clicked_element_data, viewer_instance, r)
                    handler2(val, pname)
                    handler3 = make_on_head_type_changed(viewer_instance.clicked_element_data, viewer_instance, r)
                    handler3(val, pname)
                    handler4 = make_on_fangchongban_face_changed(viewer_instance.clicked_element_data, viewer_instance, r)
                    handler4(val, pname)
                    handler5 = make_on_fenchenggeban_changed(viewer_instance.clicked_element_data, viewer_instance, r)
                    handler5(val, pname)
            except Exception:
                pass
            class _Fake:
                def __init__(self, t): self._t = t
                def currentText(self): return self._t
            with FreezeUI(table):
                toggle_covering_fields(table, _Fake(val), pname)
                if val == "是":
                    type_field = "覆层材料类型"
                    r_type = find_row_by_param_name(table, type_field, param_col)
                    if r_type is not None:
                        it_type = table.item(r_type, value_col)
                        cur_type = it_type.text().strip() if it_type else ""
                        _apply_cladding_type_logic(table, param_col, value_col, type_field, cur_type)
                    
                    # # ✅ 新增：当覆层开关为"是"时，自动带出"存在覆层时的焊接凹槽深度"的默认值
                    # groove_param_name = "存在覆层时的焊接凹槽深度"
                    # r_groove = find_row_by_param_name(table, groove_param_name, param_col)
                    # if r_groove is not None:
                    #     groove_item = table.item(r_groove, value_col)
                    #     if groove_item is None:
                    #         groove_item = ensure_editable_item(r_groove, value_col, "")
                    #     current_groove_val = groove_item.text().strip() if groove_item else ""
                    #     # 只有当前值为空时，才设置默认值（避免覆盖用户已输入的值）
                    #     if not current_groove_val:
                    #         # TODO: 请根据实际需求设置默认值，例如："3" 或其他数值
                    #         default_groove_value = "3"  # ⚠️ 请在此处填入实际的默认值
                    #         if default_groove_value:
                    #             table.blockSignals(True)
                    #             try:
                    #                 groove_item.setText(str(default_groove_value))
                    #             finally:
                    #                 table.blockSignals(False)

        # 这三个原来你用的是 `if pname in "法兰密封面"`（会按字符匹配），这里修正为相等判断
        if pname == "法兰密封面":
            try:
                sel_ids = getattr(viewer_instance, "selected_element_ids", []) or []
                if len(sel_ids) <= 1:
                    handler = make_on_flange_face_changed(viewer_instance.clicked_element_data, viewer_instance, r)
                    handler(val, pname)
            except Exception:
                pass
            _apply_flange_seal_face_to_seal_height_ui(only_if_height_empty=False)
        if pname == "封头类型代号":
            try:
                sel_ids = getattr(viewer_instance, "selected_element_ids", []) or []
                if len(sel_ids) <= 1:
                    handler = make_on_head_type_changed(viewer_instance.clicked_element_data, viewer_instance, r)
                    handler(val, pname)
            except Exception:
                pass
        if pname == "防冲板形式":
            try:
                sel_ids = getattr(viewer_instance, "selected_element_ids", []) or []
                if len(sel_ids) <= 1:
                    handler = make_on_fangchongban_face_changed(viewer_instance.clicked_element_data, viewer_instance, r)
                    handler(val, pname)
            except Exception:
                pass
        if pname == "排净孔型式":
            try:
                sel_ids = getattr(viewer_instance, "selected_element_ids", []) or []
                if len(sel_ids) <= 1:
                    handler = make_on_fenchenggeban_changed(viewer_instance.clicked_element_data, viewer_instance, r)
                    handler(val, pname)
            except Exception:
                pass
        if pname == "装置类型":
            try:
                sel_ids = getattr(viewer_instance, "selected_element_ids", []) or []
                if len(sel_ids) <= 1:
                    handler = make_on_jiedizhuangzhi_type_changed(viewer_instance.clicked_element_data, viewer_instance, r)
                    handler(val, pname)
            except Exception:
                pass
            # 装置类型切换后，按新零件（接地片/接地端子）刷新材料类型可选范围
            try:
                en = _element_name_for_material_linkage(viewer_instance, table, param_col, value_col)
                if en == "接地装置":
                    part = _part_names_for_material_type_filter(viewer_instance, table, param_col, value_col)
                    allowed = get_allowed_material_types(part) if part else None
                    r_type = _find_row_by_param(table, param_col, "材料类型")
                    if r_type >= 0 and allowed is not None:
                        it = table.item(r_type, value_col)
                        cur_t = (it.text() or "").strip() if it else ""
                        if cur_t and cur_t not in set(allowed):
                            table.blockSignals(True)
                            try:
                                for pname_clear in ("材料类型", "材料牌号", "材料标准", "供货状态"):
                                    rr = _find_row_by_param(table, param_col, pname_clear)
                                    if rr >= 0:
                                        iv = table.item(rr, value_col)
                                        if iv:
                                            iv.setText("")
                            finally:
                                table.blockSignals(False)
                    install_material_delegate_linkage(table, param_col, value_col, viewer_instance)
            except Exception:
                pass
        if pname in COVERING_SWITCH_SIDED:
            try:
                sel_ids = getattr(viewer_instance, "selected_element_ids", []) or []
                if len(sel_ids) <= 1:
                    refresh = make_on_fixed_tube_covering_changed_v2(
                        viewer_instance.clicked_element_data, viewer_instance, table, param_col, value_col
                    ); refresh()
            except Exception:
                pass
            class _Fake:
                def __init__(self, t): self._t = t
                def currentText(self): return self._t
            with FreezeUI(table):
                toggle_covering_fields(table, _Fake(val), pname)
                if val == "是":
                    prefix = "管程侧" if pname.startswith("管程侧") else "壳程侧"
                    type_field = f"{prefix}覆层材料类型"
                    r_type = find_row_by_param_name(table, type_field, param_col)
                    if r_type is not None:
                        it_type = table.item(r_type, value_col)
                        cur_type = it_type.text().strip() if it_type else ""
                        _apply_cladding_type_logic(table, param_col, value_col, type_field, cur_type)
                defer_qiuguan_sided_cladding_type_refresh(table, param_col, value_col)

        # ==== 折流/支持板厚度四项：任一改动 → 其它三项跟随 + 同步写库 ====
        try:
            if pname in SYNC_THICK_PARAMS:
                # 1) UI 同步：其它三个参数的值设为当前 val（避免递归：blockSignals）
                others = SYNC_THICK_PARAMS - {pname}
                table.blockSignals(True)
                try:
                    for tgt in others:
                        rr = find_row_by_param_name(table, tgt, param_col)
                        if rr is not None:
                            if table.item(rr, value_col) is None:
                                ensure_editable_item(rr, value_col, "")
                            table.item(rr, value_col).setText(val)
                finally:
                    table.blockSignals(False)

                # 2) DB 同步：四个参数统一写入（按 产品ID + 参数名称）
                try:
                    pid = getattr(viewer_instance, "product_id", None)
                    if pid:
                        sync_baffle_thickness_to_db(pid, SYNC_THICK_PARAMS, val)
                except Exception as ee:
                    print(f"[厚度同步写库失败] {ee}")
        except Exception as e:
            print(f"[厚度联动失败] {e}")

        # ==== 管板强度削弱系数μ → 联动刚度削弱系数η（仅UI，不写库） ====
        if pname.strip() == "管板强度削弱系数μ":
            try:
                r_eta = find_row_by_param_name(table, "管板刚度度削弱系数", param_col)
                if r_eta is not None:
                    if table.item(r_eta, value_col) is None:
                        ensure_editable_item(r_eta, value_col, "")
                    table.blockSignals(True)
                    try:
                        table.item(r_eta, value_col).setText(val)
                    finally:
                        table.blockSignals(False)
            except Exception as e:
                print(f"[联动失败] μ→η: {e}")

        # ==== 装配凸台高度 → 隔板槽深度（仅 UI：两参数同时存在时，装配凸台高度改为任意值后槽深与之一致） ====
        if pname == "装配凸台高度":
            if _is_buguan_tube_pass_count_one(getattr(viewer_instance, "product_id", None)):
                table._last_assembly_boss_height = val
                return
            try:
                last_boss = getattr(table, "_last_assembly_boss_height", None)
                if last_boss is not None and str(val).strip() == str(last_boss).strip():
                    return
                r_slot = find_row_by_param_name(table, "隔板槽深度", param_col)
                if r_slot is None:
                    r_slot = find_row_by_param_name(table, "隔板槽深度", param_col, fuzzy=True)
                if r_slot is not None:
                    if table.item(r_slot, value_col) is None:
                        ensure_editable_item(r_slot, value_col, "")
                    table.blockSignals(True)
                    try:
                        table.item(r_slot, value_col).setText(val)
                        w = table.cellWidget(r_slot, value_col)
                        if isinstance(w, QLineEdit):
                            w.setText(val)
                        elif isinstance(w, QComboBox):
                            i = w.findText(val)
                            if i >= 0:
                                w.setCurrentIndex(i)
                            elif w.isEditable():
                                w.setEditText(val)
                        tm = table.model()
                        if tm:
                            ix = tm.index(r_slot, value_col)
                            if ix.isValid():
                                tm.setData(ix, val)
                    finally:
                        table.blockSignals(False)
                table._last_assembly_boss_height = val
            except Exception as e:
                print(f"[装配凸台高度→隔板槽深度联动] {e}")

        # ==== 拉杆型式：根据换热管外径自动带入（对比“库中外径数值”，变了才覆盖；允许用户改） ====
        try:
            # 缓存：上次使用过的外径数值
            if not hasattr(table, "_tierod_od_last"):
                table._tierod_od_last = None

            r_tierod = find_row_by_param_name(table, "拉杆型式", param_col)
            if r_tierod is not None and getattr(viewer_instance, "product_id", None):
                # 直接从库里拿当前外径（不依赖本表是否触发了 itemChanged）
                od_txt = query_extra_param_value(viewer_instance.product_id, "换热管外径")

                import re
                s_num = "".join(re.findall(r"[-\d.]+", str(od_txt or "").strip()))
                od_val = float(s_num) if s_num else None

                # 只有当“库中外径数值”与缓存不同，才覆盖拉杆型式
                if od_val is not None and od_val != table._tierod_od_last:
                    target = "焊接拉杆" if od_val < 19.0 else "螺纹拉杆"

                    if table.item(r_tierod, value_col) is None:
                        it = QTableWidgetItem("")
                        it.setTextAlignment(Qt.AlignCenter)
                        it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
                        table.setItem(r_tierod, value_col, it)

                    table.blockSignals(True)
                    try:
                        table.item(r_tierod, value_col).setText(target)
                    finally:
                        table.blockSignals(False)

                    # 根据拉杆型式更新定距管元件的定义状态
                    try:
                        if target == "焊接拉杆":
                            # 焊接拉杆不需要定距管，将相关元件设为未定义
                            update_spacer_tube_status_to_undefined(viewer_instance.product_id)
                        elif target == "螺纹拉杆":
                            # 螺纹拉杆需要定距管，将相关元件恢复为已定义
                            restore_spacer_tube_status_to_defined(viewer_instance.product_id)
                    except Exception as e:
                        print(f"[定距管状态更新失败] {e}")

                    table._tierod_od_last = od_val  # 更新缓存
        except Exception as e:
            print(f"[拉杆型式自动带入] 失败：{e}")

        # ==== 换热管 / U形换热管：级别或外径变化 -> 查库回填/清空 ====
        try:
            ele_name = _current_element_name()
            if ele_name in {"换热管", "U形换热管"} and pname in {"管束级别", "换热管外径"}:
                # 读取当前“管束级别”“换热管外径”的值
                r_lvl = find_row_by_param_name(table, "管束级别", param_col)
                r_od = find_row_by_param_name(table, "换热管外径", param_col)
                if r_lvl is not None and r_od is not None:
                    it_lvl = table.item(r_lvl, value_col)
                    it_od = table.item(r_od, value_col)
                    lvl = (it_lvl.text() if it_lvl else "").strip()
                    od_txt = (it_od.text() if it_od else "").strip()
                    if lvl and od_txt:
                        try:
                            od_val = float(od_txt)
                        except:
                            od_val = None

                        if od_val is not None:
                            spec = query_tube_specs_by_level_and_od(lvl, od_val)

                            # 目标行
                            r_tol_od = find_row_by_param_name(table, "换热管外径允许偏差", param_col)
                            r_hole_d = find_row_by_param_name(table, "管孔直径", param_col)
                            r_tol_h = find_row_by_param_name(table, "管孔直径允许偏差", param_col)

                            def _ensure_cell(rr):
                                if rr is None: return
                                if not table.item(rr, value_col):
                                    ensure_editable_item(rr, value_col, "")

                            def _write_or_clear(rr, value: str):
                                if rr is None: return
                                _ensure_cell(rr)
                                table.item(rr, value_col).setText(value if value else "")

                            # —— 回填（命中写值；未命中清空）——
                            with FreezeUI(table):
                                _write_or_clear(r_tol_od, spec.get("换热管外径允许偏差", ""))
                                _write_or_clear(r_hole_d, spec.get("管孔直径") or "")
                                _write_or_clear(r_tol_h, spec.get("管孔直径允许偏差", ""))

                            # —— 同步写库（同样命中写值；未命中写空串）——
                            try:
                                product_id = viewer_instance.product_id
                                element_id = viewer_instance.clicked_element_data.get("元件ID", "")
                                update_element_para_data(product_id, element_id, "换热管外径允许偏差",
                                                         spec.get("换热管外径允许偏差", ""))
                                update_element_para_data(product_id, element_id, "管孔直径", spec.get("管孔直径") or "")
                                update_element_para_data(product_id, element_id, "管孔直径允许偏差",
                                                         spec.get("管孔直径允许偏差", ""))
                            except Exception as ee:
                                print(f"[写库失败-换热管联动] {ee}")

        except Exception as e:
            print(f"[换热管联动] 计算失败：{e}")

        # ==== 垫片：驱动变更 → 清锁 + 强制覆盖；未变更 → 保护手动值 ====
        try:
            ele_name = _current_element_name()
            gasket_triggers = {"垫片标准", "垫片类型", "垫片型式", "公称压力PN"}
            if ("垫片" in (ele_name or "")) and (pname in gasket_triggers):
                if getattr(table, "_loading", False):
                    return

                # —— 读三要素 —— #
                def _val(param):
                    rr = find_row_by_param_name(table, param, param_col)
                    it0 = table.item(rr, value_col) if rr is not None else None
                    return (it0.text() if it0 else "").strip()

                gasket_name     = _val("垫片名称") or ele_name
                gasket_standard = _val("垫片标准")
                gasket_type     = _val("垫片型式") or _val("垫片类型")
                nominal_pressure = _val("公称压力PN")
                cur_sig         = f"{gasket_name}|{gasket_standard}|{gasket_type}|{nominal_pressure}"

                driver_changed = (table._gasket_last_sig != cur_sig)

                # —— 查尺寸与材料 —— #
                spec  = resolve_gasket_dimensions(
                    product_id=viewer_instance.product_id,
                    gasket_name=gasket_name,
                    gasket_standard=gasket_standard,
                    gasket_type=gasket_type,
                    pn=_val("公称压力PN")
                )

                # —— 2) 查材料/y/m（按类型+标准+当前材料优先） ——
                props = query_gasket_material_options_by_type_std(
                    gasket_type,
                    gasket_standard,
                    _val("垫片材料"),
                )

                # 结果示例：{"垫片材料": "...", "垫片比压力y": "3.0", "垫片系数m": "1.0"} 或 {}

                # —— 工具：找行 / 置可编辑 / 写值 ——
                def _find_any(names):
                    for nm in names:
                        rr = find_row_by_param_name(table, nm, param_col)
                        if rr is not None:
                            return rr
                    return None

                row_D2n = _find_any(["垫片名义外径D2n", "垫片外径D", "外径D", "垫片外径"])
                row_D1n = _find_any(["垫片名义内径D1n", "垫片内径d", "内径d", "垫片内径"])
                row_d1 = _find_any(["环内径d1", "环内径", "d1"])

                row_mat = _find_any(["垫片材料"])
                row_y = _find_any(["垫片比压力y", "垫片比压y", "比压力y"])
                row_m = _find_any(["垫片系数m", "垫片系数M", "系数m"])
                row_metal = _find_any(["金属材料", "金属材料名称"])
                row_filler = _find_any(["填充材料", "填充材料名称"])

                def _ensure_editable(rr):
                    if rr is None: return
                    itx = table.item(rr, value_col)
                    if itx is None:
                        itx = QTableWidgetItem("")
                        table.setItem(rr, value_col, itx)
                    itx.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
                    itx.setTextAlignment(Qt.AlignCenter)

                def _pname_of_row(rr):
                    itp = table.item(rr, param_col)
                    return (itp.text().strip() if itp else "")

                def _clear_gasket_locks_for(params):
                    for nm in params:
                        table._gasket_user_lock.pop(nm, None)

                def _set_by_spec(rr, v, force=False):
                    if rr is None:
                        return
                    # 行级锁：仅在非强制 且 锁签名==当前签名 时拦截
                    tgt_name = _pname_of_row(rr)
                    if (not force):
                        locked_sig = table._gasket_user_lock.get(tgt_name)
                        if locked_sig and locked_sig == cur_sig:
                            return

                    _ensure_editable(rr)
                    itx      = table.item(rr, value_col)
                    cur_txt  = (itx.text().strip() if itx else "")
                    prev_sig = (itx.data(ROLE_SIG) if itx else None)
                    src_tag  = (itx.data(ROLE_SRC) if itx else None)

                    # ========== 【修改标记1】智能垫片驱动变化检测 ==========
                    # 检查是否是垫片类型或材料标准变化导致的强制更新
                    gasket_driver_changed = False
                    # 始终检查垫片驱动变化，不依赖于force参数
                    try:
                        # 获取当前垫片类型和材料标准
                        current_gasket_type = _val("垫片型式") or _val("垫片类型")
                        current_gasket_standard = _val("垫片标准")
                        current_nominal_pressure = _val("公称压力PN")

                        # 检查垫片类型是否变化
                        gasket_type_changed = False
                        if current_gasket_type:
                            last_type = getattr(table, '_last_gasket_type', None)
                            if last_type and last_type != current_gasket_type:
                                gasket_type_changed = True
                                if DEBUG_VERBOSE_DEFINE_UI:
                                    print(f"[DBG] 垫片联动: 垫片类型已变化: {last_type} → {current_gasket_type}")
                                # 设置全局变化状态
                                table._gasket_type_changing = True
                                # 主动触发垫片标准的更新
                                _trigger_gasket_standard_update_on_type_change(table)

                            table._last_gasket_type = current_gasket_type

                        # 检查是否处于垫片类型变化状态
                        if getattr(table, '_gasket_type_changing', False):
                            gasket_type_changed = True

                        # 检查材料标准是否变化
                        gasket_standard_changed = False
                        if current_gasket_standard:
                            last_standard = getattr(table, '_last_gasket_standard', None)
                            if last_standard and last_standard != current_gasket_standard:
                                gasket_standard_changed = True
                                if DEBUG_VERBOSE_DEFINE_UI:
                                    print(f"[DBG] 垫片联动: 垫片标准已变化: {last_standard} → {current_gasket_standard}")
                                # 设置全局变化状态
                                table._gasket_standard_changing = True
                            table._last_gasket_standard = current_gasket_standard

                        # 检查是否处于垫片标准变化状态
                        if getattr(table, '_gasket_standard_changing', False):
                            gasket_standard_changed = True

                        # 检查公称压力是否变化
                        nominal_pressure_changed = False
                        if current_nominal_pressure is not None:
                            last_np = getattr(table, '_last_nominal_pressure', None)
                            if last_np is not None and last_np != current_nominal_pressure:
                                nominal_pressure_changed = True
                                if DEBUG_VERBOSE_DEFINE_UI:
                                    print(f"[DBG] 垫片联动: 公称压力PN已变化: {last_np} → {current_nominal_pressure}")
                                table._gasket_nominal_pressure_changing = True
                            table._last_nominal_pressure = current_nominal_pressure

                        if getattr(table, '_gasket_nominal_pressure_changing', False):
                            nominal_pressure_changed = True

                        gasket_driver_changed = gasket_type_changed or gasket_standard_changed or nominal_pressure_changed
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[DBG] 垫片联动: 垫片驱动变化={gasket_driver_changed} (类型变化={gasket_type_changed}, 标准变化={gasket_standard_changed}, 公称压力变化={nominal_pressure_changed})")

                    except Exception as e:
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[DBG] 垫片联动: 检测垫片驱动变化失败: {e}")
                        gasket_driver_changed = False

                    # ========== 【修改标记2】用户手动修改检查逻辑 ==========
                    # 如果当前值不是弱值且不是自动值，说明用户手动修改过
                    user_manually_modified = (cur_txt not in WEAK_VALS) and (src_tag != AUTO_TAG) and (cur_txt != "")
                    try:
                        if tgt_name == "公称压力PN" and user_manually_modified and viewer_instance:
                            element_id = getattr(viewer_instance, "clicked_element_data", {}).get("元件ID", "")
                            mark_pn_user_input(getattr(viewer_instance, "product_id", ""), element_id)
                        if tgt_name in {"垫片名义外径D2n","垫片名义内径D1n","环内径d1"} and user_manually_modified and viewer_instance:
                            pid = getattr(viewer_instance, "product_id", "")
                            ele_name = getattr(table, "_element_name", "") or ""
                            if not ele_name:
                                try:
                                    ele_name = getattr(viewer_instance, "clicked_element_data", {}).get("元件名称", "") or getattr(viewer_instance, "clicked_element_data", {}).get("零件名称", "")
                                except Exception:
                                    ele_name = ""
                            try:
                                element_id = getattr(viewer_instance, "clicked_element_data", {}).get("元件ID", "")
                                mark_dim_user_input(pid, element_id, tgt_name)
                            except Exception:
                                pass
                    except Exception:
                        pass

                    # ★★★ 关键判断：只有在垫片类型或材料标准变化时才覆盖用户修改；
                    # 但若单元格签名变化(prev_sig != cur_sig)，也允许覆盖（标准切换带来的新签名）。★★★
                    # 首次进入页面时，单元格通常还没有历史签名(prev_sig is None)。
                    # 这种情况不应被判定为“签名变化”，否则会把数据库中的手工值误覆盖成推荐值。
                    sig_changed_at_cell = (prev_sig is not None and prev_sig != cur_sig)
                    if user_manually_modified and (not gasket_driver_changed) and (not sig_changed_at_cell):
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[DBG] 垫片联动: 参数{tgt_name}已被用户手动修改为{cur_txt}，且垫片驱动未变化，跳过覆盖")
                        return

                    # ========== 【修改标记3】垫片驱动变化时的强制覆盖逻辑 ==========
                    # 如果垫片类型或材料标准变化，即使参数被手动修改过，也要强制更新
                    if gasket_driver_changed:
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[DBG] 垫片联动: 垫片驱动已变化，强制覆盖参数{tgt_name}为{v}")

                        # 特殊处理垫片材料：垫片类型变化时必须清空用户锁
                        if tgt_name == "垫片材料" and getattr(table, '_gasket_type_changing', False):
                            if DEBUG_VERBOSE_DEFINE_UI:
                                print(f"[DBG] 垫片联动: 垫片类型变化，清空垫片材料用户锁")
                            table._gasket_user_lock.pop(tgt_name, None)

                        # 执行强制覆盖（None 显示为“程序推荐”）
                        itx.setText("程序推荐" if v is None else str(v))
                        itx.setData(ROLE_SRC, AUTO_TAG)
                        itx.setData(ROLE_SIG, cur_sig)
                        table._gasket_user_lock.pop(tgt_name, None)
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[DBG] 垫片联动: 强制覆盖参数{tgt_name}为{v}")
                        try:
                            if tgt_name in {"垫片名义外径D2n","垫片名义内径D1n","环内径d1"} and viewer_instance:
                                pid = getattr(viewer_instance, "product_id", "")
                                element_id = getattr(viewer_instance, "clicked_element_data", {}).get("元件ID", "")
                                clear_dim_user_input(pid, element_id, tgt_name)
                        except Exception:
                            pass

                        # 如果这是最后一个垫片参数，清除变化状态
                        if tgt_name in ["垫片名义内径D1n", "垫片名义外径D2n"]:
                            # 检查所有垫片参数是否都已处理完成
                            gasket_params = ["垫片名义内径D1n", "垫片名义外径D2n", "环内径d1"]
                            processed_count = getattr(table, '_gasket_processed_count', 0) + 1
                            table._gasket_processed_count = processed_count

                            if processed_count >= len(gasket_params):
                                # 清除变化状态
                                table._gasket_type_changing = False
                                table._gasket_standard_changing = False
                                table._gasket_processed_count = 0
                                table._gasket_nominal_pressure_changing = False
                                if DEBUG_VERBOSE_DEFINE_UI:
                                    print(f"[DBG] 垫片联动: 所有垫片参数处理完成，清除变化状态")

                        return

                    # 强制 或 签名变更 → 覆盖并清锁
                    if force or sig_changed_at_cell:
                        # None 显示为“程序推荐”
                        itx.setText("程序推荐" if v is None else str(v))
                        itx.setData(ROLE_SRC, AUTO_TAG)
                        itx.setData(ROLE_SIG, cur_sig)
                        table._gasket_user_lock.pop(tgt_name, None)
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[DBG] 垫片联动: 强制覆盖参数{tgt_name}为{v}")
                        try:
                            if tgt_name in {"垫片名义外径D2n","垫片名义内径D1n","环内径d1"} and viewer_instance:
                                pid = getattr(viewer_instance, "product_id", "")
                                element_id = getattr(viewer_instance, "clicked_element_data", {}).get("元件ID", "")
                                clear_dim_user_input(pid, element_id, tgt_name)
                        except Exception:
                            pass
                        return

                    # 签名未变：弱值/自动 才覆盖
                    if (cur_txt in WEAK_VALS) or (src_tag == AUTO_TAG):
                        # None 显示为“程序推荐”
                        itx.setText("程序推荐" if v is None else str(v))
                        itx.setData(ROLE_SRC, AUTO_TAG)
                        itx.setData(ROLE_SIG, cur_sig)

                # —— 写回 —— #
                if getattr(table, "_gasket_ui_guard", False):
                    return
                table._gasket_ui_guard = True
                table.blockSignals(True)
                try:
                    with FreezeUI(table):
                        if gasket_standard == "非标垫片":
                            pass
                        else:
                            if driver_changed:
                                _clear_gasket_locks_for(DIM_PARAMS)

                            if not spec.get("nonstd", True):
                                _set_by_spec(row_D2n, spec.get("外直径D"), force=driver_changed)
                                _set_by_spec(row_D1n, spec.get("内直径d"), force=driver_changed)
                                _set_by_spec(row_d1,  spec.get("环内径d1"), force=driver_changed)
                            else:
                                for rr in (row_D2n, row_D1n, row_d1):
                                    _set_by_spec(rr, None, force=driver_changed)  # “程序推荐”

                            # 2.2 材料 / y / m / 金属 / 填充 写回（按类型+标准+材料）
                            if props:
                                mats = (props.get("垫片材料候选") or [])
                                if driver_changed:
                                    eff_gm = mats[0] if mats else ""
                                    props = query_gasket_material_options_by_type_std(
                                        gasket_type, gasket_standard, eff_gm
                                    ) or props
                                    if mats:
                                        props.setdefault("垫片材料候选", mats)
                                if row_mat is not None:
                                    _ensure_editable(row_mat)
                                    table.setItemDelegateForRow(row_mat, ComboDelegate(mats, table))
                                    if driver_changed and mats:
                                        _set_by_spec(row_mat, mats[0], force=True)
                                _set_by_spec(row_y, props.get("垫片比压力y"), force=driver_changed)
                                _set_by_spec(row_m, props.get("垫片系数m"), force=driver_changed)
                                if driver_changed:
                                    _setup_gasket_combo_row(
                                        table, row_metal, value_col,
                                        props.get("金属材料候选") or [],
                                        props.get("金属材料"),
                                        force_write=True,
                                        readonly_if_empty=True,
                                    )
                                    _setup_gasket_combo_row(
                                        table, row_filler, value_col,
                                        props.get("填充材料候选") or [],
                                        props.get("填充材料"),
                                        force_write=True,
                                        readonly_if_empty=True,
                                    )
                                else:
                                    _setup_gasket_combo_row(
                                        table, row_metal, value_col,
                                        props.get("金属材料候选") or [],
                                        props.get("金属材料"),
                                        force_write=False,
                                        readonly_if_empty=True,
                                    )
                                    _setup_gasket_combo_row(
                                        table, row_filler, value_col,
                                        props.get("填充材料候选") or [],
                                        props.get("填充材料"),
                                        force_write=False,
                                        readonly_if_empty=True,
                                    )
                            else:
                                for rr in (row_mat, row_y, row_m):
                                    _set_by_spec(rr, None, force=driver_changed)
                                for rr in (row_metal, row_filler):
                                    _setup_gasket_combo_row(
                                        table, rr, value_col, [],
                                        force_write=True,
                                        readonly_if_empty=True,
                                    )

                finally:
                    table.blockSignals(False)
                    table._gasket_ui_guard = False

                # 更新“上次签名”
                table._gasket_last_sig = cur_sig

                tip = getattr(viewer_instance, "line_tip", None)
                if tip:
                    pn_tip = getattr(table, "_pn_validation_tip", None)
                    if pn_tip:
                        tip.setStyleSheet("color: red;")
                        tip.setText(pn_tip)
                        try:
                            setattr(table, "_pn_validation_tip", None)
                        except Exception:
                            pass
                    else:
                        tip.setStyleSheet("color:orange;" if spec.get("nonstd", True) else "color:;")
                        tip.setText("垫片尺寸将由程序推荐，用户可手动更改。" if spec.get("nonstd", True) else "")


        except Exception as e:
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[垫片联动] 计算失败：{e}")


        # ==== 显隐规则：每次值变化后再评估 ====
        try:
            ele_name = _current_element_name()
            if ele_name:
                effects = evaluate_visibility_rules_from_db(
                    ele_name, table=table, param_col=param_col, value_col=value_col, viewer_instance=viewer_instance
                )
                with FreezeUI(table):
                    for tgt_param, act in effects.items():
                        rr = find_row_by_param_name(table, tgt_param, param_col)
                        if rr is not None:
                            table.setRowHidden(rr, act == "HIDE")
        except Exception as e:
            print(f"[显隐规则-变更后评估失败] {e}")

    # 防重复绑定
    old_handler = getattr(table, "_covering_item_changed_handler", None)
    if old_handler is not None:
        try:
            table.itemChanged.disconnect(old_handler)
        except Exception:
            pass
    table.itemChanged.connect(_on_item_changed)
    table._covering_item_changed_handler = _on_item_changed

    # 5) 单击进入编辑
    def _edit_on_click(r, c):
        if readonly_local_missing:
            return
        idx = table.model().index(r, c)
        it = table.item(r, c)
        if idx.isValid() and it and (it.flags() & Qt.ItemIsEditable):
            table.setCurrentIndex(idx); table.edit(idx)
    try:
        table.cellClicked.disconnect()
    except Exception:
        pass
    table.cellClicked.connect(_edit_on_click)

    # —— 首次渲染后，主动按库中外径带入一次 ——
    def _bootstrap_tierod_by_db():
        try:
            r_tierod = find_row_by_param_name(table, "拉杆型式", param_col)
            if r_tierod is None or not getattr(viewer_instance, "product_id", None):
                return
            od_txt = query_extra_param_value(viewer_instance.product_id, "换热管外径")
            import re
            s_num = "".join(re.findall(r"[-\d.]+", str(od_txt or "").strip()))
            od_val = float(s_num) if s_num else None
            if od_val is None:
                return
            target = "焊接拉杆" if od_val < 19.0 else "螺纹拉杆"
            if table.item(r_tierod, value_col) is None:
                it = QTableWidgetItem("")
                it.setTextAlignment(Qt.AlignCenter)
                it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
                table.setItem(r_tierod, value_col, it)
            table.blockSignals(True)
            try:
                table.item(r_tierod, value_col).setText(target)
            finally:
                table.blockSignals(False)
            table._tierod_od_last = od_val  # 初始化缓存
        except Exception as e:
            print(f"[拉杆型式引导带入] 失败：{e}")

    QTimer.singleShot(0, _bootstrap_tierod_by_db)

    # 材料四字段联动代理须在其它下拉/事件绑定完成后安装，避免被覆盖（含结构钢白名单元件）
    try:
        install_material_delegate_linkage(table, param_col, value_col, viewer_instance)
    except Exception as _e_mat_link:
        print(f"[apply_paramname_combobox] 材料联动安装失败: {_e_mat_link}")

    # 进页后以库为准恢复隔板槽深度（避免装配凸台高度联动在加载阶段覆盖手工改库的值）
    def _bootstrap_slot_depth_from_db():
        try:
            pid = getattr(viewer_instance, "product_id", None)
            ci = getattr(viewer_instance, "clicked_element_data", {}) or {}
            eid = ci.get("元件ID", "")
            if not (pid and eid):
                return
            r_slot = find_row_by_param_name(table, "隔板槽深度", param_col)
            r_boss = find_row_by_param_name(table, "装配凸台高度", param_col)
            if r_slot is None or r_boss is None:
                return
            # 管程程数=1：只读置灰，不写库（0 由管束模块写入元件附加参数表）
            if _apply_slot_depth_locked_by_tube_pass_one():
                it_boss = table.item(r_boss, value_col)
                table._last_assembly_boss_height = (
                    (it_boss.text() if it_boss else "") or ""
                ).strip()
                return
            conn = get_connection(**db_config_1)
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT 参数值 FROM 产品设计活动表_元件附加参数表
                        WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = %s
                        LIMIT 1
                        """,
                        (pid, eid, "隔板槽深度"),
                    )
                    row = cur.fetchone()
            finally:
                conn.close()
            if not row:
                return
            db_val = (
                (row.get("参数值") if isinstance(row, dict) else row[0]) or ""
            )
            db_val = str(db_val).strip()
            table.blockSignals(True)
            try:
                ensure_editable_item(r_slot, value_col, db_val)
                table.item(r_slot, value_col).setText(db_val)
                w = table.cellWidget(r_slot, value_col)
                if isinstance(w, QLineEdit):
                    w.setText(db_val)
            finally:
                table.blockSignals(False)
            it_boss = table.item(r_boss, value_col)
            table._last_assembly_boss_height = (
                (it_boss.text() if it_boss else "") or ""
            ).strip()
        except Exception as e:
            print(f"[隔板槽深度-库值恢复] 失败: {e}")

    QTimer.singleShot(0, _bootstrap_slot_depth_from_db)

    def _bootstrap_flange_image_from_table():
        try:
            ci = getattr(viewer_instance, "clicked_element_data", {}) or {}
            comp_name = (ci.get("零件名称") or ci.get("元件名称") or "").strip()
            if "法兰" not in comp_name:
                return
            _refresh_flange_schematic_image(viewer_instance, table, param_col, value_col, comp_name)
            if DEBUG_VERBOSE_DEFINE_UI:
                seal_face, covering = _read_flange_seal_params_from_table(table, param_col, value_col)
                print(f"[法兰示意图] 初始加载: 元件={comp_name}, 标准名={resolve_to_standard_name(comp_name)}, "
                      f"密封面={seal_face}, 覆层={covering}")
        except Exception as e:
            print(f"[法兰示意图] 初始加载失败: {e}")

    QTimer.singleShot(100, _bootstrap_flange_image_from_table)

    if readonly_local_missing and viewer_instance is not None:
        try:
            from modules.chanpinguanli.local_product_folder import (
                schedule_readonly_for_element_define_viewer,
            )

            schedule_readonly_for_element_define_viewer(viewer_instance)
        except Exception as _e_sch:
            print(f"[apply_paramname_combobox] schedule readonly: {_e_sch}")






from PyQt5.QtCore import Qt


def _query_flange_type_allowed_by_outer_base(viewer_instance):
    """
    按「是否以外径为基准*」与「封头类型代号联动参数表」中被联动参数「法兰类型」的联动选项，
    得到法兰类型主字段允许项的顺序列表（与 apply_paramname_combobox 侧数据来源一致）。
    """
    _default_inner = [
        "NB/T 47021 甲型平焊法兰",
        "NB/T 47022 乙型平焊法兰",
        "NB/T 47023 长颈对焊法兰",
    ]
    _default_outer = _default_inner + [
        "HG/T 20615 带颈对焊法兰",
        "HG/T 20592 带颈对焊法兰",
    ]
    if not viewer_instance:
        return list(_default_inner)
    product_id = getattr(viewer_instance, "product_id", None)
    if not product_id:
        return list(_default_inner)

    is_outer_base = None
    try:
        conn = get_connection(**db_config_1)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT 数值
                    FROM 产品设计活动表_通用数据表
                    WHERE 产品ID = %s AND 参数名称 = %s
                    """,
                    (product_id, "是否以外径为基准*"),
                )
                row_result = cur.fetchone()
                if row_result and "数值" in row_result:
                    is_outer_base = str(row_result["数值"] or "").strip()
        finally:
            conn.close()
    except Exception as e:
        print(f"[法兰类型联动过滤] 读取「是否以外径为基准*」失败: {e}")

    options = []
    if is_outer_base in ("是", "否"):
        try:
            conn = get_connection(**db_config_2)
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT 联动选项
                        FROM 封头类型代号联动参数表
                        WHERE 主参数名称 = %s
                          AND 主参数值 = %s
                          AND 被联动参数名称 = %s
                        """,
                        ("是否以外径为基准*", is_outer_base, "法兰类型"),
                    )
                    result = cur.fetchone()
                    raw = (result or {}).get("联动选项")
                    if raw:
                        try:
                            options = json.loads(raw)
                            if not isinstance(options, list):
                                options = []
                        except Exception:
                            options = [
                                x.strip()
                                for x in re.split(r"[，、,;；\s]+", str(raw))
                                if x.strip()
                            ]
            finally:
                conn.close()
        except Exception as e:
            print(f"[法兰类型联动过滤] 读取封头类型代号联动参数表（法兰类型）失败: {e}")

    if not options:
        options = list(_default_outer if is_outer_base == "是" else _default_inner)
    return options


def apply_linked_param_combobox(table, param_col, value_col, mapping, viewer_instance=None):
    from PyQt5.QtWidgets import QTableWidgetItem, QAbstractItemView

    try:
        import modules.chanpinguanli.bianl as _bianl_ro_lm
        readonly_local_missing = bool(getattr(_bianl_ro_lm, "product_local_files_missing_readonly", False))
    except Exception:
        readonly_local_missing = False

    # 与 apply_paramname_combobox 一致：普通参数表「元件名称/零件名称」仅展示不可改。
    # 本函数会把联动映射内的主/从字段一律设为可编辑并安装代理，若不排除则会覆盖上述只读。
    READONLY_VALUE_PARAMS = frozenset({"元件名称", "零件名称"})

    # ---- 小工具 ----
    def _ensure_editable_item(tbl, r, c):
        it = tbl.item(r, c)
        if it is None:
            it = QTableWidgetItem("")
            tbl.setItem(r, c, it)
        it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
        it.setTextAlignment(Qt.AlignCenter)
        return it

    def _get(r):
        it = table.item(r, value_col)
        return (it.text().strip() if it else "")

    def _set(r, txt):
        _ensure_editable_item(table, r, value_col)
        table.item(r, value_col).setText("" if txt is None else str(txt))

    # —— 名称同义词（统一以“垫片类型”为规范名）——
    _CANON = {
        "垫片型式": "垫片类型",
        "垫片类型": "垫片类型",
        "垫片结构形式代号": "垫片结构型式代号",
        "垫片结构式代号": "垫片结构型式代号",
        "垫片结构型式": "垫片结构型式代号",
        "垫片结构型式代号": "垫片结构型式代号",
        "垫片标准": "垫片标准",
    }
    _REV = {}
    for k, v in _CANON.items():
        _REV.setdefault(v, set()).add(k)

    def _canon(name: str) -> str:
        n = (name or "").strip()
        return _CANON.get(n, n)

    # —— 字段名 -> 行号（含别名注册）——
    name_to_row = {}
    def _register_row(label: str, row: int):
        raw = (label or "").strip()
        canon = _canon(raw)
        name_to_row[raw] = row
        name_to_row.setdefault(canon, row)
        for alias in _REV.get(canon, []):
            name_to_row.setdefault(alias, row)

    for r in range(table.rowCount()):
        it = table.item(r, param_col)
        if it and (it.text() or "").strip():
            _register_row(it.text(), r)

    def _row_of(field_name: str) -> int:
        if field_name in name_to_row:
            return name_to_row[field_name]
        cn = _canon(field_name)
        if cn in name_to_row:
            return name_to_row[cn]
        for k, r in name_to_row.items():
            if _canon(k) == cn:
                return r
        return -1

    # —— 收集单主映射 ——（忽略元数据键，避免多行法兰联动扩展破坏主字段列表）
    _META_KEYS = frozenset({"_compound_rules", "_dependent_defaults"})
    master_fields = [k for k in (mapping or {}).keys() if k not in _META_KEYS]
    dependent_fields_all = {}
    for mf in master_fields:
        deps = set()
        for _, submap in (mapping.get(mf, {}) or {}).items():
            deps.update((submap or {}).keys())
        dependent_fields_all[mf] = deps

    # —— 可编辑 ——
    for fname in set(master_fields) | set().union(*dependent_fields_all.values()):
        if (fname or "").strip() in READONLY_VALUE_PARAMS:
            continue
        r = _row_of(fname)
        if r >= 0:
            if table.cellWidget(r, value_col):
                table.setCellWidget(r, value_col, None)
            _ensure_editable_item(table, r, value_col)

    if readonly_local_missing:
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    else:
        table.setEditTriggers(QAbstractItemView.SelectedClicked)

    # —— 当前元件名称（与模板 / 附加参数里「元件名称」「零件名称」一致）——
    element_ctx = ""
    try:
        ci = (getattr(viewer_instance, "clicked_element_data", {}) or {}) if viewer_instance else {}
        element_ctx = (
            getattr(table, "_element_name", "")
            or ci.get("元件名称", "")
            or ci.get("零件名称", "")
            or ""
        ).strip()
        if element_ctx:
            element_ctx = resolve_to_standard_name(element_ctx)
    except Exception:
        element_ctx = ""

    # —— 复合规则 ——
    rules = (mapping or {}).get("_compound_rules") or []
    compound_master_set = {_canon(n) for rule in rules for (n, _v) in (rule.get("masters") or [])}

    def _apply_compound_rules():
        if not rules:
            return
        for rule in rules:
            raw_dep_rule = (rule.get("dependent") or "").strip()
            if raw_dep_rule in READONLY_VALUE_PARAMS:
                continue
            dep = _canon(rule.get("dependent", ""))
            r_dep = _row_of(dep)
            if r_dep < 0:
                continue
            masters_can = [(_canon(n), v) for (n, v) in (rule.get("masters") or [])]
            matched = all((_get(_row_of(n)) == v) for (n, v) in masters_can)
            if matched:
                # 去空/去重/保序
                seen, opts = set(), []
                for o in (rule.get("options") or []):
                    s = (o or "").strip()
                    if s and s not in seen:
                        seen.add(s); opts.append(s)
                table.setItemDelegateForRow(
                    r_dep, MaterialInstantDelegate(opts, table, field_name=dep, on_pick=None)
                )
                try:
                    cur_val = _get(r_dep)
                    if dep == "垫片标准" and (
                        cur_val == "非标垫片" or getattr(table, "_last_gasket_standard", "") == "非标垫片"
                    ):
                        pass
                    else:
                        _set(r_dep, opts[0] if opts else "")
                except Exception:
                    _set(r_dep, opts[0] if opts else "")

    # —— 安装被联动字段 ——
    def _install_dependent_delegate(
        sub_field,
        options,
        *,
        force_default=False,
        triggerable=False,
        preserve_current=True,
        master_field=None,
        master_value=None,
    ):
        if (sub_field or "").strip() in READONLY_VALUE_PARAMS:
            return
        r = _row_of(sub_field)
        if r < 0:
            return
        seen, opts = set(), []
        for o in (options or []):
            s = (o or "").strip()
            if s and s not in seen:
                seen.add(s); opts.append(s)

        def _db_default_for_linked_field():
            """《法兰参数联动表》扩展列：按 (主字段, 主值, 从字段) + 当前元件 取默认。"""
            if not (master_field and master_value and element_ctx):
                return ""
            key = (
                (master_field or "").strip(),
                (master_value or "").strip(),
                (sub_field or "").strip(),
            )
            cm = (mapping or {}).get("_dependent_defaults", {}).get(key) or {}
            return (cm.get(element_ctx) or "").strip()

        def _value_when_no_valid_current(current_val):
            """当前值不在可选项中（或为空）时：优先库里的默认，否则第一项。"""
            if not opts:
                return ""
            ddef = _db_default_for_linked_field()
            if ddef and ddef in opts:
                return ddef
            return opts[0]

        def _cb(_field_name, new_text, _row, _col):
            _apply_compound_rules()

        need_cb = (_canon(sub_field) in compound_master_set)
        table.setItemDelegateForRow(
            r,
            MaterialInstantDelegate(opts, table, field_name=sub_field,
                                    on_pick=_cb if (need_cb or triggerable) else None)
        )

        # 处理值设置逻辑
        if force_default and not preserve_current:
            # 强制设置默认值
            _set(r, _value_when_no_valid_current(""))
        elif preserve_current and not force_default:
            # 保持当前值：若当前值在选项中则保留；
            # 特例：垫片标准为“非标垫片”时，即使不在选项中也保持不变。
            current_val = _get(r)
            if current_val in opts:
                _set(r, current_val)
            else:
                if _canon(sub_field) == "垫片标准" and (current_val == "非标垫片"):
                    _set(r, current_val)
                elif opts:
                    _set(r, _value_when_no_valid_current(current_val))
        elif force_default and preserve_current:
            # 既有强制又有保持，优先强制设置默认值
            _set(r, _value_when_no_valid_current(""))
        else:
            # 不设置值，保持原有状态
            pass

    # —— 安装主字段 ——
    def _install_master_delegate(master_field):
        r_master = _row_of(master_field)
        if r_master < 0:
            return

        saved = _get(r_master)
        base_opts = list((mapping.get(master_field) or {}).keys())
        if saved and (saved not in base_opts):
            base_opts = base_opts + [saved]

        # 「法兰类型」在法兰参数联动表里主键为 5 项；需按「是否以外径为基准*」与封头联动表再筛成 3/5 项，
        # 否则 apply_paramname_combobox 已设好的下拉会被此处覆盖为全集。
        if (master_field or "").strip() == "法兰类型" and viewer_instance is not None:
            allowed_ordered = _query_flange_type_allowed_by_outer_base(viewer_instance)
            mk = set(base_opts)
            base_opts = [x for x in allowed_ordered if x in mk]
            if not base_opts:
                base_opts = list((mapping.get(master_field) or {}).keys())
            saved = _get(r_master)
            if saved and saved not in base_opts:
                prefer = "NB/T 47023 长颈对焊法兰"
                nv = prefer if prefer in base_opts else (base_opts[0] if base_opts else "")
                if nv:
                    _set(r_master, nv)
                    saved = nv

        def on_master_pick(_field_name, new_text, _row, _col):
            if not (new_text or "").strip():
                return
            submap = (mapping.get(master_field, {}) or {}).get(new_text, {}) or {}
            is_gasket_master = (_canon(master_field) == "垫片类型")
            master_type_changed = (saved != new_text)  # 检查垫片类型是否真的变化了

            # 垫片类型的特殊处理：检查全局变化状态
            if is_gasket_master:
                global_type_changed = getattr(table, '_gasket_type_changing', False)
                # 如果有全局变化状态，或者是文本变化，都认为类型变化了
                actual_type_changed = master_type_changed or global_type_changed
                master_type_changed = actual_type_changed
                if DEBUG_VERBOSE_DEFINE_UI:
                    print(f"[DBG] 垫片标准联动: 垫片类型'{master_field}'从'{saved}'变更为'{new_text}', 文本变化={saved != new_text}, 全局变化={global_type_changed}, 实际变化={actual_type_changed}")

            for sub_field in dependent_fields_all.get(master_field, []):
                opts = submap.get(sub_field, [])

                if is_gasket_master and _canon(sub_field) == "垫片标准":
                    # 垫片标准的特殊处理逻辑
                    r_standard = _row_of(sub_field)  # 找到垫片标准行

                    if master_type_changed:
                        # 垫片类型发生变化：先清空，再使用默认值（第一个选项）
                        _set(r_standard, "")  # 先清空当前值
                        _install_dependent_delegate(
                            sub_field,
                            opts,
                            force_default=True,
                            preserve_current=False,
                            master_field=master_field,
                            master_value=new_text,
                        )
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[DBG] 垫片联动: 垫片类型变化，垫片标准已清空并设置为默认值: {opts[0] if opts else '无选项'}")
                    else:
                        # 垫片类型没有变化：使用保存的垫片标准值，绝对不碰默认值
                        _install_dependent_delegate(
                            sub_field,
                            opts,
                            force_default=False,
                            preserve_current=True,
                            master_field=master_field,
                            master_value=new_text,
                        )
                else:
                    # 其他依赖字段的常规处理（法兰密封面等：库配置按元件默认）
                    _install_dependent_delegate(
                        sub_field,
                        opts,
                        force_default=False,
                        master_field=master_field,
                        master_value=new_text,
                    )

            _apply_compound_rules()
            table.viewport().update()

        table.setItemDelegateForRow(
            r_master,
            MaterialInstantDelegate(base_opts, table, field_name=master_field, on_pick=on_master_pick)
        )
        if saved:
            on_master_pick(master_field, saved, r_master, value_col)

    for mf in master_fields:
        if (mf or "").strip() in READONLY_VALUE_PARAMS:
            continue
        _install_master_delegate(mf)

    _apply_compound_rules()

    try:
        pid = getattr(viewer_instance, "product_id", "")
        ci = getattr(viewer_instance, "clicked_element_data", {}) or {}
        ele_name = getattr(table, "_element_name", "") or (ci.get("元件名称", "") or ci.get("零件名称", ""))
        if pid and ele_name:
            from modules.cailiaodingyi.funcs.funcs_pdf_change import query_element_name_param_value
            std_db = (query_element_name_param_value(pid, ele_name, "垫片标准") or "").strip()
            if std_db == "非标垫片":
                table.blockSignals(True)
                try:
                    r_std = find_row_by_param_name(table, "垫片标准", param_col)
                    if r_std is not None:
                        _ensure_editable_item(table, r_std, value_col)
                        table.item(r_std, value_col).setText("非标垫片")
                        table._last_gasket_standard = "非标垫片"
                    for nm in ("垫片名义内径D1n", "垫片名义外径D2n", "环内径d1"):
                        rr = find_row_by_param_name(table, nm, param_col)
                        if rr is not None:
                            val_db = query_element_name_param_value(pid, ele_name, nm)
                            _ensure_editable_item(table, rr, value_col)
                            table.item(rr, value_col).setText("" if val_db is None else str(val_db).strip())
                finally:
                    table.blockSignals(False)
    except Exception:
        pass

    # 再次锁定「元件名称/零件名称」：复合规则等路径仍可能给这些行装上代理
    for _ro_name in READONLY_VALUE_PARAMS:
        _r = _row_of(_ro_name)
        if _r < 0:
            continue
        table.setItemDelegateForRow(_r, None)
        if table.cellWidget(_r, value_col):
            table.setCellWidget(_r, value_col, None)
        _it = table.item(_r, value_col)
        _cur = (_it.text() if _it else "").strip()
        if _it is None:
            _it = QTableWidgetItem(_cur)
            table.setItem(_r, value_col, _it)
        _it.setTextAlignment(Qt.AlignCenter)
        _it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)

    if readonly_local_missing and viewer_instance is not None:
        try:
            from modules.chanpinguanli.local_product_folder import (
                schedule_readonly_for_element_define_viewer,
            )

            schedule_readonly_for_element_define_viewer(viewer_instance)
        except Exception as _e_sch:
            print(f"[apply_linked_param_combobox] schedule readonly: {_e_sch}")














def apply_gk_paramname_combobox(table, param_col, value_col, component_info=None, viewer_instance=None):
    field_widgets = {}
    positive_float_params = {"焊缝金属截面积", "管程接管腐蚀裕量", "壳程接管腐蚀裕量", "覆层厚度"}
    toggle_cover_dependent_fields = [
        "覆层材料类型", "覆层材料牌号", "覆层材料级别",
        "覆层材料标准", "覆层成型工艺", "覆层使用状态", "覆层厚度"
    ]

    for row in range(table.rowCount()):
        try:
            param_item = table.item(row, param_col)
            param_name = param_item.text().strip() if param_item else ""

            value_item = table.item(row, value_col)
            current_value = value_item.text().strip() if value_item else ""

            # 处理是否添加覆层
            if param_name == "是否添加覆层":
                combo = QComboBox()
                combo.addItems(["是", "否"])
                combo.setEditable(True)
                combo.setCurrentText("是" if current_value == "是" else "否")
                combo.lineEdit().setAlignment(Qt.AlignCenter)
                combo.setStyleSheet("""
                    QComboBox { border: none; background-color: transparent; font-size: 9pt; font-family: "Microsoft YaHei"; padding-left: 2px; }
                """)
                table.setItem(row, value_col, None)
                table.setCellWidget(row, value_col, combo)

                # ✅ 直接把当前 component_info 存入 combo 属性
                combo.component_info = component_info
                combo.viewer_instance = viewer_instance

                # ✅ 定义信号槽时，取 combo 内部绑定的 component_info
                def on_cover_changed(value, combo_ref=combo):
                    ci = getattr(combo_ref, "component_info", None)
                    viewer = getattr(combo_ref, "viewer_instance", None)
                    has_covering = (value.strip() == "是")

                    for r in range(table.rowCount()):
                        pitem = table.item(r, param_col)
                        if not pitem:
                            continue
                        pname = pitem.text().strip()
                        if pname in toggle_cover_dependent_fields:
                            table.setRowHidden(r, not has_covering)

                            # ✅ 仅在隐藏行时清空控件内的值，保留控件
                            if not has_covering:
                                widget = table.cellWidget(r, value_col)
                                if isinstance(widget, QLineEdit):
                                    widget.clear()
                                elif isinstance(widget, QComboBox):
                                    widget.setCurrentIndex(0)  # 置为空白项（第一项）
                                    widget.setCurrentText("")  # 保险起见再清空显示文本

                    # 6.12覆层新增
                    try:
                        update_cladding_groove_depth_visibility(
                            table, param_col, value_col, control_field="是否添加覆层"
                        )
                    except Exception:
                        pass

                    # 刷新图片逻辑
                    if ci and viewer:
                        template_name = ci.get("模板名称")
                        template_id = query_template_id(template_name) if template_name else ci.get("模板ID")
                        element_id = ci.get("管口零件ID")
                        if template_id and element_id:
                            image_path = query_guankou_image_from_database(template_id, element_id, has_covering)
                            if image_path:
                                viewer.display_image(image_path)

                # 初始化 & 绑定信号
                on_cover_changed(combo.currentText())
                combo.currentTextChanged.connect(on_cover_changed)

                continue

            # 处理覆层材料类型及其联动
            if param_name == "覆层材料类型":
                options = get_options_for_param(param_name) or []
                combo = QComboBox()
                combo.addItem("")
                combo.addItems(options)
                combo.setEditable(True)
                combo.setCurrentText(current_value)
                combo.lineEdit().setAlignment(Qt.AlignCenter)
                combo.setStyleSheet("""
                    QComboBox { border: none; background-color: transparent; font-size: 9pt; font-family: "Microsoft YaHei"; padding-left: 2px; }
                """)
                table.setItem(row, value_col, None)
                table.setCellWidget(row, value_col, combo)
                field_widgets["覆层材料类型"] = combo

                def on_material_type_changed(index, c=combo):
                    value = c.currentText().strip()
                    cover_value = ""
                    for rr in range(table.rowCount()):
                        item = table.item(rr, param_col)
                        if item and item.text().strip() == "是否添加覆层":
                            widget = table.cellWidget(rr, value_col)
                            if isinstance(widget, QComboBox):
                                cover_value = widget.currentText().strip()
                            break

                    # 控制“覆层材料级别”和“覆层使用状态”的显示
                    for r in range(table.rowCount()):
                        pitem = table.item(r, param_col)
                        if not pitem:
                            continue
                        pname = pitem.text().strip()
                        if pname == "覆层材料级别":
                            table.setRowHidden(r, not (cover_value == "是" and value == "钢板"))
                        if pname == "覆层使用状态":
                            table.setRowHidden(r, not (cover_value == "是" and value == "钢板"))

                    # ✅ 更新覆层成型工艺的下拉内容
                    if "覆层成型工艺" in field_widgets and cover_value == "是":
                        combo_widget = field_widgets["覆层成型工艺"]
                        combo_widget.blockSignals(True)
                        combo_widget.clear()
                        combo_widget.addItem("")
                        if value == "钢板":
                            combo_widget.addItems(["轧制复合", "爆炸焊接"])
                            combo_widget.setCurrentText("爆炸焊接")
                        elif value == "焊材":
                            combo_widget.addItem("堆焊")
                            combo_widget.setCurrentText("堆焊")
                        else:
                            combo_widget.setCurrentText("")
                        combo_widget.blockSignals(False)
                    # 6.12覆层新增
                    if cover_value == "是":
                        cur_th = ""
                        th_row = None
                        for rr in range(table.rowCount()):
                            pitem = table.item(rr, param_col)
                            if pitem and pitem.text().strip() == "覆层厚度":
                                th_row = rr
                                widget = table.cellWidget(rr, value_col)
                                if isinstance(widget, QLineEdit):
                                    cur_th = widget.text().strip()
                                else:
                                    it = table.item(rr, value_col)
                                    cur_th = it.text().strip() if it else ""
                                break
                        new_th = cladding_thickness_default_if_needed(
                            table, "覆层材料类型", value, cur_th
                        )
                        if new_th and th_row is not None:
                            widget = table.cellWidget(th_row, value_col)
                            if isinstance(widget, QLineEdit):
                                widget.setText(new_th)
                            else:
                                it = table.item(th_row, value_col)
                                if it is None:
                                    it = QTableWidgetItem(new_th)
                                    table.setItem(th_row, value_col, it)
                                else:
                                    it.setText(new_th)

                    try:
                        update_cladding_groove_depth_visibility(
                            table, param_col, value_col, control_field="是否添加覆层"
                        )
                    except Exception:
                        pass

                combo.currentIndexChanged.connect(on_material_type_changed)
                QTimer.singleShot(0, lambda: on_material_type_changed(combo.currentIndex()))
                continue

            # 处理覆层成型工艺
            if param_name == "覆层成型工艺":
                combo = QComboBox()
                combo.setEditable(True)
                combo.setInsertPolicy(QComboBox.NoInsert)
                combo.addItem("")  # 添加空项，避免空下拉无法点击

                # ✅ 根据 current_value 判断初始化选项
                if current_value == "爆炸焊接":
                    combo.addItems(["轧制复合", "爆炸焊接"])
                elif current_value == "堆焊":
                    combo.addItem("堆焊")

                # ✅ 设置当前值（确保显示）
                combo.setCurrentText(current_value)

                combo.lineEdit().setAlignment(Qt.AlignCenter)
                combo.setStyleSheet("""
                    QComboBox {
                        border: none;
                        background-color: transparent;
                        font-size: 9pt;
                        font-family: "Microsoft YaHei";
                        padding-left: 2px;
                    }
                """)
                table.setItem(row, value_col, None)
                table.setCellWidget(row, value_col, combo)
                field_widgets["覆层成型工艺"] = combo
                continue

            # 处理一般正浮点数
            if param_name in positive_float_params:
                line_edit = QLineEdit()
                line_edit.setText(current_value)
                line_edit.setAlignment(Qt.AlignCenter)
                line_edit.setStyleSheet("""
                    QLineEdit { border: none; font-size: 9pt; font-family: "Microsoft YaHei"; }
                """)

                def validate(le=line_edit, pname=param_name, r=row, tip=viewer_instance.line_tip):
                    try:
                        val = float(le.text().strip())
                        if val < 0 or (pname == "焊缝金属截面积" and val == 0):
                            raise ValueError
                        tip.setText("")  # 输入合法时清空提示
                    except:
                        tip.setText(f"第 {r + 1} 行参数“{pname}”输入值不合法")
                        tip.setStyleSheet("color: red;")
                        le.setText("")

                line_edit.editingFinished.connect(validate)
                table.setItem(row, value_col, None)
                table.setCellWidget(row, value_col, line_edit)
                continue

            # 其他通用下拉
            options = get_options_for_param(param_name)
            if options:
                combo = QComboBox()
                combo.addItem("")
                combo.addItems(options)
                combo.setEditable(True)
                combo.setCurrentText(current_value)
                combo.lineEdit().setAlignment(Qt.AlignCenter)
                combo.setStyleSheet("""
                    QComboBox { border: none; background-color: transparent; font-size: 9pt; font-family: "Microsoft YaHei"; padding-left: 2px; }
                """)
                table.setItem(row, value_col, None)
                table.setCellWidget(row, value_col, combo)

        except Exception as e:
            print(f"[接管参数处理失败] 第{row}行 参数名: {param_name}，错误: {e}")



def sync_component_params_to_buguan(table_widget, product_id):
    """
    将元件参数定义表中的部分参数同步到布管参数表
    """

    #元件参数-->布管参数
    # 说明：以元件侧参数名为键。元件侧参数少于布管侧，只保证元件有的能对齐布管。
    # 异名映射（拉杆型式/规格）按布管侧真实参数名写；旁路挡板宽度元件表无对应行，不同步。
    MAPPING_DICT = {
        "换热管外径": "换热管外径 do",
        "拉杆型式": "拉杆形式",
        "拉杆规格": "拉杆直径",
        "防冲板形式": "防冲板形式",
        "防冲板厚度": "防冲板厚度",
        "防冲板折边角度": "防冲板折边角度",
        "防冲板宽度": "防冲板宽度",
        "防冲板方位角": "防冲板方位角",
        "至圆筒内壁距离": "至圆筒内壁距离",
        "放置位置": "放置位置",
        "滑道定位": "滑道定位",
        "滑道高度": "滑道高度",
        "滑道厚度": "滑道厚度",
        "滑道与竖直中心线夹角": "滑道与竖直中心线夹角",
        "滑道切边长度": "滑道切边长度",
        "滑道切边高度": "滑道切边高度",
        "切边长度 L1": "切边长度 L1",
        "切边高度 h": "切边高度 h",
        "中间挡板厚度": "中间挡板厚度",
        "中间挡板宽度": "中间挡板宽度",
        "中间挡板安装方式": "中间挡板安装方式",
        "中间挡管安装方式": "中间挡管安装方式",
        "旁路挡板厚度": "旁路挡板厚度",
    }
    try:
        conn = get_connection("localhost", 3306, "root", "123456", "产品设计活动库")
        with conn.cursor() as cursor:
            for row in range(table_widget.rowCount()):
                name_item = table_widget.item(row, 0)  # 假设第0列是 参数名称
                value_item = table_widget.item(row, 1) # 假设第1列是 参数值

                if not name_item or not value_item:
                    continue

                param_name = name_item.text().strip()
                param_value = value_item.text().strip()

                if param_name in MAPPING_DICT:
                    mapped_name = MAPPING_DICT[param_name]

                    cursor.execute("""
                        UPDATE 产品设计活动表_布管参数表
                        SET 参数值=%s
                        WHERE 产品ID=%s AND 参数名=%s
                    """, (param_value, product_id, mapped_name))

        conn.commit()
        print("[布管参数同步] 成功")
    except Exception as e:
        print(f"[布管参数同步] 失败: {e}")
    finally:
        conn.close()


def query_template_element_merged_para_data(template_id, element_id):
    """从材料库查询元件附加参数合并表模板数据"""
    print(f"[调试] 查询参数: template_id={template_id}, element_id={element_id}")
    
    connection = get_connection(**db_config_2)
    try:
        with connection.cursor() as cursor:
            sql = """
            SELECT 
                元件ID,
                参数名称,
                参数值,
                参数单位,
                Tab分类,
                模板ID
            FROM 元件附加参数合并表
            WHERE 模板ID = %s AND 元件ID = %s
            ORDER BY Tab分类, 参数名称
            """
            cursor.execute(sql, (template_id, element_id))
            result = cursor.fetchall()
            # print(f"[调试] 查询结果: {len(result)} 条数据")
            
            # 打印原始数据以调试
            # for i, row in enumerate(result):
            #     print(f"[调试] 原始数据 {i+1}: {row}")
            #     print(f"[调试] 原始数据字段: 元件ID={row.get('元件ID')}, 参数名称={row.get('参数名称')}, 参数值={row.get('参数值')}, 参数单位={row.get('参数单位')}")

            # 转换数据结构 - 直接使用字段名
            converted_result = []
            for row in result:
                # 直接使用字段名进行映射
                converted_row = {
                    '元件ID': row['元件ID'],
                    '参数名称': row['参数名称'],
                    '参数值': row['参数值'],
                    '参数单位': row['参数单位'] or '',
                    'Tab分类': row['Tab分类'] or 'PNO.1',
                    '模板ID': row['模板ID']
                }
                converted_result.append(converted_row)
                # print(f"[调试] 转换后数据: {converted_row}")
                # print(f"[调试] 转换后字段: 元件ID={converted_row['元件ID']}, 参数名称={converted_row['参数名称']}, 参数值={converted_row['参数值']}")
                
                # 验证数据是否正确
                # if converted_row['参数名称'] == converted_row['参数值']:
                #     print(f"[警告] 参数名称和参数值相同，可能数据有问题！")
                # if not converted_row['参数名称'] and converted_row['参数值']:
                #     print(f"[警告] 参数名称为空但参数值有值，可能字段映射错误！")
            
            return converted_result
    finally:
        connection.close()


def insert_or_update_element_merged_para_data(product_id, element_id, merged_para_info, template_name):
    """将元件附加参数合并表数据插入到产品活动库"""
    if not merged_para_info:
        print(f"[元件附加参数合并表] 元件 {element_id} 没有附加参数数据，跳过插入")
        return
        
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            # 先删除该元件的现有数据
            cursor.execute("""
                DELETE FROM 产品设计活动表_元件附加参数合并表 
                WHERE 产品ID = %s AND 元件ID = %s
            """, (product_id, element_id))
            
            # 按Tab分类分组数据，为每个Tab生成唯一的Tab_ID
            tab_groups = {}
            for item in merged_para_info:
                tab_name = item.get('Tab分类', 'PNO.1')
                if tab_name not in tab_groups:
                    tab_groups[tab_name] = []
                tab_groups[tab_name].append(item)
            
            # 为每个Tab生成Tab_ID并插入数据
            insert_count = 0
            for tab_name, tab_items in tab_groups.items():
                # 为当前Tab生成唯一的Tab_ID
                tab_id = generate_unique_tab_id()
                # print(f"[元件附加参数合并表] Tab {tab_name} 生成Tab_ID: {tab_id}")
                
                for item in tab_items:
                    param_name = item.get('参数名称', '')
                    param_value = item.get('参数值', '')
                    
                    # print(f"[调试] 准备插入数据: {item}")
                    # print(f"[调试] 插入字段: 参数名称='{param_name}', 参数值='{param_value}', Tab_ID='{tab_id}'")
                    
                    # # 验证数据是否正确
                    # if not param_name and param_value:
                    #     print(f"[错误] 参数名称为空但参数值有值: '{param_value}'")
                    # if param_name and not param_value:
                    #     print(f"[错误] 参数名称有值但参数值为空: '{param_name}'")
                    # if param_name == param_value:
                    #     print(f"[错误] 参数名称和参数值相同: '{param_name}'")
                    
                    cursor.execute("""
                        INSERT INTO 产品设计活动表_元件附加参数合并表 
                        (产品ID, 元件ID, 参数名称, 参数值, 参数单位, Tab分类, Tab_ID, 模板名称, 模板ID)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (
                        product_id,
                        element_id,
                        param_name,
                        param_value,
                        item.get('参数单位', ''),
                        tab_name,
                        tab_id,
                        template_name,
                        item.get('模板ID')
                    ))
                    insert_count += 1
                
            connection.commit()
            # print(f"[元件附加参数合并表] 成功插入 {insert_count} 条 {element_id} 的附加参数数据")
            
    except Exception as e:
        # print(f"[元件附加参数合并表] 插入失败: {e}")
        connection.rollback()
    finally:
        connection.close()


def get_template_merged_para_element_ids(template_id):
    """获取模板中所有有附加参数合并表的元件ID列表"""
    connection = get_connection(**db_config_2)
    try:
        with connection.cursor() as cursor:
            sql = """
            SELECT DISTINCT 元件ID 
            FROM 元件附加参数合并表 
            WHERE 模板ID = %s
            """
            cursor.execute(sql, (template_id,))
            result = cursor.fetchall()
            element_ids = [row['元件ID'] for row in result]
            # print(f"[调试] 找到元件ID列表: {element_ids}")
            return element_ids
    finally:
        connection.close()


def _is_truthy_config_value(value) -> bool:
    """将user_config.value解析为布尔值。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value == 1
    if value is None:
        return False

    text = str(value).strip()
    if not text:
        return False

    lower_text = text.lower()
    if lower_text in {"true", "1", "yes", "y", "on"}:
        return True
    if lower_text in {"false", "0", "no", "n", "off", "none", "null"}:
        return False

    # 兼容 user_config 中存 JSON 文本的情况
    try:
        parsed = json.loads(text)
        if isinstance(parsed, bool):
            return parsed
        if isinstance(parsed, (int, float)):
            return parsed == 1
        if isinstance(parsed, str):
            return parsed.strip().lower() in {"true", "1", "yes", "y", "on"}
    except Exception:
        pass
    return False


def _resolve_fastener_stud_root_series_from_user_config() -> Optional[str]:
    """
    从配置库 user_config 读取设备法兰紧固件“螺柱根径系列”默认值。
    按 2.4.5.4 -> GB、2.4.5.5 -> TEMA、2.4.5.6 -> UN 的优先顺序，
    取第一个 value=True 的配置。
    """
    config_db = {
        'host': 'localhost',
        'port': 3306,
        'user': 'root',
        'password': '123456',
        'database': '配置库'
    }
    ordered_rules = [
        ("2.4.5.4", "GB"),
        ("2.4.5.5", "TEMA"),
        ("2.4.5.6", "UN"),
    ]

    conn = get_connection(**config_db)
    try:
        with conn.cursor() as cursor:
            for config_id, series_name in ordered_rules:
                cursor.execute("SELECT value FROM user_config WHERE id = %s LIMIT 1", (config_id,))
                row = cursor.fetchone()
                if row and _is_truthy_config_value(row.get("value")):
                    return series_name
    except Exception as e:
        print(f"[设备法兰紧固件] 读取配置库失败: {e}")
    finally:
        conn.close()

    # 兼容：如果 2.4.5.4/2.4.5.5/2.4.5.6 全部为 False，
    # 按需求默认取 GB
    return "GB"


def sync_fastener_stud_root_series_template_value() -> Optional[str]:
    """
    同步材料库模板中的“螺柱根径系列”默认值（所有模板）。
    仅修改螺柱字段“螺柱根径系列1”。
    """
    default_series = _resolve_fastener_stud_root_series_from_user_config()
    if not default_series:
        return None

    conn = get_connection(**db_config_2)
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE 元件附加参数合并表
                SET 参数值 = %s
                WHERE 参数名称 = %s
                  AND 模板ID IN (
                      SELECT DISTINCT 模板ID
                      FROM 元件材料模板表
                      WHERE TRIM(IFNULL(模板名称, '')) <> ''
                        AND LOWER(TRIM(IFNULL(模板名称, ''))) <> 'none'
                  )
                  AND IFNULL(参数值, '') <> %s
                """,
                (default_series, "螺柱根径系列1", default_series),
            )
            updated_rows = cursor.rowcount or 0
        conn.commit()
        if DEBUG_VERBOSE_DEFINE_UI:
            if updated_rows <= 0:
                print(f"[设备法兰紧固件] 螺柱根径系列同步未命中任何记录，目标值={default_series}")
            else:
                print(f"[设备法兰紧固件] 已同步螺柱根径系列记录数: {updated_rows}，目标值={default_series}")
    except Exception as e:
        conn.rollback()
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[设备法兰紧固件] 同步材料库螺柱根径系列失败: {e}")
        return None
    finally:
        conn.close()

    return default_series


def batch_insert_element_merged_para_data(product_id, template_id, template_name):
    """批量处理模板中所有有附加参数合并表的元件"""
    # print(f"[调试] 开始批量处理: product_id={product_id}, template_id={template_id}")
    try:
        synced_series = sync_fastener_stud_root_series_template_value()
        if synced_series:
            print(f"[设备法兰紧固件] 螺柱根径系列默认值已同步为: {synced_series}")
    except Exception as e:
        print(f"[设备法兰紧固件] 螺柱根径系列同步异常: {e}")
    
    # 获取所有需要处理的元件ID
    element_ids = get_template_merged_para_element_ids(template_id)
    
    # if not element_ids:
    #     print(f"[批量处理] 模板 {template_id} 没有找到需要处理的元件")
    #     return
    #
    # print(f"[批量处理] 开始处理 {len(element_ids)} 个元件的附加参数合并表数据: {element_ids}")

    has_insul_attach = has_insulation_device_from_attachment(product_id)

    for element_id in element_ids:
        try:
            ename = _get_product_element_name(product_id, element_id)
            if ename == INSULATION_DEVICE_NAME:
                if not has_insul_attach:
                    # 无附件触发：不写入合并表
                    delete_element_merged_para_rows(product_id, element_id)
                    print(f"[保温装置] 附件表无触发，跳过合并表模板灌入 element_id={element_id}")
                    continue
                if get_insulation_device_visibility_flag(product_id, element_id) == "否":
                    # 结构树不显示：保留已清空后的合并表（含元件名称），勿用模板覆写
                    print(f"[保温装置] 结构树不显示，跳过模板覆写合并表 element_id={element_id}")
                    continue
                # 有附件且显示：灌模板结构后，再用管口附件回填空的「元件名称」
                # （模板里元件名称常为空；名称来自附件表/用户勾选，不能只靠模板）

            merged_para_info = query_template_element_merged_para_data(template_id, element_id)
            insert_or_update_element_merged_para_data(product_id, element_id, merged_para_info, template_name)

        except Exception as e:
            print(f"[批量处理] 处理元件 {element_id} 失败: {e}")
            continue

    if has_insul_attach:
        try:
            reconcile_insulation_merged_para_with_attachment(product_id)
        except Exception as e:
            print(f"[保温装置] 批量灌入后按附件对齐失败: {e}")

    print(f"[批量处理] 完成所有元件的附加参数合并表数据处理")


def _get_product_element_name(product_id, element_id) -> str:
    if not product_id or element_id is None:
        return ""
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 元件名称
                FROM 产品设计活动表_元件材料表
                WHERE 产品ID = %s AND 元件ID = %s
                LIMIT 1
                """,
                (product_id, element_id),
            )
            row = cursor.fetchone()
            if not row:
                return ""
            return str((row.get("元件名称") if isinstance(row, dict) else row[0]) or "").strip()
    except Exception:
        return ""
    finally:
        connection.close()


def delete_element_merged_para_rows(product_id, element_id) -> int:
    """删除某元件在活动库合并表中的全部行（保温装置无附件触发时用）。"""
    if not product_id or element_id is None:
        return 0
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                DELETE FROM 产品设计活动表_元件附加参数合并表
                WHERE 产品ID = %s AND 元件ID = %s
                """,
                (product_id, element_id),
            )
            n = cursor.rowcount or 0
            connection.commit()
            if n:
                print(f"[保温装置] 已删除合并表数据 product={product_id} element={element_id} rows={n}")
            return n
    except Exception as e:
        print(f"[保温装置] 删除合并表失败: {e}")
        try:
            connection.rollback()
        except Exception:
            pass
        return 0
    finally:
        connection.close()


def _count_element_merged_para_rows(product_id, element_id) -> int:
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM 产品设计活动表_元件附加参数合并表
                WHERE 产品ID = %s AND 元件ID = %s
                """,
                (product_id, element_id),
            )
            row = cursor.fetchone()
            if not row:
                return 0
            return int((row.get("cnt") if isinstance(row, dict) else row[0]) or 0)
    except Exception:
        return 0
    finally:
        connection.close()


def ensure_insulation_merged_para_from_template(product_id, element_id=None, force_reload: bool = False) -> bool:
    """
    按当前产品模板灌入保温装置合并表（材料库「元件附加参数合并表」）。

    force_reload=False（默认/场景②）：仅当活动库尚无合并表行时写入；已有行（含结构树清空后的空行）不覆盖。
    force_reload=True（场景③）：强制按模板重灌，覆盖结构树清空留下的空参数行。
    """
    if not product_id or not has_insulation_device_from_attachment(product_id):
        return False
    if element_id is None:
        element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return False
    if not force_reload and _count_element_merged_para_rows(product_id, element_id) > 0:
        return False

    template_name = "None"
    template_id = None

    # 1) 元件材料表只有「模板名称」（无模板ID列）
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 模板名称
                FROM 产品设计活动表_元件材料表
                WHERE 产品ID = %s AND 元件ID = %s
                LIMIT 1
                """,
                (product_id, element_id),
            )
            row = cursor.fetchone()
            if row:
                template_name = str(
                    (row.get("模板名称") if isinstance(row, dict) else row[0]) or "None"
                ).strip() or "None"
            # 同产品其它合并元件行上常带有模板ID
            cursor.execute(
                """
                SELECT 模板ID, 模板名称
                FROM 产品设计活动表_元件附加参数合并表
                WHERE 产品ID = %s
                  AND 模板ID IS NOT NULL AND TRIM(CAST(模板ID AS CHAR)) <> ''
                  AND TRIM(CAST(模板ID AS CHAR)) <> '0'
                LIMIT 1
                """,
                (product_id,),
            )
            row2 = cursor.fetchone()
            if row2:
                tid = row2.get("模板ID") if isinstance(row2, dict) else row2[0]
                tname = row2.get("模板名称") if isinstance(row2, dict) else (row2[1] if len(row2) > 1 else None)
                if tid not in (None, ""):
                    try:
                        template_id = int(tid)
                    except (TypeError, ValueError):
                        template_id = tid
                if tname and (not template_name or template_name.lower() == "none"):
                    template_name = str(tname).strip() or template_name
    except Exception as e:
        print(f"[保温装置] 读取产品模板信息失败: {e}")
    finally:
        connection.close()

    # 2) 按模板名称解析
    if not template_id and template_name and template_name.lower() != "none":
        try:
            from modules.cailiaodingyi.funcs.funcs_pdf_input import get_template_id_by_name
            template_id = get_template_id_by_name(template_name)
        except Exception as e:
            print(f"[保温装置] get_template_id_by_name 失败: {e}")
            template_id = None

    # 3) 材料库：按元件ID反查任一模板
    if not template_id:
        connection = get_connection(**db_config_2)
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT 模板ID FROM 元件附加参数合并表
                    WHERE 元件ID = %s
                    ORDER BY 模板ID DESC
                    LIMIT 1
                    """,
                    (element_id,),
                )
                row = cursor.fetchone()
                if row:
                    template_id = row.get("模板ID") if isinstance(row, dict) else row[0]
        except Exception as e:
            print(f"[保温装置] 材料库反查模板ID失败: {e}")
        finally:
            connection.close()

    if not template_id:
        print(f"[保温装置] 无法解析模板ID，跳过合并表灌入 product={product_id} template_name={template_name}")
        return False

    merged_para_info = query_template_element_merged_para_data(template_id, element_id)
    if not merged_para_info:
        print(f"[保温装置] 模板无合并表结构 template_id={template_id} element_id={element_id}")
        return False
    insert_or_update_element_merged_para_data(product_id, element_id, merged_para_info, template_name)
    print(f"[保温装置] 已按模板灌入合并表 product={product_id} element={element_id} template_id={template_id}")
    return True


def clear_element_merged_para_ui(viewer_instance):
    """清空合并元件 Tab UI，避免残留上一元件（如铭牌）页面。"""
    try:
        tab_widget = getattr(viewer_instance, "tabWidget_2", None)
        if tab_widget is not None:
            while tab_widget.count() > 0:
                tab_widget.removeTab(0)
        if hasattr(viewer_instance, "dynamic_element_merged_para_tabs"):
            viewer_instance.dynamic_element_merged_para_tabs = {}
    except Exception as e:
        print(f"[合并元件] 清空UI失败: {e}")


def reconcile_insulation_merged_para_with_attachment(product_id) -> None:
    """
    保温装置合并表与附件表对齐（不含场景③强制灌模板；场景③走 ensure_insulation_device_visible(..., force=True)）：
    - 无附件触发：
        · 合并表已有结构（曾定义过，管口后删光）→ 取消全部勾选并收成空白 Tab，不整表删除
        · 合并表无行 → 无需处理（点进仍提示无保温装置）
        · 结构树不显示 → 删除残留合并表
    - 有附件但结构树不显示（场景②清空态）：不灌模板，仅必要时回填空的「元件名称」
    - 有附件且已显示：仅当合并表无行时补模板结构；元件名称为空时按附件回填
    对齐后始终按 Tab 重算「是否定义」（不照搬模板表定义状态）。
    """
    if not product_id:
        return
    element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return
    if not has_insulation_device_from_attachment(product_id):
        flag = get_insulation_device_visibility_flag(product_id, element_id)
        if flag == "是" and _count_element_merged_para_rows(product_id, element_id) > 0:
            blank_insulation_merged_when_no_attachment(product_id, element_id)
        else:
            delete_element_merged_para_rows(product_id, element_id)
        refresh_insulation_define_status(product_id, element_id)
        return
    if get_insulation_device_visibility_flag(product_id, element_id) == "否":
        # 场景②：不显示则不灌模板参数
        sync_insulation_merged_component_names_from_attachment(product_id, element_id)
        return
    # 已显示：不 force_reload，避免场景②「清空后再选回」被模板重新填满
    ensure_insulation_merged_para_from_template(product_id, element_id, force_reload=False)
    sync_insulation_merged_component_names_from_attachment(product_id, element_id)
    # 场景③收尾：合并表已有材料、左侧仍空 → 从元件材料模板表补左侧
    maybe_restore_insulation_left_material_from_template(product_id, element_id)
    refresh_insulation_define_status(product_id, element_id)


def get_first_tab_for_element(product_id, element_id):
    """获取元件的第一个Tab页名称（Tab_ID最小的）"""
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            sql = """
            SELECT DISTINCT Tab分类, Tab_ID
            FROM 产品设计活动表_元件附加参数合并表
            WHERE 产品ID = %s AND 元件ID = %s
            ORDER BY Tab_ID ASC
            LIMIT 1
            """
            cursor.execute(sql, (product_id, element_id))
            result = cursor.fetchone()
            if result:
                first_tab_name = result.get('Tab分类', 'PNO.1')
                # print(f"[第一个Tab判断] 元件 {element_id} 的第一个Tab: {first_tab_name}")
                return first_tab_name
            else:
                # 如果没有数据，默认返回PNO.1
                if DEBUG_VERBOSE_DEFINE_UI:
                    print(f"[第一个Tab判断] 元件 {element_id} 没有Tab数据，返回默认值 PNO.1")
                return 'PNO.1'
    except Exception as e:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[第一个Tab判断] 查询失败: {e}")
        return 'PNO.1'  # 异常情况下返回默认值
    finally:
        connection.close()


def is_first_tab_for_element(product_id, element_id, tab_name):
    """判断指定的Tab是否是元件的第一个Tab页（Tab_ID最小的）"""
    if not product_id or not element_id or not tab_name:
        return False
    
    first_tab = get_first_tab_for_element(product_id, element_id)
    is_first = (tab_name == first_tab)
    if DEBUG_VERBOSE_DEFINE_UI:
        print(f"[第一个Tab判断] Tab {tab_name} 是否是第一个Tab: {is_first} (第一个Tab是: {first_tab})")
    return is_first


def load_element_merged_para_tab_data(product_id, element_id, tab_name):
    """从产品活动库加载指定Tab页的附加参数合并表数据"""
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            sql = """
            SELECT 
                参数名称,
                参数值,
                参数单位,
                Tab分类,
                Tab_ID,
                模板名称,
                模板ID
            FROM 产品设计活动表_元件附加参数合并表
            WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s
            ORDER BY Tab_ID, 参数名称
            """
            cursor.execute(sql, (product_id, element_id, tab_name))
            result = cursor.fetchall()
            # print(f"[支座] Tab页 {tab_name} 加载数据: {len(result)} 条")
            return result
    finally:
        connection.close()


def load_element_merged_para_product_data(product_id, element_id):
    """从产品活动库加载元件的附加参数合并表数据（所有Tab）"""
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            sql = """
            SELECT 
                参数名称,
                参数值,
                参数单位,
                Tab分类
            FROM 产品设计活动表_元件附加参数合并表
            WHERE 产品ID = %s AND 元件ID = %s
            ORDER BY Tab分类, 参数名称
            """
            cursor.execute(sql, (product_id, element_id))
            result = cursor.fetchall()
            # print(f"[支座] 加载数据: {len(result)} 条")
            return result
    finally:
        connection.close()


def clear_other_tabs_lower_params(product_id, element_id, current_tab_name):
    """清空其他tab页的下半部分字段（元件名称、材料类型、材料牌号、材料标准、供货状态）"""
    # 下半部分字段列表（各tab页独立的字段）
    lower_params = ["元件名称", "材料类型", "材料牌号", "材料标准", "供货状态"]
    
    try:
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                # 更新其他tab页的下半部分字段为空
                for param_name in lower_params:
                    # 对元件名称特殊处理：设置为空JSON数组[]
                    if param_name == "元件名称":
                        param_value = "[]"
                    else:
                        param_value = ""
                    
                    cursor.execute("""
                        UPDATE 产品设计活动表_元件附加参数合并表 
                        SET 参数值 = %s
                        WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = %s AND Tab分类 != %s
                    """, (param_value, product_id, element_id, param_name, current_tab_name))
                    
                    updated_count = cursor.rowcount
                    # print(f"[支座清空] 清空其他tab页的{param_name}: {updated_count} 条记录")
                
                connection.commit()
                # print(f"[支座清空] 其他tab页下半部分字段清空完成")
                
        finally:
            connection.close()
            
    except Exception as e:
        print(f"[支座清空] 清空其他tab页下半部分字段失败: {e}")
        import traceback
        traceback.print_exc()


def sync_fixed_saddle_param_across_tabs(viewer_instance, product_id, tab_name):
    """同步支座关键参数到所有Tab页"""
    # 需要同步的参数列表
    sync_params = ["支座型式", "支座标准", "支座型号", "鞍座高度", "腐蚀裕量", "内件重量占容器重量百分比"]
    
    try:
        # 动态获取支座的元件ID
        element_id = get_fixed_saddle_element_id_from_db(product_id)
        if not element_id:
            print(f"[支座参数同步] 未找到支座的元件ID")
            return
        
        # print(f"[支座参数同步] 开始同步参数: product={product_id}, tab={tab_name}, element_id={element_id}")
        
        # 从当前Tab页获取关键参数的值
        current_tab_data = load_element_merged_para_tab_data(product_id, element_id, tab_name)
        sync_values = {}
        
        for item in current_tab_data:
            param_name = item.get('参数名称', '')
            if param_name in sync_params:
                sync_values[param_name] = item.get('参数值', '')
        
        # print(f"[支座参数同步] 当前Tab页关键参数值: {sync_values}")
        
        # 检查是否支座型式发生了改变
        old_support_type = None
        new_support_type = sync_values.get('支座型式', '')
        
        # 更新数据库中所有Tab页的这些参数
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                # 获取旧的支座型式值进行比较
                cursor.execute("""
                    SELECT 参数值 FROM 产品设计活动表_元件附加参数合并表 
                    WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '支座型式' 
                    AND Tab分类 != %s LIMIT 1
                """, (product_id, element_id, tab_name))
                result = cursor.fetchone()
                if result:
                    old_support_type = result.get('参数值', '')
                
                # 更新数据库中所有Tab页的这些参数（除了当前Tab页）
                for param_name, param_value in sync_values.items():
                    cursor.execute("""
                        UPDATE 产品设计活动表_元件附加参数合并表 
                        SET 参数值 = %s
                        WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = %s AND Tab分类 != %s
                    """, (param_value, product_id, element_id, param_name, tab_name))
                    
                    updated_count = cursor.rowcount
                    # print(f"[支座参数同步] {param_name}={param_value} 更新了 {updated_count} 条记录")
                
                # 如果支座型式发生了改变，需要验证和清空无效的元件名称选择
                if old_support_type and old_support_type != new_support_type:
                    # print(f"[支座参数同步] 支座型式改变: {old_support_type} -> {new_support_type}")
                    validate_and_clear_invalid_component_names(connection, product_id, element_id, new_support_type)
                
                connection.commit()
                # print(f"[支座参数同步] 数据库更新完成")
                
        finally:
            connection.close()
        
        # 刷新所有Tab页的UI显示
        if hasattr(viewer_instance, 'dynamic_element_merged_para_tabs'):
            for tab_name, table in viewer_instance.dynamic_element_merged_para_tabs.items():
                try:
                    # 重新加载该Tab页的数据并刷新UI
                    tab_data = load_element_merged_para_tab_data(product_id, element_id, tab_name)
                    render_element_merged_para_table_data(table, tab_data)
                    
                    # 在应用下拉框之前，确保元件名称单元格显示正确的值
                    for row in range(table.rowCount()):
                        pitem = table.item(row, 0)
                        if pitem and pitem.text().strip() == "元件名称":
                            for item in tab_data:
                                if item.get('参数名称') == '元件名称':
                                    val = str(item.get('参数值', '')).strip()
                                    if val.startswith("[") and val.endswith("]"):
                                        try:
                                            import json
                                            parsed = json.loads(val)
                                            table.item(row, 1).setText("、".join(parsed) if parsed else "")
                                        except json.JSONDecodeError:
                                            table.item(row, 1).setText("")
                                    else:
                                        table.item(row, 1).setText(val)
                                    break
                            break
                    
                    apply_element_merged_para_paramname_combobox(table, 0, 1, viewer_instance, tab_data)
                    # print(f"[支座参数同步] Tab {tab_name} UI刷新完成")
                except Exception as e:
                    print(f"[支座参数同步] Tab {tab_name} UI刷新失败: {e}")
        
        # print(f"[支座参数同步] 同步完成: product={product_id}")
        
    except Exception as e:
        # print(f"[支座参数同步] 同步失败: {e}")
        import traceback
        traceback.print_exc()


def validate_and_clear_invalid_component_names(connection, product_id, element_id, new_support_type):
    """
    验证和清空无效的元件名称选择
    
    【支座专用函数】
    当支座的"支座型式"发生改变时，需要清理所有Tab页中的无效元件名称选择。
    
    工作原理：
    1. 从数据库获取新支座型式对应的有效元件名称候选值
    2. 遍历所有Tab页的元件名称选择
    3. 移除不在新候选值列表中的无效选项
    4. 更新数据库，只保留有效的元件名称选择
    
    示例：
        旧支座型式：A型 -> 有效元件：["A1", "A2", "B1"]
        新支座型式：B型 -> 有效元件：["B1", "B2", "B3"]
        如果Tab1选择了["A1", "B1"]，则A1被清空，只保留B1
    
    注意：此函数仅用于支座，铭牌元件名称选项是硬编码固定的。
    """
    try:
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_2
        from modules.cailiaodingyi.db_cnt import get_connection as get_connection_2
        
        # print(f"[元件名称验证] 开始验证支座型式: {new_support_type}")
        
        # 获取新支座型式下的有效元件名称候选值
        conn2 = get_connection_2(**db_config_2)
        try:
            with conn2.cursor() as cur:
                sql = """
                    SELECT 联动选项 
                    FROM 法兰参数联动表 
                    WHERE 主参数名称 = %s AND 主参数值 = %s AND 被联动参数名称 = %s
                """
                cur.execute(sql, ("支座型式", new_support_type, "元件名称"))
                result = cur.fetchone()
                
                valid_component_names = []
                if result and result["联动选项"]:
                    raw_text = result["联动选项"].strip()
                    try:
                        import json
                        valid_component_names = json.loads(raw_text)
                        # print(f"[元件名称验证] 新支座型式有效候选值: {valid_component_names}")
                    except json.JSONDecodeError:
                        valid_component_names = [x.strip() for x in raw_text.split(",") if x.strip()]
                        # print(f"[元件名称验证] 新支座型式有效候选值(逗号分割): {valid_component_names}")
        finally:
            conn2.close()
        
        # 查询所有Tab页的元件名称选择
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT Tab分类, 参数值
                FROM 产品设计活动表_元件附加参数合并表
                WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '元件名称'
                AND 参数值 != '' AND 参数值 != '[]'
            """, (product_id, element_id))
            results = cursor.fetchall()
            
            for row in results:
                tab_name = row.get('Tab分类', '')
                param_value = row.get('参数值', '')
                
                if not param_value:
                    continue
                
                # 解析当前选择的元件名称
                current_selected = []
                try:
                    import json
                    current_selected = json.loads(param_value)
                except json.JSONDecodeError:
                    current_selected = [x.strip() for x in param_value.split('、') if x.strip()]
                
                # 检查哪些选择是无效的
                valid_selected = [name for name in current_selected if name in valid_component_names]
                invalid_selected = [name for name in current_selected if name not in valid_component_names]
                
                # print(f"[元件名称验证] Tab {tab_name} 当前选择: {current_selected}")
                # print(f"[元件名称验证] Tab {tab_name} 新候选值: {valid_component_names}")
                # print(f"[元件名称验证] Tab {tab_name} 有效选择: {valid_selected}")
                # print(f"[元件名称验证] Tab {tab_name} 无效选择: {invalid_selected}")
                
                # 只有当有无效选择时才更新数据库
                if invalid_selected:
                    # 更新数据库，只保留用户实际选择的有效项
                    if valid_selected:
                        new_value = json.dumps(valid_selected, ensure_ascii=False)
                    else:
                        new_value = '[]'
                    
                    cursor.execute("""
                        UPDATE 产品设计活动表_元件附加参数合并表 
                        SET 参数值 = %s
                        WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '元件名称' AND Tab分类 = %s
                    """, (new_value, product_id, element_id, tab_name))
                    
                    # print(f"[元件名称验证] Tab {tab_name} 已更新为: {new_value}")
                else:
                    print(f"[元件名称验证] Tab {tab_name} 所有选择都有效，无需更新")
        
        # print(f"[元件名称验证] 验证完成")
        
    except Exception as e:
        # print(f"[元件名称验证] 验证失败: {e}")
        import traceback
        traceback.print_exc()


def on_clear_element_merged_para_update(viewer_instance):
    """
    安全清空附加参数合并表数据表格（支座/铭牌），并同步到数据库
    """
    # 1) 询问确认 —— 使用标准信息样式的确认框
    # 使用信息提示图标，默认按钮为“取消”，在用户明确确认前不进行任何写库/清空操作
    tabs = getattr(viewer_instance, "tabWidget_2", None)
    if tabs is None:
        return

    box = QMessageBox(QMessageBox.Information, "清空确认", "清空后不可撤销，是否继续？", QMessageBox.NoButton, tabs)
    ok = box.addButton("确认", QMessageBox.YesRole)
    cancel = box.addButton("取消", QMessageBox.NoRole)
    box.setDefaultButton(cancel)
    exec_message_box(box)
    if box.clickedButton() is not ok:
        return

    # 2) 当前 Tab / 表
    # 校验当前激活的 Tab；通过页面的 property('param_table') 获取参数表，避免硬编码到具体控件
    if tabs.currentIndex() < 0:
        return
    cur_idx = tabs.currentIndex()
    tab_name = tabs.tabText(cur_idx).strip()
    current_page = tabs.widget(cur_idx)
    table_param = current_page.property("param_table") if current_page else None
    if table_param is None:
        # 未能获取参数表时直接提示错误并返回，避免后续出现空指针操作
        box = QMessageBox(QMessageBox.Warning, "错误", f"未找到 {tab_name} 的参数表", QMessageBox.NoButton, viewer_instance)
        box.addButton("确认", QMessageBox.AcceptRole)
        exec_message_box(box)
        return

    # 3) 获取元件类型和判断需要保留的参数
    # 当前点击的元件数据：用于支座首/非首 Tab 动态判断，以及后续铭牌完整性校验
    element_data = getattr(viewer_instance, "clicked_element_data", {}) or {}
    element_name = element_data.get("零件名称", "未知元件")
    product_id = getattr(viewer_instance, "product_id", None)
    element_id = element_data.get("元件ID", None)

    # 支座后续 Tab 需要保留的只读字段（上半部分字段不清空，避免破坏跨页联动）
    fixed_saddle_readonly_fields = {"支座型式", "支座标准", "支座型号", "鞍座高度", "腐蚀裕量", "内件重量占容器重量百分比"}
    # 优先使用动态判断首 Tab（根据产品/元件/Tab 名）；缺少 product_id/element_id 时回退旧逻辑（PNO.1）以保障兼容性
    if element_name == "支座" and product_id and element_id:
        is_fixed_saddle_non_first_tab = not is_first_tab_for_element(product_id, element_id, tab_name)
    else:
        is_fixed_saddle_non_first_tab = (element_name == "支座" and tab_name != "PNO.1")
    # 非首 Tab 保留只读字段；首 Tab 不保留（全部可清空），用于后续 UI 与 DB 清空步骤
    preserved_params = fixed_saddle_readonly_fields if is_fixed_saddle_non_first_tab else set()

    # 4) UI 清空（不销毁委托/控件，只清文本）
    # 为避免触发 itemChanged 信号导致联动误操作，先阻断信号；仅将非保留字段的显示值清空
    # UI 统一清空为空字符串；“元件名称”的 JSON 空数组写入由下方写库步骤处理
    table_param.blockSignals(True)
    try:
        for r in range(table_param.rowCount()):
            it0 = table_param.item(r, 0)
            label_ui = it0.text().strip() if it0 else ""
            if not label_ui or label_ui in preserved_params:
                continue
            v = ""
            it = table_param.item(r, 1)
            if it:
                it.setText(v)  # 使用现有 item，避免破坏委托/编辑器
            else:
                table_param.setItem(r, 1, QTableWidgetItem(v))  # 缺失则补充一个纯文本 item
    finally:
        table_param.blockSignals(False)

    # 5) DB 批量清空
    # 写库前再次校验 element_id，防止误操作；清空动作尊重 preserved_params（保留后续 Tab 的只读字段）
    try:
        if not element_id:
            box = QMessageBox(QMessageBox.Warning, "错误", "未找到元件的元件ID", QMessageBox.NoButton, viewer_instance)
            box.addButton("确认", QMessageBox.AcceptRole)
            exec_message_box(box)
            return

        clear_element_merged_para_for_tab(
            viewer_instance, table_param, product_id, element_id, tab_name, preserved_params=preserved_params
        )

        # 6) 如果是支座的第一个 Tab 页，同步清空后的值到其他 Tab 页
        # 先清空其他 Tab 的下半部字段（数据库操作），再同步上半部固定字段；同步过程中会刷新所有 Tab 的 UI
        if element_name == "支座" and is_first_tab_for_element(product_id, element_id, tab_name):
            try:
                clear_other_tabs_lower_params(product_id, element_id, tab_name)
                sync_fixed_saddle_param_across_tabs(viewer_instance, product_id, tab_name)
            except Exception as e:
                print(f"[支座清空] 同步失败: {e}")
                import traceback
                traceback.print_exc()

        # 7) 清空后重新渲染当前 Tab 页，恢复正确的参数顺序与联动逻辑（仅支座需要）
        if element_name == "支座":
            try:
                patch_element_merged_para_params_for_current_tab(table_param, tab_name, viewer_instance)
            except Exception as e:
                print(f"[支座清空] 重新渲染失败: {e}")
                import traceback
                traceback.print_exc()

        # 8) 如果是铭牌：检查元件完整性（缺失/已选）并更新左侧材料表的定义状态；
        # 刷新左表放在所有写库动作之后，确保数据一致
        if element_name in ["铭牌"]:
            try:
                is_complete, missing, all_selected = check_nameplate_component_completeness(product_id, element_id)
                update_nameplate_material_status(product_id, element_id, bool(is_complete))
                updated = load_element_data_by_product_id(product_id)
                updated = move_guankou_to_first(updated)
                updated = move_guankou_attachment_to_second(updated)
                viewer_instance.element_data = updated
                viewer_instance.render_data_to_table(updated)
            except Exception as e:
                print(f"[铭牌元件检查] 检查失败: {e}")
                import traceback
                traceback.print_exc()
        elif element_name in ["保温装置"]:
            try:
                is_complete, missing, all_selected = check_insulation_support_completeness(product_id, element_id)
                update_insulation_support_material_status(product_id, element_id, bool(is_complete))
                updated = load_element_data_by_product_id(product_id)
                updated = move_guankou_to_first(updated)
                updated = move_guankou_attachment_to_second(updated)
                viewer_instance.element_data = updated
                viewer_instance.render_data_to_table(updated)
            except Exception as e:
                print(f"[保温装置元件检查] 检查失败: {e}")
                import traceback
                traceback.print_exc()
        elif element_name in ["支座"]:
            try:
                is_complete, missing, all_selected = check_fixed_saddle_completeness(product_id, element_id)
                update_fixed_saddle_material_status(product_id, element_id, bool(is_complete))
                updated = load_element_data_by_product_id(product_id)
                updated = move_guankou_to_first(updated)
                updated = move_guankou_attachment_to_second(updated)
                viewer_instance.element_data = updated
                viewer_instance.render_data_to_table(updated)
            except Exception as e:
                print(f"[支座元件检查] 检查失败: {e}")
                import traceback
                traceback.print_exc()
    except Exception as e:
        print("[支座数据库错误] 清空支座参数失败：", e)


def clear_element_merged_para_for_tab(viewer_instance, table, product_id, element_id, tab_name, preserved_params=None):
    """清空附加参数合并表Tab页的数据（更新参数值为空，不删除记录），用于支座和铭牌"""
    if preserved_params is None:
        preserved_params = set()
    
    try:
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                # 更新指定Tab页的参数值（保留记录结构）
                # 重要：必须包含element_id条件，避免不同元件的同名Tab被误清空
                # 特殊处理：
                # 1. 元件名称参数需要保持JSON格式，设置为[]而不是空字符串
                # 2. preserved_params中的参数不清空（支座的后续tab页需要保留只读字段）
                
                if preserved_params:
                    # 如果有需要保留的参数，构建排除条件
                    preserved_list = list(preserved_params)
                    placeholders = ','.join(['%s'] * len(preserved_list))
                    cursor.execute(f"""
                        UPDATE 产品设计活动表_元件附加参数合并表
                        SET 参数值 = CASE 
                            WHEN 参数名称 = '元件名称' THEN '[]'
                            ELSE ''
                        END
                        WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s
                        AND 参数名称 NOT IN ({placeholders})
                    """, (product_id, element_id, tab_name) + tuple(preserved_list))
                else:
                    # 没有需要保留的参数，清空所有（除了保留的参数名称）
                    cursor.execute("""
                        UPDATE 产品设计活动表_元件附加参数合并表
                        SET 参数值 = CASE 
                            WHEN 参数名称 = '元件名称' THEN '[]'
                            ELSE ''
                        END
                        WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s
                    """, (product_id, element_id, tab_name))
                
                updated_count = cursor.rowcount
                connection.commit()
                # print(f"[支座清空] 数据库清空完成: {updated_count} 条记录（参数值已清空）")
                
        finally:
            connection.close()
            
    except Exception as e:
        print(f"[支座清空] 数据库清空失败: {e}")
        raise


def update_element_merged_para_tab_data_from_table(table_param, product_id, element_id, tab_name):
    """更新附加参数合并表Tab页的所有参数到数据库（用于支座和铭牌）"""
    # 需要更新的所有参数：不再硬编码列表，直接动态遍历表格行获取
    # 遍历表格中的参数行，逐项更新到数据库（更易扩展）
    try:
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                # 在表格中查找对应的参数行，读取参数名/值/单位
                for r in range(table_param.rowCount()):
                    it0 = table_param.item(r, 0)
                    param_name = it0.text().strip() if it0 else ""
                    if not param_name:
                        continue

                    # 获取参数值
                    it1 = table_param.item(r, 1)
                    param_value = it1.text().strip() if it1 else ""

                    # 获取参数单位
                    it2 = table_param.item(r, 2)
                    param_unit = it2.text().strip() if it2 else ""

                    # 对元件名称进行特殊处理：确保保持JSON格式
                    if param_name == "元件名称":
                        if not param_value:
                            # 如果表格中的值是空的，保持数据库中的空JSON数组格式
                            param_value = "[]"
                        elif not (param_value.startswith("[") and param_value.endswith("]")):
                            # 如果不是JSON格式，尝试转换为JSON格式
                            try:
                                import json
                                # 如果是用"、"分隔的字符串，转换为JSON数组
                                if "、" in param_value:
                                    options = [x.strip() for x in param_value.split("、") if x.strip()]
                                    param_value = json.dumps(options, ensure_ascii=False)
                                else:
                                    # 单个值，也转换为JSON数组格式
                                    options = [param_value.strip()]
                                    param_value = json.dumps(options, ensure_ascii=False)
                            except Exception as e:
                                # 转换失败，保持原值
                                print(f"[支座Tab更新] 元件名称格式转换失败: {e}")

                    # 更新数据库中的参数值
                    cursor.execute(
                        """
                        UPDATE 产品设计活动表_元件附加参数合并表
                        SET 参数值 = %s, 参数单位 = %s
                        WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = %s AND Tab分类 = %s
                        """,
                        (param_value, param_unit, product_id, element_id, param_name, tab_name)
                    )
                    updated_count = cursor.rowcount
                
                connection.commit()
                # print(f"[支座Tab更新] Tab {tab_name} 所有参数更新完成")
                
        finally:
            connection.close()
            
    except Exception as e:
        print(f"[支座Tab更新] 失败: {e}")
        raise


def get_fixed_saddle_element_id_from_db(product_id):
    """从数据库中获取支座的元件ID"""
    try:
        connection = get_connection(**db_config_1)
        with connection.cursor() as cursor:
            # 查询支座相关的元件ID
            cursor.execute("""
                SELECT DISTINCT 元件ID 
                FROM 产品设计活动表_元件附加参数合并表 
                WHERE 产品ID = %s 
                AND 参数名称 IN ('支座型式', '支座标准', '支座型号', '鞍座高度')
                ORDER BY 元件ID
            """, (product_id,))
            
            results = cursor.fetchall()
            if results:
                # 返回第一个找到的元件ID
                element_id = results[0]['元件ID']
                # print(f"[支座元件ID] 产品 {product_id} 的支座元件ID: {element_id}")
                return element_id
            else:
                # print(f"[支座元件ID] 产品 {product_id} 未找到支座元件ID")
                return None
                
    except Exception as e:
        # print(f"[支座元件ID] 查询失败: {e}")
        return None
    finally:
        if 'connection' in locals():
            connection.close()


def on_confirm_element_merged_para_param(viewer_instance):
    """附加参数合并表确定按钮处理（用于支座和铭牌）"""
    # 获取当前Tab页
    tabs = getattr(viewer_instance, "tabWidget_2", None)
    if not tabs or tabs.currentIndex() < 0:
        return

    cur_idx = tabs.currentIndex()
    tab_name = tabs.tabText(cur_idx).strip()

    # 获取当前Tab页的表格
    table_param = None
    if hasattr(viewer_instance, "dynamic_element_merged_para_tabs"):
        table_param = viewer_instance.dynamic_element_merged_para_tabs.get(tab_name)
    if table_param is None:
        box = QMessageBox(QMessageBox.Warning, "错误", f"未找到 {tab_name} 的参数表", QMessageBox.NoButton, viewer_instance)
        box.addButton("确认", QMessageBox.AcceptRole)
        exec_message_box(box)
        return

    product_id = getattr(viewer_instance, "product_id", None)
    if not product_id:
        box = QMessageBox(QMessageBox.Warning, "错误", "未找到产品ID", QMessageBox.NoButton, viewer_instance)
        box.addButton("确认", QMessageBox.AcceptRole)
        exec_message_box(box)
        return

    try:
        # 1) 获取当前元件的 element_id 与名称
        element_data = getattr(viewer_instance, "clicked_element_data", {}) or {}
        element_id = element_data.get("元件ID", None)
        element_name = element_data.get("零件名称", "未知元件")
        if not element_id:
            box = QMessageBox(QMessageBox.Warning, "错误", "未找到元件的元件ID", QMessageBox.NoButton, viewer_instance)
            box.addButton("确认", QMessageBox.AcceptRole)
            exec_message_box(box)
            return

        # 2) 保存当前Tab页的所有参数到数据库
        update_element_merged_para_tab_data_from_table(table_param, product_id, element_id, tab_name)

        # 2.5) 保温装置：元件名称为空则删 Tab / 收成空白 Tab（须在刷新 UI 前）
        insulation_pruned = False
        if element_name in ["保温装置"]:
            try:
                insulation_pruned = bool(
                    prune_insulation_tabs_with_empty_component_names(product_id, element_id)
                )
            except Exception as e:
                print(f"[保温装置] 确定时清理空Tab失败: {e}")

        # 2) 强制提交数据库事务
        if hasattr(viewer_instance, "force_commit"):
            viewer_instance.force_commit()

        # 3) 同步支座关键参数到其他Tab页（仅支座；保温装置/铭牌勿走此逻辑）
        if element_name == "支座":
            try:
                sync_fixed_saddle_param_across_tabs(viewer_instance, product_id, tab_name)
            except Exception as e:
                print(f"[支座确定] 关键参数同步失败：{e}")

        # 4) 刷新 UI
        try:
            if insulation_pruned:
                all_data = load_element_merged_para_product_data(product_id, element_id)
                render_element_merged_para_data_to_ui(viewer_instance, all_data, element_name)
            else:
                data = load_element_merged_para_tab_data(product_id, element_id, tab_name)
                render_element_merged_para_table_data(table_param, data, element_name)
                is_readonly = not is_first_tab_for_element(product_id, element_id, tab_name)
                apply_element_merged_para_paramname_combobox(table_param, 0, 1, viewer_instance, data, is_readonly=is_readonly)
        except Exception as e:
            print(f"[支座确定] UI刷新失败：{e}")

        # 4.5) 铭牌：刷新其他Tab并重新计算显隐
        if element_name in ["铭牌"]:
            try:
                if hasattr(viewer_instance, "dynamic_element_merged_para_tabs"):
                    for other_tab_name, other_table in viewer_instance.dynamic_element_merged_para_tabs.items():
                        if other_tab_name == tab_name:
                            continue
                        other_data = load_element_merged_para_tab_data(product_id, element_id, other_tab_name)
                        render_element_merged_para_table_data(other_table, other_data, element_name)
                        other_is_readonly = not is_first_tab_for_element(product_id, element_id, other_tab_name)
                        apply_element_merged_para_paramname_combobox(other_table, 0, 1, viewer_instance, other_data, is_readonly=other_is_readonly)
                control_nameplate_accessory_visibility(viewer_instance, 0, 1)
            except Exception as e:
                print(f"[支座确定] 刷新所有tab页失败：{e}")
                import traceback
                traceback.print_exc()

        # 5) 铭牌：检查完整性并更新左表
        if element_name in ["铭牌"]:
            try:
                is_complete, missing, all_selected = check_nameplate_component_completeness(product_id, element_id)
                update_nameplate_material_status(product_id, element_id, bool(is_complete))
                updated = load_element_data_by_product_id(viewer_instance.product_id)
                updated = move_guankou_to_first(updated)
                updated = move_guankou_attachment_to_second(updated)
                viewer_instance.element_data = updated
                viewer_instance.render_data_to_table(updated)
            except Exception as e:
                print(f"[铭牌元件检查] 检查失败: {e}")
                import traceback
                traceback.print_exc()
        elif element_name in ["保温装置"]:
            try:
                is_complete, missing, all_selected = check_insulation_support_completeness(product_id, element_id)
                update_insulation_support_material_status(product_id, element_id, bool(is_complete))
                updated = load_element_data_by_product_id(viewer_instance.product_id)
                updated = move_guankou_to_first(updated)
                updated = move_guankou_attachment_to_second(updated)
                viewer_instance.element_data = updated
                viewer_instance.render_data_to_table(updated)
            except Exception as e:
                print(f"[保温装置元件检查] 检查失败: {e}")
                import traceback
                traceback.print_exc()
        elif element_name in ["支座"]:
            try:
                is_complete, missing, all_selected = check_fixed_saddle_completeness(product_id, element_id)
                update_fixed_saddle_material_status(product_id, element_id, bool(is_complete))
                updated = load_element_data_by_product_id(viewer_instance.product_id)
                updated = move_guankou_to_first(updated)
                updated = move_guankou_attachment_to_second(updated)
                viewer_instance.element_data = updated
                viewer_instance.render_data_to_table(updated)
            except Exception as e:
                print(f"[支座元件检查] 检查失败: {e}")
                import traceback
                traceback.print_exc()

        # 6) 显示成功提示
        box = QMessageBox(QMessageBox.Information, "提示", f"{tab_name} 的参数已保存", QMessageBox.NoButton, viewer_instance)
        box.addButton("确认", QMessageBox.AcceptRole)
        exec_message_box(box)

    except Exception as e:
        box = QMessageBox(QMessageBox.Warning, "错误", f"保存失败：{e}", QMessageBox.NoButton, viewer_instance)
        box.addButton("确认", QMessageBox.AcceptRole)
        exec_message_box(box)


def delete_element_merged_para_data_from_db(product_id, element_id, tab_name):
    """从数据库删除指定Tab页的附加参数合并表数据（用于支座和铭牌）"""
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            # 删除指定Tab分类的数据
            # 重要：必须包含element_id条件，避免不同元件的同名Tab被误删除
            cursor.execute("""
                DELETE FROM 产品设计活动表_元件附加参数合并表
                WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s
            """, (product_id, element_id, tab_name))
            
            deleted_count = cursor.rowcount
            connection.commit()
            # print(f"[支座] 删除Tab页 {tab_name} 数据: {deleted_count} 条")
            
    except Exception as e:
        # print(f"[支座] 删除Tab页数据失败: {e}")
        connection.rollback()
    finally:
        connection.close()


def _on_element_merged_para_tab_right_menu(viewer_instance, pos):
    """附加参数合并表Tab页右键菜单处理（用于支座和铭牌）"""
    # from PyQt5.QtWidgets import QMenu, QMessageBox
    from PyQt5.QtCore import Qt
    
    tab_widget = getattr(viewer_instance, 'tabWidget_2', None)
    if not tab_widget:
        return
    
    # ★ 修复：检查是否正在删除tab，如果是则直接返回，避免删除后重复触发右键菜单
    if hasattr(viewer_instance, '_is_removing_element_merged_para_tab'):
        if viewer_instance._is_removing_element_merged_para_tab:
            return
    
    bar = tab_widget.tabBar()
    index = bar.tabAt(pos)
    if index < 0:
        return

    text = tab_widget.tabText(index).strip()
    if text in {"+", "＋"}:
        return

    total = tab_widget.count()
    has_plus = total > 0 and tab_widget.tabText(total - 1).strip() in {"+", "＋"}
    real_count = total - (1 if has_plus else 0)

    menu = QMenu(tab_widget)
    act_delete = menu.addAction("删除此分类")
    act = menu.exec_(bar.mapToGlobal(pos))
    
    if act is act_delete:
        _remove_element_merged_para_tab(viewer_instance, index)


def _remove_element_merged_para_tab(viewer_instance, index):
    """删除附加参数合并表Tab页（用于支座和铭牌）"""
    # from PyQt5.QtWidgets import QMessageBox
    # from PyQt5.QtCore import QTimer
    
    tab_widget = getattr(viewer_instance, 'tabWidget_2', None)
    if not tab_widget:
        return
    
    # ★ 修复：设置删除标志，防止删除过程中再次触发右键菜单
    viewer_instance._is_removing_element_merged_para_tab = True
    
    # 防止删除 "+"
    tab_text = tab_widget.tabText(index).strip()
    if tab_text in {"+", "＋"}:
        # ★ 修复：延迟清除删除标志，避免事件触发右键菜单
        def clear_removing_flag_after_plus():
            viewer_instance._is_removing_element_merged_para_tab = False
        QTimer.singleShot(200, clear_removing_flag_after_plus)
        return

    # 至少保留一个（排除"+"）
    total = tab_widget.count()
    has_plus = total > 0 and tab_widget.tabText(total - 1).strip() in {"+", "＋"}
    real_count = total - (1 if has_plus else 0)
    if real_count <= 1:
        box = QMessageBox(QMessageBox.Information, "提示", "至少保留一个支座分类，不能删除最后一个 tab", QMessageBox.NoButton, tab_widget)
        box.addButton("确认", QMessageBox.AcceptRole)
        exec_message_box(box)
        # ★ 修复：提示框关闭后延迟清除删除标志，避免提示框关闭时的鼠标事件触发右键菜单
        def clear_removing_flag_after_dialog():
            viewer_instance._is_removing_element_merged_para_tab = False
        QTimer.singleShot(200, clear_removing_flag_after_dialog)
        return

    tab_name = tab_widget.tabText(index)
    # print(f"[支座] 正在删除 tab: {tab_name}")

    # 删库
    product_id = getattr(viewer_instance, "product_id", None)
    element_id = getattr(viewer_instance, 'clicked_element_data', {}).get('元件ID', None)
    
    if product_id and element_id:
        delete_element_merged_para_data_from_db(product_id, element_id, tab_name)
    else:
        if not product_id:
            print("[支座] 当前 product_id 不存在，无法删除数据库记录")
        if not element_id:
            print("[支座] 当前 element_id 不存在，无法删除数据库记录")

    # 从映射字典中移除
    if hasattr(viewer_instance, 'dynamic_element_merged_para_tabs'):
        viewer_instance.dynamic_element_merged_para_tabs.pop(tab_name, None)

    # UI 移除
    tab_widget.removeTab(index)

    # 选中一个合理的 tab
    cnt = tab_widget.count()
    if cnt:
        sel = min(index, cnt - 1)
        if tab_widget.tabText(sel).strip() in {"+", "＋"} and sel > 0:
            sel -= 1
        tab_widget.setCurrentIndex(sel)

    # 让 PlusTabManager 重新判断"+"用页签还是右上角按钮
    if hasattr(viewer_instance, "fixed_saddle_plus_mgr") and viewer_instance.fixed_saddle_plus_mgr:
        viewer_instance.fixed_saddle_plus_mgr.refresh_after_model_change()
    
    # ★ 修复：延迟清除删除标志，确保菜单关闭事件不会再次触发右键菜单
    # 使用QTimer延迟200ms后清除标志，这样可以避免删除tab后菜单关闭时的鼠标事件触发新的右键菜单
    def clear_removing_flag():
        viewer_instance._is_removing_element_merged_para_tab = False
    
    QTimer.singleShot(200, clear_removing_flag)
    
    # ★ 新增：如果是铭牌，删除tab页后检查铭牌元件完整性
    element_name = getattr(viewer_instance, 'clicked_element_data', {}).get('零件名称', '未知元件')
    if element_name in ["铭牌"]:
        try:
            print(f"[铭牌元件检查] 删除tab页后检查铭牌元件完整性")
            is_complete, missing, all_selected = check_nameplate_component_completeness(product_id, element_id)
            
            if is_complete:
                print(f"[铭牌元件检查] 所有必需元件已定义")
                # 更新左侧材料表的状态为"已定义"
                update_nameplate_material_status(product_id, element_id, True)
            else:
                print(f"[铭牌元件检查] 缺少必需元件: {missing}")
                print(f"[铭牌元件检查] 已选择元件: {all_selected}")
                # 更新左侧材料表的状态为"未定义"
                update_nameplate_material_status(product_id, element_id, False)
            
            # 刷新左表（放在所有写库动作之后）
            updated = load_element_data_by_product_id(viewer_instance.product_id)
            updated = move_guankou_to_first(updated)
            updated = move_guankou_attachment_to_second(updated)
            viewer_instance.element_data = updated
            viewer_instance.render_data_to_table(updated)
        except Exception as e:
            print(f"[铭牌元件检查] 检查失败: {e}")
            import traceback
            traceback.print_exc()
    elif element_name in ["支座"]:
        try:
            print(f"[支座元件检查] 删除tab页后检查支座元件完整性")
            is_complete, missing, all_selected = check_fixed_saddle_completeness(product_id, element_id)
            if is_complete:
                print(f"[支座元件检查] 所有必需元件已定义")
                update_fixed_saddle_material_status(product_id, element_id, True)
            else:
                print(f"[支座元件检查] 缺少必需元件: {missing}")
                print(f"[支座元件检查] 已选择元件: {all_selected}")
                update_fixed_saddle_material_status(product_id, element_id, False)
            updated = load_element_data_by_product_id(viewer_instance.product_id)
            updated = move_guankou_to_first(updated)
            updated = move_guankou_attachment_to_second(updated)
            viewer_instance.element_data = updated
            viewer_instance.render_data_to_table(updated)
        except Exception as e:
            print(f"[支座元件检查] 检查失败: {e}")
            import traceback
            traceback.print_exc()

    elif element_name in ["保温装置"]:
        try:
            print(f"[保温装置元件检查] 删除tab页后检查保温装置元件完整性")
            is_complete, missing, all_selected = check_insulation_support_completeness(product_id, element_id)
            if is_complete:
                print(f"[保温装置元件检查] 所有必需元件已定义")
                update_insulation_support_material_status(product_id, element_id, True)
            else:
                print(f"[保温装置元件检查] 缺少必需元件: {missing}")
                print(f"[保温装置元件检查] 已选择元件: {all_selected}")
                update_insulation_support_material_status(product_id, element_id, False)
            updated = load_element_data_by_product_id(viewer_instance.product_id)
            updated = move_guankou_to_first(updated)
            updated = move_guankou_attachment_to_second(updated)
            viewer_instance.element_data = updated
            viewer_instance.render_data_to_table(updated)
        except Exception as e:
            print(f"[保温装置元件检查] 检查失败: {e}")
            import traceback
            traceback.print_exc()


def _on_element_merged_para_tab_changed(viewer_instance, index: int):
    """附加参数合并表Tab页切换时的数据加载逻辑（用于支座和铭牌）"""
    tab_widget = getattr(viewer_instance, 'tabWidget_2', None)
    if not tab_widget or index < 0 or index >= tab_widget.count():
        return

    tab_name = tab_widget.tabText(index).strip()
    if tab_name in {"+", "＋"}:
        # 点击 + 标签，跳回上一页
        tab_widget.setCurrentIndex(max(0, index - 1))
        return

    # print(f"[支座] Tab页切换: {tab_name}")
    
    # 获取当前Tab页对应的表格
    page = tab_widget.widget(index)
    table = page.property('param_table') if page else None
    
    if table is None:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[支座] 未找到 {tab_name} 的参数表，跳过刷新")
        return
    
    # 刷新当前Tab页的数据
    try:
        patch_element_merged_para_params_for_current_tab(table, tab_name, viewer_instance)
    except Exception as e:
        print(f"[支座] Tab页数据刷新失败: {e}")


def generate_unique_element_merged_para_label(viewer_instance):
    """生成唯一的附加参数合并表Tab页标签（PNO.1, PNO.2, PNO.3...），用于支座和铭牌"""
    tab_widget = getattr(viewer_instance, 'tabWidget_2', None)
    if not tab_widget:
        return "PNO.1"
    
    # 获取当前所有Tab页的标签
    existing_labels = set()
    for i in range(tab_widget.count()):
        text = tab_widget.tabText(i).strip()
        if text not in {"+", "＋"}:
            existing_labels.add(text)
    
    # 查找最大的PNO.x编号
    max_idx = 0
    for label in existing_labels:
        if label.startswith("PNO."):
            try:
                idx = int(label.split(".")[1])
                max_idx = max(max_idx, idx)
            except (ValueError, IndexError):
                continue
    
    # 返回下一个编号
    next_idx = max_idx + 1
    return f"PNO.{next_idx}"


def generate_unique_tab_id():
    """生成唯一的Tab_ID"""
    import time
    import random
    return f"TAB_{int(time.time() * 1000)}_{random.randint(1000, 9999)}"


def copy_element_merged_para_data_for_new_tab(source_data, new_tab_name, new_tab_id, element_name):
    """
    复制源Tab页数据到新Tab页，清空指定字段（用于支座和铭牌）
    
    复制策略（支座和铭牌都相同）：
    - 复制字段：支座型式、支座标准、支座型号、鞍座高度、腐蚀裕量、内件重量占容器重量百分比
    - 清空字段：元件名称、材料类型、材料牌号、材料标准、供货状态
    """
    copied_data = []
    
    # 需要复制的字段（保持原值）
    copy_fields = {'支座型式', '支座标准', '支座型号', '鞍座高度', '腐蚀裕量', '内件重量占容器重量百分比'}
    
    for item in source_data:
        param_name = item.get('参数名称', '')
        param_value = item.get('参数值', '')
        param_unit = item.get('参数单位', '')
        template_name = item.get('模板名称', '')
        template_id = item.get('模板ID', '')
        
        # 创建新的数据项
        if param_name in copy_fields:
            # 在复制列表中的字段，复制原值
            new_value = param_value
        else:
            # 不在复制列表中的字段，清空
            new_value = ''
        
        new_item = {
            '参数名称': param_name,
            '参数值': new_value,
            '参数单位': param_unit,
            'Tab分类': new_tab_name,
            'Tab_ID': new_tab_id,
            '模板名称': template_name,
            '模板ID': template_id
        }
        
        # 特殊处理：元件名称需要清空为空的JSON数组
        if param_name == '元件名称' and new_value == '':
            new_item['参数值'] = '[]'
        
        # # 调试信息：特别关注腐蚀裕量和模板信息
        # if param_name == '腐蚀裕量':
        #     print(f"[支座] 复制腐蚀裕量: 原值={param_value}, 是否复制={'是' if param_name in copy_fields else '否'}, 新值={new_item['参数值']}")
        #
        # # 调试信息：显示模板信息
        # if param_name == '支座型式':  # 用第一个参数来显示模板信息
        #     print(f"[支座] 源数据模板信息: 模板名称='{template_name}', 模板ID='{template_id}'")
        
        copied_data.append(new_item)
        # print(f"[支座] 复制参数: {param_name} = {new_item['参数值']}")
    
    return copied_data


def save_element_merged_para_data_for_tab(product_id, element_id, tab_name, tab_id, data):
    """保存新Tab页的附加参数合并表数据到数据库（用于支座和铭牌）"""
    # print(f"[支座] 开始保存数据: product_id={product_id}, element_id={element_id}, tab_name={tab_name}")
    # print(f"[支座] 数据条数: {len(data)}")
    
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            # 插入新Tab页的数据
            for i, item in enumerate(data):
                # print(f"[支座] 保存第{i+1}条数据: {item['参数名称']} = {item['参数值']}")
                # 处理模板ID，确保是整数
                template_id = item.get('模板ID', 0)
                if template_id == '' or template_id is None:
                    template_id = 0
                else:
                    try:
                        template_id = int(template_id)
                    except (ValueError, TypeError):
                        template_id = 0
                
                cursor.execute("""
                    INSERT INTO 产品设计活动表_元件附加参数合并表 
                    (产品ID, 元件ID, 参数名称, 参数值, 参数单位, Tab分类, Tab_ID, 模板名称, 模板ID)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    product_id,
                    element_id,
                    item['参数名称'],
                    item['参数值'],
                    item['参数单位'],
                    item['Tab分类'],
                    item['Tab_ID'],
                    item.get('模板名称', ''),  # 使用复制的模板名称
                    template_id               # 确保是整数的模板ID
                ))
            
            connection.commit()
            # print(f"[支座] 新Tab页 {tab_name} 数据保存完成: {len(data)} 条")
            
    except Exception as e:
        # print(f"[支座] 保存新Tab页数据失败: {e}")
        import traceback
        traceback.print_exc()
        connection.rollback()
    finally:
        connection.close()



def _add_single_element_merged_para_tab_copy_only(viewer_instance, source_tab_index, source_tab_name):
    """新增元件附加参数合并表Tab页（模仿管口的_add_single_table_tab_copy_only）"""
    try:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[附加参数合并表] 开始新增Tab页，源Tab: {source_tab_name}")
        
        tab_widget = getattr(viewer_instance, 'tabWidget_2', None)
        if not tab_widget:
            if DEBUG_VERBOSE_DEFINE_UI:
                print("[附加参数合并表] 未找到tabWidget_2")
            return
        
        # 生成新的Tab标签和ID
        new_tab_name = generate_unique_element_merged_para_label(viewer_instance)
        new_tab_id = generate_unique_tab_id()
        
        # print(f"[附加参数合并表] 新Tab标签: {new_tab_name}, Tab_ID: {new_tab_id}")
        
        # 获取源Tab页的数据
        product_id = getattr(viewer_instance, 'product_id', None)
        element_id = getattr(viewer_instance, 'clicked_element_data', {}).get('元件ID', '')
        
        if not product_id or not element_id:
            if DEBUG_VERBOSE_DEFINE_UI:
                print("[附加参数合并表] 缺少product_id或element_id")
            return
        
        # 加载源Tab页的数据
        # print(f"[附加参数合并表] 尝试加载源Tab页数据: {source_tab_name}")
        source_data = load_element_merged_para_tab_data(product_id, element_id, source_tab_name)
        if not source_data:
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[附加参数合并表] 源Tab页 {source_tab_name} 没有数据")
            return
        
        # print(f"[附加参数合并表] 源Tab页数据加载成功: {len(source_data)} 条")
        for item in source_data:
            if item.get('参数名称') == '腐蚀裕量':
                if DEBUG_VERBOSE_DEFINE_UI:
                    print(f"[附加参数合并表] 源Tab页腐蚀裕量: {item.get('参数值')}")
                break
        
        # 获取element_name
        element_name = getattr(viewer_instance, 'clicked_element_data', {}).get('零件名称', '未知元件')

        try:
            if element_name == "支座" and product_id:
                eid = get_fixed_saddle_element_id_from_db(product_id)
                if eid:
                    element_id = eid
            used_names = get_all_component_names_from_tabs(product_id, element_id) or set()
        except Exception:
            used_names = set()

        all_options = None
        if element_name == "支座":
            support_type = ""
            for it in source_data:
                if (it.get('参数名称') or '').strip() == '支座型式':
                    support_type = (it.get('参数值') or '').strip()
                    break
            if support_type:
                import json
                from modules.cailiaodingyi.db_cnt import get_connection
                from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_2
                conn = None
                cur = None
                try:
                    conn = get_connection(db_config_2)
                    cur = conn.cursor()
                    sql = """
                        SELECT 联动选项 FROM 法兰参数联动表
                        WHERE 主参数名称=%s AND 主参数值=%s AND 被联动参数名称=%s
                    """
                    cur.execute(sql, ("支座型式", support_type, "元件名称"))
                    row = cur.fetchone()
                    if row and row[0]:
                        s = str(row[0]).strip()
                        if s.startswith("["):
                            try:
                                all_options = json.loads(s)
                            except Exception:
                                all_options = []
                        else:
                            all_options = [x.strip() for x in s.split("、") if x.strip()]
                except Exception:
                    all_options = all_options or []
                finally:
                    try:
                        if cur:
                            cur.close()
                    except Exception:
                        pass
                    try:
                        if conn:
                            conn.close()
                    except Exception:
                        pass
                allowed_map = {
                    "鞍式支座": {"底板", "腹板", "筋板", "垫板"},
                    "耳式支座": {"底板", "筋板", "垫板", "盖板"},
                }
                allowed = allowed_map.get(support_type)
                if allowed is not None:
                    if not all_options:
                        all_options = list(allowed)
                    else:
                        all_options = [x for x in all_options if x in allowed]
        elif element_name in ["铭牌"]:
            all_options = ["铭牌垫板", "铭牌支架", "铭牌板", "铆钉"]
        elif element_name in ["保温装置"]:
            all_options = list(INSULATION_COMPONENT_OPTIONS)

        if all_options:
            avail = [opt for opt in all_options if opt not in used_names]
            if not avail:
                box = QMessageBox(QMessageBox.Information, "提示", "合并元件已完成定义，不允许新建", QMessageBox.NoButton, tab_widget)
                box.addButton("确认", QMessageBox.AcceptRole)
                exec_message_box(box)
                try:
                    from PyQt5.QtCore import QTimer
                    QTimer.singleShot(0, lambda: tab_widget.setCurrentIndex(source_tab_index))
                except Exception:
                    pass
                return
        
        # 复制数据并清空指定字段
        copied_data = copy_element_merged_para_data_for_new_tab(source_data, new_tab_name, new_tab_id, element_name)
        # print(f"[附加参数合并表] 复制数据完成: {len(copied_data)} 条")
        
        # 保存新Tab页的数据到数据库
        # print(f"[附加参数合并表] 开始保存数据到数据库: {new_tab_name}")
        save_element_merged_para_data_for_tab(product_id, element_id, new_tab_name, new_tab_id, copied_data)
        # print(f"[附加参数合并表] 数据库保存完成")
        
        # 创建新的Tab页UI
        create_element_merged_para_tab_ui(viewer_instance, new_tab_name, copied_data)
        
        # print(f"[附加参数合并表] 新增Tab页完成: {new_tab_name}")
        
    except Exception as e:
        print(f"[附加参数合并表] 新增Tab页失败: {e}")
        import traceback
        traceback.print_exc()
        
def create_element_merged_para_tab_ui(viewer_instance, tab_name, data):
    """创建新Tab页的UI（用于支座和铭牌）"""
    from PyQt5.QtWidgets import QWidget, QVBoxLayout, QTableWidget, QTableWidgetItem, QAbstractItemView, QHeaderView
    from PyQt5.QtCore import Qt
    
    tab_widget = getattr(viewer_instance, 'tabWidget_2', None)
    if not tab_widget:
        return
    
    # 创建新的Tab页
    tab_page = QWidget()
    tab_widget.addTab(tab_page, tab_name)
    
    # 创建表格（与普通元件详细定义表同一套新 UI 样式）
    table = QTableWidget()
    table.setColumnCount(3)
    table.setHorizontalHeaderLabels(['参数名称', '参数值', '参数单位'])
    setup_param_detail_table(table)
    install_param_detail_selection_highlight(table)
    
    # 创建布局
    layout = QVBoxLayout(tab_page)
    layout.addWidget(table)
    
    # 设置表格属性到页面
    tab_page.setProperty('param_table', table)
    
    # 添加到映射字典
    if not hasattr(viewer_instance, 'dynamic_element_merged_para_tabs'):
        viewer_instance.dynamic_element_merged_para_tabs = {}
    viewer_instance.dynamic_element_merged_para_tabs[tab_name] = table
    
    # 设置表格属性，用于选项过滤
    table._viewer_instance = viewer_instance
    table._current_tab_name = tab_name
    
    # 获取element_name
    element_name = getattr(viewer_instance, 'clicked_element_data', {}).get('零件名称', '未知元件')
    
    # 渲染数据，传递element_name
    render_element_merged_para_table_data(table, data, element_name)
    apply_element_merged_para_paramname_combobox(table, 0, 1, viewer_instance, data)
    
    # 安装悬停提示功能
    _install_element_merged_para_tooltip_updater(table)
    
    # 切换到新Tab页
    tab_widget.setCurrentIndex(tab_widget.count() - 1)
    
    if DEBUG_VERBOSE_DEFINE_UI:
        print(f"[附加参数合并表] 新Tab页UI创建完成: {tab_name}")


def patch_element_merged_para_params_for_current_tab(table, tab_name, viewer_instance):
    """刷新当前Tab页的数据（模仿管口的patch_codes_for_current_tab）"""
    try:
        # ★ 修复：在重新渲染前，先断开所有事件连接，清除残留状态
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[附加参数合并表] 开始刷新Tab页 {tab_name}，清理旧事件和状态")
        
        # 1. 断开所有可能的事件连接
        try:
            table.itemChanged.disconnect()
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[附加参数合并表] 已断开 itemChanged 事件")
        except Exception:
            pass  # 如果事件未连接，忽略错误
        
        try:
            table.cellClicked.disconnect()
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[附加参数合并表] 已断开 cellClicked 事件")
        except Exception:
            pass
        
        # 2. 阻止信号，防止清理过程中触发事件
        table.blockSignals(True)
        
        # 3. 设置加载标志，防止残留事件处理器执行
        table._loading = True
        
        # 4. 清理可能残留的 _old_ 属性
        old_attrs = ["_old_支座型式", "_old_支座标准", "_old_支座型号"]
        for attr in old_attrs:
            if hasattr(table, attr):
                delattr(table, attr)
                if DEBUG_VERBOSE_DEFINE_UI:
                    print(f"[附加参数合并表] 已清理 {attr} 属性")
        
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[附加参数合并表] 清理完成，开始重新渲染")
        
        # 从数据库加载当前Tab页的数据
        product_id = getattr(viewer_instance, 'product_id', None)
        # 从viewer_instance中获取当前元件的element_id和element_name
        element_id = getattr(viewer_instance, 'clicked_element_data', {}).get('元件ID', None)
        element_name = getattr(viewer_instance, 'clicked_element_data', {}).get('零件名称', '未知元件')
        
        if not product_id:
            if DEBUG_VERBOSE_DEFINE_UI:
                print("[附加参数合并表] 缺少product_id，跳过数据刷新")
            # 恢复信号
            table.blockSignals(False)
            table._loading = False
            return
        
        # 加载数据
        data = load_element_merged_para_tab_data(product_id, element_id, tab_name)
        if not data:
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[附加参数合并表] Tab页 {tab_name} 没有数据")
            # 恢复信号（apply_element_merged_para_paramname_combobox 不会被执行）
            table.blockSignals(False)
            table._loading = False
            return
            
        # 重新渲染表格，传递element_name
        render_element_merged_para_table_data(table, data, element_name)
        
        # ★ 修复：更新当前Tab页名称，确保选项过滤逻辑使用正确的Tab名称
        table._current_tab_name = tab_name
        
        # ★ 修复：使用动态判断第一个tab，而不是硬编码PNO.1
        is_readonly = not is_first_tab_for_element(product_id, element_id, tab_name)
        # 注意：apply_element_merged_para_paramname_combobox 内部会管理 blockSignals 和 _loading
        # 但我们已经在函数开头设置了，所以会先恢复后再重新设置
        apply_element_merged_para_paramname_combobox(table, 0, 1, viewer_instance, data, is_readonly=is_readonly)
        
        # 安装悬停提示功能
        _install_element_merged_para_tooltip_updater(table)
        
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[附加参数合并表] Tab页 {tab_name} 数据刷新完成")
        
    except Exception as e:
        print(f"[附加参数合并表] Tab页数据刷新失败: {e}")
        import traceback
        traceback.print_exc()
        # 确保异常情况下也恢复信号
        try:
            table.blockSignals(False)
            table._loading = False
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[附加参数合并表] 已恢复信号和加载状态")
        except Exception:
            pass


def render_element_merged_para_data_to_ui(viewer_instance, merged_para_data, element_name=None):
    """将元件附加参数合并表数据渲染到UI（完全模仿apply_paramname_combobox的逻辑）"""
    if not merged_para_data:
        # 无数据时必须清空旧 Tab，否则会残留上一元件（如铭牌）界面
        clear_element_merged_para_ui(viewer_instance)
        if DEBUG_VERBOSE_DEFINE_UI:
            print("[附加参数合并表] 没有数据需要渲染，已清空UI")
        return

    # 如果没有传入element_name，尝试从viewer_instance中获取
    if not element_name:
        element_name = getattr(viewer_instance, 'clicked_element_data', {}).get('零件名称', '未知元件')

    # print(f"[附加参数合并表] 开始渲染数据: {len(merged_para_data)} 条")

    # ✅ 修改：移除每次渲染时的自动同步，避免覆盖用户手动修改的值
    # 鞍座高度同步现在只在以下情况触发：
    # 1. 公称直径改变时（在条件输入保存时）
    # 2. 支座型号改变时（在支座内部）
    # 3. 首次加载时（通过其他机制触发）

    # 根据Tab分类分组数据
    tab_data = {}
    for item in merged_para_data:
        tab_name = item.get('Tab分类', 'PNO.1')
        if tab_name not in tab_data:
            tab_data[tab_name] = []
        tab_data[tab_name].append(item)

    # print(f"[附加参数合并表] Tab分组: {list(tab_data.keys())}")

    # 获取元件附加参数合并表的TabWidget
    try:
        tab_widget = viewer_instance.tabWidget_2  # 元件附加参数合并表的TabWidget
        if not tab_widget:
            if DEBUG_VERBOSE_DEFINE_UI:
                print("[附加参数合并表] 未找到TabWidget_2")
            return

        # 清空现有Tab页
        while tab_widget.count() > 0:
            tab_widget.removeTab(0)

        # 为每个Tab分类创建Tab页
        for tab_name, data in tab_data.items():
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[附加参数合并表] 创建Tab页: {tab_name}, 数据条数: {len(data)}")

            # 创建新的Tab页
            tab_page = QWidget()
            tab_widget.addTab(tab_page, tab_name)

            # 初始化基础数据结构
            if not hasattr(viewer_instance, 'dynamic_element_merged_para_tabs'):
                viewer_instance.dynamic_element_merged_para_tabs = {}

            # 创建表格 - 与普通元件 / 设备法兰紧固件一致的新 UI 样式
            table = QTableWidget()
            table.setColumnCount(3)  # 参数名称 | 参数值 | 参数单位
            table.setHorizontalHeaderLabels(['参数名称', '参数值', '参数单位'])
            setup_param_detail_table(table)
            install_param_detail_selection_highlight(table)

            # 创建布局
            layout = QVBoxLayout(tab_page)
            layout.addWidget(table)

            # 设置表格属性到页面
            tab_page.setProperty('param_table', table)

            # 添加到映射字典
            viewer_instance.dynamic_element_merged_para_tabs[tab_name] = table

            # 设置表格属性，用于选项过滤
            table._viewer_instance = viewer_instance
            table._current_tab_name = tab_name

            # 先填充数据到表格，然后使用apply_paramname_combobox的逻辑渲染
            render_element_merged_para_table_data(table, data, element_name)

            # ★ 修复：使用动态判断第一个tab，而不是硬编码PNO.1
            product_id = getattr(viewer_instance, 'product_id', None)
            element_id = getattr(viewer_instance, 'clicked_element_data', {}).get('元件ID', None)
            if product_id and element_id:
                is_readonly = not is_first_tab_for_element(product_id, element_id, tab_name)
            else:
                # 如果没有product_id或element_id，默认使用旧逻辑（向后兼容）
                is_readonly = (tab_name != "PNO.1")
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[附加参数合并表] Tab页 {tab_name} 设置为{'只读' if is_readonly else '可编辑'}模式 (元件: {element_name})")

            apply_element_merged_para_paramname_combobox(table, 0, 1, viewer_instance, data, is_readonly=is_readonly)

            # 安装悬停提示功能
            _install_element_merged_para_tooltip_updater(table)

        # 连接Tab页切换信号
        try:
            if not getattr(tab_widget, "_element_merged_para_tab_changed_wired", False):
                tab_widget.currentChanged.connect(lambda index: _on_element_merged_para_tab_changed(viewer_instance, index))
                setattr(tab_widget, "_element_merged_para_tab_changed_wired", True)
        except Exception as e:
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[附加参数合并表] Tab页切换信号连接失败: {e}")

        # 连接右键菜单信号
        try:
            if not getattr(tab_widget, "_element_merged_para_context_wired", False):
                from PyQt5.QtCore import Qt
                tab_widget.tabBar().setContextMenuPolicy(Qt.CustomContextMenu)
                tab_widget.tabBar().customContextMenuRequested.connect(lambda pos: _on_element_merged_para_tab_right_menu(viewer_instance, pos))
                setattr(tab_widget, "_element_merged_para_context_wired", True)
        except Exception as e:
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[附加参数合并表] 右键菜单信号连接失败: {e}")

        try:
            from modules.cailiaodingyi.controllers.style import skip_tab_bar_focus
            skip_tab_bar_focus(tab_widget)
        except Exception:
            pass

        # 初始化PlusTabManager（在创建完所有Tab页后）
        try:
            # 如果PlusTabManager已存在，先清理
            if hasattr(viewer_instance, 'fixed_saddle_plus_mgr'):
                try:
                    # 断开信号连接
                    viewer_instance.fixed_saddle_plus_mgr.tw.tabBar().tabBarClicked.disconnect()
                    viewer_instance.fixed_saddle_plus_mgr.tw.removeEventFilter(viewer_instance.fixed_saddle_plus_mgr)
                    viewer_instance.fixed_saddle_plus_mgr.tw.tabBar().removeEventFilter(viewer_instance.fixed_saddle_plus_mgr)
                except:
                    pass
                del viewer_instance.fixed_saddle_plus_mgr

            # 将_add_single_element_merged_para_tab_copy_only方法绑定到viewer_instance
            if not hasattr(viewer_instance, '_add_single_element_merged_para_tab_copy_only'):
                def wrapper_add_element_merged_para_tab(source_tab_index, source_tab_name):
                    return _add_single_element_merged_para_tab_copy_only(viewer_instance, source_tab_index, source_tab_name)
                viewer_instance._add_single_element_merged_para_tab_copy_only = wrapper_add_element_merged_para_tab

            # 创建新的PlusTabManager
            viewer_instance.fixed_saddle_plus_mgr = PlusTabManager(
                tab_widget,
                viewer_instance._add_single_element_merged_para_tab_copy_only
            )
            # print("[附加参数合并表] PlusTabManager 初始化完成")

            # 延迟刷新PlusTabManager状态，确保UI完全渲染后显示"+"按钮
            def delayed_refresh():
                try:
                    if hasattr(viewer_instance, 'fixed_saddle_plus_mgr'):
                        mgr = viewer_instance.fixed_saddle_plus_mgr
                        # print(f"[附加参数合并表] PlusTabManager 状态: _ready={mgr._ready}, _plus_as_tab={mgr._plus_as_tab}")
                        # print(f"[附加参数合并表] TabWidget 可见性: {tab_widget.isVisible()}, TabBar可见性: {tab_widget.tabBar().isVisible()}")
                        # print(f"[附加参数合并表] TabBar宽度: {tab_widget.tabBar().width()}")
                        # print(f"[附加参数合并表] 当前Tab数量: {tab_widget.count()}")

                        mgr.refresh_after_model_change()
                        mgr.update_mode()  # 强制更新模式

                        # print(f"[附加参数合并表] 刷新后状态: _ready={mgr._ready}, _plus_as_tab={mgr._plus_as_tab}")
                        # print(f"[附加参数合并表] 角落按钮可见性: {mgr._btn.isVisible()}")
                        # print(f"[附加参数合并表] 页签中是否有'+': {any(tab_widget.tabText(i) == '+' for i in range(tab_widget.count()))}")
                        # print("[附加参数合并表] PlusTabManager 延迟刷新完成")
                except Exception as e:
                    # print(f"[附加参数合并表] PlusTabManager 延迟刷新失败: {e}")
                    import traceback
                    traceback.print_exc()

            QTimer.singleShot(100, delayed_refresh)  # 100ms后刷新

        except Exception as e:
            # print(f"[附加参数合并表] PlusTabManager 初始化失败: {e}")
            import traceback
            traceback.print_exc()

    except Exception as e:
        print(f"[附加参数合并表] UI渲染失败: {e}")


def render_element_merged_para_table_data(table, data, element_name=None):
    """将元件附加参数合并表数据填充到表格中，根据元件类型显示不同参数"""
    from PyQt5.QtWidgets import QTableWidgetItem
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QHeaderView
    
    if not data:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[{element_name or '元件'}] 没有数据需要填充")
        return
    
    if DEBUG_VERBOSE_DEFINE_UI:
        print(f"[render_element_merged_para_table_data] 接收到 element_name: {element_name}")
    
    # 根据参数名称分组数据（保留库中首次出现顺序）
    param_groups = {}
    for item in data:
        param_name = (item.get('参数名称') or '').strip()
        if param_name and param_name not in param_groups:
            param_groups[param_name] = item

    # 软优先顺序：只影响排序，不作为白名单过滤。
    # 最终只显示库里真实存在的参数 → 容器有「内件重量…」才显示，换热器没有则不显示。
    preferred_by_element = {
        "支座": [
            '支座型式',
            '支座标准',
            '支座型号',
            '鞍座高度',
            '腐蚀裕量',
            '内件重量占容器重量百分比',
            '元件名称',
            '材料类型',
            '材料牌号',
            '材料标准',
            '供货状态',
            '锻件级别',
        ],
        "铭牌": [
            '元件名称',
            '材料类型',
            '材料牌号',
            '材料标准',
            '供货状态',
            '锻件级别',
            '铭牌附属元件',
            '表面处理工艺',
        ],
        "保温装置": [
            '元件名称',
            '材料类型',
            '材料牌号',
            '材料标准',
            '供货状态',
            '锻件级别',
            '螺柱型式',
            '表面处理工艺',
        ],
    }

    preferred = preferred_by_element.get(element_name) or []
    display_params = [p for p in preferred if p in param_groups]
    for p in param_groups:
        if p not in display_params:
            display_params.append(p)

    if DEBUG_VERBOSE_DEFINE_UI:
        print(f"[{element_name or '元件'}] 按库渲染参数: {display_params}")
    
    # 完全模仿render_additional_info_table的逻辑
    with FreezeUI(table):   # 🚩 批量操作前冻结
        table.setRowCount(0)
        table.clearContents()
        headers = ["参数名称", "参数值", "参数单位"]
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setRowCount(len(display_params))
        
        # 按照指定顺序渲染数据（全部来自库）
        for row_idx, param_name in enumerate(display_params):
            row_data = param_groups[param_name]
            
            # 渲染三列数据
            for col_idx, header_name in enumerate(headers):
                # 获取原始值
                raw_value = row_data.get(header_name, "")
                
                # 初始化显示值
                display_value = raw_value
                
                # 对元件名称进行特殊处理：解析JSON数组并显示所有选中的选项
                if param_name == "元件名称" and header_name == "参数值":
                    val = str(raw_value).strip()
                    if val.startswith("[") and val.endswith("]"):
                        try:
                            import json
                            parsed_options = json.loads(val)
                            if parsed_options:
                                display_value = "、".join(parsed_options)
                            else:
                                display_value = ""
                        except json.JSONDecodeError:
                            display_value = ""
                    elif val == "":
                        display_value = ""
                    else:
                        display_value = val
                
                item = QTableWidgetItem(str(display_value))
                item.setTextAlignment(Qt.AlignCenter)
                # ✅ 设置只读（不可编辑）列：参数名称 和 参数单位
                if col_idx in [0, 2]:  # 参数名称列 和 参数单位列
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                table.setItem(row_idx, col_idx, item)
    
    # print(f"[附加参数合并表] 数据填充完成，表格行数: {table.rowCount()}")


def _install_element_merged_para_tooltip_updater(table):
    """
    为元件附加参数合并表表格安装动态更新悬停提示的机制
    当表格内容变化时，自动更新悬停提示
    """
    def combo_formatter(combo: QComboBox, row: int, col: int):
        text = combo.currentText().strip()
        return f"当前选择: {text}" if text else "请选择选项"

    def item_formatter(item: QTableWidgetItem, row: int, col: int):
        text = (item.text() or "").strip()
        if text:
            return text
        if col == 0:
            param_name = (table.item(row, col).text() if table.item(row, col) else "").strip()
            return f"参数名: {param_name}" if param_name else ""
        return "点击编辑"

    ensure_table_tooltip_updater(
        table,
        combo_formatter=combo_formatter,
        item_formatter=item_formatter,
    )



# ===== 通用的显隐控制函数（替代所有专用显隐控制函数） =====
def control_param_visibility(table, element_name, trigger_param_name, trigger_param_value, target_param_name, param_col, value_col, default_visible=False, default_value=None):
    """
    通用的参数显隐控制函数
    
    Args:
        table: QTableWidget表格对象
        element_name: 元件名称，如"支座"、"铭牌"
        trigger_param_name: 触发参数名称，如"支座型式"、"材料类型"
        trigger_param_value: 触发参数值，如"鞍式支座"、"钢板"
        target_param_name: 目标参数名称，如"鞍座高度"、"表面处理工艺"
        param_col: 参数列索引
        value_col: 值列索引
        default_visible: 当未找到规则时的默认行为，True表示默认显示，False表示默认隐藏
        default_value: 如果显示且值为空时设置默认值（可选）
    
    Returns:
        bool: True表示显示，False表示隐藏
    """
    try:
        # 查询显隐规则（无论触发参数值是否为空）
        found, rule_show = check_param_visibility_rule(element_name, trigger_param_name, trigger_param_value or "", target_param_name)
        if found:
            # 找到了规则，使用规则值
            show_param = rule_show
        else:
            # 未找到规则，使用默认行为
            show_param = default_visible
        
        # 查找目标参数行
        for row in range(table.rowCount()):
            pitem = table.item(row, param_col)
            if pitem and pitem.text().strip() == target_param_name:
                # 控制整行的显示/隐藏
                table.setRowHidden(row, not show_param)
                if DEBUG_VERBOSE_DEFINE_UI:
                    print(f"[{element_name}显隐] {target_param_name}行{row}: {trigger_param_name}='{trigger_param_value}' -> {'显示' if show_param else '隐藏'}")
                
                # 如果显示且值为空且有默认值，设置默认值
                if show_param and default_value is not None:
                    vitem = table.item(row, value_col)
                    if vitem and (not vitem.text() or vitem.text().strip() == ""):
                        vitem.setText(default_value)
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[{element_name}显隐] {target_param_name}默认值设置为: {default_value}")
                break
        
        return show_param
                
    except Exception as e:
        print(f"[{element_name}显隐] 控制失败: {e}")
        return False


# ===== 支座显隐控制函数（保留原有接口，内部调用通用函数） =====
def control_saddle_height_visibility(table, support_type, param_col, value_col):
    """根据支座型式控制鞍座高度的显隐"""
    return control_param_visibility(table, "支座", "支座型式", support_type, "鞍座高度", param_col, value_col, default_visible=False)

def control_corrosion_allowance_visibility(table, support_standard, param_col, value_col):
    """根据支座标准控制腐蚀裕量的显隐"""
    return control_param_visibility(table, "支座", "支座标准", support_standard, "腐蚀裕量", param_col, value_col, default_visible=True)

def control_support_model_visibility(table, support_standard, param_col, value_col):
    """根据支座标准控制支座型号的显隐"""
    return control_param_visibility(table, "支座", "支座标准", support_standard, "支座型号", param_col, value_col, default_visible=True)

# ===== 铭牌显隐控制函数（保留原有接口，内部调用通用函数） =====
def control_surface_treatment_visibility(table, material_type, param_col, value_col):
    """根据材料类型控制表面处理工艺的显隐"""
    element_name = getattr(table, "_element_name", None) or "铭牌"
    default_show = (material_type == "钢棒")
    return control_param_visibility(table, element_name, "材料类型", material_type, "表面处理工艺", param_col, value_col, default_visible=default_show, default_value="/")

def control_forging_grade_visibility(table, material_type, param_col, value_col):
    element_name = getattr(table, "_element_name", None) or "支座"
    default_show = (material_type == "钢锻件")
    return control_param_visibility(table, element_name, "材料类型", material_type, "锻件级别", param_col, value_col, default_visible=default_show, default_value="Ⅱ")

def control_nameplate_accessory_visibility(viewer_instance, param_col, value_col):
    """
    控制"铭牌附属元件"的跨tab页显隐
    
    规则：
    1. 若所有tab页都不含"铭牌垫板"和"铭牌支架"，则所有tab页都不显示"铭牌附属元件"
    2. 若存在"铭牌垫板"tab页且存在"铭牌支架"tab页，则在"铭牌垫板"tab页显示"铭牌附属元件"（优先）
    3. 若不存在"铭牌垫板"但存在"铭牌支架"tab页，则在"铭牌支架"tab页显示"铭牌附属元件"
    4. 若只存在"铭牌垫板"tab页，在该tab页显示"铭牌附属元件"
    """
    try:
        if not hasattr(viewer_instance, 'dynamic_element_merged_para_tabs'):
            if DEBUG_VERBOSE_DEFINE_UI:
                print("[铭牌附属元件显隐] 未找到dynamic_element_merged_para_tabs，跳过")
            return
        
        # 第一步：扫描所有tab页，检查是否存在"铭牌垫板"和"铭牌支架"
        has_nameplate_pad = False
        has_nameplate_bracket = False
        
        for tab_name, table in viewer_instance.dynamic_element_merged_para_tabs.items():
            # 获取该tab页的"元件名称"值
            component_names = []
            for row in range(table.rowCount()):
                pitem = table.item(row, param_col)
                if pitem and pitem.text().strip() == "元件名称":
                    vitem = table.item(row, value_col)
                    if vitem:
                        component_names_text = vitem.text().strip()
                        # 解析JSON数组
                        if component_names_text and component_names_text.startswith("["):
                            try:
                                import json
                                component_names = json.loads(component_names_text)
                            except json.JSONDecodeError:
                                # 如果不是JSON格式，按"、"分割
                                component_names = [x.strip() for x in component_names_text.split("、") if x.strip()]
                        else:
                            # 如果不包含JSON格式，按"、"分割
                            component_names = [x.strip() for x in component_names_text.split("、") if x.strip()]
                        break
            
            # 检查是否包含"铭牌垫板"或"铭牌支架"
            if "铭牌垫板" in component_names:
                has_nameplate_pad = True
            if "铭牌支架" in component_names:
                has_nameplate_bracket = True
        
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[铭牌附属元件显隐] 扫描结果: 铭牌垫板={has_nameplate_pad}, 铭牌支架={has_nameplate_bracket}")
        product_id = getattr(viewer_instance, 'product_id', None)
        clicked_data = getattr(viewer_instance, 'clicked_element_data', {}) or {}
        element_id = clicked_data.get('元件ID', None)
        
        # 第二步：根据规则决定每个tab页是否显示"铭牌附属元件"
        show_map = {}
        acc_values = {}
        acc_rows = {}
        tabs_to_clear = []
        for tab_name, table in viewer_instance.dynamic_element_merged_para_tabs.items():
            # 获取该tab页的"元件名称"值
            component_names = []
            for row in range(table.rowCount()):
                pitem = table.item(row, param_col)
                if pitem and pitem.text().strip() == "元件名称":
                    vitem = table.item(row, value_col)
                    if vitem:
                        component_names_text = vitem.text().strip()
                        # 解析JSON数组
                        if component_names_text and component_names_text.startswith("["):
                            try:
                                import json
                                component_names = json.loads(component_names_text)
                            except json.JSONDecodeError:
                                component_names = [x.strip() for x in component_names_text.split("、") if x.strip()]
                        else:
                            component_names = [x.strip() for x in component_names_text.split("、") if x.strip()]
                        break
            
            # 判断该tab页是否应该显示"铭牌附属元件"
            should_show = False
            
            if has_nameplate_pad and has_nameplate_bracket:
                # 规则2：若存在"铭牌垫板"tab页且存在"铭牌支架"tab页，则在"铭牌垫板"tab页显示
                if "铭牌垫板" in component_names:
                    should_show = True
            elif not has_nameplate_pad and has_nameplate_bracket:
                # 规则3：若不存在"铭牌垫板"但存在"铭牌支架"tab页，则在"铭牌支架"tab页显示
                if "铭牌支架" in component_names:
                    should_show = True
            elif has_nameplate_pad and not has_nameplate_bracket:
                # 规则4：若只存在"铭牌垫板"tab页，在该tab页显示
                if "铭牌垫板" in component_names:
                    should_show = True
            # 规则1：若所有tab页都不含"铭牌垫板"和"铭牌支架"，则所有tab页都不显示（should_show保持为False）
            
            # 应用显隐控制
            for row in range(table.rowCount()):
                pitem = table.item(row, param_col)
                if pitem and pitem.text().strip() == "铭牌附属元件":
                    table.setRowHidden(row, not should_show)
                    show_map[tab_name] = should_show
                    vitem = table.item(row, value_col)
                    acc_values[tab_name] = (vitem.text().strip() if vitem else "")
                    acc_rows[tab_name] = row
                    if not should_show and acc_values.get(tab_name):
                        tabs_to_clear.append(tab_name)
                    if DEBUG_VERBOSE_DEFINE_UI:
                        print(f"[铭牌附属元件显隐] Tab页{tab_name}: 元件名称={component_names} -> {'显示' if should_show else '隐藏'}")
                    break

        try:
            if product_id and element_id and show_map:
                target_tabs = [tn for tn, sh in show_map.items() if sh]
                conn = get_connection(**db_config_1)
                try:
                    with conn.cursor() as cursor:
                        cursor.execute(
                            """
                            UPDATE 产品设计活动表_元件附加参数合并表 
                            SET 参数值 = '' 
                            WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '铭牌附属元件'
                            """,
                            (product_id, element_id)
                        )
                        if target_tabs:
                            target = target_tabs[0]
                            r = acc_rows.get(target)
                            table_target = viewer_instance.dynamic_element_merged_para_tabs.get(target)
                            if table_target is not None and r is not None:
                                it = table_target.item(r, value_col)
                                if it:
                                    it.setText("壳体圆筒")
                            cursor.execute(
                                """
                                UPDATE 产品设计活动表_元件附加参数合并表 
                                SET 参数值 = %s 
                                WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s AND 参数名称 = '铭牌附属元件'
                                """,
                                ("壳体圆筒", product_id, element_id, target)
                            )
                    conn.commit()
                finally:
                    conn.close()
        except Exception:
            pass
                    
    except Exception as e:
        print(f"[铭牌附属元件显隐] 控制失败: {e}")
        import traceback
        traceback.print_exc()

def control_insulation_support_stud_type_visibility(viewer_instance, param_col, value_col):  # 新增保温装置
    try:
        if not hasattr(viewer_instance, 'dynamic_element_merged_para_tabs'):
            if DEBUG_VERBOSE_DEFINE_UI:
                print("[保温装置-螺柱型式显隐] 未找到dynamic_element_merged_para_tabs，跳过")
            return

        for tab_name, table in viewer_instance.dynamic_element_merged_para_tabs.items():
            has_stud = False
            # 读取该tab的元件名称
            for row in range(table.rowCount()):
                pitem = table.item(row, param_col)
                if pitem and pitem.text().strip() == "元件名称":
                    vitem = table.item(row, value_col)
                    if vitem:
                        text = vitem.text().strip()
                        if text and text.startswith("[") and text.endswith("]"):
                            try:
                                import json
                                names = json.loads(text)
                            except Exception:
                                names = [x.strip() for x in text.split("、") if x.strip()]
                        else:
                            names = [x.strip() for x in text.split("、") if x.strip()]
                        has_stud = any("螺柱" in (n or "") for n in (names or []))
                    break

            # 应用显隐并在显示时设置默认值
            for row in range(table.rowCount()):
                pitem = table.item(row, param_col)
                if pitem and pitem.text().strip() == "螺柱型式":
                    table.setRowHidden(row, not has_stud)
                    if has_stud:
                        vitem = table.item(row, value_col)
                        if vitem and not vitem.text().strip():
                            vitem.setText("（C）全螺纹螺柱")
                    break
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[保温装置-螺柱型式显隐] Tab页{tab_name}: {'显示' if has_stud else '隐藏'}")  # 新增保温装置
    except Exception as e:
        print(f"[保温装置-螺柱型式显隐] 控制失败: {e}")
        import traceback
        traceback.print_exc()


def apply_element_merged_para_paramname_combobox(table: QTableWidget, param_col: int, value_col: int, viewer_instance, data=None, is_readonly=False):
    """
    处理支座和铭牌等元件的参数联动逻辑
    
    设计思路：
    1. 根据元件名称（从viewer_instance.clicked_element_data获取）进行条件分支
    2. 公共材料联动逻辑：材料类型、材料牌号、材料标准、材料状态/供货状态
    3. 支座特有联动：支座型式、支座标准、支座型号、鞍座高度、腐蚀裕量
    4. 铭牌特有联动：表面处理工艺、螺柱型式
    5. 支持只读模式（非PNO.1 tab页）
    
    参数字段分类：
    - 公共材料字段：材料类型、材料牌号、材料标准、材料状态（铭牌）/供货状态（支座）
    - 支座特有：支座型式、支座标准、支座型号、鞍座高度、腐蚀裕量
    - 铭牌特有：表面处理工艺、螺柱型式
    - 通用字段：元件名称
    """
    try:
        table._viewer_instance = viewer_instance
    except Exception:
        pass
    try:
        import modules.chanpinguanli.bianl as _bianl_ro_lm
        readonly_local_missing = bool(getattr(_bianl_ro_lm, "product_local_files_missing_readonly", False))
    except Exception:
        readonly_local_missing = False

    # 定义只读delegate类 - 模仿非标支座的成功做法
    class ReadOnlyDelegate(QStyledItemDelegate):
        def createEditor(self, parent, option, index):
            # 返回None表示不可编辑
            return None

    # ===== 获取当前元件名称 =====
    def _get_current_element_name() -> str:
        """从viewer_instance.clicked_element_data获取当前元件名称"""
        try:
            clicked_data = getattr(viewer_instance, 'clicked_element_data', None) or {}
            element_name = clicked_data.get('零件名称', '').strip()
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[元件识别] 当前元件名称: {element_name}")
            return element_name
        except Exception as e:
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[元件识别] 获取元件名称失败: {e}")
            return ""

    # ===== 常量集合 =====
    # 公共材料字段（支座和铭牌支架都有的）
    COMMON_MATERIAL_FIELDS = {"材料类型", "材料牌号", "材料标准", "供货状态"}
    
    # 支座特有字段
    FIXED_SADDLE_SPECIFIC_FIELDS = {
        "支座型式", "支座标准", "支座型号", "鞍座高度", "腐蚀裕量", "内件重量占容器重量百分比"
    }
    
    # 铭牌支架特有字段
    NAMEPLATE_SPECIFIC_FIELDS = {"铭牌附属元件"}
    INSULATION_SUPPORT_SPECIFIC_FIELDS = {"螺柱型式"}  # 新增保温装置
    
    # 通用字段
    COMMON_FIELDS = {
        "元件名称"
    }
    
    # 只读参数
    READONLY_PARAMS = {"零件名称"}
    # 合并元件「元件名称」仅展示不可编辑（支座/铭牌）；保温装置可编辑多选。多选下拉逻辑仍保留在安装分支中，便于恢复
    SUPPORT_COMPONENT_NAME_READONLY = True
    COMPONENT_NAME_READONLY_ELEMENTS = frozenset({"支座", "铭牌"})
    
    # 数值参数
    NUMERIC_PARAMS = {"鞍座高度", "腐蚀裕量", "内件重量占容器重量百分比"}
    
    # 下拉参数
    DROPDOWN_PARAMS = {"支座型式", "支座标准", "支座型号", "元件名称", "材料类型", "材料牌号", "材料标准", "供货状态", "铭牌附属元件","螺柱型式", "锻件级别"}
    
    # ===== 公共材料联动逻辑 =====
    def _apply_common_material_linkage(table, param_col, value_col, viewer_instance, is_readonly):
        """公共材料联动逻辑：材料类型、材料牌号、材料标准、材料状态/供货状态"""
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[公共材料联动] 开始处理材料字段联动")
        
        # 这里可以添加材料四字段的联动逻辑
        # 例如：材料类型 -> 材料牌号 -> 材料标准的联动
        # 这个逻辑对支座和铭牌都适用
        
        # TODO: 实现材料联动逻辑
        # 1. 材料类型改变时，更新材料牌号选项
        # 2. 材料牌号改变时，更新材料标准选项
        # 3. 材料标准改变时，更新材料状态/供货状态选项
        pass

    # ===== 支座特有联动逻辑 =====
    def _apply_fixed_saddle_specific_linkage(table, param_col, value_col, viewer_instance, is_readonly):
        """支座特有的联动逻辑：支座型式、支座标准、支座型号、鞍座高度、腐蚀裕量"""
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[支座联动] 开始处理支座特有字段联动")
        
        # 获取当前支座型式、支座标准的值
        support_type = ""
        for row in range(table.rowCount()):
            pitem = table.item(row, param_col)
            if pitem and pitem.text().strip() == "支座型式":
                vitem = table.item(row, value_col)
                if vitem:
                    support_type = vitem.text().strip()
                break
        
        support_standard = ""
        for row in range(table.rowCount()):
            pitem = table.item(row, param_col)
            if pitem and pitem.text().strip() == "支座标准":
                vitem = table.item(row, value_col)
                if vitem:
                    support_standard = vitem.text().strip()
                break
        
        # 应用显隐控制（即使值为空也执行，确保初始状态正确）
        control_saddle_height_visibility(table, support_type, param_col, value_col)
        control_corrosion_allowance_visibility(table, support_standard, param_col, value_col)
        control_support_model_visibility(table, support_standard, param_col, value_col)
        mt = ""
        for r in range(table.rowCount()):
            pi = table.item(r, param_col)
            if pi and pi.text().strip() == "材料类型":
                vi = table.item(r, value_col)
                if vi:
                    mt = vi.text().strip()
                break
        control_forging_grade_visibility(table, mt, param_col, value_col)
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[支座显隐] 已应用所有显隐规则：支座型式='{support_type}', 支座标准='{support_standard}'")

    # ===== 铭牌特有联动逻辑 =====
    def _apply_nameplate_specific_linkage(table, param_col, value_col, viewer_instance, is_readonly):
        """铭牌特有的联动逻辑：铭牌附属元件、表面处理工艺"""
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[铭牌支架联动] 开始处理铭牌支架特有字段联动")
        
        # 获取当前材料类型的值
        material_type = ""
        for row in range(table.rowCount()):
            pitem = table.item(row, param_col)
            if pitem and pitem.text().strip() == "材料类型":
                vitem = table.item(row, value_col)
                if vitem:
                    material_type = vitem.text().strip()
                break
        
        # 使用通用显隐控制函数设置表面处理工艺的显隐（即使材料类型为空也执行，可以隐藏表面处理工艺）
        control_surface_treatment_visibility(table, material_type, param_col, value_col)
        control_forging_grade_visibility(table, material_type, param_col, value_col)

    # ===== 保温支持特有联动逻辑 =====
    def _apply_insulation_support_specific_linkage(table, param_col, value_col, viewer_instance, is_readonly):
        mt = ""
        for r in range(table.rowCount()):
            p = table.item(r, param_col)
            if p and p.text().strip() == "材料类型":
                v = table.item(r, value_col)
                if v:
                    mt = v.text().strip()
                break
        control_surface_treatment_visibility(table, mt, param_col, value_col)
        control_forging_grade_visibility(table, mt, param_col, value_col)
        control_insulation_support_stud_type_visibility(viewer_instance, param_col, value_col)

    # ===== 主逻辑：根据元件名称进行条件分支 =====
    element_name = _get_current_element_name()
    try:
        setattr(table, "_element_name", element_name)
    except Exception:
        pass
    
    # 公共的材料联动逻辑（对所有元件都适用）
    _apply_common_material_linkage(table, param_col, value_col, viewer_instance, is_readonly)
    
    # 根据元件名称应用特定联动
    if element_name == "支座":
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[元件联动] 检测到支座，应用支座特有联动逻辑")
        _apply_fixed_saddle_specific_linkage(table, param_col, value_col, viewer_instance, is_readonly)
    elif element_name in ["铭牌"]:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[元件联动] 检测到铭牌，应用铭牌特有联动逻辑")
        _apply_nameplate_specific_linkage(table, param_col, value_col, viewer_instance, is_readonly)
    elif element_name in ["保温装置"]:  # 新增保温装置
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[元件联动] 检测到保温装置，应用特有联动逻辑")  # 新增保温装置
        _apply_insulation_support_specific_linkage(table, param_col, value_col, viewer_instance, is_readonly)  # 新增保温装置
    else:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[元件联动] 未知元件类型: {element_name}，跳过特定联动逻辑")

    # ===== 工具函数 =====
    def ensure_editable_item(r, c, txt=""):
        it = table.item(r, c)
        if it is None:
            it = QTableWidgetItem(txt); table.setItem(r, c, it)
        it.setTextAlignment(Qt.AlignCenter)
        it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
        return it
    def ensure_readonly_item(r, c, txt=""):
        it = table.item(r, c)
        if it is None:
            it = QTableWidgetItem(txt); table.setItem(r, c, it)
        it.setTextAlignment(Qt.AlignCenter)
        it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
        return it


    # 从数据库获取参数选项
    def get_options_from_database(param_name):
        """从数据库获取参数的可选值"""
        try:
            # 如果是元件名称，根据元件类型返回不同的选项
            if param_name == "元件名称":
                element_name = _get_current_element_name()
                
                # 如果是铭牌或铭牌支架，返回固定选项
                if element_name in ["铭牌"]:
                    all_options = ["铭牌垫板", "铭牌支架", "铭牌板", "铆钉"]
                    # 获取其他Tab页已选的选项（用于过滤）
                    selected_in_other_tabs = get_selected_component_names_from_other_tabs(table, None)
                    available_options = [opt for opt in all_options if opt not in selected_in_other_tabs]
                    if DEBUG_VERBOSE_DEFINE_UI:
                        print(f"[铭牌] 元件名称总可选: {all_options}, 其他Tab已选: {selected_in_other_tabs}, 当前Tab可选: {available_options}")
                    return available_options
                if element_name in ["保温装置"]:  # 新增保温装置
                    all_options = list(INSULATION_COMPONENT_OPTIONS)
                    selected_in_other_tabs = get_selected_component_names_from_other_tabs(table, None)
                    available_options = [opt for opt in all_options if opt not in selected_in_other_tabs]
                    if DEBUG_VERBOSE_DEFINE_UI:
                        print(f"[保温装置] 元件名称总可选: {all_options}, 其他Tab已选: {selected_in_other_tabs}, 当前Tab可选: {available_options}")  # 新增保温装置
                    return available_options
                
                # 如果是支座，从数据库或表格数据中解析
                if element_name == "支座":
                    # 从数据库获取支座型式对应的元件名称选项
                    from modules.cailiaodingyi.db_cnt import get_connection
                    from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_2
                    
                    # 获取支座型式
                    support_type = ""
                    for row in range(table.rowCount()):
                        pitem = table.item(row, param_col)
                        if pitem and pitem.text().strip() == "支座型式":
                            vitem = table.item(row, value_col)
                            if vitem:
                                support_type = vitem.text().strip()
                                break
                    
                    # 从数据库获取元件名称选项
                    if support_type:
                        conn = get_connection(**db_config_2)
                        try:
                            with conn.cursor() as cur:
                                sql = """
                                    SELECT 联动选项 
                                    FROM 法兰参数联动表 
                                    WHERE 主参数名称 = '支座型式' 
                                    AND 主参数值 = %s
                                    AND 被联动参数名称 = '元件名称'
                                """
                                cur.execute(sql, (support_type,))
                                result = cur.fetchone()
                                if result and result["联动选项"]:
                                    import json
                                    options = json.loads(result["联动选项"])
                                    if DEBUG_VERBOSE_DEFINE_UI:
                                        print(f"[支座] 从数据库获取元件名称选项: {options}")
                                    return options
                        finally:
                            conn.close()
                    
                    # 如果数据库没有，从表格数据中解析
                    for row in range(table.rowCount()):
                        pitem = table.item(row, param_col)
                        if pitem and pitem.text().strip() == "元件名称":
                            vitem = table.item(row, value_col)
                            if vitem:
                                raw_text = vitem.text().strip()
                                if raw_text:
                                    try:
                                        import json
                                        options = json.loads(raw_text)
                                        if DEBUG_VERBOSE_DEFINE_UI:
                                            print(f"[支座] 从表格数据解析元件名称: {raw_text} -> {options}")
                                        return options
                                    except json.JSONDecodeError:
                                        options = [x.strip() for x in raw_text.split("、") if x.strip()]
                                        if DEBUG_VERBOSE_DEFINE_UI:
                                            print(f"[支座] 从表格数据按逗号分割元件名称: {raw_text} -> {options}")
                                        return options
                    return []
                
                # 其他元件类型，返回空
                return []
            
            from modules.cailiaodingyi.funcs.funcs_pdf_change import get_dependency_mapping_from_db
            
            # 从数据库获取联动规则
            mapping = get_dependency_mapping_from_db()
            
            # 根据参数名获取选项
            if param_name in ["支座型式", "支座标准", "支座型号"]:
                # 从法兰参数联动表获取参数的选项
                from modules.cailiaodingyi.db_cnt import get_connection
                from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_2
                
                conn = get_connection(**db_config_2)
                try:
                    with conn.cursor() as cur:
                        sql = "SELECT DISTINCT 主参数值 FROM 法兰参数联动表 WHERE 主参数名称 = %s"
                        cur.execute(sql, (param_name,))
                        results = cur.fetchall()
                        options = [row["主参数值"] for row in results if row["主参数值"]]
                        # 添加空值选项
                        options = [""] + options
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[支座] 从数据库获取{param_name}选项: {options}")
                        return options
                finally:
                    conn.close()
            elif param_name == "铭牌附属元件":
                # 从参数表获取铭牌附属元件的选项
                from modules.cailiaodingyi.db_cnt import get_connection
                from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_2
                
                if DEBUG_VERBOSE_DEFINE_UI:
                    print(f"[铭牌] 开始从数据库获取铭牌附属元件选项")
                conn = get_connection(**db_config_2)
                try:
                    with conn.cursor() as cur:
                        sql = "SELECT 参数值 FROM 参数表 WHERE 参数名称 = %s"
                        cur.execute(sql, ("铭牌附属元件",))
                        result = cur.fetchone()
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[铭牌] 数据库查询结果: {result}")
                        if result and result["参数值"]:
                            import json
                            options = json.loads(result["参数值"])
                            # 不添加空值选项，直接返回数据库的值
                            if DEBUG_VERBOSE_DEFINE_UI:
                                print(f"[铭牌] 从数据库获取铭牌附属元件选项: {options}")
                            return options
                        else:
                            if DEBUG_VERBOSE_DEFINE_UI:
                                print(f"[铭牌] 数据库中没有找到铭牌附属元件的选项")
                except Exception as e:
                    print(f"[铭牌] 查询铭牌附属元件选项失败: {e}")
                    import traceback
                    traceback.print_exc()
                finally:
                    conn.close()
            elif param_name == "螺柱型式":
                # 从参数表获取保温装置的螺柱型式选项
                from modules.cailiaodingyi.db_cnt import get_connection
                from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_2
                try:
                    conn = get_connection(**db_config_2)
                    with conn.cursor() as cur:
                        sql = "SELECT 参数值 FROM 参数表 WHERE 参数名称 = %s"
                        cur.execute(sql, ("螺柱型式",))
                        result = cur.fetchone()
                        if result and result.get("参数值"):
                            import json
                            options = json.loads(result["参数值"]) or []
                            if DEBUG_VERBOSE_DEFINE_UI:
                                print(f"[保温装置] 从数据库获取螺柱型式选项: {options}")
                            return options
                except Exception as e:
                    print(f"[保温装置] 查询螺柱型式选项失败: {e}")
                    import traceback
                    traceback.print_exc()
                finally:
                    try:
                        conn.close()
                    except Exception:
                        pass
                # 无数据则返回空列表，不回退到默认
                if DEBUG_VERBOSE_DEFINE_UI:
                    print(f"[保温装置] 数据库未返回螺柱型式选项")
                return []
            else:
                # 其他参数暂时返回空列表，由联动逻辑处理
                return []
                
        except Exception as e:
            print(f"[获取{param_name}选项] 失败: {e}")
            return []

    # ---------- 数值代理 ----------
    class NumericDelegate(QStyledItemDelegate):
        def __init__(self, rule: str, pname_for_tip: str, minmax=None, allowed_texts=None):
            super().__init__(table)
            self.rule = rule
            self.pname = pname_for_tip
            self.minmax = minmax or (None, None, True, True)
            self.allowed_texts = set(allowed_texts or [])

        def highlight_row(self, row):
            """与普通元件 ComboDelegate 一致：Tab/编辑时浅蓝高亮"""
            for r in range(table.rowCount()):
                for c in range(table.columnCount()):
                    item = table.item(r, c)
                    if item:
                        item.setBackground(QColor("#ffffff"))
            for c in range(table.columnCount()):
                item = table.item(row, c)
                if item:
                    item.setBackground(QColor("#d0e7ff"))

        def createEditor(self, parent, option, index):
            self.highlight_row(index.row())
            le = QLineEdit(parent)
            le.setAlignment(Qt.AlignCenter)
            le.setAutoFillBackground(True)
            le.setStyleSheet("""
                QLineEdit{
                    border:none;
                    background:palette(base);
                    font-size:9pt;
                    font-family:"Microsoft YaHei";
                    padding-left:2px;
                }
            """)
            le.editingFinished.connect(lambda: self.commitData.emit(le))
            le.returnPressed.connect(lambda: (self.commitData.emit(le), self.closeEditor.emit(le, QStyledItemDelegate.NoHint)))
            le.installEventFilter(self)
            return le

        def eventFilter(self, editor, ev):
            if isinstance(editor, QLineEdit) and ev.type() == QEvent.FocusOut:
                try:
                    self.commitData.emit(editor)
                except Exception:
                    pass
            return super().eventFilter(editor, ev)

        def setEditorData(self, editor, index):
            editor.setText(index.data() or "")
            editor.selectAll()

        def updateEditorGeometry(self, editor, option, index):
            editor.setGeometry(option.rect)

        def setModelData(self, editor, model, index):
            tip = getattr(viewer_instance, "line_tip", None)
            txt = (editor.text() or "").strip()

            def show_tip(msg: str):
                if not tip:
                    return
                tip.setStyleSheet("color:red;")
                tip.setText(msg)
                QTimer.singleShot(0, lambda: (tip.setStyleSheet("color:red;"), tip.setText(msg)))
                QTimer.singleShot(50, lambda: (tip.setStyleSheet("color:red;"), tip.setText(msg)))

            def clear_tip():
                if tip:
                    tip.setText("")

            if txt == "":
                model.setData(index, "")
                clear_tip()
                return

            # 放行允许字面值
            if txt in self.allowed_texts:
                clear_tip()
                model.setData(index, txt)
                return

            try:
                val = float(txt)
                ok = True
                limit_msg = "有效数值"

                if self.rule == "gt0":
                    ok = (val > 0)
                    limit_msg = "大于 0"
                elif self.rule == "ge0":
                    ok = (val >= 0)
                    limit_msg = "大于等于 0"
                elif self.rule == "range":
                    lo, hi, lo_inc, hi_inc = self.minmax
                    parts = []
                    if lo is not None:
                        ok = ok and (val >= lo if lo_inc else val > lo)
                        parts.append(("≥" if lo_inc else ">") + str(lo))
                    if hi is not None:
                        ok = ok and (val <= hi if hi_inc else val < hi)
                        parts.append(("≤" if hi_inc else "<") + str(hi))
                    limit_msg = " 且 ".join(parts) if parts else "有效范围"

                if not ok:
                    extra = f"，或输入：{'、'.join(sorted(self.allowed_texts))}" if self.allowed_texts else ""
                    show_tip(f"第 {index.row() + 1} 行参数'{self.pname}'的值应为{limit_msg}的数字{extra}！")
                    model.setData(index, "")
                    return

                clear_tip()
                model.setData(index, txt)
            except Exception:
                extra = f"，或输入：{'、'.join(sorted(self.allowed_texts))}" if self.allowed_texts else ""
                show_tip(f"第 {index.row() + 1} 行参数'{self.pname}'的值应为数字{extra}！")
                model.setData(index, "")

    # 下拉框代理：复用 controllers.combo.ComboDelegate（含 #d0e7ff Tab/编辑高亮）
    # 勿再定义本地 ComboDelegate，否则会丢掉新 UI 高亮色

    # 1) 单击进入编辑（本地未恢复时禁止，避免 cellClicked 槽强制 table.edit）
    if readonly_local_missing:
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    else:
        table.setEditTriggers(QAbstractItemView.SelectedClicked)

    # 2) 清理 value 列 cellWidget
    for r in range(table.rowCount()):
        if table.cellWidget(r, value_col):
            table.setCellWidget(r, value_col, None)

    # 3) 初次渲染：用总闸防误触发 - 完全模仿apply_paramname_combobox
    table._loading = True
    table.blockSignals(True)
    
    # 获取元件名称
    element_name = _get_current_element_name()
    
    try:
        # 如果是只读模式，根据元件类型设置只读字段
        if is_readonly:
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[支座] 只读模式：根据元件类型设置只读字段 (元件: {element_name})")
            
            # 支座：支座型式、支座标准、支座型号、鞍座高度、腐蚀裕量、内件重量占容器重量百分比只读
            # 铭牌：所有字段都可编辑
            fixed_saddle_readonly_fields = {"支座型式", "支座标准", "支座型号", "鞍座高度", "腐蚀裕量", "内件重量占容器重量百分比"}
            
            for row in range(table.rowCount()):
                pitem = table.item(row, param_col)
                pname = pitem.text().strip() if pitem else ""
                
                # 设置显示值
                cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                ensure_editable_item(row, value_col, cur_text)
                
                # 对于支座，某些字段设置为只读；对于铭牌和铭牌支架，所有字段都可编辑
                if element_name == "支座" and pname in fixed_saddle_readonly_fields:
                    # 支座的特定字段设置为只读（同时清掉 ItemIsEditable，避免 Tab 仍落入）
                    table.setItemDelegateForRow(row, ReadOnlyDelegate(table))
                    ensure_readonly_item(row, value_col, cur_text)
                    if DEBUG_VERBOSE_DEFINE_UI:
                        print(f"[支座] 参数'{pname}'设置为只读模式（支座特有）")
                # 其他字段（包括铭牌的所有字段）保持可编辑，跳过后续逻辑
            
            # 继续执行后续的可编辑逻辑，为可编辑字段设置下拉框等
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[支座] 只读模式：继续设置可编辑字段的下拉框等")
            
            # 为可编辑字段设置下拉框等
            for row in range(table.rowCount()):
                pitem = table.item(row, param_col)
                pname = pitem.text().strip() if pitem else ""
                
                # 跳过已经设置为只读的字段（只对支座）
                if element_name == "支座" and pname in fixed_saddle_readonly_fields:
                    continue
                
                # 只读参数
                if pname in READONLY_PARAMS:
                    table.setItemDelegateForRow(row, None)
                    if table.cellWidget(row, value_col): 
                        table.setCellWidget(row, value_col, None)
                    cur = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                    ensure_readonly_item(row, value_col, cur)
                    continue

                # 材料字段 - 可编辑
                if pname in COMMON_MATERIAL_FIELDS:
                    cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                    ensure_editable_item(row, value_col, cur_text)
                    continue

                # 数值字段（如果在可编辑字段列表中）
                if pname in NUMERIC_PARAMS and (element_name != "支座" or pname not in fixed_saddle_readonly_fields):
                    vitem = table.item(row, value_col)
                    cur_text = vitem.text().strip() if vitem else ""
                    ensure_editable_item(row, value_col, cur_text)
                    if pname == "鞍座高度":
                        table.setItemDelegateForRow(row, NumericDelegate("gt0", pname))
                    elif pname in ("腐蚀裕量", "内件重量占容器重量百分比"):
                        table.setItemDelegateForRow(row, NumericDelegate("ge0", pname))
                    continue

                # 下拉框字段 - 从数据库读取选项
                if pname in DROPDOWN_PARAMS and (element_name != "支座" or pname not in fixed_saddle_readonly_fields):
                    # 从数据库获取选项
                    options = get_options_from_database(pname)
                    
                    # 如果从数据库获取不到选项，使用默认选项
                    if not options:  # 空列表或None
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[支座] 数据库未返回{pname}选项，使用默认选项")
                        if pname == "支座型式":
                            options = ["", "鞍式支座", "耳式支座"]
                        elif pname == "支座标准":
                            options = ["", "NB/T 47065.1", "NB/T 47065.2", "非标支座"]
                        elif pname == "支座型号":
                            options = ["", "A", "BI", "BII", "BIII", "BIV", "BV", "-"]
                        elif pname == "锻件级别":
                            options = ["", "Ⅰ", "Ⅱ", "Ⅲ", "Ⅳ"]
                        elif pname == "元件名称":
                            # 根据元件类型使用不同的默认选项
                            element_name_current = _get_current_element_name()
                            if element_name_current in ["铭牌", "保温装置"]:
                                # 选项已在 get_options_from_database 处理；空列表表示其他 Tab 已占满
                                if DEBUG_VERBOSE_DEFINE_UI:
                                    print(f"[铭牌/保温] 元件名称无可用选项，按只读展示当前值")
                                v = ""
                                for item in (data or []):
                                    if item.get('参数名称') == '元件名称':
                                        v = str(item.get('参数值', '')).strip()
                                        break
                                display_value = ""
                                if v.startswith("[") and v.endswith("]"):
                                    try:
                                        import json
                                        parsed_options = json.loads(v)
                                        display_value = "、".join(parsed_options) if parsed_options else ""
                                    except json.JSONDecodeError:
                                        display_value = ""
                                else:
                                    display_value = v
                                if not display_value:
                                    display_value = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                                if SUPPORT_COMPONENT_NAME_READONLY and element_name_current in COMPONENT_NAME_READONLY_ELEMENTS:
                                    ensure_readonly_item(row, value_col, display_value)
                                    table.setItemDelegateForRow(row, ReadOnlyDelegate(table))
                                else:
                                    table.setItemDelegateForRow(row, None)
                                    ensure_editable_item(row, value_col, display_value)
                                continue
                            else:
                                # 默认使用支座的选项
                                options = ["底板", "腹板", "筋板", "垫板", "盖板"]
                                if DEBUG_VERBOSE_DEFINE_UI:
                                    print(f"[支座] 使用支座的默认元件名称选项: {options}")
                    else:
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[支座] 使用数据库返回的{pname}选项: {options}")
                    
                    if options:
                        # 对于元件名称，需要特殊处理显示值
                        if pname == "元件名称":
                            # 从原始数据中获取JSON值，而不是从表格中读取
                            v = ""
                            for item in data:
                                if item.get('参数名称') == '元件名称':
                                    v = str(item.get('参数值', '')).strip()
                                    break
                            display_value = ""
                            if v.startswith("[") and v.endswith("]"):
                                try:
                                    import json
                                    parsed_options = json.loads(v)
                                    display_value = "、".join(parsed_options) if parsed_options else ""
                                except json.JSONDecodeError:
                                    display_value = ""
                            else:
                                display_value = v
                            
                            # 支座/铭牌：元件名称不可编辑；保温装置走 else 多选下拉
                            if SUPPORT_COMPONENT_NAME_READONLY and element_name in COMPONENT_NAME_READONLY_ELEMENTS:
                                ensure_readonly_item(row, value_col, display_value)
                                table.setItemDelegateForRow(row, ReadOnlyDelegate(table))
                            else:
                                # 设置显示值
                                ensure_editable_item(row, value_col, display_value)
                                # 使用复选下拉框（真正的多选）
                                from modules.cailiaodingyi.controllers.checkcombo import CheckComboDelegate
                                table.setItemDelegateForRow(row, CheckComboDelegate(options, table))
                        else:
                            # 其他参数使用普通下拉框
                            cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                            ensure_editable_item(row, value_col, cur_text)
                            if DEBUG_VERBOSE_DEFINE_UI:
                                print(f"[支座] 为参数'{pname}'创建下拉框，选项: {options}")
                            table.setItemDelegateForRow(row, ComboDelegate(options, table))
                    continue
                
                # 其他字段保持可编辑
                cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                ensure_editable_item(row, value_col, cur_text)
        else:
            # 可编辑模式：使用原有的复杂逻辑
            for row in range(table.rowCount()):
                pitem = table.item(row, param_col)
                pname = pitem.text().strip() if pitem else ""

                # 只读参数
                if pname in READONLY_PARAMS:
                    table.setItemDelegateForRow(row, None)
                    if table.cellWidget(row, value_col): 
                        table.setCellWidget(row, value_col, None)
                    cur = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                    ensure_readonly_item(row, value_col, cur)
                    continue

                # 材料字段 - 暂时设为可编辑，后续会安装材料联动
                if pname in COMMON_MATERIAL_FIELDS:
                    cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                    ensure_editable_item(row, value_col, cur_text)
                    continue

                # 数值字段
                if pname in NUMERIC_PARAMS:
                    vitem = table.item(row, value_col)
                    cur_text = vitem.text().strip() if vitem else ""
                    ensure_editable_item(row, value_col, cur_text)
                    if pname == "鞍座高度":
                        table.setItemDelegateForRow(row, NumericDelegate("gt0", pname))
                    elif pname in ("腐蚀裕量", "内件重量占容器重量百分比"):
                        table.setItemDelegateForRow(row, NumericDelegate("ge0", pname))
                    continue

                # 下拉框字段 - 从数据库读取选项
                if pname in DROPDOWN_PARAMS:
                    # 从数据库获取选项
                    options = get_options_from_database(pname)
                    
                    # 如果从数据库获取不到选项，使用默认选项
                    if not options:  # 空列表或None
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[支座] 数据库未返回{pname}选项，使用默认选项")
                        if pname == "支座型式":
                            options = ["", "鞍式支座", "耳式支座"]
                        elif pname == "支座标准":
                            options = ["", "NB/T 47065.1", "NB/T 47065.2", "非标支座"]
                        elif pname == "支座型号":
                            options = ["", "A", "BI", "BII", "BIII", "BIV", "BV", "-"]
                        elif pname == "锻件级别":
                            options = ["", "Ⅰ", "Ⅱ", "Ⅲ", "Ⅳ"]
                        elif pname == "元件名称":
                            # 根据元件类型使用不同的默认选项
                            element_name_current = _get_current_element_name()
                            if element_name_current in ["铭牌", "保温装置"]:
                                # 选项已在 get_options_from_database 处理；空列表表示其他 Tab 已占满
                                if DEBUG_VERBOSE_DEFINE_UI:
                                    print(f"[铭牌/保温] 元件名称无可用选项，按只读展示当前值")
                                v = ""
                                for item in (data or []):
                                    if item.get('参数名称') == '元件名称':
                                        v = str(item.get('参数值', '')).strip()
                                        break
                                display_value = ""
                                if v.startswith("[") and v.endswith("]"):
                                    try:
                                        import json
                                        parsed_options = json.loads(v)
                                        display_value = "、".join(parsed_options) if parsed_options else ""
                                    except json.JSONDecodeError:
                                        display_value = ""
                                else:
                                    display_value = v
                                if not display_value:
                                    display_value = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                                if SUPPORT_COMPONENT_NAME_READONLY and element_name_current in COMPONENT_NAME_READONLY_ELEMENTS:
                                    ensure_readonly_item(row, value_col, display_value)
                                    table.setItemDelegateForRow(row, ReadOnlyDelegate(table))
                                else:
                                    table.setItemDelegateForRow(row, None)
                                    ensure_editable_item(row, value_col, display_value)
                                continue
                            else:
                                # 默认使用支座的选项
                                options = ["底板", "腹板", "筋板", "垫板", "盖板"]
                                if DEBUG_VERBOSE_DEFINE_UI:
                                    print(f"[支座] 使用支座的默认元件名称选项: {options}")
                    else:
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[支座] 使用数据库返回的{pname}选项: {options}")
                    
                    if options:
                        # 对于元件名称，需要特殊处理显示值
                        if pname == "元件名称":
                            # 从原始数据中获取JSON值，而不是从表格中读取
                            v = ""
                            for item in data:
                                if item.get('参数名称') == '元件名称':
                                    v = str(item.get('参数值', '')).strip()
                                    break
                            display_value = ""
                            if v.startswith("[") and v.endswith("]"):
                                try:
                                    import json
                                    parsed_options = json.loads(v)
                                    display_value = "、".join(parsed_options) if parsed_options else ""
                                except json.JSONDecodeError:
                                    display_value = ""
                            else:
                                display_value = v
                            
                            # 支座/铭牌：元件名称不可编辑；保温装置走 else 多选下拉
                            if SUPPORT_COMPONENT_NAME_READONLY and element_name in COMPONENT_NAME_READONLY_ELEMENTS:
                                ensure_readonly_item(row, value_col, display_value)
                                table.setItemDelegateForRow(row, ReadOnlyDelegate(table))
                            else:
                                # 设置显示值
                                ensure_editable_item(row, value_col, display_value)
                                # 使用复选下拉框（真正的多选）
                                from modules.cailiaodingyi.controllers.checkcombo import CheckComboDelegate
                                table.setItemDelegateForRow(row, CheckComboDelegate(options, table))
                        else:
                            # 其他参数使用普通下拉框
                            cur_text = table.item(row, value_col).text().strip() if table.item(row, value_col) else ""
                            ensure_editable_item(row, value_col, cur_text)
                            if DEBUG_VERBOSE_DEFINE_UI:
                                print(f"[支座] 为参数'{pname}'创建下拉框，选项: {options}")
                            table.setItemDelegateForRow(row, ComboDelegate(options, table))
                    continue


    finally:
        table.blockSignals(False)
        table._loading = False

    # 4) 根据当前数据值设置初始联动状态
    try:
        # 获取当前支座型式的值
        current_support_type = None
        for row in range(table.rowCount()):
            pitem = table.item(row, param_col)
            if pitem and pitem.text().strip() == "支座型式":
                vitem = table.item(row, value_col)
                if vitem:
                    current_support_type = vitem.text().strip()
                break
        
        # ★ 修复：无论值是否为空，都要初始化_old_属性，确保联动逻辑能正确触发
        setattr(table, "_old_支座型式", current_support_type or "")
        
        # 如果支座型式有值，设置相应的联动（不自动更新值，只更新选项）
        if current_support_type:
            # print(f"[支座] 初始联动: 支座型式={current_support_type}")
            # 已在上方初始化_old_属性
            
            # 更新支座标准选项（不自动更新值）
            update_support_standard_options(table, current_support_type, param_col, value_col, auto_update=False, is_readonly=is_readonly)
            # 更新元件名称选项（不自动更新值）
            update_component_name_options(table, current_support_type, param_col, value_col, auto_update=False)
            # 控制鞍座高度的显隐
            control_saddle_height_visibility(table, current_support_type, param_col, value_col)
            
            # 获取当前支座标准的值，设置支座型号联动
            current_support_standard = None
            for row in range(table.rowCount()):
                pitem = table.item(row, param_col)
                if pitem and pitem.text().strip() == "支座标准":
                    vitem = table.item(row, value_col)
                    if vitem:
                        current_support_standard = vitem.text().strip()
                    break
            
            if current_support_standard:
                # print(f"[支座] 初始联动: 支座标准={current_support_standard}")
                # 保存初始值用于后续比较
                setattr(table, "_old_支座标准", current_support_standard)
                
                # 更新支座型号选项（不自动更新值）
                update_support_model_options(table, current_support_standard, param_col, value_col, auto_update=False, is_readonly=is_readonly)
                # 控制腐蚀裕量的显隐
                control_corrosion_allowance_visibility(table, current_support_standard, param_col, value_col)
                
                # 获取当前支座型号的值，设置初始值用于后续比较
                current_support_model = None
                for row in range(table.rowCount()):
                    pitem = table.item(row, param_col)
                    if pitem and pitem.text().strip() == "支座型号":
                        vitem = table.item(row, value_col)
                        if vitem:
                            current_support_model = vitem.text().strip()
                        break
                
                if current_support_model:
                    # print(f"[支座] 初始联动: 支座型号={current_support_model}")
                    # 保存初始值用于后续比较
                    setattr(table, "_old_支座型号", current_support_model)
    except Exception as e:
        print(f"[支座] 初始联动设置失败: {e}")

    # 5) 安装材料四字段联动逻辑 - 完全模仿apply_paramname_combobox
    install_material_delegate_linkage(table, param_col, value_col, viewer_instance)

    def _clear_material_fields_if_component_name_empty(element_name, val):
        # 仅当元件名称真正空了才清材料；部分取消勾选（仍有其它名称）不动材料
        names = parse_component_names_cell(val)
        is_empty = len(names) == 0
        if is_empty:
            print(f"[{element_name}] 元件名称为空，清空材料四字段")
            material_fields = ["材料类型", "材料牌号", "材料标准", "供货状态"]
            table.blockSignals(True)
            try:
                for row in range(table.rowCount()):
                    pitem = table.item(row, param_col)
                    if pitem:
                        pn = pitem.text().strip()
                        if pn in material_fields:
                            vitem = table.item(row, value_col)
                            if vitem:
                                vitem.setText("")
                                old_attr_name = f"_old_{pn}"
                                if hasattr(table, old_attr_name):
                                    setattr(table, old_attr_name, "")
            finally:
                table.blockSignals(False)
            exists_surface = find_row_by_param_name(table, "表面处理工艺", param_col) is not None
            if element_name in ["铭牌", "保温装置"] or exists_surface:
                control_surface_treatment_visibility(table, "", param_col, value_col)
        return is_empty

    # 5) 事件处理 - 完全模仿apply_paramname_combobox
    def _on_item_changed(item: QTableWidgetItem):
        # 总闸
        if getattr(table, "_loading", False):
            return
        if item.column() != value_col:
            return

        r = item.row()
        pitem = table.item(r, param_col)
        if not pitem:
            return

        pname = pitem.text().strip()
        val = (item.text() or "").strip()

        # 支座型式联动逻辑 - 只在值真正改变时触发
        if pname == "支座型式":
            try:
                # 检查值是否真的改变了
                old_value = getattr(table, f"_old_{pname}", "")
                if old_value != val:
                    # print(f"[支座] 支座型式值改变: {old_value} -> {val}")
                    # 更新支座标准选项（自动更新值）
                    update_support_standard_options(table, val, param_col, value_col, auto_update=True, is_readonly=is_readonly)
                    # 更新元件名称选项（自动更新值）
                    update_component_name_options(table, val, param_col, value_col, auto_update=True)
                    # 控制鞍座高度的显隐
                    control_saddle_height_visibility(table, val, param_col, value_col)
                    # 刷新支座示意图
                    try:
                        sel_ids = getattr(viewer_instance, "selected_element_ids", []) or []
                        if len(sel_ids) <= 1:
                            handler = make_on_zhizuo_type_changed(viewer_instance.clicked_element_data, viewer_instance, r)
                            handler(val, pname)
                    except Exception as e:
                        print(f"[支座示意图刷新] 失败: {e}")
                    # 保存当前值
                    setattr(table, f"_old_{pname}", val)
                else:
                    if DEBUG_VERBOSE_DEFINE_UI:
                        print(f"[支座] 支座型式值未改变: {val}")
            except Exception as e:
                print(f"[支座型式联动] 失败: {e}")

        # 支座标准联动逻辑 - 只在值真正改变时触发
        elif pname == "支座标准":
            try:
                # 检查值是否真的改变了
                old_value = getattr(table, f"_old_{pname}", "")
                if old_value != val:
                    # print(f"[支座] 支座标准值改变: {old_value} -> {val}")
                    # 更新支座型号选项（自动更新值）
                    update_support_model_options(table, val, param_col, value_col, auto_update=True, is_readonly=is_readonly)
                    # 控制腐蚀裕量的显隐
                    control_corrosion_allowance_visibility(table, val, param_col, value_col)
                    # 控制支座型号的显隐
                    control_support_model_visibility(table, val, param_col, value_col)
                    # 保存当前值
                    setattr(table, f"_old_{pname}", val)
                else:
                    if DEBUG_VERBOSE_DEFINE_UI:
                        print(f"[支座] 支座标准值未改变: {val}")
            except Exception as e:
                print(f"[支座标准联动] 失败: {e}")

        # 支座型号联动逻辑 - 只在值真正改变时触发
        elif pname == "支座型号":
            try:
                # 检查值是否真的改变了
                old_value = getattr(table, f"_old_{pname}", "")
                # print(f"[调试] 支座型号联动检查: 旧值='{old_value}', 新值='{val}'")
                
                if old_value != val:
                    if DEBUG_VERBOSE_DEFINE_UI:
                        print(f"[支座] 支座型号值改变: {old_value} -> {val}")
                    
                    # 获取公称直径
                    product_id = getattr(viewer_instance, 'product_id', None)
                    # print(f"[调试] 产品ID: {product_id}")
                    
                    if product_id:
                        nominal_diameter = get_nominal_diameter_from_design_table(product_id)
                        # print(f"[调试] 公称直径: {nominal_diameter}")
                        
                        if nominal_diameter:
                            # 查询对应的鞍座高度
                            saddle_height = get_saddle_height_by_model_and_diameter(val, nominal_diameter)
                            # print(f"[调试] 查询到的鞍座高度: {saddle_height}")
                            
                            if saddle_height:
                                # 自动填入鞍座高度（同时更新数据库）
                                # print(f"[调试] 开始更新鞍座高度UI和数据库")
                                update_saddle_height_in_table(table, saddle_height, param_col, value_col, viewer_instance)
                                
                                # 验证UI是否真的更新了
                                for row in range(table.rowCount()):
                                    pitem = table.item(row, param_col)
                                    if pitem and pitem.text().strip() == "鞍座高度":
                                        vitem = table.item(row, value_col)
                                        if vitem:
                                            current_height = vitem.text().strip()
                                            # print(f"[调试] UI中鞍座高度当前值: {current_height}")
                                        break
                            else:
                                if DEBUG_VERBOSE_DEFINE_UI:
                                    print(f"[支座] 未找到型号{val}对应的鞍座高度")
                        else:
                            if DEBUG_VERBOSE_DEFINE_UI:
                                print(f"[支座] 未找到产品{product_id}的公称直径")
                    else:
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[支座] 未找到产品ID")
                    
                    # 保存当前值
                    setattr(table, f"_old_{pname}", val)
                else:
                    if DEBUG_VERBOSE_DEFINE_UI:
                        print(f"[支座] 支座型号值未改变: {val}")
            except Exception as e:
                # print(f"[支座型号联动] 失败: {e}")
                import traceback
                traceback.print_exc()

        # 材料类型联动逻辑（用于铭牌的表面处理工艺显隐）- 只在值真正改变时触发
        elif pname == "材料类型":
            try:
                # 检查值是否真的改变了
                old_value = getattr(table, f"_old_{pname}", "")
                if old_value != val:
                    element_name = _get_current_element_name()
                    if element_name in ["铭牌", "铭牌支架", "保温装置", "支座"]:
                        control_surface_treatment_visibility(table, val, param_col, value_col)
                        control_forging_grade_visibility(table, val, param_col, value_col)
                    # 保存当前值
                    setattr(table, f"_old_{pname}", val)
            except Exception as e:
                print(f"[材料类型联动] 失败: {e}")
        
        # 元件名称联动逻辑（用于铭牌附属元件的跨tab页显隐）- 只在值真正改变时触发
        elif pname == "元件名称":
            try:
                # 检查值是否真的改变了
                old_value = getattr(table, f"_old_{pname}", "")
                if old_value != val:
                    element_name = _get_current_element_name()
                    if element_name in ["铭牌"]:
                        control_nameplate_accessory_visibility(viewer_instance, param_col, value_col)
                    if element_name in ["保温装置"]:
                        control_insulation_support_stud_type_visibility(viewer_instance, param_col, value_col)
                    _clear_material_fields_if_component_name_empty(element_name, val)
                    
                    # 保存当前值
                    setattr(table, f"_old_{pname}", val)
            except Exception as e:
                print(f"[元件名称联动] 失败: {e}")
                import traceback
                traceback.print_exc()
        
        # 参数修改时只更新UI，不保存到数据库
        # 真正的保存和同步逻辑在确定按钮中处理
        # print(f"[支座-参数修改] {pname}={val} (仅UI更新，未保存到数据库)")

    # 6) 单击进入编辑
    def _edit_on_click(r, c):
        if readonly_local_missing:
            return
        idx = table.model().index(r, c)
        it = table.item(r, c)
        if idx.isValid() and it and (it.flags() & Qt.ItemIsEditable):
            table.setCurrentIndex(idx)
            table.edit(idx)

    # 绑定事件
    try:
        table.itemChanged.disconnect()
    except Exception:
        pass
    
    # 对于铭牌/保温装置/支座：即便标记为只读（如支座的后续Tab），下半部分字段仍可编辑，
    # 需要监听 itemChanged 以触发元件名称为空时的材料字段清空等逻辑。
    if not is_readonly or element_name in ["铭牌", "保温装置", "支座"]:  # 支座加入白名单
        table.itemChanged.connect(_on_item_changed)
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[支座] Tab页绑定itemChanged事件（{'可编辑模式' if not is_readonly else '保温装置/铭牌/支座后续Tab页（可编辑字段监听）'}）")
    else:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[支座] Tab页跳过itemChanged事件绑定（只读模式）")

    try:
        table.cellClicked.disconnect()
    except Exception:
        pass
    table.cellClicked.connect(_edit_on_click)
    
    # 在渲染完成后，再次调用铭牌的显隐控制（确保所有Tab页都生效）
    if element_name in ["铭牌"]:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[铭牌显隐] 渲染完成后再次设置显隐规则")
        material_type = ""
        for row in range(table.rowCount()):
            pitem = table.item(row, param_col)
            if pitem and pitem.text().strip() == "材料类型":
                vitem = table.item(row, value_col)
                if vitem:
                    material_type = vitem.text().strip()
                break
        
        control_surface_treatment_visibility(table, material_type, param_col, value_col)
        control_forging_grade_visibility(table, material_type, param_col, value_col)
        
        # 控制"铭牌附属元件"的跨tab页显隐
        control_nameplate_accessory_visibility(viewer_instance, param_col, value_col)
    elif element_name in ["保温装置"]:  # 新增保温装置
        mt = ""
        for row in range(table.rowCount()):
            pitem = table.item(row, param_col)
            if pitem and pitem.text().strip() == "材料类型":
                vitem = table.item(row, value_col)
                if vitem:
                    mt = vitem.text().strip()
                break
        control_surface_treatment_visibility(table, mt, param_col, value_col)
        control_forging_grade_visibility(table, mt, param_col, value_col)
        control_insulation_support_stud_type_visibility(viewer_instance, param_col, value_col)
    elif element_name == "支座":
        # 在渲染完成后，根据当前支座型式刷新示意图
        def _refresh_zhizuo_image():
            try:
                support_type = ""
                for row in range(table.rowCount()):
                    pitem = table.item(row, param_col)
                    if pitem and pitem.text().strip() == "支座型式":
                        vitem = table.item(row, value_col)
                        if vitem:
                            support_type = vitem.text().strip()
                        break
                
                if support_type:
                    comp_name = getattr(viewer_instance, 'clicked_element_data', {}).get('零件名称', '').strip()
                    if comp_name and "支座" in comp_name:
                        # 更新缓存
                        _zhizuo_state_cache.setdefault(comp_name, {})["support_type"] = support_type
                        # 查询并刷新示意图
                        image_path = _query_zhizuo_image(support_type, comp_name)
                        _set_pixmap_if_changed(viewer_instance, image_path)
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[支座示意图] 加载完成后刷新: 支座型式={support_type}, 图片={image_path}")
            except Exception as e:
                print(f"[支座示意图刷新] 失败: {e}")
                import traceback
                traceback.print_exc()
        
        # 延迟执行，确保UI渲染完成
        QTimer.singleShot(100, _refresh_zhizuo_image)


def update_support_standard_options(table, support_type, param_col, value_col, auto_update=True, is_readonly=False):
    """根据支座型式更新支座标准选项 - 从数据库读取联动规则"""
    try:
        if not hasattr(update_support_standard_options, "_cache"):
            update_support_standard_options._cache = {}
        _cached = update_support_standard_options._cache.get(support_type)
        if _cached is not None:
            for row in range(table.rowCount()):
                pitem = table.item(row, param_col)
                if pitem and pitem.text().strip() == "支座标准":
                    options = [""] + [x for x in _cached if x.strip()]
                    if options:
                        if is_readonly:
                            pass
                        else:
                            table.setItemDelegateForRow(row, ComboDelegate(options, table))
                        if auto_update:
                            actual_options = [opt for opt in options if opt.strip()]
                            if len(actual_options) == 1:
                                table.item(row, value_col).setText(actual_options[0])
                            elif len(actual_options) > 1:
                                table.item(row, value_col).setText(actual_options[0])
                            else:
                                table.item(row, value_col).setText("")
                    return
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_2
        
        # 直接从数据库查询联动规则
        conn = get_connection(**db_config_2)
        try:
            with conn.cursor() as cur:
                # 查询该支座型式对应的所有支座标准选项
                sql = """
                    SELECT 联动选项 
                    FROM 法兰参数联动表 
                    WHERE 主参数名称 = %s AND 主参数值 = %s AND 被联动参数名称 = %s
                """
                cur.execute(sql, ("支座型式", support_type, "支座标准"))
                results = cur.fetchall()
                
                # 查找支座标准行
                for row in range(table.rowCount()):
                    pitem = table.item(row, param_col)
                    if pitem and pitem.text().strip() == "支座标准":
                        # 构建选项列表
                        options = [""]  # 始终包含空值选项
                        
                        # 添加所有联动选项
                        for result in results:
                            if result and result["联动选项"]:
                                standard_value = result["联动选项"].strip()
                                if standard_value and standard_value not in options:
                                    options.append(standard_value)
                        
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[支座] 支座型式'{support_type}'联动更新支座标准选项: {options}")
                        try:
                            update_support_standard_options._cache[support_type] = [opt for opt in options if opt.strip()]
                        except Exception:
                            pass
                        
                        # 更新下拉框选项
                        if options:
                            if is_readonly:
                                # 只读模式：不更新delegate，保持只读状态
                                if DEBUG_VERBOSE_DEFINE_UI:
                                    print(f"[支座] 只读模式，跳过支座标准delegate更新")
                            else:
                                # 可编辑模式：使用本地定义的ComboDelegate，而不是重新导入
                                table.setItemDelegateForRow(row, ComboDelegate(options, table))
                            
                            # 只有在用户手动修改时才自动更新值
                            if auto_update:
                                # 过滤掉空字符串，获取实际选项
                                actual_options = [opt for opt in options if opt.strip()]
                                if len(actual_options) == 1:
                                    # 有唯一值就直接填入唯一值
                                    table.item(row, value_col).setText(actual_options[0])
                                    # print(f"[支座] 自动更新支座标准为: {actual_options[0]}")
                                elif len(actual_options) > 1:
                                    # 有多个值就填入第一个
                                    table.item(row, value_col).setText(actual_options[0])
                                    # print(f"[支座] 自动更新支座标准为第一个选项: {actual_options[0]}")
                                else:
                                    # 没有选项就清空
                                    table.item(row, value_col).setText("")
                                    # print(f"[支座] 清空支座标准")
                        break
        finally:
            conn.close()
    except Exception as e:
        print(f"[更新支座标准选项] 失败: {e}")


# 鞍式支座型号：DN 空/落空区间时的全集与默认值（UI 联动）
SADDLE_SUPPORT_STANDARD = "NB/T 47065.1"
SADDLE_MODEL_DEFAULT = "BI"
SADDLE_MODEL_ALL = ["A", "BI", "BII", "BIII", "BIV", "BV"]


def get_saddle_model_options_by_dn(support_standard, shell_dn_mm):
    """
    从《鞍式支座型号适用范围表》按壳程公称直径筛选可选支座型号。
    shell_dn_mm 为空/无法解析时返回 None。
    有 DN 但落在断开区间（无匹配）时返回空列表 []。
    """
    if not support_standard or shell_dn_mm is None:
        return None
    try:
        dn = int(float(shell_dn_mm))
    except (TypeError, ValueError):
        return None
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        conn = get_connection(**db_config_2)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT 支座型号
                    FROM 鞍式支座型号适用范围表
                    WHERE 支座标准 = %s
                      AND DN下限 <= %s
                      AND DN上限 >= %s
                    GROUP BY 支座型号
                    ORDER BY MIN(排序), 支座型号
                    """,
                    (support_standard, dn, dn),
                )
                rows = cur.fetchall() or []
                models = []
                for r in rows:
                    m = (r.get("支座型号") or "").strip()
                    if m and m not in models:
                        models.append(m)
                return models
        finally:
            conn.close()
    except Exception as e:
        print(f"[鞍式支座型号DN筛选] 查询失败: {e}")
        return None


def _resolve_shell_dn_for_support_model(table):
    """
    读取条件输入公称直径(mm)。
    换热器：取「公称直径*」壳程数值；容器 UI 虽显示「数值」，库字段仍为壳程数值。
    """
    try:
        viewer = getattr(table, "_viewer_instance", None)
        product_id = getattr(viewer, "product_id", None) if viewer else None
        if not product_id:
            return None
        return get_shell_nominal_diameter_mm(product_id)
    except Exception:
        return None


def _pick_saddle_model_default(actual_options):
    """条件输入侧纠错用：优先 BI，否则取候选第一项。元件 UI 不调用此函数填值。"""
    actual = [opt for opt in (actual_options or []) if str(opt).strip()]
    if SADDLE_MODEL_DEFAULT in actual:
        return SADDLE_MODEL_DEFAULT
    return actual[0] if actual else ""


def _filter_saddle_models_by_shell_dn(linkage_options, shell_dn):
    """
    鞍式型号候选：
    - DN 为空，或 DN 不在任何型号区间内 → 全部 6 项
    - 否则 → 按适用范围表筛选（与联动表求交，保序）
    返回 (model_options, used_fallback_all)
    """
    base = [m for m in (linkage_options or []) if str(m).strip()]
    if not base:
        base = list(SADDLE_MODEL_ALL)
    base_set = set(base)

    if shell_dn is None:
        return [m for m in SADDLE_MODEL_ALL if m in base_set] or list(SADDLE_MODEL_ALL), True

    allowed = get_saddle_model_options_by_dn(SADDLE_SUPPORT_STANDARD, shell_dn)
    if not allowed:  # None(查询失败) 或 [](落在断开区间)
        return [m for m in SADDLE_MODEL_ALL if m in base_set] or list(SADDLE_MODEL_ALL), True

    filtered = [m for m in allowed if m in base_set]
    if not filtered:
        return [m for m in SADDLE_MODEL_ALL if m in base_set] or list(SADDLE_MODEL_ALL), True
    return filtered, False


def update_support_model_options(table, support_standard, param_col, value_col, auto_update=True, is_readonly=False):
    """根据支座标准更新支座型号下拉可选项；鞍式再按壳程公称直径筛选。不在此强制带入 BI（由条件输入保存负责）。"""
    try:
        support_standard = (support_standard or "").strip()
        shell_dn = _resolve_shell_dn_for_support_model(table)
        try:
            dn_key = int(float(shell_dn)) if shell_dn is not None else "all"
        except (TypeError, ValueError):
            dn_key = "all"
        # 落空区间与有匹配区间缓存键不同：后者用 dn；前者用 (dn, 'fallback')
        cache_suffix = "all"
        if support_standard == SADDLE_SUPPORT_STANDARD and shell_dn is not None:
            _allowed_probe = get_saddle_model_options_by_dn(support_standard, shell_dn)
            cache_suffix = dn_key if _allowed_probe else f"{dn_key}:fallback"
        elif support_standard == SADDLE_SUPPORT_STANDARD:
            cache_suffix = "all"
        else:
            cache_suffix = dn_key
        cache_key = (support_standard, cache_suffix)

        if support_standard != "非标支座":
            if not hasattr(update_support_model_options, "_cache"):
                update_support_model_options._cache = {}
            _cached = update_support_model_options._cache.get(cache_key)
            if _cached is not None:
                for row in range(table.rowCount()):
                    pitem = table.item(row, param_col)
                    if pitem and pitem.text().strip() == "支座型号":
                        options = [""] + list(_cached)
                        if not is_readonly:
                            table.setItemDelegateForRow(row, ComboDelegate(options, table))
                        _apply_support_model_cell_value(
                            table, row, value_col, options, auto_update=auto_update
                        )
                        return

        from modules.cailiaodingyi.db_cnt import get_connection

        conn = get_connection(**db_config_2)
        try:
            with conn.cursor() as cur:
                sql = """
                    SELECT 联动选项
                    FROM 法兰参数联动表
                    WHERE 主参数名称 = %s AND 主参数值 = %s AND 被联动参数名称 = %s
                """
                cur.execute(sql, ("支座标准", support_standard, "支座型号"))
                result = cur.fetchone()

                for row in range(table.rowCount()):
                    pitem = table.item(row, param_col)
                    if not (pitem and pitem.text().strip() == "支座型号"):
                        continue

                    options = [""]
                    model_options = []
                    if result and result.get("联动选项"):
                        try:
                            import json
                            model_options = json.loads(result["联动选项"])
                            if not isinstance(model_options, list):
                                model_options = []
                        except Exception:
                            model_options = [
                                x.strip()
                                for x in str(result["联动选项"]).split(",")
                                if x.strip()
                            ]

                    # 鞍式：DN 空/落空 → 全部 6 项；否则按表筛选
                    if support_standard == SADDLE_SUPPORT_STANDARD:
                        model_options, used_fallback = _filter_saddle_models_by_shell_dn(
                            model_options, shell_dn
                        )
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(
                                f"[支座型号] 鞍式DN筛选 shell_dn={shell_dn} "
                                f"fallback={used_fallback} -> {model_options}"
                            )

                    options.extend(model_options)

                    if is_readonly:
                        if DEBUG_VERBOSE_DEFINE_UI:
                            print(f"[支座] 只读模式，跳过支座型号delegate更新")
                        _apply_support_model_cell_value(
                            table, row, value_col, options, auto_update=False
                        )
                    elif support_standard == "非标支座":
                        from PyQt5.QtWidgets import QStyledItemDelegate

                        class ReadOnlyDelegate(QStyledItemDelegate):
                            def createEditor(self, parent, option, index):
                                return None

                        table.setItemDelegateForRow(row, ReadOnlyDelegate(table))
                        if auto_update:
                            table.item(row, value_col).setText("-")
                            if DEBUG_VERBOSE_DEFINE_UI:
                                print(f"[支座] 非标支座，设置支座型号为固定值: -")
                    else:
                        if options:
                            table.setItemDelegateForRow(row, ComboDelegate(options, table))
                            try:
                                update_support_model_options._cache[cache_key] = [
                                    opt for opt in options if opt.strip()
                                ]
                            except Exception:
                                pass
                            _apply_support_model_cell_value(
                                table, row, value_col, options, auto_update=auto_update
                            )
                    break
        finally:
            conn.close()
    except Exception as e:
        print(f"[更新支座型号选项] 失败: {e}")


def _apply_support_model_cell_value(table, row, value_col, options, auto_update=True):
    """
    元件侧仅配合下拉联动处理单元格，不强制带入 BI、不因 DN 写库：
    - 初次渲染：原样保留（含空值）；用户可清空
    - auto_update（如改支座标准）：仅当当前值不在新候选中时，填候选第一项（历史联动行为）
    DN 冲突写 BI 只在条件输入保存 sync_support_after_condition_dn_change 中处理。
    """
    vitem = table.item(row, value_col)
    if vitem is None:
        return
    actual = [opt for opt in (options or []) if str(opt).strip()]
    cur = (vitem.text() or "").strip()

    if not auto_update:
        # 打开/刷新支座页：不改用户或库中已有值（含空）
        return

    # 改支座标准等：当前合法则保留；否则取候选第一项（不强制 BI）
    if cur == "-":
        return
    if cur and cur in actual:
        return
    if actual:
        vitem.setText(actual[0])
    else:
        vitem.setText("")


def update_component_name_options(table, support_type, param_col, value_col, auto_update=True):
    """根据支座型式更新元件名称选项 - 从数据库读取联动规则并过滤已选择的选项"""
    # 与 apply_element_merged_para_paramname_combobox 一致：支座元件名称不可编辑；改为 False 可恢复多选下拉
    SUPPORT_COMPONENT_NAME_READONLY = True
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_2
        from PyQt5.QtWidgets import QLineEdit, QStyledItemDelegate, QTableWidgetItem
        from PyQt5.QtCore import Qt

        class _ReadOnlyDelegate(QStyledItemDelegate):
            def createEditor(self, parent, option, index):
                return None

        def _lock_component_name_row(row):
            """支座元件名称：去掉可编辑标志并安装只读代理。"""
            it = table.item(row, value_col)
            if it is None:
                it = QTableWidgetItem("")
                table.setItem(row, value_col, it)
            it.setTextAlignment(Qt.AlignCenter)
            it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            table.setItemDelegateForRow(row, _ReadOnlyDelegate(table))

        if not hasattr(update_component_name_options, "_cache"):
            update_component_name_options._cache = {}
        _cached = update_component_name_options._cache.get(support_type)
        if _cached is not None:
            for row in range(table.rowCount()):
                pitem = table.item(row, param_col)
                if pitem and pitem.text().strip() == "元件名称":
                    selected_in_other_tabs = get_selected_component_names_from_other_tabs(table, support_type)
                    available_options = [opt for opt in _cached if opt not in selected_in_other_tabs]
                    if SUPPORT_COMPONENT_NAME_READONLY:
                        # 不可编辑：仅锁定展示；多选下拉逻辑保留在下方 else
                        if not available_options and auto_update and table.item(row, value_col):
                            table.item(row, value_col).setText("")
                        _lock_component_name_row(row)
                    elif available_options:
                        from modules.cailiaodingyi.controllers.checkcombo import CheckComboDelegate
                        table.setItemDelegateForRow(row, CheckComboDelegate(available_options, table))
                    else:
                        table.setItemDelegateForRow(row, None)
                        if auto_update:
                            table.item(row, value_col).setText("")
                    return
        
        # 直接从数据库查询联动规则
        conn = get_connection(**db_config_2)
        try:
            with conn.cursor() as cur:
                sql = """
                    SELECT 联动选项 
                    FROM 法兰参数联动表 
                    WHERE 主参数名称 = %s AND 主参数值 = %s AND 被联动参数名称 = %s
                """
                cur.execute(sql, ("支座型式", support_type, "元件名称"))
                result = cur.fetchone()
                
                # 查找元件名称行
                for row in range(table.rowCount()):
                    pitem = table.item(row, param_col)
                    if pitem and pitem.text().strip() == "元件名称":
                        # 从数据库获取选项并解析JSON数组
                        all_options = []
                        if result and result["联动选项"]:
                            raw_text = result["联动选项"].strip()
                            try:
                                import json
                                # 解析JSON数组
                                all_options = json.loads(raw_text)
                                # print(f"[支座] 联动解析元件名称JSON: {raw_text} -> {all_options}")
                            except json.JSONDecodeError:
                                # 如果不是JSON，按逗号分割
                                all_options = [x.strip() for x in raw_text.split(",") if x.strip()]
                                # print(f"[支座] 联动按逗号分割元件名称: {raw_text} -> {all_options}")
                        update_component_name_options._cache[support_type] = all_options
                        
                        # 获取其他Tab页已选择的元件名称
                        selected_in_other_tabs = get_selected_component_names_from_other_tabs(table, support_type)
                        # print(f"[支座] 其他Tab页已选择的元件名称: {selected_in_other_tabs}")
                        
                        # 过滤掉已选择的选项
                        available_options = [opt for opt in all_options if opt not in selected_in_other_tabs]
                        # print(f"[支座] 当前Tab页可选的元件名称: {available_options}")
                        
                        # 根据可用选项数量决定使用下拉框还是文本框
                        if SUPPORT_COMPONENT_NAME_READONLY:
                            # 支座元件名称不可编辑；原多选下拉逻辑见下方 else
                            if not available_options and auto_update and table.item(row, value_col):
                                table.item(row, value_col).setText("")
                            _lock_component_name_row(row)
                        elif available_options:
                            # 有可选选项，使用复选下拉框
                            from modules.cailiaodingyi.controllers.checkcombo import CheckComboDelegate
                            table.setItemDelegateForRow(row, CheckComboDelegate(available_options, table))
                            
                            # 不要自动更新值，保持当前数据库中的值
                            # 让UI从数据库重新加载数据时显示正确的值
                            # print(f"[支座] 设置元件名称下拉框，可用选项: {available_options}")
                        else:
                            # 没有可选选项，使用文本框
                            # print(f"[支座] 没有可选元件名称，切换到文本框")
                            table.setItemDelegateForRow(row, None)  # 移除下拉框代理
                            
                            # 只有在用户手动修改时才清空
                            if auto_update:
                                table.item(row, value_col).setText("")
                                # print(f"[支座] 清空元件名称")
                        break
        finally:
            conn.close()
    except Exception as e:
        print(f"[更新元件名称选项] 失败: {e}")


def get_all_component_names_from_tabs(product_id, element_id):
    """获取所有Tab页已选择的元件名称集合（通用函数）"""
    try:
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                sql = """
                SELECT 参数值, Tab分类
                FROM 产品设计活动表_元件附加参数合并表
                WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '元件名称' 
                AND 参数值 != '' AND 参数值 != '[]'
                """
                cursor.execute(sql, (product_id, element_id))
                results = cursor.fetchall()
                
                all_selected_names = set()
                for row in results:
                    param_value = row.get('参数值', '')
                    tab_name = row.get('Tab分类', '')
                    if param_value:
                        try:
                            import json
                            names = json.loads(param_value)
                            if isinstance(names, list):
                                all_selected_names.update(names)
                        except json.JSONDecodeError:
                            names = [x.strip() for x in param_value.split('、') if x.strip()]
                            all_selected_names.update(names)
                
                # 返回去重后的集合
                # print(f"[附加参数合并表] 所有Tab页已选择的元件名称: {all_selected_names}")
                return all_selected_names
                
        finally:
            connection.close()
    except Exception as e:
        print(f"[附加参数合并表] 获取所有元件名称失败: {e}")
        return set()



def update_nameplate_material_status(product_id, element_id, is_complete):
    """更新铭牌元件的左侧材料表状态"""
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_1
        
        # 定义状态
        define_status = "已定义" if is_complete else "未定义"
        
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                # 更新铭牌元件的定义状态
                sql = """
                    UPDATE 产品设计活动表_元件材料表
                    SET 定义状态 = %s
                    WHERE 产品ID = %s AND 元件ID = %s
                """
                cursor.execute(sql, (define_status, product_id, element_id))
                updated_count = cursor.rowcount
                
                connection.commit()
                print(f"[铭牌状态更新] 产品{product_id} 铭牌元件定义状态已更新为: {define_status} (更新了{updated_count}行)")
                
        finally:
            connection.close()
            
    except Exception as e:
        print(f"[铭牌状态更新] 更新失败: {e}")
        import traceback
        traceback.print_exc()


def check_nameplate_component_completeness(product_id, element_id):
    """检查铭牌元件完整性
    
    Args:
        product_id: 产品ID
        element_id: 元件ID
        
    Returns:
        tuple: (is_complete, missing_components, all_selected)
               is_complete: True表示所有必需元件都存在，False表示有缺少
               missing_components: 缺少的元件列表
               all_selected: 所有已选择的元件名称集合
    """
    # 获取所有Tab页已选择的元件名称
    all_selected = get_all_component_names_from_tabs(product_id, element_id)
    
    # 必需的元件名称（不包括"铭牌垫板"）
    required_components = {"铭牌支架", "铭牌板", "铆钉"}

    rows = load_element_merged_para_product_data(product_id, element_id) or []

    tab_to_names = {}
    tab_to_materials = {}
    for row in rows:
        tab = (row.get("Tab分类") or "").strip()
        pname = (row.get("参数名称") or "").strip()
        pval = (row.get("参数值") or "").strip()
        if pname == "元件名称":
            names = []
            if pval:
                try:
                    import json
                    parsed = json.loads(pval)
                    if isinstance(parsed, list):
                        names = [str(x).strip() for x in parsed if str(x).strip()]
                    else:
                        names = [x.strip() for x in str(pval).split("、") if x.strip()]
                except Exception:
                    names = [x.strip() for x in pval.split("、") if x.strip()]
            tab_to_names[tab] = set(names)
        elif pname in {"材料类型", "材料牌号", "材料标准", "供货状态"}:
            m = tab_to_materials.setdefault(tab, {})
            m[pname] = pval

    missing_or_incomplete = set()
    for comp in required_components:
        if comp not in all_selected:
            missing_or_incomplete.add(comp)
            continue
        candidate_tabs = [t for t, names in tab_to_names.items() if comp in (names or set())]
        has_complete_materials = False
        for t in candidate_tabs:
            mvals = tab_to_materials.get(t, {})
            if (
                (mvals.get("材料类型") or "").strip()
                and (mvals.get("材料牌号") or "").strip()
                and (mvals.get("材料标准") or "").strip()
                and (mvals.get("供货状态") or "").strip()
            ):
                has_complete_materials = True
                break
        if not has_complete_materials:
            missing_or_incomplete.add(comp)

    is_complete = len(missing_or_incomplete) == 0
    return (is_complete, list(missing_or_incomplete), all_selected)


# 保温装置辅助逻辑（附件表联动 / 结构树强制显示）


def _insulation_attachment_base_name(name: str) -> str:
    """附件表元件名去尾号：保温支撑板1 → 保温支撑板。"""
    s = (name or "").strip()
    if not s:
        return ""
    m = re.match(r"^(.*?)(\d+)$", s)
    return ((m.group(1) if m else s) or "").strip()


def query_insulation_related_attachment_names(product_id):
    """从产品设计活动表_附件表读取与保温装置相关的元件名称（原始值，含编号）。"""
    if not product_id:
        return []
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 元件名称
                FROM 产品设计活动表_附件表
                WHERE 产品ID = %s
                  AND 元件名称 IS NOT NULL
                  AND TRIM(元件名称) <> ''
                """,
                (product_id,),
            )
            rows = cursor.fetchall() or []
        out = []
        for row in rows:
            raw = (row.get("元件名称") if isinstance(row, dict) else (row[0] if row else "")) or ""
            raw = str(raw).strip()
            if not raw:
                continue
            if _insulation_attachment_base_name(raw) in INSULATION_ATTACHMENT_TRIGGER_BASES:
                out.append(raw)
        return out
    except Exception as e:
        print(f"[保温装置] 读取附件表失败: {e}")
        return []
    finally:
        connection.close()


def has_insulation_device_from_attachment(product_id) -> bool:
    """管口定义附件表是否已定义保温支撑板或保温支撑环（含编号变体）。"""
    return bool(query_insulation_related_attachment_names(product_id))


def build_insulation_component_names_from_attachment(product_id):
    """
    按附件表生成合并表初始「元件名称」列表：
    - 有保温支撑板 → 写入 保温支撑板 + 支耳(保温)
    - 有保温支撑环 → 写入 保温支撑环
    """
    has_plate = False
    has_ring = False
    for raw in query_insulation_related_attachment_names(product_id):
        base = _insulation_attachment_base_name(raw)
        if base == "保温支撑板":
            has_plate = True
        elif base == "保温支撑环":
            has_ring = True
    names = []
    if has_plate:
        names.extend(["保温支撑板", "支耳(保温)"])
    if has_ring:
        names.append("保温支撑环")
    # 去重保序
    seen = set()
    ordered = []
    for n in names:
        if n not in seen:
            seen.add(n)
            ordered.append(n)
    return ordered


def find_insulation_device_element_id(product_id):
    """活动库元件材料表中「保温装置」的元件ID。"""
    if not product_id:
        return None
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 元件ID
                FROM 产品设计活动表_元件材料表
                WHERE 产品ID = %s AND 元件名称 = %s
                LIMIT 1
                """,
                (product_id, INSULATION_DEVICE_NAME),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return row.get("元件ID") if isinstance(row, dict) else row[0]
    except Exception as e:
        print(f"[保温装置] 查找元件ID失败: {e}")
        return None
    finally:
        connection.close()


def query_insulation_attachment_bases(product_id) -> set:
    """附件表中当前存在的保温触发基名集合：{'保温支撑板','保温支撑环'}。"""
    bases = set()
    for raw in query_insulation_related_attachment_names(product_id):
        base = _insulation_attachment_base_name(raw)
        if base in INSULATION_ATTACHMENT_TRIGGER_BASES:
            bases.add(base)
    return bases


def _list_insulation_merged_tabs(product_id, element_id):
    """返回 [(Tab分类, Tab_ID), ...]，按 Tab_ID 升序。"""
    if not product_id or element_id is None:
        return []
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT Tab分类, MIN(Tab_ID) AS Tab_ID
                FROM 产品设计活动表_元件附加参数合并表
                WHERE 产品ID = %s AND 元件ID = %s
                GROUP BY Tab分类
                ORDER BY MIN(Tab_ID) ASC
                """,
                (product_id, element_id),
            )
            rows = cursor.fetchall() or []
        out = []
        for row in rows:
            if isinstance(row, dict):
                out.append((str(row.get("Tab分类") or "").strip(), row.get("Tab_ID")))
            else:
                out.append((str(row[0] or "").strip(), row[1] if len(row) > 1 else None))
        return [(n, tid) for n, tid in out if n]
    except Exception as e:
        print(f"[保温装置] 列举Tab失败: {e}")
        return []
    finally:
        connection.close()


def _get_tab_component_names(product_id, element_id, tab_name):
    from modules.cailiaodingyi.funcs.funcs_pdf_change import parse_component_names_cell
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 参数值
                FROM 产品设计活动表_元件附加参数合并表
                WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s AND 参数名称 = '元件名称'
                LIMIT 1
                """,
                (product_id, element_id, tab_name),
            )
            row = cursor.fetchone()
            if not row:
                return []
            raw = (row.get("参数值") if isinstance(row, dict) else row[0]) or ""
            return parse_component_names_cell(str(raw).strip())
    except Exception:
        return []
    finally:
        connection.close()


def _set_tab_component_names(product_id, element_id, tab_name, names) -> bool:
    names = [n for n in (names or []) if str(n).strip()]
    new_val = json.dumps(names, ensure_ascii=False) if names else "[]"
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE 产品设计活动表_元件附加参数合并表
                SET 参数值 = %s
                WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s AND 参数名称 = '元件名称'
                """,
                (new_val, product_id, element_id, tab_name),
            )
            connection.commit()
            return True
    except Exception as e:
        print(f"[保温装置] 写回元件名称失败 tab={tab_name}: {e}")
        try:
            connection.rollback()
        except Exception:
            pass
        return False
    finally:
        connection.close()


def clear_insulation_tab_param_values(product_id, element_id, tab_name) -> bool:
    """清空某 Tab 全部参数值（元件名称写成 []），保留行结构 → 空白 tab。"""
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE 产品设计活动表_元件附加参数合并表
                SET 参数值 = CASE
                    WHEN 参数名称 = '元件名称' THEN '[]'
                    ELSE ''
                END
                WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s
                """,
                (product_id, element_id, tab_name),
            )
            connection.commit()
            return True
    except Exception as e:
        print(f"[保温装置] 清空Tab参数失败 tab={tab_name}: {e}")
        try:
            connection.rollback()
        except Exception:
            pass
        return False
    finally:
        connection.close()


def prune_insulation_tabs_with_empty_component_names(product_id, element_id=None) -> bool:
    """
    元件名称为空的 Tab：
    - 仍有其它 Tab：删除该 Tab 整页数据
    - 只剩最后一个：
        · 附件侧板+环都没了 → 清空全部参数，保留一个空白 Tab
        · 附件侧仍有保温触发 → 只保持名称空，不清材料（避免删板后名称短暂变空把材料清掉，随后又勾上环）
    """
    if not product_id:
        return False
    if element_id is None:
        element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return False
    tabs = _list_insulation_merged_tabs(product_id, element_id)
    if not tabs:
        return False
    changed = False
    empty_tabs = []
    for tab_name, _tid in tabs:
        names = _get_tab_component_names(product_id, element_id, tab_name)
        if not names:
            empty_tabs.append(tab_name)

    if not empty_tabs:
        return False

    allow_blank_clear = not has_insulation_device_from_attachment(product_id)
    remaining = len(tabs)
    for tab_name in empty_tabs:
        if remaining > 1:
            delete_element_merged_para_data_from_db(product_id, element_id, tab_name)
            remaining -= 1
            changed = True
            print(f"[保温装置] 元件名称为空，已删除Tab: {tab_name}")
        else:
            if allow_blank_clear:
                clear_insulation_tab_param_values(product_id, element_id, tab_name)
                changed = True
                print(f"[保温装置] 附件已无板/环，保留空白Tab并清空材料: {tab_name}")
            else:
                # 名称已是 []，材料等参数原样保留
                print(
                    f"[保温装置] Tab[{tab_name}] 元件名称为空但附件仍有保温项，"
                    f"不清空材料（仅取消名称勾选）"
                )
            break
    return changed


def sync_insulation_names_after_attachment_change(product_id, removed_bases=None) -> bool:
    """
    管口附件变更后，按「被删掉的基名」取消元件侧勾选（只改「元件名称」，不主动清材料）：
    - 删了保温支撑板 → 取消「保温支撑板」+「支耳(保温)」
    - 删了保温支撑环 → 取消「保温支撑环」
    - 板+环都没了 → 取消三项，并收成空白 Tab（此时才清空材料）
    某 Tab 名称被取消后若仍有其它勾选：材料保持不动。
    """
    if not product_id:
        return False
    element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return False
    if _count_element_merged_para_rows(product_id, element_id) <= 0:
        return False

    removed_bases = set(removed_bases or [])
    to_remove = set()
    if "保温支撑板" in removed_bases:
        to_remove.add("保温支撑板")
        to_remove.add("支耳(保温)")
    if "保温支撑环" in removed_bases:
        to_remove.add("保温支撑环")
    if not has_insulation_device_from_attachment(product_id):
        to_remove = set(INSULATION_COMPONENT_OPTIONS)

    if not to_remove:
        return False

    changed = False
    for tab_name, _tid in _list_insulation_merged_tabs(product_id, element_id):
        names = _get_tab_component_names(product_id, element_id, tab_name)
        if not names:
            continue
        new_names = [n for n in names if n not in to_remove]
        if new_names != names:
            _set_tab_component_names(product_id, element_id, tab_name, new_names)
            changed = True
            print(f"[保温装置] Tab[{tab_name}] 按附件取消勾选: {names} -> {new_names}")

    if changed or to_remove:
        if prune_insulation_tabs_with_empty_component_names(product_id, element_id):
            changed = True
        try:
            is_complete, _, _ = check_insulation_support_completeness(product_id, element_id)
            update_insulation_support_material_status(product_id, element_id, bool(is_complete))
        except Exception as e:
            print(f"[保温装置] 取消勾选后刷新定义状态失败: {e}")
    return changed


def _find_insulation_tab_containing_name(product_id, element_id, component_name: str):
    """返回包含指定子零件名的 Tab分类；没有则 None。"""
    name = (component_name or "").strip()
    if not name:
        return None
    for tab_name, _tid in _list_insulation_merged_tabs(product_id, element_id):
        names = _get_tab_component_names(product_id, element_id, tab_name)
        if name in names:
            return tab_name
    return None


def _first_insulation_tab_name(product_id, element_id):
    tabs = _list_insulation_merged_tabs(product_id, element_id)
    return tabs[0][0] if tabs else None


def _append_names_to_tab(product_id, element_id, tab_name, names_to_add) -> bool:
    """向某 Tab 的元件名称追加（去重保序）；成功返回是否有变化。"""
    if not tab_name or not names_to_add:
        return False
    cur = _get_tab_component_names(product_id, element_id, tab_name)
    new_names = list(cur)
    changed = False
    for n in names_to_add:
        n = (n or "").strip()
        if n and n not in new_names:
            new_names.append(n)
            changed = True
    if changed:
        _set_tab_component_names(product_id, element_id, tab_name, new_names)
        print(f"[保温装置] Tab[{tab_name}] 按附件追加勾选: {cur} -> {new_names}")
    return changed


def sync_insulation_names_after_attachment_add(product_id, added_bases=None) -> bool:
    """
    管口附件新增保温基名后，把对应勾选补到已有 Tab（不新建 Tab）：
    - 新增「保温支撑环」→ 勾到含「保温支撑板」的 Tab（无板则落到首 Tab）
    - 新增「保温支撑板」→ 「保温支撑板」+「支耳(保温)」都勾到含「保温支撑环」的 Tab
      （支耳若在其他 Tab，先从他页拿掉再放到目标 Tab，避免跨 Tab 重复）
    已存在同名勾选则跳过（幂等）。
    """
    if not product_id:
        return False
    element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return False
    if _count_element_merged_para_rows(product_id, element_id) <= 0:
        return False

    added_bases = set(added_bases or [])
    if not added_bases:
        return False

    changed = False

    # 1) 新增支撑环 → 跟支撑板同 Tab
    if "保温支撑环" in added_bases:
        if not _find_insulation_tab_containing_name(product_id, element_id, "保温支撑环"):
            target = _find_insulation_tab_containing_name(product_id, element_id, "保温支撑板")
            if not target:
                target = _first_insulation_tab_name(product_id, element_id)
            if target and _append_names_to_tab(product_id, element_id, target, ["保温支撑环"]):
                changed = True

    # 2) 新增支撑板 → 板+支耳都跟支撑环同 Tab
    if "保温支撑板" in added_bases:
        if not _find_insulation_tab_containing_name(product_id, element_id, "保温支撑板"):
            target = _find_insulation_tab_containing_name(product_id, element_id, "保温支撑环")
            if not target:
                target = _first_insulation_tab_name(product_id, element_id)
            if target:
                # 支耳与板配套：先从其他 Tab 移除，再与板一起写入目标 Tab
                for tab_name, _tid in _list_insulation_merged_tabs(product_id, element_id):
                    if tab_name == target:
                        continue
                    names = _get_tab_component_names(product_id, element_id, tab_name)
                    if "支耳(保温)" not in names:
                        continue
                    new_names = [n for n in names if n != "支耳(保温)"]
                    _set_tab_component_names(product_id, element_id, tab_name, new_names)
                    changed = True
                    print(f"[保温装置] Tab[{tab_name}] 支耳改挂到支撑板所在Tab，已从本页移除")
                if _append_names_to_tab(
                    product_id, element_id, target, ["保温支撑板", "支耳(保温)"]
                ):
                    changed = True

    if changed:
        if prune_insulation_tabs_with_empty_component_names(product_id, element_id):
            changed = True
        try:
            is_complete, _, _ = check_insulation_support_completeness(product_id, element_id)
            update_insulation_support_material_status(product_id, element_id, bool(is_complete))
        except Exception as e:
            print(f"[保温装置] 追加勾选后刷新定义状态失败: {e}")
    return changed


def blank_insulation_merged_when_no_attachment(product_id, element_id=None) -> bool:
    """
    附件表已无保温触发、但合并表仍有结构（曾定义过）：
    取消全部三项勾选并收成一个空白 Tab；不整表删除（便于左侧仍可见空白详细页）。
    """
    if not product_id:
        return False
    if element_id is None:
        element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return False
    if has_insulation_device_from_attachment(product_id):
        return False
    if _count_element_merged_para_rows(product_id, element_id) <= 0:
        return False
    return sync_insulation_names_after_attachment_change(
        product_id, removed_bases=set(INSULATION_ATTACHMENT_TRIGGER_BASES)
    )


def sync_insulation_merged_component_names_from_attachment(product_id, element_id=None) -> bool:
    """
    附件表有触发时，若首 Tab「元件名称」仍为空/[]/误写成父级名，则按附件规则写入 JSON。
    不覆盖用户已勾选的内容。
    """
    if not product_id or not has_insulation_device_from_attachment(product_id):
        return False
    if element_id is None:
        element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return False
    seed_names = build_insulation_component_names_from_attachment(product_id)
    if not seed_names:
        return False
    first_tab = get_first_tab_for_element(product_id, element_id)
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 参数值
                FROM 产品设计活动表_元件附加参数合并表
                WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s AND 参数名称 = '元件名称'
                LIMIT 1
                """,
                (product_id, element_id, first_tab),
            )
            row = cursor.fetchone()
            cur_val = ""
            if row:
                cur_val = (row.get("参数值") if isinstance(row, dict) else row[0]) or ""
            cur_val = str(cur_val).strip()
            from modules.cailiaodingyi.funcs.funcs_pdf_change import parse_component_names_cell
            parsed = parse_component_names_cell(cur_val)
            # 空、或误写成父级「保温装置」时才灌入
            if parsed and not (len(parsed) == 1 and parsed[0] == INSULATION_DEVICE_NAME):
                return False
            new_val = json.dumps(seed_names, ensure_ascii=False)
            cursor.execute(
                """
                UPDATE 产品设计活动表_元件附加参数合并表
                SET 参数值 = %s
                WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s AND 参数名称 = '元件名称'
                """,
                (new_val, product_id, element_id, first_tab),
            )
            if cursor.rowcount == 0:
                print(f"[保温装置] 首Tab无元件名称行，跳过灌入 product={product_id} element={element_id}")
                connection.rollback()
                return False
            connection.commit()
            print(f"[保温装置] 已从附件表灌入元件名称: {seed_names}")
            return True
    except Exception as e:
        print(f"[保温装置] 灌入元件名称失败: {e}")
        import traceback
        traceback.print_exc()
        try:
            connection.rollback()
        except Exception:
            pass
        return False
    finally:
        connection.close()


def get_insulation_device_visibility_flag(product_id, element_id=None):
    """
    读取保温装置「是否显示」。
    返回 '是' / '否' / None（活动库尚无该行，如初次结构树确认前）。
    """
    if not product_id:
        return None
    if element_id is None:
        element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return None
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 是否显示
                FROM 产品设计活动表_元件材料表
                WHERE 产品ID = %s AND 元件ID = %s
                LIMIT 1
                """,
                (product_id, element_id),
            )
            row = cursor.fetchone()
            if not row:
                return None
            flag = str((row.get("是否显示") if isinstance(row, dict) else row[0]) or "").strip()
            if flag in ("是", "1", "true", "True", "Y", "y"):
                return "是"
            if flag in ("否", "0", "false", "False", "N", "n"):
                return "否"
            return None
    except Exception as e:
        print(f"[保温装置] 读取是否显示失败: {e}")
        return None
    finally:
        connection.close()


def _insulation_left_materials_blank(product_id, element_id) -> bool:
    """左侧元件材料表四字段是否均为空（结构树清空后的典型状态）。"""
    if not product_id or element_id is None:
        return False
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 材料类型, 材料牌号, 材料标准, 供货状态
                FROM 产品设计活动表_元件材料表
                WHERE 产品ID = %s AND 元件ID = %s
                LIMIT 1
                """,
                (product_id, element_id),
            )
            row = cursor.fetchone()
            if not row:
                return False
            if isinstance(row, dict):
                vals = [row.get("材料类型"), row.get("材料牌号"), row.get("材料标准"), row.get("供货状态")]
            else:
                vals = list(row[:4])
            return all(not str(v or "").strip() for v in vals)
    except Exception:
        return False
    finally:
        connection.close()


def _insulation_merged_has_material_values(product_id, element_id) -> bool:
    """合并表是否已有材料参数（用于区分场景③已灌模板 vs 场景②仅清空）。"""
    if not product_id or element_id is None:
        return False
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 参数值
                FROM 产品设计活动表_元件附加参数合并表
                WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '材料类型'
                LIMIT 5
                """,
                (product_id, element_id),
            )
            rows = cursor.fetchall() or []
            for row in rows:
                val = (row.get("参数值") if isinstance(row, dict) else row[0]) or ""
                if str(val).strip():
                    return True
            return False
    except Exception:
        return False
    finally:
        connection.close()


def restore_insulation_left_material_from_template(product_id, element_id=None) -> bool:
    """
    从材料库「元件材料模板表」恢复保温装置左侧零件列表行
    （材料类型/牌号/标准/供货状态/有无覆层/示意图）。
    不照搬模板「定义状态」——由 refresh_insulation_define_status 按 Tab 重算。
    场景③：结构树清空过左侧，合并表已从模板灌入后，左侧仍为空时调用。
    """
    if not product_id:
        return False
    if element_id is None:
        element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return False

    template_name = ""
    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 模板名称
                FROM 产品设计活动表_元件材料表
                WHERE 产品ID = %s AND 元件ID = %s
                LIMIT 1
                """,
                (product_id, element_id),
            )
            row = cursor.fetchone()
            if row:
                template_name = str(
                    (row.get("模板名称") if isinstance(row, dict) else row[0]) or ""
                ).strip()
    except Exception as e:
        print(f"[保温装置] 读取模板名称失败: {e}")
        return False
    finally:
        connection.close()

    if not template_name or template_name.lower() == "none":
        print(f"[保温装置] 无有效模板名称，跳过左侧材料恢复 product={product_id}")
        return False

    tpl = None
    connection = get_connection(**db_config_2)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 材料类型, 材料牌号, 材料标准, 供货状态, 有无覆层, 元件示意图
                FROM 元件材料模板表
                WHERE 模板名称 = %s AND 元件ID = %s
                LIMIT 1
                """,
                (template_name, element_id),
            )
            tpl = cursor.fetchone()
            if not tpl:
                cursor.execute(
                    """
                    SELECT 材料类型, 材料牌号, 材料标准, 供货状态, 有无覆层, 元件示意图
                    FROM 元件材料模板表
                    WHERE 模板名称 = %s AND 元件名称 = %s
                    LIMIT 1
                    """,
                    (template_name, INSULATION_DEVICE_NAME),
                )
                tpl = cursor.fetchone()
    except Exception as e:
        print(f"[保温装置] 查询元件材料模板表失败: {e}")
        return False
    finally:
        connection.close()

    if not tpl:
        print(f"[保温装置] 模板无保温装置材料行 template={template_name} element={element_id}")
        return False

    def _g(key, idx):
        if isinstance(tpl, dict):
            return tpl.get(key) or ""
        return tpl[idx] if len(tpl) > idx else ""

    mat_type = str(_g("材料类型", 0) or "").strip()
    mat_grade = str(_g("材料牌号", 1) or "").strip()
    mat_std = str(_g("材料标准", 2) or "").strip()
    mat_state = str(_g("供货状态", 3) or "").strip()
    clad = str(_g("有无覆层", 4) or "").strip()
    sketch = str(_g("元件示意图", 5) or "").strip()

    connection = get_connection(**db_config_1)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE 产品设计活动表_元件材料表
                SET 材料类型 = %s, 材料牌号 = %s, 材料标准 = %s, 供货状态 = %s,
                    有无覆层 = %s, 元件示意图 = COALESCE(NULLIF(%s, ''), 元件示意图)
                WHERE 产品ID = %s AND 元件ID = %s
                """,
                (
                    mat_type, mat_grade, mat_std, mat_state,
                    clad, sketch,
                    product_id, element_id,
                ),
            )
            n = cursor.rowcount or 0
            connection.commit()
            if n:
                print(
                    f"[保温装置] 已从元件材料模板表恢复左侧材料 "
                    f"product={product_id} element={element_id} type={mat_type!r}"
                )
            return n > 0
    except Exception as e:
        print(f"[保温装置] 恢复左侧材料失败: {e}")
        import traceback
        traceback.print_exc()
        try:
            connection.rollback()
        except Exception:
            pass
        return False
    finally:
        connection.close()


def maybe_restore_insulation_left_material_from_template(product_id, element_id=None) -> bool:
    """
    场景③收尾：左侧材料空、但合并表已有材料参数 → 从元件材料模板表恢复左侧。
    场景②（合并表材料亦空）不会触发。
    """
    if not product_id or not has_insulation_device_from_attachment(product_id):
        return False
    if element_id is None:
        element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return False
    if get_insulation_device_visibility_flag(product_id, element_id) != "是":
        return False
    if not _insulation_left_materials_blank(product_id, element_id):
        return False
    if not _insulation_merged_has_material_values(product_id, element_id):
        return False
    ok = restore_insulation_left_material_from_template(product_id, element_id)
    if ok:
        refresh_insulation_define_status(product_id, element_id)
    return ok


def ensure_insulation_device_visible_from_attachment(product_id, force: bool = False) -> bool:
    """
    附件表已有保温支撑板/环时的显示与灌入。

    force=True（管口附件刚保存，场景③）：
      结构树原先未选保温装置（是否显示≠是）时，强制显示，并**从合并表模板重灌参数**；
      同时恢复左侧零件列表材料行；再按管口附件回填空的「元件名称」。
    force=False：
      若已为不显示则尊重场景②，不拉回、不灌模板；
      已显示时仅补「无行」结构；若左侧空且合并表已有材料则补左侧（场景③收尾）。
    返回是否需要刷新左表（显示状态变化或左侧材料刚恢复）。
    """
    if not product_id or not has_insulation_device_from_attachment(product_id):
        return False
    element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return False

    flag = get_insulation_device_visibility_flag(product_id, element_id)
    was_not_visible = flag != "是"
    if not force and flag == "否":
        # 尊重结构树「不显示」：不强制拉回左侧零件列表（场景②）
        return False

    changed = False
    if force or flag != "是":
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE 产品设计活动表_元件材料表
                    SET 是否显示 = '是'
                    WHERE 产品ID = %s AND 元件ID = %s
                    """,
                    (product_id, element_id),
                )
                if cursor.rowcount:
                    connection.commit()
                    if flag != "是":
                        changed = True
                        print(f"[保温装置] 附件表已有相关定义，已显示元件ID={element_id} force={force}")
        except Exception as e:
            print(f"[保温装置] 强制显示失败: {e}")
            import traceback
            traceback.print_exc()
        finally:
            connection.close()

    # 仅场景③（force 且此前未显示）：强制读合并表模板；场景②再选回不走这里的 force
    force_reload = bool(force and was_not_visible)
    ensure_insulation_merged_para_from_template(
        product_id, element_id, force_reload=force_reload
    )
    sync_insulation_merged_component_names_from_attachment(product_id, element_id)

    # 场景③：合并表有了模板材料后，左侧零件列表也要从「元件材料模板表」恢复
    if force_reload:
        if restore_insulation_left_material_from_template(product_id, element_id):
            changed = True
    elif maybe_restore_insulation_left_material_from_template(product_id, element_id):
        changed = True

    # 左侧可能早已有「见参数定义/未定义」（结构树或模板灌入），也须按 Tab 重算
    refresh_insulation_define_status(product_id, element_id)
    return changed


def augment_structure_tree_for_insulation(product_id, all_elements, visible_ids, mandatory_ids):
    """
    结构树：附件表已有保温相关时：
    - 活动库尚无「是否显示」记录（初次进入）：默认放入右侧，可移到左侧
    - 活动库已为「否」：尊重用户选择，不再强行放回右侧
    - 活动库已为「是」：保持在右侧（visible_ids 通常已含）
    """
    visible_ids = list(visible_ids or [])
    mandatory_ids = set(mandatory_ids or set())
    if not has_insulation_device_from_attachment(product_id):
        return visible_ids, mandatory_ids

    eid = None
    for item in all_elements or []:
        name = (item.get("零件名称") or item.get("元件名称") or "").strip()
        if name == INSULATION_DEVICE_NAME:
            eid = item.get("元件ID")
            break
    if eid is None:
        eid = find_insulation_device_element_id(product_id)
    if eid is None:
        return visible_ids, mandatory_ids

    flag = get_insulation_device_visibility_flag(product_id, eid)
    if flag == "否":
        # 用户已明确不显示：从右侧拿掉（防止其它逻辑误加入）
        visible_ids = [x for x in visible_ids if x != eid]
        return visible_ids, mandatory_ids

    if eid not in visible_ids:
        visible_ids.append(eid)
    return visible_ids, mandatory_ids


def update_insulation_support_material_status(product_id, element_id, is_complete):
    """更新保温装置元件的左侧材料表状态"""
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_1
        define_status = "已定义" if is_complete else "未定义"
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                sql = """
                    UPDATE 产品设计活动表_元件材料表
                    SET 定义状态 = %s
                    WHERE 产品ID = %s AND 元件ID = %s
                """
                cursor.execute(sql, (define_status, product_id, element_id))
                updated_count = cursor.rowcount
                connection.commit()
                if DEBUG_VERBOSE_DEFINE_UI:
                    print(f"[保温装置状态更新] 产品{product_id} 保温装置元件定义状态已更新为: {define_status} (更新了{updated_count}行)")
        finally:
            connection.close()
    except Exception as e:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[保温装置状态更新] 更新失败: {e}")
            import traceback
            traceback.print_exc()


def refresh_insulation_define_status(product_id, element_id=None) -> bool:
    """
    按合并表 Tab 重算活动库「定义状态」，不照搬元件材料模板表。
    模板表「未定义」只作初始默认；有附件触发且 Tab 材料已齐 → 已定义。
    """
    if not product_id:
        return False
    if element_id is None:
        element_id = find_insulation_device_element_id(product_id)
    if not element_id:
        return False
    try:
        # 无附件且无合并表结构：与点进「无保温装置」一致，强制未定义
        if (
            not has_insulation_device_from_attachment(product_id)
            and _count_element_merged_para_rows(product_id, element_id) <= 0
        ):
            update_insulation_support_material_status(product_id, element_id, False)
            return False
        is_complete, _, _ = check_insulation_support_completeness(product_id, element_id)
        update_insulation_support_material_status(product_id, element_id, bool(is_complete))
        return bool(is_complete)
    except Exception as e:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[保温装置] 刷新定义状态失败: {e}")
        return False


def check_insulation_support_completeness(product_id, element_id):
    """
    保温装置「是否定义」：按元件侧 Tab 判定。
    - 至少有一个 Tab 勾选了「元件名称」
    - 凡已勾选元件名称的 Tab，材料四字段（类型/牌号/标准/供货状态）均已填齐
    → 已定义；不再要求三项子零件全部选齐。
    返回 (is_complete, incomplete_tabs, all_selected_names)
    """
    all_selected = get_all_component_names_from_tabs(product_id, element_id)
    rows = load_element_merged_para_product_data(product_id, element_id) or []
    tab_to_names = {}
    tab_to_materials = {}
    for row in rows:
        tab = (row.get("Tab分类") or "").strip()
        if not tab:
            continue
        pname = (row.get("参数名称") or "").strip()
        pval = (row.get("参数值") or "").strip()
        if pname == "元件名称":
            names = []
            if pval:
                try:
                    import json
                    parsed = json.loads(pval)
                    if isinstance(parsed, list):
                        names = [str(x).strip() for x in parsed if str(x).strip()]
                    else:
                        names = [x.strip() for x in str(pval).split("、") if x.strip()]
                except Exception:
                    names = [x.strip() for x in pval.split("、") if x.strip()]
            tab_to_names[tab] = set(names)
        elif pname in {"材料类型", "材料牌号", "材料标准", "供货状态"}:
            m = tab_to_materials.setdefault(tab, {})
            m[pname] = pval

    tabs_with_names = [t for t, names in tab_to_names.items() if names]
    if not tabs_with_names:
        # 无任何勾选 → 未定义
        return (False, ["(无勾选元件名称)"], all_selected)

    incomplete_tabs = []
    for tab in tabs_with_names:
        mvals = tab_to_materials.get(tab, {})
        if not (
            (mvals.get("材料类型") or "").strip()
            and (mvals.get("材料牌号") or "").strip()
            and (mvals.get("材料标准") or "").strip()
            and (mvals.get("供货状态") or "").strip()
        ):
            incomplete_tabs.append(tab)

    is_complete = len(incomplete_tabs) == 0
    return (is_complete, incomplete_tabs, all_selected)

def update_fixed_saddle_material_status(product_id, element_id, is_complete):
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_1
        define_status = "已定义" if is_complete else "未定义"
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                sql = """
                    UPDATE 产品设计活动表_元件材料表
                    SET 定义状态 = %s
                    WHERE 产品ID = %s AND 元件ID = %s
                """
                cursor.execute(sql, (define_status, product_id, element_id))
                updated_count = cursor.rowcount
                connection.commit()
                print(f"[支座状态更新] 产品{product_id} 支座元件定义状态已更新为: {define_status} (更新了{updated_count}行)")
        finally:
            connection.close()
    except Exception as e:
        print(f"[支座状态更新] 更新失败: {e}")
        import traceback
        traceback.print_exc()

def check_fixed_saddle_completeness(product_id, element_id):
    all_selected = get_all_component_names_from_tabs(product_id, element_id)
    rows = load_element_merged_para_product_data(product_id, element_id) or []
    support_type = ""
    tab_to_names = {}
    tab_to_materials = {}
    for row in rows:
        tab = (row.get("Tab分类") or "").strip()
        pname = (row.get("参数名称") or "").strip()
        pval = (row.get("参数值") or "").strip()
        if pname == "支座型式":
            if (pval or "").strip():
                support_type = (pval or "").strip()
        elif pname == "元件名称":
            names = []
            if pval:
                try:
                    import json
                    parsed = json.loads(pval)
                    if isinstance(parsed, list):
                        names = [str(x).strip() for x in parsed if str(x).strip()]
                    else:
                        names = [x.strip() for x in str(pval).split("、") if x.strip()]
                except Exception:
                    names = [x.strip() for x in pval.split("、") if x.strip()]
            tab_to_names[tab] = set(names)
        elif pname in {"材料类型", "材料牌号", "材料标准", "供货状态"}:
            m = tab_to_materials.setdefault(tab, {})
            m[pname] = pval
    if support_type == "鞍式支座":
        required_components = {"底板", "腹板", "筋板", "垫板"}
    elif support_type == "耳式支座":
        required_components = {"底板", "筋板", "垫板", "盖板"}
    else:
        return (False, ["支座型式"], all_selected)
    missing_or_incomplete = set()
    for comp in required_components:
        if comp not in all_selected:
            missing_or_incomplete.add(comp)
            continue
        candidate_tabs = [t for t, names in tab_to_names.items() if comp in (names or set())]
        has_complete_materials = False
        for t in candidate_tabs:
            mvals = tab_to_materials.get(t, {})
            if (
                (mvals.get("材料类型") or "").strip()
                and (mvals.get("材料牌号") or "").strip()
                and (mvals.get("材料标准") or "").strip()
                and (mvals.get("供货状态") or "").strip()
            ):
                has_complete_materials = True
                break
        if not has_complete_materials:
            missing_or_incomplete.add(comp)
    is_complete = len(missing_or_incomplete) == 0
    return (is_complete, list(missing_or_incomplete), all_selected)


def update_fastener_material_status(product_id, element_id, is_complete):
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_1
        define_status = "已定义" if is_complete else "未定义"
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                sql = """
                    UPDATE 产品设计活动表_元件材料表
                    SET 定义状态 = %s
                    WHERE 产品ID = %s AND 元件ID = %s
                """
                cursor.execute(sql, (define_status, product_id, element_id))
                connection.commit()
        finally:
            connection.close()
    except Exception as e:
        print(f"[设备法兰紧固件状态更新] 更新失败: {e}")


def check_fastener_completeness(product_id, element_id):
    try:
        first_tab = get_first_tab_for_element(product_id, element_id)
        rows_first = load_element_merged_para_tab_data(product_id, element_id, first_tab) or []
        template_id = None
        for it in rows_first:
            tid = it.get('模板ID', None)
            if tid not in (None, ''):
                template_id = tid
                break
        from modules.cailiaodingyi.funcs.funcs_pdf_change import get_fastener_component_options_by_template_id
        all_options = get_fastener_component_options_by_template_id(template_id) or []
        rows = load_element_merged_para_product_data(product_id, element_id) or []
        tab_to_belonging = {}
        tab_mat_flags = {}
        bases = ("材料类型", "材料牌号", "材料标准", "供货状态")
        import re
        for row in rows:
            tab = (row.get('Tab分类') or '').strip()
            pname = (row.get('参数名称') or '').strip()
            pval = (row.get('参数值') or '').strip()
            if pname == '元件所属':
                if pval:
                    try:
                        import json
                        vals = []
                        if pval.startswith('['):
                            parsed = json.loads(pval)
                            if isinstance(parsed, list):
                                vals = [str(x).strip() for x in parsed if str(x).strip()]
                        if not vals:
                            vals = [x.strip() for x in pval.split('、') if x.strip()]
                        s = tab_to_belonging.setdefault(tab, set())
                        for x in vals:
                            s.add(x)
                    except Exception:
                        tab_to_belonging.setdefault(tab, set()).add(pval)
                continue
            for b in bases:
                if pname == b or pname.startswith(b):
                    m = tab_mat_flags.setdefault(tab, {}).setdefault(b, {'1': False, '2': False, '': False})
                    suf = ''
                    mt = re.match(r'^'+re.escape(b)+r'(\d+)$', pname)
                    if mt:
                        suf = mt.group(1)
                    if pval:
                        m[suf] = True
                    break
        selected = set()
        for vs in tab_to_belonging.values():
            for v in (vs or set()):
                selected.add(v)
        missing_total = set(all_options) - selected
        missing_or_incomplete = set(missing_total)
        for tab, belongs in tab_to_belonging.items():
            flags = tab_mat_flags.get(tab, {})
            ok = True
            for b in bases:
                f = flags.get(b, {'1': False, '2': False})
                if not (f.get('1') and f.get('2')):
                    ok = False
                    break
            if not ok:
                for belong in (belongs or set()):
                    missing_or_incomplete.add(belong)
        is_complete = len(missing_or_incomplete) == 0 and len(all_options) > 0
        return (is_complete, list(missing_or_incomplete), selected)
    except Exception as e:
        print(f"[设备法兰紧固件完整性检查] 失败: {e}")
        return (False, [], set())

def get_selected_component_names_from_other_tabs(table, support_type):
    """获取其他Tab页已选择的元件名称（用于过滤当前Tab页的选项）"""
    try:
        # 获取viewer_instance
        viewer_instance = getattr(table, '_viewer_instance', None)
        if not viewer_instance:
            if DEBUG_VERBOSE_DEFINE_UI:
                print("[附加参数合并表] 未找到viewer_instance，无法获取其他Tab页数据")
            return []
        
        # 获取当前Tab页名称
        current_tab_name = getattr(table, '_current_tab_name', None)
        if not current_tab_name:
            if DEBUG_VERBOSE_DEFINE_UI:
                print("[附加参数合并表] 未找到当前Tab页名称")
            return []
        
        # 从数据库查询其他Tab页已选择的元件名称
        product_id = getattr(viewer_instance, 'product_id', None)
        element_id = getattr(viewer_instance, 'clicked_element_data', {}).get('元件ID', '')
        
        if not product_id or not element_id:
            if DEBUG_VERBOSE_DEFINE_UI:
                print("[附加参数合并表] 缺少product_id或element_id")
            return []
        
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                sql = """
                SELECT 参数值
                FROM 产品设计活动表_元件附加参数合并表
                WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '元件名称' 
                AND Tab分类 != %s AND 参数值 != '' AND 参数值 != '[]'
                """
                cursor.execute(sql, (product_id, element_id, current_tab_name))
                results = cursor.fetchall()
                
                selected_names = []
                for row in results:
                    param_value = row.get('参数值', '')
                    if param_value:
                        try:
                            import json
                            # 解析JSON数组
                            names = json.loads(param_value)
                            if isinstance(names, list):
                                selected_names.extend(names)
                        except json.JSONDecodeError:
                            # 如果不是JSON，按"、"分割
                            names = [x.strip() for x in param_value.split('、') if x.strip()]
                            selected_names.extend(names)
                
                # 去重
                selected_names = list(set(selected_names))
                # print(f"[附加参数合并表] 其他Tab页已选择的元件名称: {selected_names}")
                return selected_names
                
        finally:
            connection.close()
            
    except Exception as e:
        print(f"[附加参数合并表] 获取其他Tab页已选择元件名称失败: {e}")
        return []


def get_nominal_diameter_from_design_table(product_id):
    """从产品设计活动表_设计数据表获取公称直径"""
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_1
        
        conn = get_connection(**db_config_1)
        try:
            with conn.cursor() as cur:
                sql = """
                    SELECT 壳程数值 
                    FROM 产品设计活动表_设计数据表 
                    WHERE 产品ID = %s AND 参数名称 = '公称直径*'
                """
                cur.execute(sql, (product_id,))
                result = cur.fetchone()
                
                if result and result['壳程数值']:
                    diameter = result['壳程数值'].strip()
                    # print(f"[公称直径查询] 产品{product_id}的公称直径: {diameter}")
                    return diameter
                else:
                    # print(f"[公称直径查询] 产品{product_id}未找到公称直径")
                    return None
        finally:
            conn.close()
    except Exception as e:
        print(f"[公称直径查询] 查询失败: {e}")
        return None


def get_saddle_height_by_model_and_diameter(model, diameter):
    """根据支座型号和公称直径获取鞍座高度"""
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_2  # 使用材料库配置
        
        # print(f"[调试] 鞍座高度查询开始: 型号={model}, 直径={diameter}")
        # print(f"[调试] 数据库配置: {db_config_2}")
        
        conn = get_connection(**db_config_2)
        try:
            with conn.cursor() as cur:
                sql = """
                    SELECT 鞍座高度 
                    FROM 支座型号鞍座高度对应表 
                    WHERE 支座型号 = %s AND 公称直径 = %s
                """
                # print(f"[调试] 执行SQL: {sql} with params: ({model}, {diameter})")
                
                cur.execute(sql, (model, diameter))
                result = cur.fetchone()
                
                # print(f"[调试] 查询结果: {result}")
                
                if result:
                    height = result['鞍座高度']
                    # print(f"[鞍座高度查询] 型号={model}, 直径={diameter} -> 高度={height}")
                    return height
                else:
                    print(f"[鞍座高度查询] 未找到对应关系: 型号={model}, 直径={diameter}")
                    return None
        finally:
            conn.close()
    except Exception as e:
        # print(f"[鞍座高度查询] 查询失败: {e}")
        import traceback
        traceback.print_exc()
        return None


def update_saddle_height_in_table(table, height, param_col, value_col, viewer_instance=None):
    """更新表格中的鞍座高度，并同时更新数据库"""
    try:
        if DEBUG_VERBOSE_DEFINE_UI:
            print(f"[调试] update_saddle_height_in_table 开始: height={height}, param_col={param_col}, value_col={value_col}")
        
        for row in range(table.rowCount()):
            pitem = table.item(row, param_col)
            if pitem and pitem.text().strip() == "鞍座高度":
                # print(f"[调试] 找到鞍座高度行: {row}")
                
                # 更新UI表格
                old_value = table.item(row, value_col).text() if table.item(row, value_col) else ""
                table.item(row, value_col).setText(str(height))
                # print(f"[鞍座高度更新] 表格中鞍座高度已更新: {old_value} -> {height}")
                
                # 验证更新是否成功
                new_value = table.item(row, value_col).text()
                # print(f"[调试] 验证更新结果: {new_value}")
                
                # 同时更新数据库
                if viewer_instance and hasattr(viewer_instance, 'product_id'):
                    product_id = viewer_instance.product_id
                    element_id = get_fixed_saddle_element_id_from_db(product_id)
                    
                    # 获取当前Tab名称
                    tab_name = getattr(table, '_current_tab_name', 'PNO.1')
                    # print(f"[调试] 准备更新数据库: product_id={product_id}, element_id={element_id}, tab_name={tab_name}")
                    
                    # 更新数据库
                    update_saddle_height_in_database(product_id, element_id, height, tab_name)
                else:
                    if DEBUG_VERBOSE_DEFINE_UI:
                        print(f"[调试] 无法更新数据库: viewer_instance={viewer_instance}")
                
                break
        else:
            if DEBUG_VERBOSE_DEFINE_UI:
                print(f"[调试] 未找到鞍座高度行")
            
    except Exception as e:
        print(f"[鞍座高度更新] 更新失败: {e}")
        import traceback
        traceback.print_exc()


def update_saddle_height_in_database(product_id, element_id, height, tab_name):
    """更新数据库中的鞍座高度"""
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_1
        
        conn = get_connection(**db_config_1)
        try:
            with conn.cursor() as cur:
                # 更新鞍座高度
                sql = """
                    UPDATE 产品设计活动表_元件附加参数合并表 
                    SET 参数值 = %s
                    WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '鞍座高度' AND Tab分类 = %s
                """
                cur.execute(sql, (str(height), product_id, element_id, tab_name))
                
                updated_count = cur.rowcount
                if updated_count > 0:
                    conn.commit()
                    # print(f"[鞍座高度数据库更新] 产品{product_id} Tab{tab_name} 鞍座高度已更新为: {height}")
                else:
                    print(f"[鞍座高度数据库更新] 未找到需要更新的记录")
                    
        finally:
            conn.close()
    except Exception as e:
        print(f"[鞍座高度数据库更新] 更新失败: {e}")


def get_current_support_model(product_id, element_id):
    """获取当前支座型号"""
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_1
        
        conn = get_connection(**db_config_1)
        try:
            with conn.cursor() as cur:
                sql = """
                    SELECT 参数值 
                    FROM 产品设计活动表_元件附加参数合并表 
                    WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '支座型号'
                    LIMIT 1
                """
                cur.execute(sql, (product_id, element_id))
                result = cur.fetchone()
                
                if result and result['参数值']:
                    model = result['参数值'].strip()
                    # print(f"[支座型号查询] 产品{product_id}的当前支座型号: {model}")
                    return model
                else:
                    print(f"[支座型号查询] 产品{product_id}未找到支座型号")
                    return None
        finally:
            conn.close()
    except Exception as e:
        print(f"[支座型号查询] 查询失败: {e}")
        return None


def update_saddle_height_in_database_all_tabs(product_id, element_id, saddle_height):
    """更新数据库中所有Tab页的鞍座高度"""
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_1
        
        conn = get_connection(**db_config_1)
        try:
            with conn.cursor() as cur:
                # 更新所有Tab页的鞍座高度
                sql = """
                    UPDATE 产品设计活动表_元件附加参数合并表 
                    SET 参数值 = %s
                    WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '鞍座高度'
                """
                cur.execute(sql, (str(saddle_height), product_id, element_id))
                
                updated_count = cur.rowcount
                if updated_count > 0:
                    conn.commit()
                    # print(f"[鞍座高度数据库更新] 产品{product_id} 所有Tab页鞍座高度已更新为: {saddle_height} (更新了{updated_count}条记录)")
                else:
                    print(f"[鞍座高度数据库更新] 未找到需要更新的记录")
                    
        finally:
            conn.close()
    except Exception as e:
        print(f"[鞍座高度数据库更新] 更新失败: {e}")


def clear_invalid_saddle_models_by_shell_dn(product_id, element_id):
    """
    条件输入公称直径变更后同步支座型号到库：
    - 鞍式标准下，DN 空或落在断开区间 → 候选视为全部 6 项；型号为空则写默认 BI
    - DN 有匹配区间且当前型号不在候选中 → 各 Tab 写为 BI（解决与条件输入冲突）
    容器/换热器均读「公称直径*」的壳程数值（容器 UI「数值」对应库字段壳程数值）。
    """
    if not product_id or not element_id:
        return
    shell_dn = get_shell_nominal_diameter_mm(product_id)
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        conn = get_connection(**db_config_1)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT 参数值 FROM 产品设计活动表_元件附加参数合并表
                    WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '支座标准'
                    LIMIT 1
                    """,
                    (product_id, element_id),
                )
                row = cur.fetchone()
                support_standard = ((row or {}).get("参数值") or "").strip()
                if support_standard != SADDLE_SUPPORT_STANDARD:
                    return

                allowed, _fallback = _filter_saddle_models_by_shell_dn(
                    list(SADDLE_MODEL_ALL), shell_dn
                )
                allowed_set = set(allowed)
                default_model = _pick_saddle_model_default(allowed)

                cur.execute(
                    """
                    SELECT 参数值, Tab分类 FROM 产品设计活动表_元件附加参数合并表
                    WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = '支座型号'
                    """,
                    (product_id, element_id),
                )
                rows = cur.fetchall() or []
                updated = 0
                for r in rows:
                    model = (r.get("参数值") or "").strip()
                    if model == "-":
                        continue
                    # 合法且非空：保留；空或不在候选：带入 BI
                    if model and model in allowed_set:
                        continue
                    if not default_model:
                        continue
                    cur.execute(
                        """
                        UPDATE 产品设计活动表_元件附加参数合并表
                        SET 参数值 = %s
                        WHERE 产品ID = %s AND 元件ID = %s
                          AND 参数名称 = '支座型号' AND Tab分类 = %s
                        """,
                        (default_model, product_id, element_id, r.get("Tab分类")),
                    )
                    updated += cur.rowcount
                if updated:
                    conn.commit()
                    print(
                        f"[支座型号DN校验] 产品{product_id} shell_dn={shell_dn} "
                        f"写默认型号 {default_model} 共 {updated} 条，可选={allowed}"
                    )
                    try:
                        if hasattr(update_support_model_options, "_cache"):
                            update_support_model_options._cache.clear()
                    except Exception:
                        pass
        finally:
            conn.close()
    except Exception as e:
        print(f"[支座型号DN校验] 失败: {e}")


def sync_support_after_condition_dn_change(product_id, element_id=None):
    """
    条件输入保存后调用：公称直径变更可能导致鞍式支座型号超出适用范围。
    1) 冲突则各 Tab 写默认型号 BI
    2) 再按（型号 + DN）同步鞍座高度
    """
    if not product_id:
        return
    if element_id is None:
        element_id = get_fixed_saddle_element_id_from_db(product_id)
    if not element_id:
        return
    try:
        clear_invalid_saddle_models_by_shell_dn(product_id, element_id)
    except Exception as e:
        print(f"[条件输入→支座型号] 同步失败: {e}")
    try:
        sync_saddle_height_on_tab_refresh(product_id, element_id)
    except Exception as e:
        print(f"[条件输入→鞍座高度] 同步失败: {e}")


def sync_saddle_height_on_tab_refresh(product_id, element_id=29):
    """在Tab页刷新时根据公称直径同步鞍座高度（不含型号纠错，型号由条件输入侧显式同步）。"""
    try:
        print(f"[鞍座高度同步] Tab页刷新时同步: 产品{product_id}")
        
        # 1. 获取公称直径（壳程数值）
        nominal_diameter = get_nominal_diameter_from_design_table(product_id)
        # print(f"[调试] 公称直径查询结果: {nominal_diameter}")
        if not nominal_diameter:
            print("[鞍座高度同步] 跳过: 未找到公称直径")
            return
        
        # 2. 获取当前支座型号
        current_model = get_current_support_model(product_id, element_id)
        # print(f"[调试] 支座型号查询结果: {current_model}")
        if not current_model:
            print("[鞍座高度同步] 跳过: 未找到支座型号")
            return
        
        # 3. 查询对应的鞍座高度
        saddle_height = get_saddle_height_by_model_and_diameter(current_model, nominal_diameter)
        # print(f"[调试] 鞍座高度查询结果: {saddle_height}")
        if not saddle_height:
            # print(f"[鞍座高度同步] 跳过: 未找到型号{current_model}直径{nominal_diameter}对应的鞍座高度")
            return
        
        # 4. 更新数据库中所有Tab页的鞍座高度
        update_saddle_height_in_database_all_tabs(product_id, element_id, saddle_height)
        
        # print(f"[鞍座高度同步] 同步完成: 公称直径{nominal_diameter}+型号{current_model} → 鞍座高度{saddle_height}")
        
    except Exception as e:
        # print(f"[鞍座高度同步] 同步失败: {e}")
        import traceback
        traceback.print_exc()


def check_param_visibility_rule(element_name, trigger_param_name, trigger_param_value, target_param_name):
    """查询参数显隐规则
    
    Args:
        element_name: 元件名称，如"支座"
        trigger_param_name: 触发参数名称，如"支座型式"
        trigger_param_value: 触发参数值，如"鞍式支座"
        target_param_name: 目标参数名称，如"鞍座高度"
    
    Returns:
        tuple: (found, show) - found表示是否找到规则，show表示是否显示
               (False, None) - 未找到规则
               (True, True) - 找到规则，显示
               (True, False) - 找到规则，隐藏
    """
    try:
        from modules.cailiaodingyi.db_cnt import get_connection
        from modules.cailiaodingyi.funcs.funcs_pdf_change import db_config_2
        
        conn = get_connection(**db_config_2)
        try:
            with conn.cursor() as cur:
                sql = """
                    SELECT 显隐 
                    FROM 参数显隐规则表 
                    WHERE 元件名称 = %s 
                    AND 触发参数名 = %s 
                    AND 触发值 = %s 
                    AND 目标参数名 = %s
                """
                std_element_name = resolve_to_standard_name(element_name)
                cur.execute(sql, (std_element_name, trigger_param_name, trigger_param_value, target_param_name))
                result = cur.fetchone()
                
                if result:
                    rule = result['显隐']
                    show = rule.upper() == 'SHOW'
                    # print(f"[参数显隐规则] 找到规则: {element_name}.{trigger_param_name}={trigger_param_value} -> {target_param_name} = {rule}")
                    return (True, show)
                else:
                    if DEBUG_VERBOSE_DEFINE_UI:
                        print(f"[参数显隐规则] 未找到规则: {element_name}.{trigger_param_name}={trigger_param_value} -> {target_param_name}")
                    return (False, None)  # 未找到规则
                    
        finally:
            conn.close()
            
    except Exception as e:
        print(f"[参数显隐规则] 查询失败: {e}")
        return (False, None)  # 出错时返回未找到规则


# 11.16设备法兰

# ============================= 设备法兰紧固件 =============================
def on_clear_fastener_param_update(viewer_instance):
    """清空当前PNO页的设备法兰紧固件参数（仅清值，保留记录与结构）"""
    from PyQt5.QtWidgets import QMessageBox, QTableWidgetItem

    tw = getattr(viewer_instance, "tabWidget_3", None)
    if tw is None or tw.currentIndex() < 0:
        return

    cur_idx = tw.currentIndex()
    tab_name = tw.tabText(cur_idx).strip()

    # 定位表格
    current_page = tw.widget(cur_idx)
    table_param = current_page.property('param_table') if current_page else None
    if table_param is None and hasattr(viewer_instance, 'dynamic_fastener_param_tabs'):
        table_param = viewer_instance.dynamic_fastener_param_tabs.get(tab_name)

    if table_param is None:
        show_warning(viewer_instance, "错误", f"未找到 {tab_name} 的参数表")
        return

    # 确认弹窗
    box = QMessageBox(QMessageBox.Information, "清空确认",
                      "清空后不可撤销，是否继续？",
                      QMessageBox.NoButton, tw)
    btn_ok = box.addButton("确认", QMessageBox.YesRole)
    btn_cancel = box.addButton("取消", QMessageBox.NoRole)
    box.setDefaultButton(btn_cancel)
    exec_message_box(box)
    if box.clickedButton() is not btn_ok:
        print("[设备法兰紧固件清空] 用户取消操作")
        return

    preserved_params = {"元件名称", "元件类型"}
    table_param.blockSignals(True)
    try:
        for r in range(table_param.rowCount()):
            it0 = table_param.item(r, 0)
            param_label = it0.text().strip() if it0 else ""
            if not param_label:
                continue

            if param_label in preserved_params:
                if param_label == "元件名称":
                    it = table_param.item(r, 1)
                    if it:
                        it.setText("设备法兰紧固件")
                    else:
                        table_param.setItem(r, 1, QTableWidgetItem("设备法兰紧固件"))
                    for c in range(2, table_param.columnCount()):
                        itc = table_param.item(r, c)
                        if itc:
                            itc.setText("")
                continue

            if param_label == "螺柱型式":
                it = table_param.item(r, 1)
                if it:
                    it.setText("")
            else:
                for c in range(1, table_param.columnCount()):
                    it = table_param.item(r, c)
                    if it:
                        it.setText("")
    finally:
        table_param.blockSignals(False)

    # DB 清空（不删除记录，仅置空参数值，保留元件名称）
    product_id = getattr(viewer_instance, 'product_id', None)
    element_id = getattr(viewer_instance, 'current_fastener_element_id', None)
    if element_id is None:
        element_id = getattr(viewer_instance, 'current_element_id', None)
    print(f"[设备法兰紧固件清空] 参数: 产品ID={product_id} 元件ID={element_id} Tab={tab_name}")
    try:
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                if product_id and element_id:
                    cursor.execute(
                        """
                        UPDATE 产品设计活动表_元件附加参数合并表
                        SET 参数值 = ''
                        WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s
                        AND 参数名称 NOT IN ('元件名称','元件类型','元件类型1','元件类型2','螺柱型式2')
                        """,
                        (product_id, element_id, tab_name)
                    )
                    try:
                        print(f"[设备法兰紧固件清空] 受影响行数: {cursor.rowcount}")
                    except Exception:
                        pass
                    connection.commit()
        finally:
            connection.close()
    except Exception as e:
        print(f"[设备法兰紧固件清空] 数据库清空失败: {e}")

    print(f"[设备法兰紧固件清空] Tab {tab_name} 清空完成")

    try:
        is_complete, missing, all_selected = check_fastener_completeness(product_id, element_id)
        update_fastener_material_status(product_id, element_id, is_complete)
        updated = load_element_data_by_product_id(viewer_instance.product_id)
        updated = move_guankou_to_first(updated)
        updated = move_guankou_attachment_to_second(updated)
        viewer_instance.element_data = updated
        viewer_instance.render_data_to_table(updated)
        try:
            from modules.cailiaodingyi.funcs.funcs_pdf_render import refresh_fastener_belonging_candidates
            refresh_fastener_belonging_candidates(viewer_instance)
        except Exception as _e:
            print(f"[设备法兰紧固件清空] 候选刷新失败: {_e}")
    except Exception as e:
        print(f"[设备法兰紧固件清空] 状态更新失败: {e}")




def update_fastener_tab_data_from_table(table_param, product_id, element_id, tab_name):
    """保存设备法兰紧固件当前Tab的所有参数到数据库。
    规则：
    - 2列结构：更新 参数名称
    - 3列结构：更新 参数名称1, 参数名称2
    - 4列结构：更新 参数名称1..3
    """
    # 拉取结构定义
    try:
        structures = get_fastener_param_structure_from_db()
        name2struct = {name: struct for name, struct, _ctl, _pre in structures}
    except Exception as e:
        print(f"[设备法兰紧固件保存] 获取结构失败，默认按3列处理: {e}")
        name2struct = {}

    try:
        connection = get_connection(**db_config_1)
        try:
            with connection.cursor() as cursor:
                tab_id = None
                template_name = ''
                template_id = 0
                try:
                    cursor.execute(
                        """
                        SELECT Tab_ID, 模板名称, 模板ID
                        FROM 产品设计活动表_元件附加参数合并表
                        WHERE 产品ID = %s AND 元件ID = %s AND Tab分类 = %s
                        LIMIT 1
                        """,
                        (product_id, element_id, tab_name)
                    )
                    meta = cursor.fetchone() or {}
                    tab_id = (meta.get('Tab_ID') if isinstance(meta, dict) else (meta[0] if meta else None))
                    template_name = (meta.get('模板名称') if isinstance(meta, dict) else (meta[1] if meta else '')) or ''
                    template_id = (meta.get('模板ID') if isinstance(meta, dict) else (meta[2] if meta else 0)) or 0
                    try:
                        template_id = int(template_id)
                    except Exception:
                        template_id = 0
                except Exception:
                    pass
                if not tab_id:
                    tab_id = generate_unique_tab_id()

                row_cnt = table_param.rowCount()
                col_cnt = table_param.columnCount()

                def _update_or_insert(name, value, unit=''):
                    try:
                        cursor.execute(
                            """
                            UPDATE 产品设计活动表_元件附加参数合并表
                            SET 参数值 = %s
                            WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = %s AND Tab分类 = %s
                            """,
                            (value, product_id, element_id, name, tab_name)
                        )
                        if cursor.rowcount == 0:
                            cursor.execute(
                                """
                                SELECT 1 FROM 产品设计活动表_元件附加参数合并表
                                WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = %s AND Tab分类 = %s
                                LIMIT 1
                                """,
                                (product_id, element_id, name, tab_name)
                            )
                            ex = cursor.fetchone()
                            if not ex:
                                cursor.execute(
                                    """
                                    INSERT INTO 产品设计活动表_元件附加参数合并表
                                    (产品ID, 元件ID, 参数名称, 参数值, 参数单位, Tab分类, Tab_ID, 模板名称, 模板ID)
                                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                                    """,
                                    (product_id, element_id, name, value, unit or '', tab_name, tab_id, template_name, template_id)
                                )
                    except Exception as inner:
                        print(f"[设备法兰紧固件保存] 写入失败 {name}={value}: {inner}")

                def _exists_param(name):
                    try:
                        cursor.execute(
                            """
                            SELECT 1 FROM 产品设计活动表_元件附加参数合并表
                            WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = %s AND Tab分类 = %s
                            LIMIT 1
                            """,
                            (product_id, element_id, name, tab_name)
                        )
                        return bool(cursor.fetchone())
                    except Exception:
                        return False

                def _delete_param(name):
                    try:
                        cursor.execute(
                            """
                            DELETE FROM 产品设计活动表_元件附加参数合并表
                            WHERE 产品ID = %s AND 元件ID = %s AND 参数名称 = %s AND Tab分类 = %s
                            """,
                            (product_id, element_id, name, tab_name)
                        )
                    except Exception:
                        pass

                for r in range(row_cnt):
                    it0 = table_param.item(r, 0)
                    if not it0:
                        continue
                    param_name = (it0.text() or '').strip()
                    if not param_name:
                        continue
                    struct = name2struct.get(param_name, '3列')

                    if struct == '2列':
                        v = table_param.item(r, 1).text().strip() if table_param.item(r, 1) else ''
                        _update_or_insert(param_name, v)
                        _delete_param(f"{param_name}1")
                        _delete_param(f"{param_name}2")
                    elif struct == '4列':
                        for i in range(1, min(col_cnt, 4)):
                            v = table_param.item(r, i).text().strip() if table_param.item(r, i) else ''
                            _update_or_insert(f"{param_name}{i}", v)
                    else:  # 默认3列
                        v1 = table_param.item(r, 1).text().strip() if table_param.item(r, 1) else ''
                        v2 = table_param.item(r, 2).text().strip() if col_cnt > 2 and table_param.item(r, 2) else ''
                        _update_or_insert(f"{param_name}1", v1)
                        _update_or_insert(f"{param_name}2", v2)

                connection.commit()
                print(f"[设备法兰紧固件保存] Tab {tab_name} 更新完成")
        finally:
            connection.close()
    except Exception as e:
        print(f"[设备法兰紧固件保存] 失败: {e}")
        raise


def on_confirm_fastener_param(viewer_instance):
    """设备法兰紧固件 - 确定按钮处理：保存并刷新UI"""
    from PyQt5.QtWidgets import QMessageBox

    tw = getattr(viewer_instance, "tabWidget_3", None)
    if tw is None or tw.currentIndex() < 0:
        print("[设备法兰紧固件确定] 未找到tabWidget_3")
        return

    cur_idx = tw.currentIndex()
    tab_name = tw.tabText(cur_idx).strip()

    # 表格
    page = tw.widget(cur_idx)
    table_param = page.property('param_table') if page else None
    if table_param is None and hasattr(viewer_instance, 'dynamic_fastener_param_tabs'):
        table_param = viewer_instance.dynamic_fastener_param_tabs.get(tab_name)

    if table_param is None:
        show_warning(viewer_instance, "错误", f"未找到 {tab_name} 的参数表")
        return

    product_id = getattr(viewer_instance, "product_id", None)
    element_id = getattr(viewer_instance, 'current_element_id', None)
    if element_id is None:
        element_id = getattr(viewer_instance, 'current_fastener_element_id', None)

    if not product_id or not element_id:
        show_warning(viewer_instance, "错误", "未找到产品或元件ID")
        return

    try:
        # 保存当前Tab全部参数
        update_fastener_tab_data_from_table(table_param, product_id, element_id, tab_name)

        # 强制提交
        if hasattr(viewer_instance, 'force_commit'):
            viewer_instance.force_commit()

        # 刷新UI：重新加载并渲染
        data = load_updated_fastener_define_data(product_id, element_id)
        render_fastener_param_to_ui(viewer_instance, data)

        try:
            tw = getattr(viewer_instance, "tabWidget_3", None)
            if tw:
                for i in range(tw.count()):
                    if tw.tabText(i).strip() == tab_name:
                        tw.setCurrentIndex(i)
                        break
        except Exception:
            pass

        show_information(viewer_instance, "提示", f"{tab_name} 的参数已保存")
    except Exception as e:
        print(f"[设备法兰紧固件确定] 保存失败：{e}")
        show_warning(viewer_instance, "错误", f"保存失败：{e}")

    try:
        is_complete, missing, all_selected = check_fastener_completeness(product_id, element_id)
        update_fastener_material_status(product_id, element_id, is_complete)
        updated = load_element_data_by_product_id(viewer_instance.product_id)
        updated = move_guankou_to_first(updated)
        updated = move_guankou_attachment_to_second(updated)
        viewer_instance.element_data = updated
        viewer_instance.render_data_to_table(updated)
    except Exception as e:
        print(f"[设备法兰紧固件确定] 状态更新失败: {e}")



def generate_unique_fastener_tab_label(viewer_instance):
    tw = getattr(viewer_instance, 'tabWidget_3', None)
    if not tw:
        return 'PNO.1'
    existing = set()
    for i in range(tw.count()):
        txt = tw.tabText(i).strip()
        if txt not in {'+', '＋'}:
            existing.add(txt)
    max_idx = 0
    for label in existing:
        if label.startswith('PNO.'):
            try:
                idx = int(label.split('.')[1])
                max_idx = max(max_idx, idx)
            except Exception:
                pass
    return f'PNO.{max_idx+1}'

def copy_fastener_data_for_new_tab(source_data, new_tab_name, new_tab_id):
    """复制源 Tab 参数到新建 Tab（与管口新建 Tab 一致：整表拷贝）。"""
    copied = []
    for item in source_data:
        pname = item.get('参数名称', '')
        pval = item.get('参数值', '')
        unit = item.get('参数单位', '')
        tname = item.get('模板名称', '')
        tid = item.get('模板ID', 0)
        val = pval
        ps = str(pname or '').strip()
        # 元件所属在各 Tab 间互斥：新 Tab 清空，由用户在剩余候选项中选择
        if ps == '元件所属' or ps.startswith('元件所属'):
            val = ''
        elif ps == '元件名称':
            val = '设备法兰紧固件'
        copied.append({
            '参数名称': pname,
            '参数值': val,
            '参数单位': unit,
            'Tab分类': new_tab_name,
            'Tab_ID': new_tab_id,
            '模板名称': tname,
            '模板ID': tid,
        })
    return copied

def _add_single_fastener_tab_copy_only(viewer_instance, source_tab_index, source_tab_name):
    try:
        tw = getattr(viewer_instance, 'tabWidget_3', None)
        if not tw:
            return
        product_id = getattr(viewer_instance, 'product_id', None)
        element_id = getattr(viewer_instance, 'current_fastener_element_id', None) or getattr(viewer_instance, 'current_element_id', None)
        if not product_id or not element_id:
            return
        new_tab_name = generate_unique_fastener_tab_label(viewer_instance)
        new_tab_id = generate_unique_tab_id()
        source_data = load_element_merged_para_tab_data(product_id, element_id, source_tab_name)
        if not source_data:
            return
        copied_data = copy_fastener_data_for_new_tab(source_data, new_tab_name, new_tab_id)
        save_element_merged_para_data_for_tab(product_id, element_id, new_tab_name, new_tab_id, copied_data)
        data = load_updated_fastener_define_data(product_id, element_id)
        render_fastener_param_to_ui(viewer_instance, data)
        tw = getattr(viewer_instance, 'tabWidget_3', None)
        if tw:
            for i in range(tw.count()):
                if tw.tabText(i).strip() == new_tab_name:
                    tw.setCurrentIndex(i)
                    break
    except Exception as e:
        print(f"[设备法兰紧固件] 新增Tab失败: {e}")



def _on_fastener_tab_right_menu(viewer_instance, pos):
    from PyQt5.QtWidgets import QMenu
    tw = getattr(viewer_instance, 'tabWidget_3', None)
    if not tw:
        return
    if hasattr(viewer_instance, '_is_removing_fastener_tab') and viewer_instance._is_removing_fastener_tab:
        return
    bar = tw.tabBar()
    index = bar.tabAt(pos)
    if index < 0:
        return
    text = tw.tabText(index).strip()
    if text in {'+', '＋'}:
        return
    menu = QMenu(tw)
    act_delete = menu.addAction('删除此分类')
    act = menu.exec_(bar.mapToGlobal(pos))
    if act is act_delete:
        _remove_fastener_tab(viewer_instance, index)


def _remove_fastener_tab(viewer_instance, index):
    from PyQt5.QtWidgets import QMessageBox
    from PyQt5.QtCore import QTimer
    tw = getattr(viewer_instance, 'tabWidget_3', None)
    if not tw:
        return
    viewer_instance._is_removing_fastener_tab = True
    tab_text = tw.tabText(index).strip()
    if tab_text in {'+', '＋'}:
        QTimer.singleShot(200, lambda: setattr(viewer_instance, '_is_removing_fastener_tab', False))
        return
    total = tw.count()
    has_plus = total > 0 and tw.tabText(total - 1).strip() in {'+', '＋'}
    real_count = total - (1 if has_plus else 0)
    if real_count <= 1:
        box = QMessageBox(QMessageBox.Information, '提示', '至少保留一个紧固件分类，不能删除最后一个 tab', QMessageBox.NoButton, tw)
        box.addButton('确认', QMessageBox.AcceptRole)
        exec_message_box(box)
        QTimer.singleShot(200, lambda: setattr(viewer_instance, '_is_removing_fastener_tab', False))
        return
    tab_name = tw.tabText(index)
    product_id = getattr(viewer_instance, 'product_id', None)
    element_id = getattr(viewer_instance, 'current_fastener_element_id', None)
    if element_id is None:
        element_id = getattr(viewer_instance, 'current_element_id', None)
    if product_id and element_id:
        try:
            delete_element_merged_para_data_from_db(product_id, element_id, tab_name)
        except Exception as e:
            print(f"[设备法兰紧固件] 删库失败: {e}")
    else:
        if not product_id:
            print('[设备法兰紧固件] 当前 product_id 不存在，无法删除数据库记录')
        if not element_id:
            print('[设备法兰紧固件] 当前 element_id 不存在，无法删除数据库记录')
    if hasattr(viewer_instance, 'dynamic_fastener_param_tabs'):
        viewer_instance.dynamic_fastener_param_tabs.pop(tab_name, None)
    tw.removeTab(index)
    cnt = tw.count()
    if cnt:
        sel = min(index, cnt - 1)
        if tw.tabText(sel).strip() in {'+', '＋'} and sel > 0:
            sel -= 1
        tw.setCurrentIndex(sel)
    if hasattr(viewer_instance, 'fastener_plus_mgr') and viewer_instance.fastener_plus_mgr:
        try:
            viewer_instance.fastener_plus_mgr.refresh_after_model_change()
        except Exception:
            pass
    QTimer.singleShot(200, lambda: setattr(viewer_instance, '_is_removing_fastener_tab', False))

    try:
        is_complete, missing, all_selected = check_fastener_completeness(product_id, element_id)
        update_fastener_material_status(product_id, element_id, is_complete)
        updated = load_element_data_by_product_id(viewer_instance.product_id)
        updated = move_guankou_to_first(updated)
        updated = move_guankou_attachment_to_second(updated)
        viewer_instance.element_data = updated
        viewer_instance.render_data_to_table(updated)
        try:
            from modules.cailiaodingyi.funcs.funcs_pdf_render import refresh_fastener_belonging_candidates
            refresh_fastener_belonging_candidates(viewer_instance)
        except Exception as _e:
            print(f"[设备法兰紧固件] 删除后候选刷新失败: {_e}")
    except Exception as e:
        print(f"[设备法兰紧固件] 删除后更新状态失败: {e}")


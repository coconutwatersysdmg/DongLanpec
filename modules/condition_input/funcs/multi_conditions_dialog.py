# modules/condition_input/funcs/multi_conditions_dialog.py
import os
from PyQt5.QtCore import Qt, QEvent
# 0522新修改
from PyQt5.QtGui import QFont
from PyQt5 import uic
from PyQt5.QtWidgets import (
    QDialog,
    QMessageBox,
    QTableWidgetItem,
    QAbstractItemView,
    QPushButton,
    QToolButton,
    QSizePolicy,
    QHeaderView,
)
from modules.condition_input.funcs.ctrl_helper import enable_full_undo
from modules.chanpinguanli.project_confirm_btn import (
    show_info_dialog,
    show_critical_dialog,
)
# 0522新修改
from modules.condition_input.funcs.funcs_cdt_input import (
    apply_table_style,
    highlight_entire_row,
    set_table_corner_label,
    sync_table_row_height,
    revalidate_custom_trial_pressure_for_table,
    is_container_viewer,
    get_product_type_from_db,
)

# PARAM_UNITS = ["MPa", "℃", "MPa", "℃", "℃", "MPa"]  # 按参数名称顺序给单位

db_config_1 = {
    'host': 'localhost',
    'port': 3306,
    'user': 'root',
    'password': '123456',
    'database': '产品设计活动库'
}
class MultiConditionsDialog(QDialog):
    # 0522新修改：多工况弹窗布局（表格与按钮间距、初始加宽）
    _TABLE_BUTTON_GAP = 100
    _EXTRA_OPEN_WIDTH = 100

    PARAM_NAMES = [
        "设计压力*",
        "设计温度（最高）*",
        "工作压力",
        "工作温度（入口）",
        "工作温度（出口）",
        "最高允许工作压力"
    ]
    # 不再硬编码固定起点；改为按产品动态计算起点（见 _compute_multi_id_base）

    # 0522新修改：仅表格与底部按钮区之间留固定间距
    def _ensure_table_button_gap(self):
        """表格与底部按钮之间固定 100px；下拉框-表格、确定-取消 保持默认紧凑间距。"""
        from PyQt5.QtWidgets import QSpacerItem, QSizePolicy, QVBoxLayout, QHBoxLayout, QFrame

        root = self.layout()
        if root is None:
            return
        root.setSpacing(6)
        inner = self.findChild(QVBoxLayout, "verticalLayout")
        if inner is not None:
            inner.setSpacing(6)
        btn_row = self.findChild(QHBoxLayout, "horizontalLayout_2")
        if btn_row is not None:
            btn_row.setSpacing(6)

        footer = self.findChild(QFrame, "frame_button_footer")
        if footer is None:
            footer = self._wrap_buttons_in_footer(btn_row)

        gap_target = footer if footer is not None else (
            btn_row.parentWidget() if btn_row is not None else None
        )
        if gap_target is None:
            return
        idx = root.indexOf(gap_target)
        if idx > 0:
            prev = root.itemAt(idx - 1)
            if prev and prev.spacerItem():
                if prev.spacerItem().sizeHint().height() >= self._TABLE_BUTTON_GAP - 5:
                    return
        if idx >= 0:
            root.insertItem(
                idx,
                QSpacerItem(20, self._TABLE_BUTTON_GAP, QSizePolicy.Minimum, QSizePolicy.Fixed),
            )

    # 0522新修改：确定/取消按钮淡灰蓝底栏（兼容旧 ui）
    def _wrap_buttons_in_footer(self, btn_row):
        """旧版 ui 无底栏时，为确定/取消按钮补上淡灰蓝底色区域。"""
        from PyQt5.QtWidgets import QFrame, QHBoxLayout

        if btn_row is None:
            return None
        root = self.layout()
        if root is None:
            return None
        idx = -1
        for i in range(root.count()):
            if root.itemAt(i).layout() is btn_row:
                idx = i
                break
        if idx < 0:
            return None

        footer = QFrame(self)
        footer.setObjectName("frame_button_footer")
        footer.setFrameShape(QFrame.NoFrame)
        footer.setStyleSheet(
            "QFrame#frame_button_footer {"
            " background-color: #f0f4f7;"
            " border: none;"
            " border-top: 1px solid #d0d8e5;"
            "}"
        )
        footer_lay = QHBoxLayout(footer)
        footer_lay.setSpacing(6)
        footer_lay.setContentsMargins(12, 10, 12, 10)
        while btn_row.count():
            footer_lay.addItem(btn_row.takeAt(0))
        root.removeItem(root.itemAt(idx))
        root.insertWidget(idx, footer)
        return footer

    def fill_table(self, gongkuang_no):
        data_map = self._data_cache.get(gongkuang_no, {})
        for r, pname in enumerate(self.PARAM_NAMES):
            kc_val, gc_val = data_map.get(pname, ("", ""))
            kc_item = QTableWidgetItem(str(kc_val))
            kc_item.setTextAlignment(Qt.AlignCenter)  # 设置居中
            self.tableWidget.setItem(r, 0, kc_item)

            if not getattr(self, "is_container", False):
                gc_item = QTableWidgetItem(str(gc_val))
                gc_item.setTextAlignment(Qt.AlignCenter)  # 设置居中
                self.tableWidget.setItem(r, 1, gc_item)

            # 单位列移到最右端（数值列之后）
            # self.tableWidget.setItem(r, 2, QTableWidgetItem(self.PARAM_UNITS[r]))
            # 获取参数单位列（最后一列）的单元格
            unit_col = self.tableWidget.columnCount() - 1
            unit_item = self.tableWidget.item(r, unit_col)
            if unit_item:
                # 移除可编辑标志，保留其他默认标志（如选中、启用等）
                unit_item.setFlags(unit_item.flags() & ~Qt.ItemIsEditable)

    def __init__(self, parent=None, product_id=None):
        super().__init__(parent)
        self.product_id = product_id
        self.current_gongkuang = 1
        self._data_cache = {}
        # 动态ID基准：避免与常规设计参数ID冲突，也避免影响已有高位工况ID
        self._multi_id_base = None
        self._multi_id_safe_threshold = 0
        self._multi_id_legacy_high = False

        # 容器模式：仅依据产品类型判定（勿用参数ID>=35，换热器常规参数含ID=40会误判）
        self.is_container = is_container_viewer(parent)
        if not self.is_container and product_id:
            try:
                prod_type = get_product_type_from_db(product_id) or ""
                self.is_container = "容器" in prod_type
            except Exception:
                pass
        
        if self.is_container:
            self.PARAM_NAMES = [
                "设计压力*",
                "设计温度（最高）*",
                "工作压力",
                "最高（低）工作温度",
                "最高允许工作压力"
            ]
            self.PARAM_UNITS = ["MPa", "℃", "MPa", "℃", "MPa"]

        # 加载 UI
        base_dir = os.path.dirname(os.path.abspath(__file__))
        ui_path = os.path.join(os.path.dirname(base_dir), "mutigongkuang_new.ui")
        if not os.path.exists(ui_path):
            ui_path = os.path.join(base_dir, "mutigongkuang.ui")
        uic.loadUi(ui_path, self)

        # 0522新修改
        self._ensure_table_button_gap()

        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint | Qt.WindowMinMaxButtonsHint)

        # 初始化工况下拉
        if not hasattr(self, "combo_gongkuang"):
            raise AttributeError("UI 中找不到 combo_gongkuang 下拉框，请检查对象名")
        self.combo_gongkuang.clear()
        for i in range(1, 4):  # 工况1~3
            self.combo_gongkuang.addItem(f"工况{i}", i)
        # 禁用鼠标滚轮切换工况
        self.combo_gongkuang.installEventFilter(self)

        # 初始化表格
        self.tableWidget.setRowCount(len(self.PARAM_NAMES))
        if self.is_container:
            self.tableWidget.setColumnCount(2)
            self.tableWidget.setHorizontalHeaderLabels(["数值", "单位"])
            # 强制覆盖 .ui 里残留的换热器单位，单位挪到最后一列
            for r, unit in enumerate(self.PARAM_UNITS):
                unit_item = QTableWidgetItem(unit)
                unit_item.setTextAlignment(Qt.AlignCenter)
                self.tableWidget.setItem(r, 1, unit_item)
        else:
            self.tableWidget.setColumnCount(3)
            self.tableWidget.setHorizontalHeaderLabels(["壳程数值", "管程数值", "单位"])

        # 0522新修改
        apply_table_style(self.tableWidget, keep_vertical_header=True)
        parent_viewer = self.parent()
        ref_table = getattr(parent_viewer, "tableWidget_design_data", None) if parent_viewer else None
        if ref_table is not None:
            self.tableWidget.setFont(ref_table.font())
        set_table_corner_label(self.tableWidget, "参数名称")
        font_metrics = self.tableWidget.fontMetrics()
        self.tableWidget.horizontalHeader().setFixedHeight(font_metrics.height() + 12)
        self.tableWidget.verticalHeader().setFixedWidth(font_metrics.width("设计温度（最高）*") + 24)
        self.tableWidget.itemSelectionChanged.connect(
            lambda: highlight_entire_row(self.tableWidget)
        )

        # 0522新修改
        self.tableWidget.verticalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        normal_font = QFont(self.tableWidget.font())
        normal_font.setBold(False)
        for r, name in enumerate(self.PARAM_NAMES):
            name_item = QTableWidgetItem(name)
            name_item.setFont(normal_font)
            name_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.tableWidget.setVerticalHeaderItem(r, name_item)
            for c in range(self.tableWidget.columnCount()):
                cell = self.tableWidget.item(r, c)
                if cell:
                    cell.setFont(normal_font)

        # 0522新修改：行高与条件输入设计数据表一致
        sync_table_row_height(self.tableWidget, ref_table)

        # ✅ 安装 undo + 校核代理（本地文件未恢复只读时不安装，避免代理下拉仍可编辑）
        try:
            import modules.chanpinguanli.bianl as bianl
            self._readonly_local_files = bool(
                getattr(bianl, "product_local_files_missing_readonly", False)
            )
        except Exception:
            self._readonly_local_files = False

        if parent_viewer and not self._readonly_local_files:
            try:
                enable_full_undo(self.tableWidget, parent_viewer, mode="design")
            except Exception as e:
                print(f"[多工况] 安装校核代理异常: {e}")


        # 绑定事件
        self.combo_gongkuang.currentIndexChanged.connect(self.on_gongkuang_changed)
        if hasattr(self, "btnok"):
            self.btnok.clicked.connect(self.save_current_gongkuang)
        else:
            print("[多工况] 警告：UI 中找不到 btnok 按钮")
        # 1113改动：取消键改为「清空」，一键清空当前工况的数值（按钮文案只在 .ui 里维护）
        if hasattr(self, "btnclear"):
            self.btnclear.setToolTip("清空当前工况的全部数值；点「确定」或切换工况时写入保存")
            self.btnclear.clicked.connect(self.clear_current_gongkuang)
        else:
            print("[多工况] 警告：UI 中找不到 btnclear 按钮")

        # 默认加载工况1数据
        self.load_gongkuang_data(1)
        self.fill_table(1)

        if self._readonly_local_files:
            self._apply_readonly_for_missing_local_files()

        # 0522新修改：打开时按内容撑开窗口，放大后列宽仍自适应
        self.tableWidget.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tableWidget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setSizeGripEnabled(True)
        self._fit_dialog_size()
        set_table_corner_label(self.tableWidget, "参数名称")

    # 0522新修改：多工况弹窗初始尺寸（全部参数可见、保留放大自适应）
    def _fit_dialog_size(self):
        """打开时按行高/列宽撑开，使全部参数可见；不锁定最大尺寸，保留放大后自适应。"""
        parent_viewer = self.parent()
        ref_table = getattr(parent_viewer, "tableWidget_design_data", None) if parent_viewer else None
        sync_table_row_height(self.tableWidget, ref_table)

        hh = self.tableWidget.horizontalHeader()
        vh = self.tableWidget.verticalHeader()
        frame = self.tableWidget.frameWidth() * 2
        cols = self.tableWidget.columnCount()
        rows = self.tableWidget.rowCount()

        table_h = sum(self.tableWidget.rowHeight(r) for r in range(rows))
        table_h += hh.height() + frame

        # 先按内容量宽度，再恢复 Stretch 以便放大窗口时列仍自适应
        for c in range(cols):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.tableWidget.resizeColumnsToContents()
        table_w = vh.width() + sum(self.tableWidget.columnWidth(c) for c in range(cols)) + frame + 8
        for c in range(cols):
            hh.setSectionResizeMode(c, QHeaderView.Stretch)

        self.tableWidget.setMinimumHeight(table_h)
        self.tableWidget.setMinimumWidth(table_w)
        self.tableWidget.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tableWidget.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        lay = self.layout()
        if lay is not None:
            lay.activate()
            hint = lay.sizeHint()
            self.resize(hint.width() + self._EXTRA_OPEN_WIDTH, hint.height())
        else:
            extra_h = 120
            if hasattr(self, "combo_gongkuang"):
                extra_h += self.combo_gongkuang.sizeHint().height() + 12
            self.resize(table_w + 24 + self._EXTRA_OPEN_WIDTH, table_h + extra_h)

    # 0522新修改
    def showEvent(self, event):
        super().showEvent(event)
        set_table_corner_label(self.tableWidget, "参数名称")
        self._fit_dialog_size()

    def _apply_table_readonly_only(self):
        """仅锁定表格与单元格内嵌控件（切换工况重新 fill 后需再调用）。"""
        self.tableWidget.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for r in range(self.tableWidget.rowCount()):
            for c in range(self.tableWidget.columnCount()):
                it = self.tableWidget.item(r, c)
                if it:
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                cw = self.tableWidget.cellWidget(r, c)
                if cw is not None:
                    cw.setEnabled(False)

    def _apply_readonly_for_missing_local_files(self):
        """产品本地文件夹未恢复时：禁止编辑表格与保存按钮；工况下拉可切换以浏览各工况数据。"""
        try:
            self._apply_table_readonly_only()
            for btn in self.findChildren(QPushButton):
                btn.setEnabled(False)
            for btn in self.findChildren(QToolButton):
                btn.setEnabled(False)
        except Exception as e:
            print(f"[多工况] 只读应用失败: {e}")

    def _make_param_field(self, param_name, gongkuang_no):
        if gongkuang_no == 1:
            return param_name
        else:
            return f"{param_name}[工况{gongkuang_no}]"

    def _get_param_unit_for_multi(self, row_index, param_name):
        """优先使用多工况弹窗表格最后一列单位，缺失时回退主界面设计数据表单位。"""
        try:
            unit_col = self.tableWidget.columnCount() - 1
            unit_item = self.tableWidget.item(row_index, unit_col)
            if unit_item and unit_item.text() and unit_item.text().strip():
                return unit_item.text().strip()
        except Exception:
            pass

        # 回退：从主界面设计数据表读取单位
        parent = self.parent()
        if not parent or not hasattr(parent, "tableWidget_design_data"):
            return ""
        table = parent.tableWidget_design_data
        # 需求改动：主表单位列按字段名定位（挪到最右后列号由 2 变为 4）
        from modules.condition_input.funcs.funcs_cdt_input import get_header_column_map
        _hm = get_header_column_map(table)
        _name_col = _hm.get("参数名称", 1)
        _unit_col = _hm.get("参数单位", 2)
        for row in range(table.rowCount()):
            name_item = table.item(row, _name_col)
            if name_item and name_item.text().strip() == param_name:
                unit_item = table.item(row, _unit_col)
                return unit_item.text().strip() if unit_item and unit_item.text() else ""
        return ""

    def _compute_multi_id_base(self):
        """
        计算多工况参数ID的动态起点（不硬编码900000）：
        - normal_max：当前产品常规参数（不含[工况]）最大ID
        - template_max：模板表（按产品型式过滤）最大ID
        - multi_max：当前产品已有多工况参数最大ID（若历史已写入高位，则沿用高位区间，避免回迁）
        “整齐化”策略：
        - 对新产品/低位多工况：固定以 safe_threshold 作为基准（即 max(normal_max, template_max)），
          从而保证工况2/3的ID区间稳定、连续，不会因导入了部分参数导致后续 base 被 multi_max 抬高。
        - 对历史已存在明显高位工况ID（例如 900xxx 或远高于常规区间）：视为 legacy_high，
          为避免扰动历史数据，继续沿用原先“跟随 multi_max”策略。
        返回 (base, safe_threshold, legacy_high)。
        同时返回 safe_threshold=max(normal_max, template_max)，用于判断是否需要把“落在常规区间”的历史工况ID迁移走。
        """
        normal_max = 0
        template_max = 0
        multi_max = 0
        try:
            from modules.condition_input.funcs.funcs_cdt_input import get_connection
            from main import get_product_form_from_db
            product_form = get_product_form_from_db(self.product_id) or "all"

            conn = get_connection(**db_config_1)
            try:
                with conn.cursor() as cur:
                    # 常规参数最大ID（排除[工况]）
                    cur.execute(
                        """
                        SELECT MAX(设计数据参数ID) AS max_id
                        FROM 产品设计活动表_设计数据表
                        WHERE 产品ID=%s
                          AND (参数名称 IS NULL OR 参数名称 NOT LIKE %s)
                        """,
                        (self.product_id, "%[工况%")
                    )
                    r = cur.fetchone() or {}
                    normal_max = int(r.get("max_id") or 0)

                    # 现有多工况最大ID（若历史已高位，沿用）
                    cur.execute(
                        """
                        SELECT MAX(设计数据参数ID) AS max_id
                        FROM 产品设计活动表_设计数据表
                        WHERE 产品ID=%s AND 参数名称 LIKE %s
                        """,
                        (self.product_id, "%[工况%")
                    )
                    r2 = cur.fetchone() or {}
                    multi_max = int(r2.get("max_id") or 0)

                    # 模板最大ID（按产品型式：NEN/AEM/AEL/BEM 额外包含对应型式行；其余仅'all'）
                    if product_form in ("NEN", "AEM", "AEL", "BEM", "NEN(H)", "单腔型", "双腔型"):
                        cur.execute(
                            """
                            SELECT MAX(设计数据参数ID) AS max_id
                            FROM 产品条件库.设计数据模板表
                            WHERE 所属型式 = %s OR 所属型式 LIKE %s
                            """,
                            ("all", f"%{product_form}%")
                        )
                    else:
                        cur.execute(
                            """
                            SELECT MAX(设计数据参数ID) AS max_id
                            FROM 产品条件库.设计数据模板表
                            WHERE 所属型式 = %s
                            """,
                            ("all",)
                        )
                    r3 = cur.fetchone() or {}
                    template_max = int(r3.get("max_id") or 0)
            finally:
                conn.close()
        except Exception as e:
            print(f"[多工况] 计算动态ID起点失败: {e}")

        safe_threshold = max(normal_max, template_max)
        # 判断是否存在“明显高位”的历史工况ID：这类产品不做整齐化回迁，避免影响既有数据
        legacy_high = False
        try:
            # 900xxx 是你们历史方案的典型区间；或 multi_max 远超 safe_threshold 也视为高位
            if int(multi_max or 0) >= 900000:
                legacy_high = True
            elif int(multi_max or 0) > int(safe_threshold or 0) + (len(self.PARAM_NAMES) * 2) + 50:
                legacy_high = True
        except Exception:
            legacy_high = False

        # 整齐化：新产品/低位工况固定基准为 safe_threshold；高位历史产品沿用 multi_max
        base = int(safe_threshold or 0) if not legacy_high else max(int(safe_threshold or 0), int(multi_max or 0))
        return base, safe_threshold, legacy_high

    def _get_multi_condition_param_id(self, gongkuang_no, param_name):
        """
        生成不与常规设计参数冲突的“动态”参数ID（不再硬编码900000）。
        规则：base + (工况号-2)*len(PARAM_NAMES) + 参数序号（1-based）
        """
        if self._multi_id_base is None:
            self._multi_id_base, self._multi_id_safe_threshold, self._multi_id_legacy_high = self._compute_multi_id_base()
        try:
            param_index = self.PARAM_NAMES.index(param_name) + 1
        except ValueError:
            param_index = 99
        # base是当前最大ID；为确保新ID>base，需要再顺延
        offset = (gongkuang_no - 2) * len(self.PARAM_NAMES) + param_index
        return int(self._multi_id_base or 0) + offset

    def eventFilter(self, obj, event):
        # 屏蔽工况下拉框的滚轮，避免误切换
        try:
            if obj is getattr(self, "combo_gongkuang", None) and event.type() == QEvent.Wheel:
                return True
        except Exception:
            pass
        return super().eventFilter(obj, event)

    def load_gongkuang_data(self, gongkuang_no):
        if gongkuang_no in self._data_cache:
            print(f"[多工况] 工况 {gongkuang_no} 已缓存，跳过加载")
            return

        data_map = {}
        if gongkuang_no == 1:
            # ✅ 工况1：直接从主界面表格抓取
            parent = self.parent()
            if parent and hasattr(parent, "tableWidget_design_data"):
                table = parent.tableWidget_design_data
                # 需求改动：主表列号按字段名定位（单位列挪到最右后，壳程/管程列号前移）
                from modules.condition_input.funcs.funcs_cdt_input import get_header_column_map
                _hm = get_header_column_map(table)
                _name_col = _hm.get("参数名称", 1)
                _shell_col = _hm.get("壳程数值", 3)
                _tube_col = _hm.get("管程数值", 4)
                for pname in self.PARAM_NAMES:
                    val_kc, val_gc = "", ""
                    for row in range(table.rowCount()):
                        name_item = table.item(row, _name_col)  # 参数名称列
                        if name_item and name_item.text().strip() == pname:
                            kc_item = table.item(row, _shell_col)  # 壳程数值/数值
                            val_kc = kc_item.text() if kc_item else ""
                            if not getattr(self, "is_container", False):
                                gc_item = table.item(row, _tube_col)  # 管程数值
                                val_gc = gc_item.text() if gc_item else ""
                            break
                    data_map[pname] = (val_kc, val_gc)
        else:
            # ✅ 工况2/3…：从数据库读取
            try:
                from modules.condition_input.funcs.funcs_cdt_input import get_connection
                conn = get_connection(**db_config_1)
                with conn.cursor() as cur:
                    for pname in self.PARAM_NAMES:
                        db_field = self._make_param_field(pname, gongkuang_no)
                        sql = """
                            SELECT 壳程数值, 管程数值
                            FROM 产品设计活动表_设计数据表
                            WHERE 产品ID=%s AND 参数名称=%s
                        """
                        cur.execute(sql, (self.product_id, db_field))
                        row = cur.fetchone()
                        if row:
                            data_map[pname] = (row.get("壳程数值") or "", row.get("管程数值") or "")
                        else:
                            data_map[pname] = ("", "")
                conn.close()
            except Exception as e:
                print(f"[多工况] 数据库读取异常: {e}")
                for pname in self.PARAM_NAMES:
                    data_map.setdefault(pname, ("", ""))

        # 缓存
        self._data_cache[gongkuang_no] = data_map

    # def fill_table(self, gongkuang_no):
    #     data_map = self._data_cache.get(gongkuang_no, {})
    #     for r, pname in enumerate(self.PARAM_NAMES):
    #         kc_val, gc_val = data_map.get(pname, ("", ""))
    #         # self.tableWidget.setItem(r, 0, QTableWidgetItem(PARAM_UNITS[r]))
    #         self.tableWidget.setItem(r, 1, QTableWidgetItem(str(kc_val)))
    #         self.tableWidget.setItem(r, 2, QTableWidgetItem(str(gc_val)))


    def _apply_gongkuang1_to_main_table(self):
        """工况1：将缓存回写主界面设计数据表，并重验自定义耐压试验压力（卧/立）。"""
        parent = self.parent()
        if not parent or not hasattr(parent, "tableWidget_design_data"):
            return
        table = parent.tableWidget_design_data
        gongkuang_no = 1
        # 需求改动：主表列号按字段名定位（单位列挪到最右后，壳程/管程列号前移）
        from modules.condition_input.funcs.funcs_cdt_input import get_header_column_map
        _hm = get_header_column_map(table)
        _name_col = _hm.get("参数名称", 1)
        _shell_col = _hm.get("壳程数值", 3)
        _tube_col = _hm.get("管程数值", 4)
        for pname in self.PARAM_NAMES:
            kc_val, gc_val = self._data_cache[gongkuang_no][pname]
            for row in range(table.rowCount()):
                name_item = table.item(row, _name_col)
                if name_item and name_item.text().strip() == pname:
                    item_kc = QTableWidgetItem(kc_val)
                    item_kc.setTextAlignment(Qt.AlignCenter)
                    table.setItem(row, _shell_col, item_kc)

                    if not getattr(self, "is_container", False):
                        item_gc = QTableWidgetItem(gc_val)
                        item_gc.setTextAlignment(Qt.AlignCenter)
                        table.setItem(row, _tube_col, item_gc)
                    break
        revalidate_custom_trial_pressure_for_table(parent, table)

    def _is_table_empty(self):
        """数值列是否已经全为空（单位列不计）。"""
        value_cols = [0] if getattr(self, "is_container", False) else [0, 1]
        for r in range(self.tableWidget.rowCount()):
            for c in value_cols:
                item = self.tableWidget.item(r, c)
                if item is not None and item.text().strip():
                    return False
        return True

    def clear_current_gongkuang(self):
        """1114：一键清空「当前工况」的数值（单位列保留、不关窗、无确认框、不落库）。
        只清界面与缓存；实际写入沿用原有两条路径：
          - 点弹窗底部「确定」→ 立即写（工况1 回主界面表格，工况2/3 commit 到数据库）
          - 切换工况 → 自动写（原有逻辑）
        只读模式下不执行。
        """
        if getattr(self, "_readonly_local_files", False):
            return

        # 已经全空就不用清（也避免对库做无意义的空值写入）
        if self._is_table_empty():
            return

        gk = self.current_gongkuang

        # 清空数值列（容器只有 1 个数值列；换热器为壳程/管程 2 列），单位列不动
        value_cols = [0] if getattr(self, "is_container", False) else [0, 1]
        for r in range(self.tableWidget.rowCount()):
            for c in value_cols:
                item = self.tableWidget.item(r, c)
                if item is not None:
                    item.setText("")
                else:
                    empty_item = QTableWidgetItem("")
                    empty_item.setTextAlignment(Qt.AlignCenter)
                    self.tableWidget.setItem(r, c, empty_item)
        # 同步清空缓存：切走时自动保存写的是这份空值，切回来也不会冒出旧值
        self._data_cache[gk] = {p: ("", "") for p in self.PARAM_NAMES}

    def save_current_gongkuang(self):
        if getattr(self, "_readonly_local_files", False):
            return
        gongkuang_no = self.current_gongkuang
        self._save_to_cache(gongkuang_no)
        if gongkuang_no == 1:
            self._apply_gongkuang1_to_main_table()
            show_info_dialog(self, "保存成功", f"工况{gongkuang_no} 已保存")
            return

        # ✅ 工况2/3 及以后：写数据库
        try:
            from modules.condition_input.funcs.funcs_cdt_input import get_connection
            conn = get_connection(**db_config_1)
            with conn.cursor() as cur:
                for row_idx, pname in enumerate(self.PARAM_NAMES):
                    kc_val, gc_val = self._data_cache[gongkuang_no][pname]
                    db_field = self._make_param_field(pname, gongkuang_no)
                    reserved_param_id = self._get_multi_condition_param_id(gongkuang_no, pname)
                    param_unit = self._get_param_unit_for_multi(row_idx, pname)

                    # 查询是否已存在
                    cur.execute("""
                        SELECT 设计数据参数ID FROM 产品设计活动表_设计数据表
                        WHERE 产品ID=%s AND 参数名称=%s
                    """, (self.product_id, db_field))
                    row = cur.fetchone()
                    exists = row is not None

                    if exists:
                        # 已存在 → 更新；若历史ID为低位冲突段，先迁移到保留高位ID
                        existing_param_id = row.get("设计数据参数ID")
                        # 只在“落在常规区间”时迁移，避免把已经是高位的历史工况ID回迁/扰动
                        if (
                            not getattr(self, "_multi_id_legacy_high", False)
                            and existing_param_id != reserved_param_id
                            and int(existing_param_id or 0) <= int(self._multi_id_safe_threshold or 0) + (len(self.PARAM_NAMES) * 2) + 50
                        ):
                            try:
                                cur.execute("""
                                    UPDATE 产品设计活动表_设计数据表
                                    SET 设计数据参数ID=%s
                                    WHERE 产品ID=%s AND 参数名称=%s
                                """, (reserved_param_id, self.product_id, db_field))
                            except Exception as migrate_err:
                                # 若高位ID已被占用，保底按参数名称更新数值，避免流程中断
                                print(f"[多工况] 参数ID迁移失败({db_field}): {migrate_err}")
                        cur.execute("""
                            UPDATE 产品设计活动表_设计数据表
                            SET 参数单位=%s, 壳程数值=%s, 管程数值=%s
                            WHERE 产品ID=%s AND 参数名称=%s
                        """, (param_unit, kc_val, gc_val, self.product_id, db_field))
                    else:
                        # 不存在 → 插入，使用高位保留ID，避免与主界面常规参数ID冲突
                        cur.execute("""
                            INSERT INTO 产品设计活动表_设计数据表
                                (设计数据参数ID, 产品ID, 参数名称, 参数单位, 壳程数值, 管程数值)
                            VALUES (%s, %s, %s, %s, %s, %s)
                        """, (reserved_param_id, self.product_id, db_field, param_unit, kc_val, gc_val))

            conn.commit()
            conn.close()
            # ❌ 不再 self.accept()，保持窗口打开
            show_info_dialog(self, "保存成功", f"工况{gongkuang_no} 已保存")
            
            # 0209新修改-多工况输入标识显示
            # ✅ 通知父窗口更新多工况状态并刷新显示
            parent = self.parent()
            if parent and hasattr(parent, "update_multi_conditions_status"):
                parent.update_multi_conditions_status()
        except Exception as e:
            show_critical_dialog(self, "保存失败", f"保存工况{gongkuang_no} 数据失败：{e}")

    def _auto_save_current_gongkuang(self, gongkuang_no):
        """静默保存当前工况（无弹窗）"""
        if getattr(self, "_readonly_local_files", False):
            return
        self._save_to_cache(gongkuang_no)

        if gongkuang_no == 1:
            self._apply_gongkuang1_to_main_table()
            return

        # 工况2/3：写数据库
        try:
            from modules.condition_input.funcs.funcs_cdt_input import get_connection
            conn = get_connection(**db_config_1)
            with conn.cursor() as cur:
                for row_idx, pname in enumerate(self.PARAM_NAMES):
                    kc_val, gc_val = self._data_cache[gongkuang_no][pname]
                    db_field = self._make_param_field(pname, gongkuang_no)
                    reserved_param_id = self._get_multi_condition_param_id(gongkuang_no, pname)
                    param_unit = self._get_param_unit_for_multi(row_idx, pname)

                    cur.execute("""
                        SELECT 设计数据参数ID FROM 产品设计活动表_设计数据表
                        WHERE 产品ID=%s AND 参数名称=%s
                    """, (self.product_id, db_field))
                    row = cur.fetchone()
                    exists = row is not None

                    if exists:
                        existing_param_id = row.get("设计数据参数ID")
                        if (
                            not getattr(self, "_multi_id_legacy_high", False)
                            and existing_param_id != reserved_param_id
                            and int(existing_param_id or 0) <= int(self._multi_id_safe_threshold or 0) + (len(self.PARAM_NAMES) * 2) + 50
                        ):
                            try:
                                cur.execute("""
                                    UPDATE 产品设计活动表_设计数据表
                                    SET 设计数据参数ID=%s
                                    WHERE 产品ID=%s AND 参数名称=%s
                                """, (reserved_param_id, self.product_id, db_field))
                            except Exception as migrate_err:
                                print(f"[多工况][AutoSave] 参数ID迁移失败({db_field}): {migrate_err}")
                        cur.execute("""
                            UPDATE 产品设计活动表_设计数据表
                            SET 参数单位=%s, 壳程数值=%s, 管程数值=%s
                            WHERE 产品ID=%s AND 参数名称=%s
                        """, (param_unit, kc_val, gc_val, self.product_id, db_field))
                    else:
                        # 1114：全空值不插库——避免「清空一个从未保存过的工况」留下 6 条空记录
                        # （与 Excel 导入多工况的处理一致；多工况标识只统计非空值，不受影响）
                        if not (kc_val or gc_val):
                            continue
                        cur.execute("""
                            INSERT INTO 产品设计活动表_设计数据表
                                (设计数据参数ID, 产品ID, 参数名称, 参数单位, 壳程数值, 管程数值)
                            VALUES (%s, %s, %s, %s, %s, %s)
                        """, (reserved_param_id, self.product_id, db_field, param_unit, kc_val, gc_val))
            conn.commit()
            conn.close()
            
            # 0209新修改-多工况输入标识显示
            # ✅ 自动保存后也更新父窗口的多工况状态（静默更新，不弹窗）
            if gongkuang_no in [2, 3]:  # 只有工况2/3才需要更新状态
                parent = self.parent()
                if parent and hasattr(parent, "update_multi_conditions_status"):
                    parent.update_multi_conditions_status()
        except Exception as e:
            print(f"[多工况][AutoSave] 工况{gongkuang_no} 自动保存失败: {e}")

    def on_gongkuang_changed(self, idx):
        text = self.combo_gongkuang.currentText().strip()

        if not text.startswith("工况"):
            print("[多工况] 工况文本格式不正确，跳过")
            return

        try:
            gongkuang_no = int(text.replace("工况", ""))
        except ValueError:
            print("[多工况] 无法解析工况号")
            return


        # 保存当前工况数据到缓存（1113：清空后切走也照常保存，空值同样写入库/主界面）
        self._auto_save_current_gongkuang(self.current_gongkuang)

        # 加载新工况数据
        self.load_gongkuang_data(gongkuang_no)

        # 填充表格
        self.fill_table(gongkuang_no)

        self.current_gongkuang = gongkuang_no

        if getattr(self, "_readonly_local_files", False):
            self._apply_table_readonly_only()

# 已改
    def _save_to_cache(self, gongkuang_no):
        data_map = {}
        for r, pname in enumerate(self.PARAM_NAMES):
            kc_item = self.tableWidget.item(r, 0)
            gc_item = self.tableWidget.item(r, 1) if not getattr(self, "is_container", False) else None

            kc_val = kc_item.text().strip() if kc_item else ""
            gc_val = gc_item.text().strip() if gc_item else ""
            data_map[pname] = (kc_val, gc_val)
            if kc_item:
                kc_item.setTextAlignment(Qt.AlignCenter)
            if gc_item:
                gc_item.setTextAlignment(Qt.AlignCenter)
        self._data_cache[gongkuang_no] = data_map

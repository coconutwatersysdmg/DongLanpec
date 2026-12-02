"""Chat-led engineering platform with integrated module results and data space."""
from __future__ import annotations

import json
from pathlib import Path
import threading
import time
import uuid
import sqlite3
import re
import datetime as dt

from PyQt5.QtCore import Qt, QEvent, QPoint, QSize, QThread, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QIcon
from PyQt5.QtWidgets import (QWidget, QMainWindow, QVBoxLayout, QHBoxLayout, QFrame, QSplitter,
    QLabel, QPushButton, QListWidget, QListWidgetItem, QTextBrowser, QPlainTextEdit, QScrollArea,
    QStackedWidget, QTreeWidget, QTreeWidgetItem, QLineEdit, QFileDialog, QMessageBox, QToolButton, QMenu,
    QActionGroup, QApplication)

from .fabric import BASE, Fabric
from .orchestrator import Orchestrator
from .presentation import ExecutionPanel, DataSpacePanel
from .run_view import duration
from .module_panel import ModulePanel
from .chat_widgets import message_row, RecentChatDelegate
from .export_settings import ExportSettingsDialog, default_save_file, export_task_drafts
from .ui_theme import (apply_theme, read_scale, save_scale, fit_initial_window,
    ResizableCard, FlowLayout, WorkspaceSurface, WorkspaceComboBox, ZOOM_PERCENTAGES)

SECTIONS = ("对话", "模块结果", "数据空间", "运行记录", "待审核")
COLLAPSED_SIDEBAR_WIDTH = 60


class Worker(QThread):
    message = pyqtSignal(str)
    complete = pyqtSignal(dict)
    failure = pyqtSignal(str)

    def __init__(self, inputs, knowledge, parent=None, review_request=None, goal="", factory=None):
        super().__init__(parent)
        self.inputs, self.knowledge, self.review_request, self.goal = inputs, knowledge, review_request, goal
        self.factory = factory or Orchestrator
        self.cancelled = threading.Event()
        self.engine = None

    def run(self):
        try:
            self.engine = self.factory(BASE / "workspace", self.message.emit, self.cancelled)
            if self.review_request:
                value = self.review_request
                result = self.engine.recheck_run(value["run_id"]) if value.get("automatic") else self.engine.resume_review(value["run_id"], value["answers"], value["expected"])
            else:
                result = self.engine.run(self.inputs, self.knowledge, user_goal=self.goal)
            self.complete.emit(result)
        except Exception as exc: self.failure.emit(str(exc))


class DatabaseWorker(QThread):
    message = pyqtSignal(str)
    complete = pyqtSignal(dict)
    failure = pyqtSignal(str)

    def __init__(self, workspace, parent=None):
        super().__init__(parent)
        self.workspace = workspace

    def run(self):
        try:
            from .bundled_database import ensure_database
            config = ensure_database(self.workspace, self.message.emit)
            self.complete.emit(dict(port=config["port"]))
        except Exception as exc: self.failure.emit(str(exc))


class ChatWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("工程 Agent · 数据空间与产品生成")
        fit_initial_window(self)
        self.setMinimumSize(880, 600)
        self.workspace = BASE / "workspace"
        self.settings_workspace = self.workspace
        self.ui_scale = read_scale(self.workspace)
        self.sidebar_manual = False
        self.fabric = Fabric(self.workspace)
        self.inputs, self.knowledge, self.worker = [], [], None
        self.database_worker, self.close_after_database = None, False
        self.last_result, self.last_output, self.active_run_id = None, None, None
        self.review_editors, self.messages = [], []
        self.bubbles = []
        self.chat_id = uuid.uuid4().hex
        self.started_at = None
        self.elapsed_value = 0
        self.history_ids = []
        self.pending_new_chat = False
        self.current_section = 0
        self.layout_timer = QTimer(self)
        self.layout_timer.setSingleShot(True)
        self.layout_timer.timeout.connect(self.adjust_layout)
        self.composer_timer = QTimer(self)
        self.composer_timer.setSingleShot(True)
        self.composer_timer.timeout.connect(self.align_composer_to_viewport)
        self.layout_closing = False
        self.layout_window = None
        central = WorkspaceSurface()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.shell_splitter = QSplitter(Qt.Horizontal)
        self.shell_splitter.setHandleWidth(7)
        root.addWidget(self.shell_splitter)
        icons = Path(__file__).with_name('icons')
        self.sidebar_panel = QWidget()
        self.sidebar_panel.setObjectName('sidebar')
        self.sidebar_panel.setMinimumWidth(210)
        self.sidebar_panel.setMaximumWidth(340)
        self.expanded_sidebar_width = 232
        sidebar_layout = QVBoxLayout(self.sidebar_panel)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)
        sidebar = QWidget()
        sidebar.setObjectName("sidebarContent")
        sidebar.setMinimumWidth(200)
        sidebar.setMaximumWidth(320)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 20, 16, 16)
        brand = QLabel("工程 Agent")
        brand.setObjectName("brand")
        brand.setWordWrap(True)
        side.addWidget(brand)
        side.addSpacing(10)
        self.new_chat_button = QPushButton("＋  新建对话")
        self.new_chat_button.setObjectName("newChat")
        self.new_chat_button.clicked.connect(self.new_chat)
        side.addWidget(self.new_chat_button)
        side.addSpacing(12)
        label = QLabel("最近任务")
        label.setObjectName("muted")
        side.addWidget(label)
        self.history = QListWidget()
        self.history.setStyleSheet("background:transparent;border:0;padding:0;")
        self.history.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.history.setUniformItemSizes(True)
        self.history.setMouseTracking(True)
        self.history.setItemDelegate(RecentChatDelegate(self.history))
        self.history.itemClicked.connect(self.select_history)
        self.history.itemActivated.connect(self.select_history)
        side.addWidget(self.history, 1)
        sidebar_scroll = QScrollArea()
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setWidget(sidebar)
        sidebar_scroll.setMinimumWidth(210)
        self.sidebar = sidebar_scroll
        sidebar_layout.addWidget(sidebar_scroll, 1)
        sidebar_layout.addStretch(0)
        footer = QHBoxLayout()
        footer.setContentsMargins(12, 8, 12, 12)
        self.navigation_button = QToolButton()
        self.navigation_button.setObjectName('navigationButton')
        self.navigation_button.setIcon(QIcon(str(icons / 'workspace-menu.svg')))
        self.navigation_button.setIconSize(QSize(19, 19))
        self.navigation_button.setFixedSize(36, 36)
        self.navigation_button.setAccessibleName("工作台菜单")
        self.navigation_button.setToolTip("工作台菜单")
        self.navigation_button.clicked.connect(self.show_navigation_menu)
        footer.addWidget(self.navigation_button)
        footer.addStretch(1)
        sidebar_layout.addLayout(footer)
        self.navigation_menu = QMenu(self.navigation_button)
        group = QActionGroup(self.navigation_menu)
        self.nav_actions = []
        for index, label in enumerate(SECTIONS):
            action = self.navigation_menu.addAction(label)
            action.setCheckable(True)
            group.addAction(action)
            action.triggered.connect(lambda _, i=index: self.navigate(i))
            self.nav_actions.append(action)
        self.navigation_menu.addSeparator()
        self.load_result_action = self.navigation_menu.addAction("载入任务结果", self.load_result)
        self.shell_splitter.addWidget(self.sidebar_panel)
        body = self.body_surface = WorkspaceSurface()
        body_layout = QVBoxLayout(body)
        self.body_layout = body_layout
        self.body_margins = (28, 18, 28, 20)
        body_layout.setContentsMargins(*self.body_margins)
        self.header_surface = WorkspaceSurface()
        header_layout = QVBoxLayout(self.header_surface)
        header_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.addWidget(self.header_surface)
        header = QHBoxLayout()
        self.sidebar_button = QToolButton()
        self.sidebar_button.setObjectName('sidebarButton')
        self.sidebar_button.setIconSize(QSize(19, 19))
        self.sidebar_button.setMinimumSize(34, 34)
        self.sidebar_icons = {
            True: QIcon(str(icons / 'sidebar-collapse.svg')),
            False: QIcon(str(icons / 'sidebar-expand.svg')),
        }
        self.sidebar_button.clicked.connect(self.toggle_sidebar)
        header.addWidget(self.sidebar_button)
        self.page_title = QLabel("对话")
        self.page_title.setObjectName("sectionTitle")
        header.addWidget(self.page_title)
        header.addStretch(1)
        header.addWidget(QLabel("字号"))
        self.font_zoom = WorkspaceComboBox()
        for percent in ZOOM_PERCENTAGES:
            self.font_zoom.addItem(f"{percent}%", percent/100)
        closest = min(ZOOM_PERCENTAGES, key=lambda percent: abs(percent - self.ui_scale*100))
        self.ui_scale = closest / 100
        self.font_zoom.setCurrentIndex(self.font_zoom.findData(self.ui_scale))
        self.font_zoom.setToolTip("调整整个工作台和模块编辑器的字号；屏幕 DPI 缩放由系统自动适配")
        self.font_zoom.currentIndexChanged.connect(self.change_scale)
        header.addWidget(self.font_zoom)
        self.settings_button = QToolButton()
        self.settings_button.setObjectName('settingsButton')
        self.settings_button.setIcon(QIcon(str(icons / 'settings.svg')))
        self.settings_button.setIconSize(QSize(19, 19))
        self.settings_button.setAccessibleName('设置')
        self.settings_button.setToolTip('设置')
        self.settings_button.clicked.connect(self.show_settings)
        header.addWidget(self.settings_button)
        header_layout.addLayout(header)
        badges = FlowLayout()
        self.clock_label = QLabel("尚未运行")
        self.clock_label.setObjectName("clock")
        self.clock_label.hide()
        badges.addWidget(self.clock_label)
        self.data_badge = QLabel("数据空间 · 本地托管")
        self.data_badge.setObjectName("badge")
        badges.addWidget(self.data_badge)
        header_layout.addLayout(badges)
        self.state = QLabel("等待提交文件")
        self.state.setObjectName("muted")
        self.state.setWordWrap(True)
        header_layout.addWidget(self.state)
        self.pages = QStackedWidget()
        body_layout.addWidget(self.pages, 1)
        self.shell_splitter.addWidget(body)
        self.shell_splitter.setChildrenCollapsible(False)
        self.shell_splitter.setStretchFactor(1, 1)
        self.set_sidebar_visible(True)
        self.build_chat()
        self.module_panel = ModulePanel(self.workspace, self)
        self.evidence = self.module_panel  # internal lifecycle compatibility only
        self.module_panel.updated.connect(self.module_updated)
        self.module_panel.message.connect(self.append_log)
        self.module_panel.busy_changed.connect(self.controls)
        self.module_panel.reply.connect(lambda text: self.bubble("assistant", text[:2400] + ("\n更多结果见模块面板。" if len(text)>2400 else "")))
        self.module_panel.editor_focus_requested.connect(self.module_editor_focus)
        self.focus_exit = QPushButton("展开对话")
        self.focus_exit.setCursor(Qt.PointingHandCursor)
        self.focus_exit.setToolTip("将模块结果放回对话记录")
        self.focus_exit.setStyleSheet(
            "QPushButton{background:#f3f6fb;border:1px solid #dfe7f2;border-radius:6px;"
            "padding:4px 12px;color:#31517e;font-size:9pt;}"
            "QPushButton:hover{background:#e8f0fd;border-color:#c2d6f5;}"
        )
        self.focus_exit.clicked.connect(self.toggle_chat_view)
        self.focus_exit.hide()
        self.chat_workspace.parentWidget().layout().insertWidget(0, self.focus_exit, 0, Qt.AlignRight)
        self.module_card, self.module_toggle = self.inline_card(
            "模块结果", self.module_panel, default_height=self._module_card_height())
        self.pages.addWidget(QWidget())  # Navigation index remains a chat anchor.
        self.data_space = DataSpacePanel()
        self.data_space.open_file.connect(lambda path: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
        self.pages.addWidget(self.data_space)
        execution_page = QWidget()
        execution_layout = QVBoxLayout(execution_page)
        execution_layout.setContentsMargins(0, 0, 0, 0)
        self.execution = ExecutionPanel()
        execution_layout.addWidget(self.execution, 1)
        self.log = QTextBrowser()
        self.log.setMinimumHeight(70)
        trace_splitter = QSplitter(Qt.Vertical)
        execution_layout.removeWidget(self.execution)
        trace_splitter.addWidget(self.execution)
        trace_splitter.addWidget(self.log)
        trace_splitter.setSizes([580, 110])
        trace_splitter.setHandleWidth(8)
        execution_layout.addWidget(trace_splitter)
        self.log.hide()
        self.events_toggle = QToolButton()
        self.events_toggle.setText('展开调用事件')
        self.events_toggle.setCheckable(True)
        def show_events(visible):
            self.log.setVisible(visible)
            self.events_toggle.setText('收起调用事件' if visible else '展开调用事件')
        self.events_toggle.toggled.connect(show_events)
        execution_layout.addWidget(self.events_toggle, 0, Qt.AlignLeft)
        self.execution_card, self.execution_toggle = self.inline_card("运行记录", execution_page)
        self.pages.addWidget(QWidget())
        self.build_review()
        apply_theme(self, self.ui_scale)
        self.execution.set_ui_scale(self.ui_scale)
        self.module_panel.set_ui_scale(self.ui_scale)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(600)
        self.load_history()
        self.navigate(0)
        self.layout_timer.start(0)

    def toggle_sidebar(self):
        self.sidebar_manual = True
        self.set_sidebar_visible(self.sidebar.isHidden())

    def set_sidebar_visible(self, visible):
        if not visible and not self.sidebar.isHidden():
            self.expanded_sidebar_width = max(self.sidebar_panel.minimumWidth(), self.sidebar_panel.width())
        self.sidebar.setVisible(visible)
        if visible:
            self.sidebar_panel.setMaximumWidth(340)
            self.sidebar_panel.setMinimumWidth(210)
            width = self.expanded_sidebar_width
        else:
            self.sidebar_panel.setFixedWidth(COLLAPSED_SIDEBAR_WIDTH)
            width = COLLAPSED_SIDEBAR_WIDTH
        self.shell_splitter.handle(1).setEnabled(visible)
        self.shell_splitter.setSizes([width, self.width() - width])
        self.sidebar_button.setIcon(self.sidebar_icons[visible])
        label = "收起侧栏" if visible else "展开侧栏"
        self.sidebar_button.setToolTip(label)
        self.sidebar_button.setAccessibleName(label)

    def show_navigation_menu(self):
        menu = self.navigation_menu
        menu.setAttribute(Qt.WA_NoMouseReplay)
        point = QPoint(0, -menu.sizeHint().height() - 6)
        menu.popup(self.navigation_button.mapToGlobal(point))

    def adapt_sidebar(self):
        if hasattr(self, 'sidebar') and not self.sidebar_manual:
            body = self.shell_splitter.widget(1)
            required = (body.minimumSizeHint().width() if body else 700)+self.sidebar.minimumWidth()+24
            visible = self.width() >= max(1020, required)
            if self.sidebar.isHidden() == visible:
                self.set_sidebar_visible(visible)
                self.centralWidget().layout().invalidate()
                self.layout().invalidate()

    def change_scale(self):
        self.ui_scale = self.font_zoom.currentData() or 1.0
        save_scale(self.settings_workspace, self.ui_scale)
        self.setUpdatesEnabled(False)
        try:
            apply_theme(self, self.ui_scale)
            if hasattr(self, "execution"):
                self.execution.set_ui_scale(self.ui_scale)
                self.module_panel.set_ui_scale(self.ui_scale)
        finally: self.setUpdatesEnabled(True)
        self.layout_timer.start(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.schedule_layout()

    def showEvent(self, event):
        super().showEvent(event)
        handle = self.windowHandle()
        if handle is not None and handle is not self.layout_window:
            self.layout_window = handle
            handle.screenChanged.connect(self.schedule_layout)
        self.schedule_layout()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            self.schedule_layout()

    def eventFilter(self, watched, event):
        event_type = event.type()
        if (event_type == QEvent.Wheel and getattr(self, "module_editor_active", False)
                and self.chat_visible and self.chat_scroll.isVisible()):
            viewport = self.chat_scroll.viewport()
            if (isinstance(watched, QWidget) and viewport.isAncestorOf(watched)
                    and not self.module_card.isAncestorOf(watched)
                    and event.modifiers() == Qt.NoModifier):
                delta = event.pixelDelta() if not event.pixelDelta().isNull() else event.angleDelta()
                scrollbar = self.chat_scroll.verticalScrollBar()
                if abs(delta.y()) > abs(delta.x()) and scrollbar.maximum() > scrollbar.minimum():
                    QApplication.sendEvent(scrollbar, event)
                    return True
        if (not self.layout_closing and hasattr(self, "composer_area")
                and watched in (self.chat_scroll.viewport(), self.composer_area)
                and (event_type == QEvent.Show or (event_type == QEvent.Resize
                     and event.size().width() != event.oldSize().width()))):
            self.composer_timer.start(0)
        return super().eventFilter(watched, event)

    def schedule_layout(self, *_):
        if hasattr(self, 'layout_timer') and not self.layout_closing:
            self.layout_timer.start(0)

    def align_composer_to_viewport(self):
        viewport = self.chat_scroll.viewport()
        if not viewport.isVisible() or not self.composer_area.isVisible():
            return
        # The input and messages must use the same usable width, after the
        # scrollbar, sidebar and window decoration have finished resizing.
        left = viewport.mapTo(self, QPoint()).x() - self.composer_area.mapTo(self, QPoint()).x()
        right = self.composer_area.width() - left - viewport.width()
        transcript = self.chat_layout.contentsMargins()
        current = self.composer_layout.getContentsMargins()
        margins = (max(0, transcript.left()+left), current[1],
                   max(0, transcript.right()+right), current[3])
        if margins != current:
            self.composer_layout.setContentsMargins(*margins)

    def adjust_layout(self):
        if self.layout_closing: return
        if hasattr(self, "body_layout"):
            margin = 16 if self.width() < 1200 else 28
            current = self.body_layout.contentsMargins()
            if (current.left(), current.top(), current.right(), current.bottom()) != (margin, 16, margin, 16):
                self.body_layout.setContentsMargins(margin, 16, margin, 16)
        self.adapt_sidebar()
        self.align_composer_to_viewport()
        for name in ("module_card", "execution_card"):
            card = getattr(self, name, None)
            if card and not card.in_workspace and not card.user_sized:
                height = self._module_card_height() if name == "module_card" else max(440, int(self.height()*.66))
                if height != card.expanded_height: card.set_content_height(height)
        self.body_surface.update()
        self.header_surface.update()

    def make_orchestrator(self, *args, **kwargs): return Orchestrator(*args, **kwargs)

    def prepare_database(self):
        if self.database_worker or self.worker or self.module_panel.busy: return
        self.data_badge.setText("自带数据库准备中…")
        self.state.setText("正在准备本机独立数据库，首次启动会自动导入基础数据。")
        self.database_worker = DatabaseWorker(self.workspace, self)
        self.database_worker.message.connect(self.append_log)
        self.database_worker.complete.connect(self.database_ready)
        self.database_worker.failure.connect(self.database_failed)
        self.database_worker.finished.connect(self.database_finished)
        self.module_panel.set_busy(True)
        self.controls()
        self.database_worker.start()

    def database_ready(self, result):
        self.data_badge.setText("数据空间与独立库已就绪")
        if not self.last_result:
            self.state.setText("数据库已准备完成，请加入文件并发送任务。")

    def database_failed(self, message):
        self.data_badge.setText("数据库准备未完成")
        self.state.setText("数据库准备未完成 · 具体原因见下方")
        self.welcome.hide()
        self.bubble("assistant", "自带数据库准备未完成："+message)

    def database_finished(self):
        self.database_worker.deleteLater()
        self.database_worker = None
        self.module_panel.set_busy(False)
        self.controls()
        if self.close_after_database: QTimer.singleShot(0, self.close)

    def build_chat(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 0, 4, 0)
        scroll = QScrollArea()
        self.chat_scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        conversation = WorkspaceSurface()
        self.conversation = conversation
        conversation.setObjectName("threadSurface")
        self.chat_layout = QVBoxLayout(conversation)
        self.chat_layout.setContentsMargins(8, 14, 8, 14)
        self.chat_layout.setSpacing(16)
        self.welcome = QWidget()
        hero = QVBoxLayout(self.welcome)
        hero.setContentsMargins(14, 48, 14, 18)
        hero.setSpacing(10)
        heading = QLabel("从工程资料生成产品数据")
        heading.setObjectName("heroTitle")
        heading.setWordWrap(True)
        hero.addWidget(heading)
        explanation = QLabel("添加文件并描述任务，结果和审核记录会显示在对话中。")
        explanation.setWordWrap(True)
        explanation.setObjectName("muted")
        hero.addWidget(explanation)
        examples = FlowLayout()
        self.shortcut_buttons = {}
        for action, text in (("products", "整理全部产品"), ("review", "核对参数与来源"),
                             ("execution", "查看执行图")):
            button = QPushButton(text)
            button.clicked.connect(lambda _, key=action: self.execute_shortcut(key))
            self.shortcut_buttons[action] = button
            examples.addWidget(button)
        hero.addLayout(examples)
        self.chat_layout.addWidget(self.welcome)
        self.report = QTextBrowser()
        self.report.setObjectName("conversation")
        self.report.setMinimumHeight(200)
        self.report_frame = QFrame()
        self.report_frame.setObjectName("assistantBubble")
        report_layout = QVBoxLayout(self.report_frame)
        report_title = QLabel("任务结果")
        report_title.setStyleSheet("font-weight:600;padding:5px;")
        report_layout.addWidget(report_title)
        report_layout.addWidget(self.report)
        result_actions = FlowLayout()
        self.export_output = QPushButton("导出审核草稿")
        self.export_output.setEnabled(False)
        self.export_output.clicked.connect(self.save_output)
        result_actions.addWidget(self.export_output)
        self.open_output = QPushButton("打开结果目录")
        self.open_output.setEnabled(False)
        self.open_output.clicked.connect(self.show_output)
        result_actions.addWidget(self.open_output)
        report_layout.addLayout(result_actions)
        self.report_frame.hide()
        self.chat_layout.addWidget(self.report_frame)
        self.chat_layout.addStretch()
        scroll.setWidget(conversation)
        self.chat_splitter = QSplitter(Qt.Vertical)
        self.chat_splitter.setHandleWidth(8)
        self.chat_splitter.setChildrenCollapsible(False)
        self.chat_splitter.addWidget(scroll)
        self.composer_area = WorkspaceSurface()
        scroll.viewport().installEventFilter(self)
        self.composer_area.installEventFilter(self)
        dock = self.composer_layout = QVBoxLayout(self.composer_area)
        dock.setContentsMargins(8, 4, 8, 0)
        self.attachments = QLabel()
        self.attachments.setObjectName("muted")
        self.attachments.setWordWrap(True)
        self.attachments.hide()
        dock.addWidget(self.attachments)
        composer = QFrame()
        composer.setObjectName("composer")
        compose = QVBoxLayout(composer)
        compose.setContentsMargins(12, 10, 12, 10)
        self.prompt = QPlainTextEdit()
        self.prompt.setObjectName("prompt")
        self.prompt.setPlaceholderText("描述任务，例如：整理全部产品并复核缺项")
        self.prompt.setMinimumHeight(64)
        compose.addWidget(self.prompt, 1)
        row = QHBoxLayout()
        self.attachment_button = QToolButton()
        self.attachment_button.setText("＋ 附件")
        self.attachment_button.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.attachment_button)
        menu.addAction("添加输入文件", self.add_inputs)
        menu.addAction("添加知识资料", self.add_knowledge)
        menu.addSeparator()
        self.clear_attachments = menu.addAction("清空附件", self.clear_selection)
        self.clear_attachments.setEnabled(False)
        self.attachment_button.setMenu(menu)
        row.addWidget(self.attachment_button)
        row.addStretch(1)
        self.cancel = QPushButton("停止")
        self.cancel.clicked.connect(self.cancel_task)
        self.cancel.setEnabled(False)
        self.cancel.hide()
        row.addWidget(self.cancel)
        self.begin = QPushButton("发送  ↑")
        self.begin.setObjectName("send")
        self.begin.clicked.connect(self.send)
        row.addWidget(self.begin)
        compose.addLayout(row)
        dock.addWidget(composer, 1)
        hint = QLabel("当前输出为可追溯的审核草稿；完整产品包和正式计算输入仍需完成工程规则与映射。")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        self.hint = hint
        dock.addWidget(hint)
        quick_bar = QWidget()
        self.quick_bar = quick_bar
        quick = QHBoxLayout(quick_bar)
        quick.setContentsMargins(0, 0, 0, 0)
        for label, index in (("查看模块结果", 1), ("查看数据空间", 2), ("查看执行图", 3)):
            button = QPushButton(label)
            button.clicked.connect(lambda _, i=index: self.navigate(i))
            quick.addWidget(button)
        quick.addStretch()
        dock.addWidget(quick_bar)
        self.chat_splitter.addWidget(self.composer_area)
        self.chat_splitter.setStretchFactor(0, 1)
        self.chat_splitter.setSizes([690, 150])
        self.module_host = QWidget()
        self.module_host_layout = QVBoxLayout(self.module_host)
        self.module_host_layout.setContentsMargins(0, 0, 0, 0)
        self.module_host_layout.setSpacing(0)
        self.chat_workspace = QStackedWidget()
        self.chat_workspace.addWidget(self.chat_splitter)
        self.chat_workspace.addWidget(self.module_host)
        self.module_editor_active = False
        self.chat_visible = True
        layout.addWidget(self.chat_workspace, 1)
        self.pages.addWidget(page)

    def _module_card_height(self):
        """模块结果卡的默认内容高度。

        管束设计这类三栏页面（参数表/图形/数据表 + 底部按钮栏）需要约 600px 以上，
        440px 会把图形和数据表裁掉。用屏幕可用高度推算，避免依赖构造期尚未定型的
        self.height()。用户手动拖拽/放大过（user_sized）后此值不再生效。
        """
        screen = QApplication.primaryScreen()
        avail_h = screen.availableGeometry().height() if screen is not None else 900
        return max(720, min(int(avail_h * 0.80), 1000))

    def inline_card(self, title, content, extra=None, default_height=None):
        if default_height is None:
            default_height = max(440, int(self.height()*.66))
        card = ResizableCard(title, content, default_height)
        if extra is not None:
            card.extra = extra
        card.enlarge.toggled.connect(lambda large: self.focus_card(card, large))
        self.chat_layout.insertWidget(self.chat_layout.count()-1, card)
        card.hide()
        return card, card.toggle

    def focus_card(self, card, large):
        if large:
            previous = getattr(self, 'focused_card', None)
            if previous and previous is not card: previous.enlarge.setChecked(False)
            self.focused_card = card
            self.composer_area.hide()
            def fit_content():
                if self.focused_card is card and not card.in_workspace:
                    card.set_content_height(max(440, self.chat_scroll.viewport().height()-110))
                    self.scroll_to_card(card)
            QTimer.singleShot(0, fit_content)
        elif getattr(self, 'focused_card', None) is card:
            self.focused_card = None
            self.composer_area.show()

    def scroll_to_card(self, card):
        if card.parent() is not getattr(self, "conversation", None):
            return  # 已搬到不滚动的模块工作区，不需要也不应该滚动聊天区
        def scroll():
            if card.isVisible() and card.parent() is self.conversation:
                position = card.mapTo(self.chat_scroll.widget(), QPoint()).y()
                self.chat_scroll.verticalScrollBar().setValue(max(0, position-12))
        QTimer.singleShot(0, scroll)

    def host_module_card(self, active):
        self.module_editor_active = bool(active)
        self.focus_exit.setVisible(active)
        self.set_chat_visible(not active)

    def set_chat_visible(self, show):
        self.chat_visible = bool(show) or not self.module_editor_active
        card = self.module_card
        app = QApplication.instance()
        app.removeEventFilter(self)
        if self.chat_visible:
            if card.parentWidget() is self.module_host:
                self.chat_layout.insertWidget(self.chat_layout.indexOf(self.execution_card), card)
                card.set_workspace_mode(False)
                card.show()
            self.chat_workspace.setCurrentWidget(self.chat_splitter)
            if self.module_editor_active:
                app.installEventFilter(self)
                self.scroll_to_card(card)
        else:
            if card.parentWidget() is not self.module_host:
                if focused := getattr(self, "focused_card", None):
                    focused.enlarge.setChecked(False)
                self.module_host_layout.addWidget(card, 1)
                card.set_workspace_mode(True)
            self.module_toggle.setChecked(True)
            card.show()
            self.chat_workspace.setCurrentWidget(self.module_host)
        self.focus_exit.setText("收起对话" if self.chat_visible else "展开对话")
        self.focus_exit.setToolTip("将模块结果切换到独立编辑区" if self.chat_visible else "将模块结果放回对话记录")
        self.schedule_layout()

    def toggle_chat_view(self):
        self.set_chat_visible(not self.chat_visible)

    def build_review(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        title = QLabel("必需参数审核")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        layout.addWidget(QLabel("只列出自动循环后仍需人工处理的必需参数。其它缺项继续暂缓，保存后重新审核。"))
        self.review_tree = QTreeWidget()
        self.review_tree.setHeaderLabels(["产品 / 参数", "范围", "单位", "审核问题", "审核值"])
        self.review_tree.setColumnWidth(0, 230)
        self.review_tree.setColumnWidth(3, 280)
        layout.addWidget(self.review_tree, 1)
        row = QHBoxLayout()
        self.submit_review = QPushButton("提交审核并继续")
        self.submit_review.setEnabled(False)
        self.submit_review.clicked.connect(self.submit_answers)
        row.addWidget(self.submit_review)
        self.recheck_button = QPushButton("继续自动复查")
        self.recheck_button.setEnabled(False)
        self.recheck_button.clicked.connect(self.recheck_current)
        row.addWidget(self.recheck_button)
        row.addStretch()
        layout.addLayout(row)
        self.pages.addWidget(panel)

    def navigate(self, index):
        self.current_section = index
        self.pages.setCurrentIndex(0 if index in (1, 3) else index)
        self.page_title.setText("对话" if index in (1, 3) else SECTIONS[index])
        self.nav_actions[index].setChecked(True)
        if index == 2 and self.active_run_id:
            self.data_space.bind(self.workspace, self.active_run_id)
        if index in (1, 3):
            card, toggle = (self.module_card, self.module_toggle) if index == 1 else (self.execution_card, self.execution_toggle)
            card.show()
            toggle.setChecked(True)
            if index == 3: self.execution.refresh(True)
            self.scroll_to_card(card)

    def module_editor_focus(self, active):
        self.host_module_card(active)
        if hasattr(self, "module_panel"):
            self.module_panel.set_focus(active)
        if active:
            self.navigate(1)

    def bubble(self, role, text, persist=True):
        row = message_row(role, text)
        self.chat_layout.insertWidget(self.chat_layout.count()-1, row)
        self.bubbles.append(row)
        self.messages.append(dict(role=role, text=text))
        if persist:
            self.persist_chat()
            QTimer.singleShot(0, lambda: self.chat_scroll.ensureWidgetVisible(row, 0, 12) if row.isVisible() else None)

    def persist_chat(self):
        from .private_database import atomic_json
        path = self.workspace / "conversations" / (self.chat_id + ".json")
        path.parent.mkdir(exist_ok=True)
        atomic_json(path, dict(id=self.chat_id, run_id=self.active_run_id, messages=self.messages))

    def add_inputs(self):
        values, _ = QFileDialog.getOpenFileNames(self, "加入输入文件", "", "工程文件 (*.pdf *.xlsx *.xlsm)")
        self.inputs = list(dict.fromkeys(self.inputs + values))
        self.update_attachments()

    def add_knowledge(self):
        values, _ = QFileDialog.getOpenFileNames(self, "加入知识资料", "", "知识资料 (*.pdf *.docx *.xlsx *.txt *.json)")
        self.knowledge = list(dict.fromkeys(self.knowledge + values))
        self.update_attachments()

    def update_attachments(self):
        files = ["输入："+Path(p).name for p in self.inputs] + ["知识："+Path(p).name for p in self.knowledge]
        self.attachments.setText("　".join(files[:3]) + (f"　等 {len(files)} 份资料" if len(files) > 3 else ""))
        self.attachments.setToolTip("\n".join(files))
        self.attachments.setVisible(bool(files))
        self.clear_attachments.setEnabled(bool(files))

    def clear_selection(self):
        if self.worker: return
        self.inputs, self.knowledge = [], []
        self.update_attachments()

    def execute_shortcut(self, action):
        if action == 'execution':
            self.navigate(3)
            return
        if self.worker or self.database_worker or self.module_panel.busy or self.pending_new_chat: return
        if action == 'review' and self.last_result:
            self.welcome.hide()
            self.bubble('user', '核对必需参数与来源')
            self.navigate(3)
            self.recheck_current()
            return
        if not self.inputs:
            self.add_inputs()
            if not self.inputs: return
        goal = ('整理输入文件中的全部产品，并核对必需参数与来源。' if action == 'review'
                else '整理输入文件中的全部产品。')
        self.welcome.hide()
        self.bubble('user', goal)
        self.start(goal)

    def send(self):
        if self.worker or self.database_worker or self.module_panel.busy or self.pending_new_chat: return
        text = self.prompt.toPlainText().strip() or "整理输入中的全部产品，并继续自动审核。"
        self.welcome.hide()
        self.bubble("user", text)
        self.prompt.clear()
        if self.last_result and any(word in text for word in ("数据空间", "知识库")):
            self.navigate(2)
        elif self.last_result and any(word in text for word in ("执行图", "运行记录", "运行逻辑")):
            self.navigate(3)
        elif self.last_result and self.inputs and any(k in text for k in ("重新生成", "重新处理", "新批次")):
            self.start(text)
        elif self.last_result and self.route_module(text):
            pass
        elif self.last_result and any(word in text for word in ("复查", "审核", "继续")):
            self.recheck_current()
        elif self.inputs:
            self.start(text)
        elif any(word in text for word in ("数据空间", "知识库")):
            self.navigate(2)
        elif any(word in text for word in ("执行图", "运行记录", "运行逻辑")):
            self.navigate(3)
        else:
            self.bubble("assistant", "请加入本次输入文件后发送。已有结果可直接进入模块结果、数据空间或运行记录。当前对话用于提交工程任务和导航，模块专业指令在对应结果面板执行。")

    def route_module(self, text):
        module = None
        if any(k in text for k in ("管口", "外伸高度", "密封面")) or re.search(r"\b[NL]\d+\b", text, re.I): module = "nozzles"
        elif any(k in text for k in ("布管", "管板", "管-板", "轴向", "拉杆", "管间距")): module = "tube_bundle"
        elif any(k in text for k in ("材料", "牌号", "供货", "Q345", "Q355")): module = "elements"
        elif any(k in text for k in ("设计压力", "设计温度", "腐蚀裕量", "公称直径", "条件")): module = "conditions"
        elif any(k in text for k in ("新增产品", "删除选中", "产品清单")): module = "project"
        elif self.current_section == 1: module = self.module_panel.module.currentData()
        if not module: return False
        identity = self.module_panel.product.currentData()
        for product in sorted(self.last_result["products"], key=lambda p: len(p.get("tag") or ""), reverse=True):
            if product.get("tag") and product["tag"].lower() in text.lower():
                identity = product["id"]
                break
        self.module_panel.dispatch_command(text, module, identity)
        self.navigate(1)
        return True

    def start(self, goal=""):
        if not self.inputs or self.worker or self.database_worker or self.module_panel.busy or self.pending_new_chat: return
        self.last_result, self.active_run_id = None, None
        self.report_frame.hide()
        self.execution_card.show()
        self.execution_toggle.setChecked(True)
        self.review_tree.clear()
        self.review_editors = []
        self.log.clear()
        self.state.setText("正在接收输入并建立任务")
        self.bubble("assistant", "已接收任务。将文件纳入数据空间，识别全部产品，再按真实类型和型式分发解析与审核。运行记录会同步生成实际执行路径。")
        self.worker = Worker(list(self.inputs), list(self.knowledge), self, goal=goal, factory=self.make_orchestrator)
        self.connect_worker()

    def connect_worker(self):
        self.started_at = time.monotonic()
        self.elapsed_value = 0
        self.module_panel.set_busy(True)
        self.worker.message.connect(self.append_log)
        self.worker.complete.connect(self.on_complete)
        self.worker.failure.connect(self.on_failure)
        self.worker.finished.connect(self.on_finished)
        self.controls()
        self.worker.start()

    def controls(self, *args):
        busy = self.worker is not None or self.database_worker is not None or self.module_panel.busy or self.pending_new_chat
        for action, button in self.shortcut_buttons.items():
            button.setEnabled(action == 'execution' or not busy)
        self.begin.setEnabled(not busy)
        self.cancel.setEnabled(self.worker is not None)
        self.cancel.setVisible(self.worker is not None)
        self.attachment_button.setEnabled(not busy)
        self.export_output.setEnabled(not busy and bool(self.last_result and any(
            p.get('draft_path') for p in self.last_result.get('products', []))))
        self.submit_review.setEnabled(bool(self.review_editors) and not busy)
        self.recheck_button.setEnabled(bool(self.last_result) and not busy)
        self.new_chat_button.setEnabled(not self.pending_new_chat)
        self.history.setEnabled(not busy)
        self.load_result_action.setEnabled(not busy)
        self.module_panel.closing = self.pending_new_chat
        self.module_panel.refresh_controls()

    def append_log(self, message):
        message = str(message).replace("原界面", "模块").replace("原模块", "模块").replace("原窗口", "模块编辑器")
        self.log.append(message)
        if self.worker or self.database_worker: self.state.setText(message)

    def tick(self):
        if self.started_at is not None:
            self.elapsed_value = time.monotonic()-self.started_at
            self.clock_label.setText("本轮运行 " + duration(self.elapsed_value))
            self.clock_label.show()
        engine = getattr(self.worker, "engine", None) if self.worker else None
        run_id = getattr(engine, "run_id", None)
        if run_id and self.active_run_id != run_id:
            self.active_run_id = run_id
            self.workspace = engine.fabric.home
            self.fabric = engine.fabric
            self.execution.bind(self.workspace, run_id)
        if self.active_run_id:
            try: self.execution.refresh()
            except (OSError, ValueError, sqlite3.DatabaseError): pass
        self.finish_new_chat()

    def on_complete(self, result):
        previous_run = self.active_run_id
        self.last_result, self.active_run_id = result, result["run_id"]
        self.last_output = result.get("run_directory")
        if self.last_output:
            self.workspace = Path(self.last_output).parent.parent
            self.fabric = Fabric(self.workspace)
            self.module_panel.workspace = self.workspace
        restoring_chat = self.worker is None and previous_run != self.active_run_id
        if restoring_chat:
            self.restore_chat(self.active_run_id)
        self.module_panel.set_summary(result)
        self.execution.bind(self.workspace, self.active_run_id)
        recorded = self.fabric.execution(self.active_run_id)
        if recorded["events"]:
            local = dt.timezone(dt.timedelta(hours=8))
            self.log.setPlainText("\n".join(dt.datetime.fromisoformat(e["created"]).astimezone(local).strftime("%Y-%m-%d %H:%M:%S") + "  " + e["message"] for e in recorded["events"]))
        self.data_space.bind(self.workspace, self.active_run_id)
        count = result.get("manual_review_count", 0)
        status = result.get("status", "")
        if status in ("failed", "processing_failed"):
            self.state.setText("本轮处理失败 · 查看运行记录与保留的结果")
        elif status == "partial_processing_failure":
            self.state.setText("部分产品处理失败 · 其它产品结果已保留")
        elif status == "cancelled":
            self.state.setText("本轮已停止 · 已完成的结果与回执保留")
        else:
            self.state.setText("等待人工审核必需参数" if count else "全部产品已完成本轮自动审核 · 仍有暂缓项及能力限制")
        lines = [f"识别产品：{result.get('discovered_products', 0)} 个；已逐台处理：{result.get('processed_products', len(result.get('products', [])))} 个。",
                 f"必需参数待审核 {count} 项；暂缓缺项 {result.get('deferred_count', 0)} 项。", ""]
        if result.get("error"): lines += ["失败原因："+str(result["error"]), ""]
        self.review_tree.clear()
        self.review_editors = []
        for product in result.get("products", []):
            lines.append(" · ".join([product.get("tag", ""), product.get("name", ""), product.get("form") or "型式待识别"]))
            if product.get("status") == "processing_failed":
                lines.extend("处理失败：" + c.get("message", "") for c in product.get("capabilities", []))
            if product.get("manual_review"):
                parent = QTreeWidgetItem([product.get("tag") or product["id"]])
                self.review_tree.addTopLevelItem(parent)
                for gap in product["manual_review"]:
                    row = QTreeWidgetItem([gap["label"], gap.get("side", ""), gap.get("unit", ""), "；".join(gap.get("errors", [])) or gap["reason"], ""])
                    parent.addChild(row)
                    editor = QLineEdit()
                    editor.setPlaceholderText("填写审核值")
                    self.review_tree.setItemWidget(row, 4, editor)
                    self.review_editors.append((product["id"], gap["id"], editor))
                parent.setExpanded(True)
        limitations = [c["message"] for c in result.get("capabilities", [])]
        if limitations:
            lines += ["", "能力说明"] + limitations
        self.report.setPlainText("\n".join(lines))
        self.report.setMinimumHeight(200)
        self.report.setMaximumHeight(440)
        for card in (self.report_frame, self.module_card, self.execution_card):
            if card is self.module_card and card.parent() is getattr(self, "module_host", None):
                continue  # 编辑器正在使用：卡片留在不滚动的模块工作区
            self.chat_layout.removeWidget(card)
            self.chat_layout.insertWidget(self.chat_layout.count()-1, card)
        self.report.show()
        self.report_frame.show()
        self.module_toggle.setText(f"模块结果 · {len(result.get('products', []))} 个产品")
        self.module_card.show()
        self.execution_card.show()
        if restoring_chat and self.bubbles:
            self.scroll_to_card(self.bubbles[0])
        else:
            self.scroll_to_card(self.report_frame)
        self.welcome.hide()
        self.open_output.setEnabled(bool(self.last_output))
        self.nav_actions[4].setText("待审核" + (f"  {count}" if count else ""))
        if self.started_at is None:
            timing = self.fabric.execution(self.active_run_id)
            self.clock_label.setText("累计执行 " + duration(timing["elapsed_seconds"]) if timing["sessions"] else "任务耗时合计 " + duration(timing["task_seconds"]) if timing["tasks"] else "运行时间未记录")
        self.clock_label.show()
        self.controls()
        self.persist_chat()
        self.load_history()

    def restore_chat(self, run_id):
        records = []
        for path in (self.workspace / "conversations").glob("*.json"):
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
                if value.get("run_id") == run_id and value.get("id") and isinstance(value.get("messages"), list):
                    records.append((path.stat().st_mtime, value))
            except (OSError, ValueError): continue
        for frame in self.bubbles:
            self.chat_layout.removeWidget(frame)
            frame.deleteLater()
        self.bubbles, self.messages = [], []
        self.chat_id = uuid.uuid4().hex
        if records:
            value = max(records, key=lambda item: item[0])[1]
            self.chat_id = value["id"]
            for message in value["messages"]:
                self.bubble(message.get("role", "assistant"), str(message.get("text", "")), persist=False)

    def on_failure(self, message):
        self.state.setText("本轮已停止 · 修改和回执仍保留")
        self.report.setPlainText(message)
        self.report.show()
        self.report_frame.show()
        self.append_log(message)

    def on_finished(self):
        if self.started_at is not None:
            self.elapsed_value = time.monotonic()-self.started_at
            self.clock_label.setText("本轮用时 " + duration(self.elapsed_value))
            self.clock_label.show()
        self.started_at = None
        self.worker.deleteLater()
        self.worker = None
        self.module_panel.set_busy(False)
        self.controls()
        self.tick()

    def submit_answers(self):
        if self.worker or self.database_worker or self.module_panel.busy or self.pending_new_chat or not self.last_result: return
        answers = {}
        for product_id, gap_id, editor in self.review_editors:
            if editor.text().strip(): answers.setdefault(product_id, {})[gap_id] = dict(value=editor.text().strip(), reason="用户在统一审核面板填写")
        if not answers: return
        expected = {p["id"]: p["draft_data_sha256"] for p in self.last_result["products"] if p["id"] in answers}
        self.worker = Worker([], [], self, review_request=dict(run_id=self.last_result["run_id"], answers=answers, expected=expected), factory=self.make_orchestrator)
        self.connect_worker()

    def recheck_current(self):
        if self.worker or self.database_worker or self.module_panel.busy or self.pending_new_chat or not self.last_result: return
        self.worker = Worker([], [], self, review_request=dict(run_id=self.last_result["run_id"], automatic=True), factory=self.make_orchestrator)
        self.connect_worker()

    def cancel_task(self):
        if self.worker:
            self.worker.cancelled.set()
            self.state.setText("正在停止，等待当前任务释放")
            self.cancel.setEnabled(False)

    def module_updated(self, result):
        if self.active_run_id == result["run_id"]:
            self.on_complete(result)
            self.module_panel.status.setText("修改已保存，审核记录和数据空间已更新。")

    def load_history(self):
        self.history.clear()
        self.history_ids = []
        with self.fabric.connection() as conn:
            rows = conn.execute("SELECT id,request,summary FROM runs ORDER BY created DESC LIMIT 40").fetchall()
        for row in rows:
            request, summary = json.loads(row["request"]), json.loads(row["summary"])
            if request.get("purpose"): continue
            title = request.get("user_goal") or (Path(request.get("input_files", ["工程任务"])[0]).name if request.get("input_files") else "工程任务")
            title = ' '.join(title.split()) or '工程任务'
            detail = f"{len(summary.get('products', []))} 个产品 · {row['id'][:8]}"
            item = QListWidgetItem(title)
            item.setData(Qt.UserRole, row["id"])
            item.setData(Qt.UserRole+1, detail)
            item.setToolTip(title + '\n' + detail)
            self.history.addItem(item)
            self.history_ids.append(row["id"])
            if row["id"] == self.active_run_id:
                self.history.setCurrentItem(item)
        if self.history.currentItem() is not None:
            self.history.scrollToItem(self.history.currentItem())

    def select_history(self, item):
        if self.worker or self.database_worker or self.module_panel.busy or self.pending_new_chat: return
        run_id = item.data(Qt.UserRole)
        if run_id not in self.history_ids:
            return
        if run_id == self.active_run_id and self.last_result:
            self.navigate(0)
            return
        path = self.workspace / "runs" / run_id / "summary.json"
        if path.is_file():
            self.on_complete(json.loads(path.read_text(encoding="utf-8")))
            self.navigate(0)

    def load_result(self):
        if self.worker or self.database_worker or self.module_panel.busy or self.pending_new_chat: return
        path, _ = QFileDialog.getOpenFileName(self, "载入任务结果", str(self.workspace / "runs"), "任务结果 (summary.json)")
        if path:
            try:
                self.on_complete(json.loads(Path(path).read_text(encoding="utf-8")))
                self.navigate(0)
            except Exception as exc: QMessageBox.warning(self, "任务结果", str(exc))

    def show_output(self):
        if self.last_output: QDesktopServices.openUrl(QUrl.fromLocalFile(self.last_output))

    def show_settings(self):
        dialog = ExportSettingsDialog(self.settings_workspace, self)
        dialog.exec_()
        dialog.deleteLater()

    def save_output(self):
        if not self.last_result or not self.export_output.isEnabled():
            return
        try:
            filename = f"审核草稿-{self.last_result['run_id'][:8]}.zip"
            initial = default_save_file(self.settings_workspace, filename)
            path, _ = QFileDialog.getSaveFileName(self, '导出审核草稿', initial, 'ZIP 压缩包 (*.zip)')
            if path:
                export_task_drafts(self.last_result, path)
                self.state.setText('审核草稿已导出')
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, '导出审核草稿', str(exc))

    def new_chat(self):
        if self.pending_new_chat: return
        self.persist_chat()
        self.pending_new_chat = True
        self.new_chat_button.setText("正在新建对话…")
        self.module_panel.pending_commands.clear()
        self.controls()
        self.finish_new_chat()

    def finish_new_chat(self):
        if not self.pending_new_chat: return
        if self.database_worker:
            self.state.setText("数据库准备完成后将自动开启新对话。")
            return
        if self.worker:
            self.state.setText("当前任务结束后将自动开启新对话；也可点击停止，已完成结果会保留。")
            return
        if not self.module_panel.request_close_all():
            self.state.setText("正在保留模块草稿并开启新对话；如有依据对话框，请先关闭它。")
            return
        self.pending_new_chat = False
        self.new_chat_button.setText("＋  新建对话")
        self.chat_id, self.messages = uuid.uuid4().hex, []
        for frame in self.bubbles:
            self.chat_layout.removeWidget(frame)
            frame.deleteLater()
        self.bubbles = []
        self.report_frame.hide()
        self.report.clear()
        self.host_module_card(False)  # 编辑器已全部关闭，模块卡搬回聊天流
        self.module_card.hide()
        self.execution_card.hide()
        for card in (self.module_card, self.execution_card): card.enlarge.setChecked(False)
        self.welcome.show()
        self.last_result, self.active_run_id, self.last_output = None, None, None
        self.module_panel.reset()
        self.execution.clear()
        self.data_space.clear()
        self.review_tree.clear()
        self.review_editors = []
        self.nav_actions[4].setText("待审核")
        self.log.clear()
        self.history.clearSelection()
        self.history.setCurrentRow(-1)
        self.started_at, self.elapsed_value = None, 0
        self.open_output.setEnabled(False)
        self.state.setText("等待提交文件")
        self.clock_label.setText("尚未运行")
        self.clock_label.hide()
        self.prompt.clear()
        self.inputs, self.knowledge = [], []
        self.update_attachments()
        self.navigate(0)
        self.controls()

    def closeEvent(self, event):
        if self.database_worker:
            self.close_after_database = True
            self.state.setText("数据库准备完成后自动退出，正在保留当前初始化进度。")
            event.ignore()
        elif self.worker:
            self.worker.cancelled.set()
            self.state.setText("正在停止后台任务，释放后可关闭")
            event.ignore()
        elif not self.module_panel.request_close_all():
            self.state.setText("正在保存模块工作副本，编辑器关闭后可退出")
            event.ignore()
        else:
            self.layout_closing = True
            QApplication.instance().removeEventFilter(self)
            self.layout_timer.stop()
            self.composer_timer.stop()
            self.timer.stop()
            self.module_panel.timer.stop()
            self.execution.flush_layout()
            self.execution.stop_updates()
            event.accept()

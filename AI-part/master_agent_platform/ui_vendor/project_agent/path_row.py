# -*- coding: utf-8 -*-
"""
「项目保存路径」输入行：可手打、可浏览、带默认值。

为什么单独做成一个控件
----------------------
多产品核对窗和单产品弹窗都要这一行，逻辑（默认值、规范化、同名目录预检）
应该一模一样，否则两条落库路径会出现两种行为。

和原界面的口径保持一致
----------------------
原版（`guanli.ui` 的 project_path_input）是 **QLineEdit + 「...」按钮**：
  · 允许手动输入/粘贴，不是只能选目录
  · 保存前 `normpath(abspath())` 转成绝对路径并回写输入框
  · 不要求目录已存在（`makedirs` 会连父目录一起建）

这里多做了两件事（原版没有，但 agent 里更需要）：
  · 记住上次用的目录（原版「新建项目」会清空）
  · 预检「该目录下已有同名项目文件夹」，避免重复建/覆盖
"""
import os

from PyQt5.QtCore import Qt, QSettings
from PyQt5.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel,
                             QLineEdit, QPushButton, QFileDialog)

import config

COLOR_MUTED = "#888888"
COLOR_WARN = "#854F0B"
COLOR_OK = "#3B6D11"

_ORG = "DongLanpec"
_APP = "project_agent"
_KEY_PATH = "last_project_root"

# 库查询只做一次，同一个进程里不重复连
_db_cache = {"done": False, "path": ""}


def guess_default_root():
    """
    默认项目保存路径。优先级：上次用过 → 库里最近项目 → config → 桌面。
    任何一步失败都往下走，绝不抛异常（弹窗不能因为查库失败打不开）。
    """
    last = last_used_root()
    if last and os.path.isdir(last):
        return last

    recent = _recent_from_db()
    if recent and os.path.isdir(recent):
        return recent

    configured = (getattr(config, "DEFAULT_PROJECT_ROOT", "") or "").strip()
    if configured:
        return os.path.normpath(os.path.abspath(configured))

    # ~/Desktop 在国内 Windows 上就是「桌面」，取不到就退到用户目录
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    return desktop if os.path.isdir(desktop) else os.path.expanduser("~")


def last_used_root():
    try:
        v = QSettings(_ORG, _APP).value(_KEY_PATH)
        return str(v or "").strip()
    except Exception:
        return ""


def remember_root(path):
    try:
        QSettings(_ORG, _APP).setValue(_KEY_PATH, path)
    except Exception:
        pass


def _recent_from_db():
    """库里最近一个项目用的父目录（只读，失败返回空）。"""
    if _db_cache["done"]:
        return _db_cache["path"]
    _db_cache["done"] = True
    try:
        import pymysql
        conn = pymysql.connect(database="项目需求库",
                               cursorclass=pymysql.cursors.DictCursor,
                               **config.DB)
        try:
            cur = conn.cursor()
            cur.execute("SELECT `项目保存路径` FROM `项目需求表` "
                        "WHERE `项目保存路径` IS NOT NULL AND `项目保存路径` <> '' "
                        "ORDER BY `建立日期` DESC LIMIT 1")
            row = cur.fetchone()
            cur.close()
        finally:
            conn.close()
        _db_cache["path"] = str((row or {}).get("项目保存路径") or "").strip()
    except Exception:
        _db_cache["path"] = ""
    return _db_cache["path"]


def normalize_path(raw):
    """跟原版一致：normpath(abspath())。空串原样返回。"""
    s = (raw or "").strip().strip('"')
    if not s:
        return ""
    return os.path.normpath(os.path.abspath(s))


class ProjectPathRow(QWidget):
    """
    一行：`项目保存路径 [输入框] [浏览…]  提示文字`

    folder_name_provider 是个回调，返回「业主名称_项目名称」，
    用来判断目标目录下是否已经有同名项目文件夹。
    """

    def __init__(self, folder_name_provider=None, parent=None):
        super().__init__(parent)
        self._folder_name_provider = folder_name_provider

        # 两行：上面是输入框，下面是提示。
        # 提示里要写项目文件夹名（业主_项目名），动辄四五十个字，
        # 跟输入框挤一行会把输入框压成一条缝、提示还会被窗口边缘截掉。
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(3)

        lay = QHBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        lab = QLabel("项目保存路径*")
        lab.setStyleSheet("font-size:13px;color:#333;")
        lay.addWidget(lab)

        self.edit = QLineEdit()
        self.edit.setMinimumHeight(30)
        self.edit.setStyleSheet(
            "QLineEdit{font-size:13px;border:1px solid #d5d5d0;border-radius:6px;"
            "padding:0 8px;background:#fff;}")
        self.edit.setPlaceholderText("项目根目录，项目文件夹会建在它下面")
        self.edit.setText(guess_default_root())
        self.edit.editingFinished.connect(self._on_edited)
        lay.addWidget(self.edit, 1)

        self.btn = QPushButton("浏览…")
        self.btn.setMinimumHeight(30)
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.setStyleSheet(
            "QPushButton{background:#f0f0ec;color:#333;border:1px solid #d5d5d0;"
            "border-radius:6px;padding:0 14px;font-size:13px;}"
            "QPushButton:hover{background:#e5e5e0;}")
        self.btn.clicked.connect(self._browse)
        lay.addWidget(self.btn)

        outer.addLayout(lay)

        self.hint = QLabel("")
        self.hint.setStyleSheet("font-size:12px;color:%s;" % COLOR_MUTED)
        self.hint.setWordWrap(True)
        outer.addWidget(self.hint)

        self.refresh_hint()

    # ---------------- 对外 ----------------

    def path(self):
        """当前路径（已规范化）。空串表示没填。"""
        return normalize_path(self.edit.text())

    def set_path(self, value):
        self.edit.setText(normalize_path(value))
        self.refresh_hint()

    def is_ok(self):
        """非空即可用；目录不存在不算错（保存时会自动建）。"""
        return bool(self.path())

    def refresh_hint(self):
        """刷新右侧提示；项目名称改了之后要重新调（文件夹名跟着变）。"""
        raw = self.edit.text().strip()
        if not raw:
            self._set_hint("必填：项目根目录，产品文件夹会建在它下面", COLOR_WARN)
            return

        p = normalize_path(raw)
        if not os.path.isdir(p):
            self._set_hint("目录不存在，确认后会自动创建", COLOR_WARN)
            return

        folder = self._folder_name()
        if folder and os.path.isdir(os.path.join(p, folder)):
            self._set_hint("该目录下已有同名项目文件夹，会沿用它：%s" % folder, COLOR_WARN)
            return

        if folder:
            self._set_hint("产品文件夹将建在这个目录下面：%s\\…" % folder, COLOR_OK)
        else:
            self._set_hint("", COLOR_MUTED)

    # ---------------- 内部 ----------------

    def _folder_name(self):
        if not self._folder_name_provider:
            return ""
        try:
            return (self._folder_name_provider() or "").strip()
        except Exception:
            return ""

    def _set_hint(self, text, color):
        self.hint.setText(text)
        self.hint.setStyleSheet("font-size:12px;color:%s;" % color)
        self.hint.setToolTip(text)

    def _on_edited(self):
        """
        失焦/回车后把输入规范化并回写。

        为什么要回写：手打相对路径时 abspath 是相对**本程序的 cwd** 算的，
        跟用户心里想的地方可能不一样。回写后用户能直接看见真实落盘位置。
        """
        raw = self.edit.text().strip()
        if raw:
            fixed = normalize_path(raw)
            if fixed != raw:
                self.edit.setText(fixed)
        self.refresh_hint()

    def _browse(self):
        start = self.edit.text().strip() or guess_default_root()
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        d = QFileDialog.getExistingDirectory(self, "选择项目保存路径（项目根目录）", start)
        if d:                      # 取消时保持原值，跟原版一致
            self.edit.setText(normalize_path(d))
            self.refresh_hint()

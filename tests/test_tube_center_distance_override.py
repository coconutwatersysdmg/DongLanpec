# -*- coding: utf-8 -*-
"""换热管中心距 S 手动覆盖标记的回归测试。

规则：
- 用户手动改过 S 后，切换“换热管排列方式”不得改动 S（标记保持）；
- 只有“换热管外径 do”变化才允许清标记并按推荐表刷新 S；
- 重新打开项目（无布管元件记录）时，若保存的 S 偏离 (do, 排列方式) 推荐值，
  视为手动覆盖，继续保护 S。
"""
import io
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from modules.buguan.buguan_ziyong.My_Piping import TubeLayoutEditor  # noqa: E402

SRC = os.path.join(
    ROOT, "modules", "buguan", "buguan_ziyong", "My_Piping.py"
)


class FakeItem:
    def __init__(self, text):
        self._text = str(text)

    def text(self):
        return self._text


class FakeTable:
    def __init__(self, names, values=None):
        self.names = names  # {row: param_name}
        self.values = values or {}  # {(row, col): text}
        self._row_count = max(names) + 1 if names else 0

    def item(self, row, col):
        if col == 1 and row in self.names:
            return FakeItem(self.names[row])
        if (row, col) in self.values:
            return FakeItem(self.values[(row, col)])
        return None

    def cellWidget(self, row, col):
        return None

    def rowCount(self):
        return self._row_count


class FakeEditor(TubeLayoutEditor):
    """绕过真实窗口初始化，只提供被测方法所需的最小状态。"""

    def __init__(self, table, default_s=25.0):
        self.param_table = table
        self.is_loading_data = False
        self._is_validating = False
        self._is_programmatic_update = False
        self._programmatic_update_params = set()
        self.original_param_values = {}
        self.modified_rows = set()
        self._default_s = default_s
        self.calls = []
        # 初始：用户已手动覆盖 S
        self._user_override_tube_center_distance = True
        self._suppress_open_s_dl_autoupdate = True
        self._user_override_tube_layout_circle_dl = True

    def _get_default_tube_center_distance_S(self):
        return self._default_s

    def reset_row_background(self, row):
        pass

    def validate_tube_do_input(self, *a, **k):
        return True

    def update_baffle_diameter(self):
        self.calls.append("update_baffle_diameter")

    def update_tube_center_distance(self):
        self.calls.append("update_tube_center_distance")

    def update_lagan(self):
        self.calls.append("update_lagan")

    def update_lagan_standard_from_params(self):
        self.calls.append("update_lagan_standard_from_params")

    def update_partition_plate_center_distance(self):
        self.calls.append("update_partition_plate_center_distance")

    def update_divider_position_and_size(self):
        self.calls.append("update_divider_position_and_size")


# ---------- 方案 B：加载阶段判定 ----------

def test_manual_override_detected_when_s_differs_from_recommended():
    ed = FakeEditor(
        FakeTable({0: "换热管中心距 S"}, values={(0, 2): "32.0"}),
        default_s=25.0,
    )
    assert ed._is_center_distance_manually_overridden() is True


def test_no_override_when_s_matches_recommended():
    ed = FakeEditor(
        FakeTable({0: "换热管中心距 S"}, values={(0, 2): "25.0"}),
        default_s=25.0,
    )
    assert ed._is_center_distance_manually_overridden() is False


def test_no_override_when_s_or_recommendation_missing():
    ed_missing_s = FakeEditor(FakeTable({0: "其他参数"}), default_s=25.0)
    assert ed_missing_s._is_center_distance_manually_overridden() is False

    ed_missing_default = FakeEditor(
        FakeTable({0: "换热管中心距 S"}, values={(0, 2): "32.0"}),
        default_s=None,
    )
    assert ed_missing_default._is_center_distance_manually_overridden() is False


# ---------- 方案 A：排列方式变化不清标记 ----------

def test_arrangement_change_preserves_manual_override_and_skips_recompute():
    ed = FakeEditor(FakeTable({2: "换热管排列方式"}))
    ed.on_combobox_changed(2, "转角正方形排列（45°）")

    assert ed._user_override_tube_center_distance is True, "排列方式变化不应清 S 覆盖标记"
    assert "update_tube_center_distance" not in ed.calls, "排列方式变化不应重算 S"
    # DL / 打开阶段抑制的联动保持原逻辑
    assert ed._suppress_open_s_dl_autoupdate is False
    assert ed._user_override_tube_layout_circle_dl is False


def test_do_change_clears_override_and_recomputes():
    ed = FakeEditor(FakeTable({0: "换热管外径 do"}))
    ed.on_combobox_changed(0, "25")

    assert ed._user_override_tube_center_distance is False, "do 变化应清 S 覆盖标记"
    assert "update_tube_center_distance" in ed.calls, "do 变化应重算 S"


# ---------- 源码结构断言（防止重复分支回归） ----------

def test_table_item_changed_only_clears_override_for_do():
    with io.open(SRC, encoding="utf-8") as f:
        src = f.read()
    old = 'if param_name in ("换热管外径 do", "换热管排列方式"):\n                    self._user_override_tube_center_distance = False'
    assert old not in src, "on_table_item_changed 仍在排列方式变化时清 S 标记"
    assert 'if param_name == "换热管外径 do":\n                    # 只有换热管外径变化才重新按推荐表刷新中心距 S' in src


def test_no_duplicate_arrangement_branch():
    import ast

    with io.open(SRC, encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    cls = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "TubeLayoutEditor"
    )
    fn = next(
        n for n in cls.body
        if isinstance(n, ast.FunctionDef) and n.name == "on_combobox_changed"
    )
    seg = ast.get_source_segment(src, fn) or ""
    # 同一函数内“换热管排列方式”elif 只应出现一次（重复分支已移除）
    assert seg.count('elif param_name == "换热管排列方式":') == 1


if __name__ == "__main__":
    pytest.main([__file__, "-q"])

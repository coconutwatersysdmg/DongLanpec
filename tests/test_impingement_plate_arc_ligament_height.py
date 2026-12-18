# -*- coding: utf-8 -*-
"""V5.0 注4（20261218增加）：圆弧形防冲板高度 = 孔桥宽度 S - do。

需求原文：圆弧形防冲板水平段内表面距参照管顶部连线的距离
A = 孔桥宽度 = 换热管中心距 - 换热管外径。
程序旧公式 max(int(S)+1, int(do/2+6)+1) 与需求不符，已改为 S-do。
"""

import io
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication

from modules.buguan.buguan_ziyong.component import impingement_plate as ip

SRC = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "modules", "buguan", "buguan_ziyong", "component", "impingement_plate.py",
)


class _FakeItem:
    def __init__(self, path, **kwargs):
        self.path = path

    def setPen(self, pen):
        pass

    def setZValue(self, value):
        pass


class _FakeScene:
    def __init__(self):
        self.items_added = []

    def addItem(self, item):
        self.items_added.append(item)

    def items(self, *args, **kwargs):
        return []


class _FakeCell:
    def __init__(self, text):
        self._text = text

    def text(self):
        return self._text


class _FakeTable:
    def rowCount(self):
        return 2

    def item(self, row, col):
        if col == 1:
            return _FakeCell(["换热管外径 do", "壳体内直径 Dis"][row])
        if col == 2:
            return _FakeCell(["25", "1700"][row])
        return None

    def cellWidget(self, row, col):
        return None


class _Editor:
    """满足圆弧形防冲板绘制所需的最小桩编辑器。"""

    def __init__(self, points, do, pitch):
        self.points = points
        self.param_table = _FakeTable()
        # 参照管位于下半圆（y>0），局部 +y 为径向朝外
        self.full_sorted_current_centers_up = {}
        self.full_sorted_current_centers_down = {0: list(points)}
        self.current_centers = list(points)
        self.selected_centers = [(-1, 1), (-1, 2)]
        self.graphics_scene = _FakeScene()
        self.baffle_items = []
        self.impingement_plate_1 = []
        self.impingement_plate_2 = []
        self.impingement_plate_dic = {}
        self.operation_order = 0
        self.heat_exchanger = "AEU"
        self.impingement_plate_thick = 0
        self.r = do / 2.0
        self.cleared = False

    def calculate_distance(self, sel):
        return 200.0

    def selected_to_current_coords(self, sel):
        return list(self.points)

    def actual_to_selected_coords(self, coords):
        try:
            idx = self.points.index(tuple(coords))
        except ValueError:
            return None
        return (-1, idx + 1)

    def calculate_and_update_bend_interfering_tubes(self, A, P, Q, B, thickness):
        pass

    def calculate_and_update_interfering_tubes(self, segment, thickness):
        pass

    def get_tube_pass_count(self):
        return "1"

    def delete_huanreguan(self, coords):
        pass

    def clear_selection_highlight(self):
        self.cleared = True


class ArcLigamentHeightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._item_patcher = patch.object(ip, "_get_clickable_rect_item", return_value=_FakeItem)
        self._item_patcher.start()

    def tearDown(self):
        self._item_patcher.stop()

    def _draw(self, points, do, pitch, angle=45.0, thickness=6):
        editor = _Editor(points, do, pitch)
        ip.build_impingement_plate(
            editor,
            [(-1, 1), (-1, 2)],
            "圆弧形",
            thickness,
            angle,
            0,
            None,
            0,
            do,
            pitch,
            None,
        )
        return editor

    def test_top_segment_inner_surface_height_equals_ligament(self):
        """水平段内表面到参照管顶部连线的抬高量应等于 S-do。"""
        points = [(-100.0, 700.0), (100.0, 700.0)]
        do, pitch, thickness = 25.0, 50.0, 6
        editor = self._draw(points, do, pitch, thickness=thickness)
        self.assertTrue(editor.graphics_scene.items_added, "圆弧形防冲板未绘制")

        path = editor.graphics_scene.items_added[0].path
        p_point = path.elementAt(1)  # A(0) -> P(1) -> Q(2) -> B(3)
        q_point = path.elementAt(2)

        tube_top_line = (points[0][1] + points[1][1]) / 2.0 + do / 2.0
        # 下半圆径向朝外为 +y；水平段内表面 = 中心线 - 半板厚
        for point in (p_point, q_point):
            inner_surface_y = point.y - thickness / 2.0
            self.assertAlmostEqual(
                inner_surface_y - tube_top_line,
                pitch - do,
                places=6,
            )

    def test_height_is_not_old_max_formula(self):
        """S-do 明显小于旧公式时，绘制高度必须取 S-do。"""
        points = [(-100.0, 700.0), (100.0, 700.0)]
        do, pitch, thickness = 25.0, 50.0, 6
        editor = self._draw(points, do, pitch, thickness=thickness)
        path = editor.graphics_scene.items_added[0].path
        p_point = path.elementAt(1)
        tube_top_line = (points[0][1] + points[1][1]) / 2.0 + do / 2.0
        actual = (p_point.y - thickness / 2.0) - tube_top_line
        old_formula = max(int(pitch) + 1, int(do / 2 + 6) + 1)
        self.assertEqual(old_formula, 51)
        self.assertAlmostEqual(actual, pitch - do)
        self.assertNotAlmostEqual(actual, old_formula)

    def test_non_positive_ligament_is_rejected(self):
        """S <= do 时孔桥宽度非正，应跳过绘制并提示。"""
        points = [(-100.0, 700.0), (100.0, 700.0)]
        with patch.object(ip.QMessageBox, "warning") as warn:
            editor = self._draw(points, 25.0, 20.0)
        self.assertEqual(editor.graphics_scene.items_added, [])
        self.assertTrue(editor.cleared)
        self.assertTrue(warn.called)

    def test_source_has_no_legacy_height_formula(self):
        with io.open(SRC, encoding="utf-8") as handle:
            src = handle.read()
        self.assertNotIn("fix_tube_half_plus_6_plus_1", src)
        self.assertNotIn("int(tube_pitch) + 1", src)
        self.assertEqual(src.count("float(tube_pitch) - float(tube_outer_diameter)"), 2)


if __name__ == "__main__":
    unittest.main()

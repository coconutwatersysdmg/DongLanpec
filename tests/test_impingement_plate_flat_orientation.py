# -*- coding: utf-8 -*-
"""平板形防冲板“参照管顶部连线”外移法向回归测试。

要求：任何方位选取的两根参照管，法向都必须背离圆心，
即防冲板落在布管区以外（靠近壳体一侧），不再固定朝屏幕上方。
"""

import math
import unittest

from modules.buguan.buguan_ziyong.component import impingement_plate


class FlatImpingementPlateOutwardNormalTests(unittest.TestCase):
    def _select_normal(self, point1, point2):
        select = getattr(
            impingement_plate,
            "select_flat_plate_outward_normal",
            None,
        )
        self.assertIsNotNone(select)
        return select(point1, point2)

    def test_cardinal_positions_point_outward(self):
        cases = (
            ((-50.0, -100.0), (50.0, -100.0), (0.0, -1.0)),  # 上 → 向上
            ((-50.0, 100.0), (50.0, 100.0), (0.0, 1.0)),  # 下 → 向下
            ((-100.0, -50.0), (-100.0, 50.0), (-1.0, 0.0)),  # 左 → 向左
            ((100.0, -50.0), (100.0, 50.0), (1.0, 0.0)),  # 右 → 向右
        )
        for point1, point2, expected in cases:
            with self.subTest(point1=point1, point2=point2):
                nx, ny = self._select_normal(point1, point2)
                self.assertAlmostEqual(nx, expected[0])
                self.assertAlmostEqual(ny, expected[1])

    def test_top_and_bottom_half_are_mirrored(self):
        top = self._select_normal((-60.0, -100.0), (60.0, -100.0))
        bottom = self._select_normal((-60.0, 100.0), (60.0, 100.0))
        self.assertAlmostEqual(top[0], bottom[0])
        self.assertAlmostEqual(top[1], -bottom[1])

    def test_outward_projection_is_positive(self):
        """法向与『圆心→参照管中点』同向，才是朝布管区以外。"""
        cases = (
            ((-80.0, 60.0), (-20.0, 90.0)),
            ((30.0, -90.0), (90.0, -40.0)),
            ((30.0, 90.0), (90.0, 40.0)),
            ((-90.0, -30.0), (-40.0, 30.0)),
            ((20.0, -80.0), (80.0, -20.0)),
            ((-20.0, 80.0), (-80.0, 20.0)),
            ((10.0, 95.0), (-10.0, 105.0)),
        )
        for point1, point2 in cases:
            with self.subTest(point1=point1, point2=point2):
                nx, ny = self._select_normal(point1, point2)
                mx = (point1[0] + point2[0]) / 2.0
                my = (point1[1] + point2[1]) / 2.0
                self.assertGreater(nx * mx + ny * my, 0.0)
                self.assertAlmostEqual(nx * nx + ny * ny, 1.0)

    def test_reversing_selected_points_keeps_the_same_direction(self):
        for point1, point2 in (
            ((-50.0, 100.0), (50.0, 100.0)),
            ((-100.0, -50.0), (-100.0, 50.0)),
            ((30.0, 90.0), (90.0, 40.0)),
        ):
            with self.subTest(point1=point1, point2=point2):
                forward = self._select_normal(point1, point2)
                reversed_points = self._select_normal(point2, point1)
                self.assertAlmostEqual(forward[0], reversed_points[0])
                self.assertAlmostEqual(forward[1], reversed_points[1])

    def test_degenerate_line_through_center_falls_back_upward(self):
        # 连线过圆心，径向外无意义，沿用旧的屏幕向上兜底
        nx, ny = self._select_normal((-40.0, 0.0), (40.0, 0.0))
        self.assertAlmostEqual(nx, 0.0)
        self.assertAlmostEqual(ny, -1.0)

    def test_identical_points_falls_back_upward(self):
        nx, ny = self._select_normal((50.0, 50.0), (50.0, 50.0))
        self.assertAlmostEqual(nx, 0.0)
        self.assertAlmostEqual(ny, -1.0)

    def test_normal_is_unit_vector_everywhere(self):
        for angle in range(0, 360, 15):
            rad = math.radians(angle)
            mx, my = 100.0 * math.cos(rad), 100.0 * math.sin(rad)
            ux, uy = -math.sin(rad), math.cos(rad)
            point1 = (mx - 40.0 * ux, my - 40.0 * uy)
            point2 = (mx + 40.0 * ux, my + 40.0 * uy)
            with self.subTest(angle=angle):
                nx, ny = self._select_normal(point1, point2)
                self.assertAlmostEqual(nx * nx + ny * ny, 1.0)
                self.assertGreater(nx * mx + ny * my, 0.0)

    def test_legacy_name_points_outward_too(self):
        legacy = getattr(impingement_plate, "select_flat_plate_up_normal", None)
        self.assertIsNotNone(legacy)
        self.assertEqual(
            legacy((-50.0, 100.0), (50.0, 100.0)),
            self._select_normal((-50.0, 100.0), (50.0, 100.0)),
        )


if __name__ == "__main__":
    unittest.main()

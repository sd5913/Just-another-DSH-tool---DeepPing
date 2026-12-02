"""Session-choice boxes stay on screen near edges and corners."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PyQt5.QtCore import QPoint  # noqa: E402
from unittest import mock  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from lolping.config import Config  # noqa: E402
from lolping.overlay import OverlayWindow  # noqa: E402


class ChoiceLayoutTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        self.window = OverlayWindow(
            self.app.primaryScreen(), Config(theme="jarvis", wheel_radius=130)
        )
        self.window.move(0, 0)
        self.window.resize(800, 600)
        self.addCleanup(self.window.shutdown)

    def _place(self, x: int, y: int) -> str:
        self.window._center = self.window.mapToGlobal(QPoint(x, y))
        return self.window._choice_layout()[0]

    def _assert_inside(self, width: int = 800, height: int = 600) -> None:
        for choice, rect in self.window._choice_rects():
            self.assertGreaterEqual(rect.left(), 0.0, choice)
            self.assertGreaterEqual(rect.top(), 0.0, choice)
            self.assertLessEqual(rect.right(), width + 0.01, choice)
            self.assertLessEqual(rect.bottom(), height + 0.01, choice)

    def test_left_edge_switches_to_the_right_side(self) -> None:
        side = self._place(100, 300)
        self.assertEqual(side, "right")
        self._assert_inside()

    def test_regular_centre_keeps_the_left_side(self) -> None:
        side = self._place(400, 300)
        self.assertEqual(side, "left")
        self._assert_inside()

    def test_top_edge_clamps_vertically(self) -> None:
        self._place(400, 10)
        self._assert_inside()
        rects = self.window._choice_rects()
        self.assertGreaterEqual(min(rect.top() for _, rect in rects), 0.0)

    def test_bottom_edge_clamps_vertically(self) -> None:
        self._place(400, 590)
        self._assert_inside()

    def test_small_screen_still_keeps_boxes_inside(self) -> None:
        self.window.resize(320, 240)
        side = self._place(30, 120)
        self.assertEqual(side, "right")
        self._assert_inside(320, 240)

    def test_choice_hit_testing_uses_the_clamped_rects(self) -> None:
        self._place(100, 300)
        rects = dict(self.window._choice_rects())
        self.assertEqual(self.window._choice_at(rects["new"].center()), "new")
        self.assertEqual(self.window._choice_at(rects["current"].center()), "current")


if __name__ == "__main__":
    unittest.main()


class ChoiceExitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        self.window = OverlayWindow(
            self.app.primaryScreen(), Config(theme="jarvis", wheel_radius=130)
        )
        self.window._center = self.window.mapToGlobal(QPoint(400, 300))
        self.window._choice_active = True
        self.window._choice_sector = 4
        self.window._search_frames_alpha = 1.0
        self.addCleanup(self.window.shutdown)

    def _advance(self, hovered: int, choice_hover: str) -> None:
        with mock.patch.object(
            self.window, "_capture_sector_active", return_value=hovered
        ), mock.patch.object(
            self.window, "_choice_at", return_value=choice_hover
        ):
            self.window._advance_search_frames(0.016)

    def test_moving_to_another_slice_closes_the_submenu(self) -> None:
        self._advance(7, "")
        self.assertFalse(self.window._choice_active)
        self.assertEqual(self.window._choice_sector, -1)

    def test_staying_on_the_same_slice_keeps_it_open(self) -> None:
        self._advance(4, "")
        self.assertTrue(self.window._choice_active)

    def test_hovering_a_choice_box_keeps_it_open(self) -> None:
        self._advance(-1, "new")
        self.assertTrue(self.window._choice_active)

    def test_moving_to_the_dead_zone_closes_it(self) -> None:
        self._advance(-1, "")
        self.assertFalse(self.window._choice_active)


class ChoiceRightClickTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        self.window = OverlayWindow(
            self.app.primaryScreen(), Config(theme="jarvis", wheel_radius=130)
        )
        self.window._center = self.window.mapToGlobal(QPoint(400, 300))
        self.window._open = True
        self.window._choice_active = True
        self.window._choice_sector = 4
        self.window._search_frames_alpha = 1.0
        self.addCleanup(self.window.shutdown)

    def _advance(self, hovered: int, choice_hover: str = "") -> None:
        import time
        self.window._frame_dwell_index = hovered
        self.window._frame_dwell_since = time.perf_counter() - 2.0
        with mock.patch.object(
            self.window, "_capture_sector_active", return_value=hovered
        ), mock.patch.object(
            self.window, "_choice_at", return_value=choice_hover
        ):
            self.window._advance_search_frames(0.016)

    def test_right_click_does_not_reopen_immediately(self) -> None:
        self.assertTrue(self.window.escape_choice())
        self.assertFalse(self.window._choice_active)
        self._advance(4)
        self.assertFalse(self.window._choice_active)

    def test_leaving_and_reentering_allows_a_new_submenu(self) -> None:
        self.window.escape_choice()
        self._advance(7)
        self.assertEqual(self.window._choice_blocked_sector, -1)
        self._advance(4)
        import time
        time.sleep(0.55)
        self._advance(4)
        self.assertTrue(self.window._choice_active)

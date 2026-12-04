"""Tests for the drag-to-select capture rectangle and its settings."""

from __future__ import annotations

import unittest

from PyQt5.QtCore import QPoint, QRect, Qt
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from lolping.capture_selector import CaptureAreaSelector
from lolping.config import Config


class CaptureSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.screen = QGuiApplication.primaryScreen()
        self.selector = CaptureAreaSelector(self.screen, QRect(20, 30, 640, 360))
        self.addCleanup(self.selector.deleteLater)

    def test_initial_rect_is_clamped_into_the_screen(self) -> None:
        area = self.screen.geometry()
        rect = self.selector._rect
        self.assertGreaterEqual(rect.left(), 0)
        self.assertGreaterEqual(rect.top(), 0)
        self.assertLessEqual(rect.right(), area.width() - 1)
        self.assertLessEqual(rect.bottom(), area.height() - 1)
        self.assertEqual((rect.width(), rect.height()), (640, 360))

    def test_selection_maps_to_global_coordinates(self) -> None:
        self.selector._rect = QRect(10, 15, 200, 100)
        selected = self.selector.selection()
        origin = self.screen.geometry().topLeft()
        self.assertEqual(selected.topLeft(), origin + QPoint(10, 15))
        self.assertEqual((selected.width(), selected.height()), (200, 100))

    def test_handles_are_hit_testable(self) -> None:
        self.selector._rect = QRect(100, 100, 300, 200)
        self.assertEqual(self.selector._handle_at(QPoint(100, 100)), "tl")
        self.assertEqual(self.selector._handle_at(QPoint(400, 300)), "br")
        self.assertEqual(self.selector._handle_at(QPoint(250, 200)), "")

    def test_resize_respects_minimum_size(self) -> None:
        self.selector._rect = QRect(100, 100, 300, 200)
        self.selector._start_rect = QRect(self.selector._rect)
        self.selector._resize("br", QPoint(101, 101))
        self.assertGreaterEqual(self.selector._rect.width(), CaptureAreaSelector.MIN_WIDTH)
        self.assertGreaterEqual(self.selector._rect.height(), CaptureAreaSelector.MIN_HEIGHT)

    def test_drag_and_enter_emits_the_selection(self) -> None:
        selected: list[QRect] = []
        self.selector.selected.connect(selected.append)
        self.selector.show()
        QTest.mousePress(self.selector, Qt.LeftButton, pos=QPoint(50, 60))
        QTest.mouseMove(self.selector, QPoint(80, 90))
        QTest.mouseRelease(self.selector, Qt.LeftButton, pos=QPoint(80, 90))
        QTest.keyClick(self.selector, Qt.Key_Return)
        self.assertTrue(selected)
        self.assertGreater(selected[0].width(), 0)

    def test_escape_cancels(self) -> None:
        cancelled: list[bool] = []
        self.selector.cancelled.connect(lambda: cancelled.append(True))
        self.selector.show()
        QTest.keyClick(self.selector, Qt.Key_Escape)
        self.assertEqual(cancelled, [True])

    def test_strip_flips_above_near_the_bottom(self) -> None:
        self.selector._rect = QRect(40, 400, 400, 150)
        strip = self.selector._strip_rect()
        self.assertLess(strip.bottom(), self.selector._rect.top())

    def test_strip_and_buttons_stay_inside_the_selector(self) -> None:
        self.selector.show()
        self.selector._position_controls()
        strip = self.selector._strip_rect()
        self.assertTrue(self.selector.rect().contains(strip))
        for button in (self.selector._capture_button, self.selector._cancel_button):
            self.assertTrue(self.selector.rect().contains(button.geometry()))


class CaptureAreaSettingsTests(unittest.TestCase):
    def test_defaults_are_off(self) -> None:
        config = Config()
        self.assertFalse(config.pick_capture_area_enemy)
        self.assertFalse(config.pick_capture_area_search)

    def test_flags_round_trip(self) -> None:
        config = Config.from_dict(
            {
                "pick_capture_area_enemy": True,
                "pick_capture_area_search": True,
            }
        )
        self.assertTrue(config.pick_capture_area_enemy)
        self.assertTrue(config.pick_capture_area_search)
        data = config.to_dict()
        self.assertTrue(data["pick_capture_area_enemy"])
        self.assertTrue(data["pick_capture_area_search"])


if __name__ == "__main__":
    unittest.main()

    def test_strip_flips_above_near_the_bottom(self) -> None:
        self.selector._rect = QRect(40, 400, 400, 150)
        strip = self.selector._strip_rect()
        self.assertLess(strip.bottom(), self.selector._rect.top())

    def test_strip_and_buttons_stay_inside_the_selector(self) -> None:
        self.selector.show()
        self.selector._position_controls()
        strip = self.selector._strip_rect()
        self.assertTrue(self.selector.rect().contains(strip))
        for button in (self.selector._capture_button, self.selector._cancel_button):
            self.assertTrue(self.selector.rect().contains(button.geometry()))

"""Flow tests for the optional capture-area picker."""

from __future__ import annotations

import unittest

from PyQt5.QtCore import QPoint, QRect
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon

from lolping import actions, dsh_environment
from lolping.app import PingApp
from lolping.config import Config


class _FakeInstance:
    def try_acquire(self) -> bool:  # pragma: no cover
        return True

    def release(self) -> None:
        pass


class CaptureAreaFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        config = Config()
        config.pick_capture_area_enemy = True
        config.pick_capture_area_search = True
        self.controller = PingApp(self.app, config, None, _FakeInstance())  # type: ignore[arg-type]
        self.addCleanup(self.controller._tray.hide)
        self._original_active = dsh_environment.dsh_mode_active
        dsh_environment.dsh_mode_active = lambda _config: True
        self.addCleanup(setattr, dsh_environment, 'dsh_mode_active', self._original_active)

    def test_enemy_missing_opens_the_picker(self) -> None:
        calls: list[tuple] = []
        self.controller._start_capture_picker = lambda *args: calls.append(args)
        self.controller._dsh_after_commit(
            "Enemy Missing", QPoint(20, 30), "current"
        )
        self.assertEqual(calls[0][0], "Enemy Missing")
        self.assertEqual(calls[0][3], actions.CAPTURE_REGION)

    def test_on_my_way_opens_the_picker(self) -> None:
        calls: list[tuple] = []
        self.controller._start_capture_picker = lambda *args: calls.append(args)
        self.controller._dsh_after_commit("On My Way", QPoint(20, 30))
        self.assertEqual(calls[0][0], "On My Way")
        self.assertEqual(calls[0][3], actions.OPEN_SEARCH)

    def test_selection_stores_the_rect_and_starts_capture(self) -> None:
        called: list[bool] = []
        self.controller._pending_dsh = (
            "Enemy Missing", QPoint(20, 30), "current", actions.CAPTURE_REGION, None
        )
        self.controller._begin_dsh_capture = lambda: called.append(True)
        selected = QRect(40, 50, 300, 200)
        self.controller._capture_area_selected(selected)
        self.assertEqual(self.controller._pending_dsh[4], selected)
        self.assertEqual(called, [True])

    def test_cancel_clears_pending_work(self) -> None:
        self.controller._pending_dsh = (
            "Enemy Missing", QPoint(20, 30), "current", actions.CAPTURE_REGION, None
        )
        self.controller._capture_area_cancelled()
        self.assertIsNone(self.controller._pending_dsh)

    def test_search_uses_the_selected_rect(self) -> None:
        seen: list[QRect | None] = []
        self.controller._dsh_open_search = lambda name, point, picked=None, frozen=None: seen.append(picked)
        selected = QRect(10, 20, 400, 300)
        self.controller._pending_dsh = (
            "On My Way", QPoint(30, 40), "", actions.OPEN_SEARCH, selected
        )
        self.controller._capture_dsh_region()
        self.assertEqual(seen, [selected])


if __name__ == "__main__":
    unittest.main()

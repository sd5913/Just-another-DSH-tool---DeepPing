"""Regression tests for the application shell.

Two defects reported from a manual test session are pinned here:

1. A tray **double-click** produced two stacked settings dialogs. Windows sends
   ``Trigger`` before ``DoubleClick``, so both branches opened the modal dialog;
   the first one blocked inside ``exec_()`` while the queued second call opened
   another.
2. (Audio is covered separately in test_sounds.py: playing from memory is not
   allowed asynchronously, so cues are played from generated files.)

The tests drive the slot methods directly; no tray icon, hook or dialog is
actually shown.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PyQt5.QtCore import QPoint  # noqa: E402
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon  # noqa: E402

from lolping import app as app_module  # noqa: E402
from lolping.config import Config  # noqa: E402
from lolping.settings_dialog import SettingsDialog  # noqa: E402

_APP = None


class _FakeInstance:
    def __init__(self) -> None:
        self.released = False

    def try_acquire(self) -> bool:  # pragma: no cover - not used here
        return True

    def release(self) -> None:
        self.released = True


class TestSettingsActivation(unittest.TestCase):
    def setUp(self) -> None:
        global _APP
        _APP = QApplication.instance() or QApplication([])
        self.controller = app_module.PingApp(
            _APP, Config(), None, _FakeInstance()  # type: ignore[arg-type]
        )
        self.opened: list[int] = []
        self._original_edit = SettingsDialog.edit

        controller = self.controller

        def fake_edit(config, parent=None, pause_state_getter=None, pause_toggled=None,
                      on_apply=None, wheel_activity=None):
            self.opened.append(1)
            # Simulate a queued second activation arriving while the first modal
            # dialog is still open: the guard must swallow it.
            controller._open_settings()
            return None

        SettingsDialog.edit = staticmethod(fake_edit)  # type: ignore[assignment]

    def tearDown(self) -> None:
        SettingsDialog.edit = self._original_edit  # type: ignore[assignment]
        self.controller._tray.hide()

    def test_single_click_does_not_open_settings(self) -> None:
        self.controller._on_tray_activated(QSystemTrayIcon.Trigger)
        self.assertEqual(self.opened, [])

    def test_double_click_opens_settings_exactly_once(self) -> None:
        # Windows emits both signals for one double-click.
        self.controller._on_tray_activated(QSystemTrayIcon.Trigger)
        self.controller._on_tray_activated(QSystemTrayIcon.DoubleClick)
        self.assertEqual(len(self.opened), 1)

    def test_reentrant_open_is_ignored(self) -> None:
        self.controller._on_tray_activated(QSystemTrayIcon.DoubleClick)
        self.assertEqual(len(self.opened), 1, "a second dialog must not stack")


class TestCueRouting(unittest.TestCase):
    def setUp(self) -> None:
        global _APP
        _APP = QApplication.instance() or QApplication([])
        self.controller = app_module.PingApp(
            _APP, Config(), None, _FakeInstance()  # type: ignore[arg-type]
        )
        self.played: list[tuple[str, float, int]] = []
        self._original_play = app_module.sounds.play
        app_module.sounds.play = lambda cue, volume=0.5, index=0: self.played.append(
            (cue, volume, index)
        )

    def tearDown(self) -> None:
        app_module.sounds.play = self._original_play
        self.controller._tray.hide()

    def test_sound_disabled_plays_nothing(self) -> None:
        self.controller._config.sound_enabled = False
        self.controller._play("commit", 2)
        self.assertEqual(self.played, [])

    def test_commit_uses_the_slice_index(self) -> None:
        self.controller._config.sound_enabled = True
        self.controller._play("commit", 5)
        self.assertEqual(self.played, [("commit", 0.5, 5)])

    def test_hover_ticks_can_be_switched_off_alone(self) -> None:
        self.controller._config.sound_enabled = True
        self.controller._config.sound_hover_ticks = False
        self.controller._on_hover_changed(3)
        self.assertEqual(self.played, [])
        self.controller._on_hover_changed(-1)  # dead zone is never a cue
        self.assertEqual(self.played, [])

    def test_hover_tick_plays_when_enabled(self) -> None:
        self.controller._config.sound_enabled = True
        self.controller._on_hover_changed(3)
        self.assertEqual(self.played, [("hover", 0.5, 3)])


class TestPauseToggle(unittest.TestCase):
    """The global hotkey flips the paused state, like the tray entry does."""

    def setUp(self) -> None:
        global _APP
        _APP = QApplication.instance() or QApplication([])
        self.controller = app_module.PingApp(
            _APP, Config(), None, _FakeInstance()  # type: ignore[arg-type]
        )

    def tearDown(self) -> None:
        self.controller._tray.hide()

    def test_hotkey_toggles_pause_and_the_menu_text(self) -> None:
        self.assertFalse(self.controller._paused)
        self.controller._toggle_pause()
        self.assertTrue(self.controller._paused)
        self.assertEqual(self.controller._action_pause.text(), "Resume")
        self.controller._toggle_pause()
        self.assertFalse(self.controller._paused)
        self.assertEqual(self.controller._action_pause.text(), "Pause")


class TestTriggerSwitchSync(unittest.TestCase):
    """The settings switch is a live view of the run-time paused state."""

    def setUp(self) -> None:
        global _APP
        _APP = QApplication.instance() or QApplication([])
        self.paused = False
        self.calls: list[bool] = []

        def getter() -> bool:
            return self.paused

        def toggled(enabled: bool) -> None:
            self.calls.append(enabled)

        self.dialog = SettingsDialog(Config(), None, getter, toggled)
        self.dialog._sync_trigger_switch()
        self.addCleanup(self.dialog.deleteLater)

    def test_starts_checked_when_pings_are_enabled(self) -> None:
        self.assertTrue(self.dialog._trigger_switch.isChecked())

    def test_follows_an_external_pause(self) -> None:
        self.paused = True
        self.dialog._sync_trigger_switch()
        self.assertFalse(self.dialog._trigger_switch.isChecked())

    def test_the_trigger_control_is_a_slider(self) -> None:
        from PyQt5.QtWidgets import QSlider

        self.assertIsInstance(self.dialog._trigger_switch, QSlider)

    def test_a_mouse_click_on_the_left_of_the_slider_turns_pings_off(self) -> None:
        from PyQt5.QtCore import QPoint, Qt
        from PyQt5.QtTest import QTest

        self.dialog.show()
        QApplication.processEvents()
        switch = self.dialog._trigger_switch
        QTest.mouseClick(
            switch,
            Qt.LeftButton,
            Qt.NoModifier,
            QPoint(4, switch.height() // 2),
        )
        QApplication.processEvents()
        self.assertEqual(self.calls, [False])

    def test_wheel_over_a_slider_scrolls_the_page(self) -> None:
        from PyQt5.QtCore import QPoint, QPointF, Qt
        from PyQt5.QtGui import QWheelEvent

        slider = self.dialog._trigger_switch
        bar = self.dialog._scroll.verticalScrollBar()
        before_value = slider.value()
        before_scroll = bar.value()
        event = QWheelEvent(
            QPointF(5.0, 5.0),
            QPointF(5.0, 5.0),
            QPoint(0, 0),
            QPoint(0, -120),
            Qt.NoButton,
            Qt.NoModifier,
            Qt.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(slider, event)
        QApplication.processEvents()
        self.assertEqual(slider.value(), before_value)
        self.assertGreater(bar.value(), before_scroll)

    def test_a_user_toggle_is_forwarded(self) -> None:
        self.dialog._trigger_switch.setChecked(False)
        self.assertEqual(self.calls, [False])
        # programmatic syncs must not echo back into the app
        self.paused = True
        self.dialog._sync_trigger_switch()
        self.assertEqual(self.calls, [False])


class _OverlayStub:
    """Records where the wheel was asked to open; nothing is painted."""

    def __init__(self) -> None:
        self.begun: list[tuple[int, int]] = []
        self._open = False

    def is_open(self) -> bool:
        return self._open

    def begin_at(self, point) -> None:
        self.begun.append((point.x(), point.y()))
        self._open = True


class _PointerStub:
    def __init__(self, point) -> None:
        self._point = point

    def pos(self):
        return self._point


class TestTriggerUsesQtPointer(unittest.TestCase):
    """The overlay centre must come from Qt, not from the physical hook pixels."""

    def setUp(self) -> None:
        global _APP
        _APP = QApplication.instance() or QApplication([])
        self._original_cursor = app_module.QCursor
        app_module.QCursor = _PointerStub(QPoint(320, 240))  # type: ignore[assignment]
        self.controller = app_module.PingApp(
            _APP, Config(), None, _FakeInstance()  # type: ignore[arg-type]
        )
        self.overlay = _OverlayStub()
        self.controller._overlay = self.overlay  # type: ignore[assignment]

    def tearDown(self) -> None:
        app_module.QCursor = self._original_cursor  # type: ignore[assignment]
        self.controller._tray.hide()

    def test_hook_pixels_are_replaced_by_the_qt_pointer(self) -> None:
        # A scaled display hands the hook (999, 888) while Qt reports (320, 240).
        self.controller._on_trigger_down(999, 888, 0.0)
        self.assertEqual(self.overlay.begun, [(320, 240)])


if __name__ == "__main__":
    unittest.main()

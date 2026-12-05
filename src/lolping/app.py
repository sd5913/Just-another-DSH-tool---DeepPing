"""Application shell: tray icon, wiring, ping log, latency probe.

The interesting logic lives in the modules around this one; this file is the
glue that turns hook signals into wheel behaviour and persisted records.

Design decisions worth knowing while reading:

* The hook thread only emits signals. Every widget touch happens here, in the
  GUI thread, through queued connections.
* Latency is measured from the hook callback timestamp to the first paint of an
  overlay window (``frame_ms``) and to the mouse-up (``commit_ms``).
* A failure to install the global hook is reported through the tray icon instead
  of a stack trace, because a windowed build has no console.
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import logging
import queue
import secrets
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

from PyQt5.QtCore import QEvent, QObject, QPoint, QRect, QTimer, Qt, QUrl
from PyQt5.QtGui import QDesktopServices, QGuiApplication
from PyQt5.QtGui import QColor, QCursor, QIcon, QImage, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
)

from . import i18n
from . import (
    __version__,
    agent_bridge,
    image_info,
    prompting,
    reply_card,
    window_context,
    actions,
    assets,
    autostart,
    dsh_environment,
    intent,
    ocr,
    overlay,
    search,
    sounds,
)
from .config import Config, app_data_dir, latency_path, log_path
from .hotkeys import format_hotkey
from .input_hook import InputBridge, InputHook
from .logging_setup import install_excepthook, setup_logging
from .mouse_guard import MouseGuard
from .capture_selector import CaptureAreaSelector
from .overlay import OverlayManager
from .settings_dialog import SettingsDialog
from .single_instance import SingleInstance

log = logging.getLogger(__name__)

__all__ = ["PingApp", "main", "run_self_test"]

_TRIGGER_HINT = "Hold {keys} + {button} click, drag, release to ping"


def _apply_dpi_attributes() -> None:
    """Must run before QApplication exists."""
    if hasattr(Qt, "AA_EnableHighDpiScaling"):
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    if hasattr(Qt, "AA_UseHighDpiPixmaps"):
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    policy = getattr(Qt, "HighDpiScaleFactorRoundingPolicy", None)
    if policy is not None:
        try:
            QApplication.setHighDpiScaleFactorRoundingPolicy(policy.PassThrough)
        except (AttributeError, TypeError):  # pragma: no cover - Qt < 5.14
            pass


def _set_app_user_model_id() -> None:
    """Give the process its own taskbar identity (no console grouping)."""
    try:  # pragma: no cover - Windows only
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            f"lolping.{__version__}"
        )
    except Exception:
        log.debug("could not set the app user model id", exc_info=True)


def _tray_icon() -> QIcon:
    """Draw the tray icon so the project ships without binary assets."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor(30, 30, 30, 235))
        painter.setPen(QPen(QColor(220, 180, 60), 4))
        painter.drawEllipse(6, 6, 52, 52)
        painter.setBrush(QColor(220, 180, 60))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(24, 24, 16, 16)
    finally:
        painter.end()
    return QIcon(pixmap)


class _FirstFrameWatcher(QObject):
    """Application-wide filter that reports the first overlay paint.

    Instrumentation only: it never changes behaviour, it just gives the latency
    probe a timestamp that includes actual painting rather than only ``show()``.
    """

    def __init__(self) -> None:
        super().__init__()
        self._armed = False
        self._callback = None
        application = QApplication.instance()
        if application is not None:
            application.installEventFilter(self)

    def arm(self, callback) -> None:
        self._callback = callback
        self._armed = True

    def disarm(self) -> None:
        self._armed = False
        self._callback = None

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt name
        if self._armed and event.type() == QEvent.Paint:
            if obj.__class__.__name__ == "OverlayWindow":
                self._armed = False
                callback = self._callback
                if callback is not None:
                    callback(time.perf_counter())
        return False


class PingApp:
    """Owns the tray, the hook, the overlay and the persisted records."""

    def __init__(
        self,
        application: QApplication,
        config: Config,
        config_file: Path | None,
        instance: SingleInstance,
        latency_probe: bool = False,
        debug: bool = False,
    ) -> None:
        self._app = application
        self._config = config
        self._config_file = config_file
        self._instance = instance
        self._latency_probe = latency_probe
        self._debug = debug

        self._paused = False
        self._settings_open = False
        self._capture_selector = None
        self._pending_frozen = None
        self._t_down = 0.0
        self._frame_ms: float | None = None
        self._wheel_centre = QPoint()

        self._overlay = OverlayManager(config)
        self._reply_cards = reply_card.ReplyCardManager()
        self._bridge_server: agent_bridge.AgentBridge | None = None
        self._bridge_requests: queue.Queue = queue.Queue()
        self._context_lock = threading.Lock()
        self._latest_context: dict[str, object] | None = None
        self._bridge_timer = QTimer()
        self._bridge_timer.setInterval(50)
        self._bridge_timer.timeout.connect(self._process_bridge_requests)
        self._bridge = InputBridge()
        self._hook = InputHook(config, self._bridge)
        self._watcher = _FirstFrameWatcher()
        # The native hook must be installed before the pynput listeners so that
        # pynput still observes the gesture and the guard withholds it from every
        # window afterwards (see mouse_guard.py for the hook-chain reasoning).
        self._mouse_guard = MouseGuard(
            config_provider=lambda: self._config,
            paused_provider=lambda: self._paused,
            wheel_open_provider=self._gesture_in_progress,
            capture_selector_provider=lambda: self._capture_selector is not None,
        )

        # Neither PingApp nor QSystemTrayIcon's parent may be a plain Python
        # object: Qt requires a QObject parent, and the tray keeps its own
        # reference here so it outlives the constructor.
        self._tray = QSystemTrayIcon(_tray_icon())
        self._tray.setToolTip(self._tooltip_text())
        self._build_menu()
        self._connect()

        self._sync_autostart()

    # ------------------------------------------------------------------ public
    def run(self) -> int:
        if self._config.suppress_trigger_gesture:
            if not self._mouse_guard.start():
                self._tray.showMessage(
                    "DeepPing",
                    "The trigger gesture cannot be kept away from other windows; "
                    "mouse clicks will reach the app underneath.",
                    QSystemTrayIcon.Warning,
                    6000,
                )
        try:
            self._hook.start()
        except Exception:
            log.exception("cannot install the global input hook")
            self._tray.showMessage(
                "DeepPing",
                "Global keyboard/mouse capture could not start. "
                "The wheel will not open. See the log for details.",
                QSystemTrayIcon.Critical,
                8000,
            )
        else:
            self._tray.showMessage(
                "DeepPing",
                f"Running. {self._trigger_hint()}",
                QSystemTrayIcon.Information,
                5000,
            )

        self._tray.show()
        self._report_dsh_state()
        if bool(getattr(self._config, "dsh_agent_tools", False)):
            self._start_agent_bridge()
        # Pay the first-gesture cost now, while no gesture is in flight: it keeps
        # the mouse-capture race window at a few milliseconds instead of ~100 ms.
        self._overlay.warm_up()
        if self._config.open_settings_on_start:
            QTimer.singleShot(250, self._open_settings)
        for screen in QGuiApplication.screens():
            geometry = screen.geometry()
            log.info(
                "screen %s geometry=%s,%s %sx%s dpr=%.2f",
                screen.name(),
                geometry.x(),
                geometry.y(),
                geometry.width(),
                geometry.height(),
                screen.devicePixelRatio(),
            )
        log.info("DeepPing %s ready (%s)", __version__, self._trigger_hint())
        return self._app.exec_()

    def quit(self) -> None:
        log.info("quit requested")
        self._watcher.disarm()
        self._mouse_guard.stop()
        try:
            self._hook.stop()
        except Exception:  # pragma: no cover
            log.exception("stopping the hook failed")
        try:
            self._overlay.shutdown()
        except Exception:  # pragma: no cover
            log.exception("shutting the overlay down failed")
        self._stop_agent_bridge()
        self._reply_cards.shutdown()
        sounds.cleanup()
        self._tray.hide()
        self._instance.release()
        self._app.quit()

    # --------------------------------------------------------------- wiring
    def _connect(self) -> None:
        self._bridge.trigger_down.connect(self._on_trigger_down)
        self._bridge.trigger_up.connect(self._on_trigger_up)
        self._bridge.cancel.connect(self._on_cancel)
        self._bridge.other_click.connect(self._on_other_click)
        self._bridge.toggle_requested.connect(self._toggle_pause)
        self._bridge.health_changed.connect(self._on_health)
        self._overlay.committed.connect(self._on_committed)
        self._overlay.hover_changed.connect(self._on_hover_changed)

    # ----------------------------------------------------------------- sound
    def _play(self, cue: str, index: int = 0) -> None:
        """Play one cue if sound is on and that cue is individually enabled."""
        config = self._config
        if not config.sound_enabled:
            return
        enabled = {
            "open": config.sound_on_open,
            "hover": config.sound_hover_ticks,
            "commit": config.sound_on_commit,
            "cancel": config.sound_on_cancel,
        }.get(cue, True)
        if enabled:
            sounds.play(cue, config.sound_volume, index)

    def _on_hover_changed(self, index: int) -> None:
        if index >= 0:
            self._play("hover", index)

    def _gesture_in_progress(self) -> bool:
        """True between the trigger press and its release (mouse guard input)."""
        return self._hook.wheel_open or self._overlay.is_open()

    def _on_trigger_down(self, x: int, y: int, pressed_at: float) -> None:
        if self._paused:
            return
        if self._overlay.is_open():
            return
        if self._capture_selector is not None:
            return
        self._t_down = pressed_at
        self._frame_ms = None
        # pynput's hook reports physical pixels, while Qt (High-DPI scaling on)
        # works in logical pixels. Mixing them puts the wheel at roughly
        # (scale - 1) x position on a scaled display - zero at the top-left
        # corner, growing towards the bottom-right. Ask Qt for the pointer so
        # the centre, the painting and the hit-testing share one coordinate
        # space; the hook value is kept for the log and the latency probe.
        pointer = QCursor.pos()
        self._wheel_centre = QPoint(pointer.x(), pointer.y())
        self._watcher.arm(self._on_first_frame)
        if (int(x), int(y)) != (pointer.x(), pointer.y()):
            log.debug(
                "trigger hook=(%s, %s) qt=(%s, %s) - display scaling differs",
                x,
                y,
                pointer.x(),
                pointer.y(),
            )
        else:
            log.debug("trigger at (%s, %s)", x, y)
        try:
            self._overlay.set_target_window(
                window_context.geometry(self._wheel_centre)
            )
        except Exception:  # pragma: no cover - geometry is optional
            log.debug("cannot read the target window", exc_info=True)
        self._overlay.begin_at(self._wheel_centre)
        self._play("open")

    def _on_first_frame(self, painted_at: float) -> None:
        if self._t_down:
            self._frame_ms = max(0.0, (painted_at - self._t_down) * 1000.0)

    def _on_trigger_up(self, released_at: float) -> None:
        if not self._overlay.is_open():
            self._watcher.disarm()
            return
        if self._overlay.choice_dismissed():
            # First right-click only closed the session options.  Releasing
            # the trigger now must not commit the old sector silently.
            log.debug("wheel cancelled after dismissing the session options")
            self._watcher.disarm()
            self._overlay.cancel()
            self._play("cancel")
            return
        name = self._overlay.commit()
        self._watcher.disarm()
        if self._latency_probe and self._t_down:
            self._record_latency(self._frame_ms, max(0.0, (released_at - self._t_down) * 1000.0))
        if name is None:
            log.debug("wheel cancelled by releasing inside the dead zone")

    def _on_cancel(self) -> None:
        if self._overlay.is_open():
            self._watcher.disarm()
            self._overlay.cancel()
            self._play("cancel")

    def _on_other_click(self, x: int, y: int) -> None:
        if self._overlay.is_open() and self._overlay.escape_choice():
            log.debug("left the secondary session options with a right click")
            return
        if self._overlay.is_open():
            log.debug("wheel cancelled by an extra click at (%s, %s)", x, y)
            self._watcher.disarm()
            self._overlay.cancel()
            self._play("cancel")

    def _on_committed(self, name: str, position: object) -> None:
        point = position if isinstance(position, QPoint) else self._wheel_centre
        log.info("ping: %s at (%s, %s)", name, point.x(), point.y())
        self._play("commit", self._sector_index(name))
        self._append_ping(name, point)
        if self._tray.isVisible():
            self._tray.setToolTip(f"DeepPing \u2014 last ping: {name}")
        self._dsh_after_commit(name, point, self._overlay.last_choice())

    # ------------------------------------------------------------------ dsh
    def _dsh_after_commit(
        self, name: str, point: QPoint, session_choice: str = ""
    ) -> None:
        """Emit an intent / open a page when the slice has an injected action."""
        if not dsh_environment.dsh_mode_active(self._config):
            return
        action = actions.sector_action(name)
        if action is None:
            return
        if action == actions.STOP_SESSION:
            self._dsh_stop_session(name, point, session_choice)
            if bool(getattr(self._config, "pick_capture_area_danger", False)):
                self._start_capture_picker(
                    name, point, session_choice or "current",
                    actions.DANGER_CAPTURE,
                )
            return
        if action == actions.OPEN_SEARCH:
            if bool(getattr(self._config, "pick_capture_area_search", False)):
                self._start_capture_picker(name, point, "", action)
                return
            # The frames fade from the moment of release; the delayed capture
            # happens after the overlay is gone, so nothing leaks into it.
            # Let the wheel and ring choreography finish before leaving lolping.
            QTimer.singleShot(
                dsh_delay_ms(self._config),
                lambda: self._dsh_open_search(name, point),
            )
            return
        if bool(getattr(self._config, "pick_capture_area_enemy", False)):
            self._start_capture_picker(
                name, point, session_choice or "current", action
            )
            return
        # Region capture: wait for the ring animation, then hide the overlay,
        # let the compositor settle, and grab the region underneath.
        self._pending_dsh = (
            name, QPoint(point), session_choice or "current", action, None
        )
        QTimer.singleShot(dsh_delay_ms(self._config), self._begin_dsh_capture)

    def _dsh_stop_session(
        self, name: str, point: QPoint, session_choice: str = ""
    ) -> None:
        """Ask the DSH plugin to cancel the current wheel-initiated agent turn."""
        self._write_dsh_intent(
            name,
            point,
            actions.STOP_SESSION,
            session=session_choice or "current",
            prompt="Stop the agent turn initiated by DeepPing. Keep the conversation.",
        )
        log.info("dsh stop requested for the current wheel session")

    def _dsh_open_search(
        self, name: str, point: QPoint, picked: QRect | None = None,
        frozen=None,
    ) -> None:
        """Capture the search area, OCR it, then route the search.

        With ``picked`` the user's rectangle is used as-is and the whole image
        is OCR'd; the fixed path keeps the historical centre-half crop.
        """
        screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        width = max(160, int(self._config.capture_width))
        height = max(90, int(self._config.capture_height))
        region = None
        screenshot = ""
        ocr_shot = ""
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        if picked is not None:
            region = (picked.x(), picked.y(), picked.width(), picked.height())
            destination = intent.captures_dir(self._config.capture_cache_dir) / f"search-{stamp}.png"
            if frozen is not None and screen is not None:
                saved = intent.crop_frozen(screen, frozen, region, destination)
            else:
                saved = screen is not None and intent.capture_rect(
                    screen, region, destination
                )
            if saved:
                screenshot = str(destination)
                # A user-selected area is intentional: OCR the whole image.
                ocr_shot = screenshot
        elif screen is not None:
            region = (
                int(point.x() - width // 2),
                int(point.y() - height // 2),
                width,
                height,
            )
            destination = intent.captures_dir(self._config.capture_cache_dir) / f"search-{stamp}.png"
            if intent.capture_centered(screen, point, width, height, destination):
                screenshot = str(destination)
                cropped = intent.captures_dir(self._config.capture_cache_dir) / f"search-ocr-{stamp}.png"
                if intent.crop_center_half(destination, cropped):
                    ocr_shot = str(cropped)
        result = ocr.recognize(ocr_shot) if ocr_shot else None
        score, query = ocr.usability(result)
        decision = search.decide(query, score)
        previous_window = self._foreground_window()
        self._write_dsh_intent(
            name, point, actions.OPEN_SEARCH,
            region=region, screenshot=screenshot,
            text=query, score=score, mode=decision.mode,
        )
        self._remember_context(
            name, point, "", "builtin", None,
            str(getattr(self._config, "dsh_window_context", "off")),
            screenshot, actions.OPEN_SEARCH,
        )
        for url in search.urls_for(decision):
            QDesktopServices.openUrl(QUrl(url))
        if decision.mode in ("both", "image") and screenshot:
            clipboard = QGuiApplication.clipboard()
            if clipboard is not None:
                clipboard.setPixmap(QPixmap(screenshot))
            if self._config.dsh_auto_paste:
                QTimer.singleShot(
                    1200,
                    lambda: self._auto_paste_screenshot(previous_window, name),
                )

        log.info(
            "search route %s (score=%s, query=%r)", decision.mode, score, query[:60]
        )

    def _activate_dsh_window(self, session_choice: str) -> None:
        """Focus DSH; for a new session also press Ctrl+N (the UI shortcut)."""
        if not self._focus_dsh_window():
            log.info("DSH window not found; skipping the focus/shortcut step")
            return
        if session_choice == "new":
            QTimer.singleShot(250, self._send_new_session_shortcut)

    @staticmethod
    def _send_new_session_shortcut() -> None:
        title = PingApp._foreground_title()
        if not title or not any(
            token in title.lower() for token in ("deepseek harness", "deepseek", "dsh")
        ):
            log.info("not sending Ctrl+N: foreground is %r", title[:60])
            return
        try:
            import time
            from pynput.keyboard import Controller, Key

            keyboard = Controller()
            keyboard.press(Key.ctrl)
            time.sleep(0.03)
            keyboard.press("n")
            time.sleep(0.03)
            keyboard.release("n")
            keyboard.release(Key.ctrl)
            log.info("sent Ctrl+N to create a new DSH session (foreground=%r)", title[:60])
        except Exception:  # pragma: no cover - input backend edge
            log.exception("cannot send the new-session shortcut")
            return
        # The plugin waits for the new session; nothing else to do here.

    @staticmethod
    def _focus_dsh_window() -> bool:
        """Bring the DSH desktop window to the foreground and verify it."""
        try:
            import ctypes
            import time
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            candidates: list[tuple[int, str, int]] = []

            @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
            def _callback(hwnd, _lparam):  # noqa: ANN001 - ctypes callback
                if not user32.IsWindowVisible(hwnd):
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                if length <= 0:
                    return True
                buffer = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buffer, length + 1)
                title = buffer.value
                lowered = title.lower()
                if "deepseek harness" in lowered:
                    candidates.append((2, title, hwnd))
                elif "deepseek" in lowered or lowered.startswith("dsh"):
                    candidates.append((1, title, hwnd))
                return True

            user32.EnumWindows(_callback, 0)
            if not candidates:
                log.info("no DSH window found")
                return False
            candidates.sort(key=lambda item: (-item[0], len(item[1])))
            _score, title, hwnd = candidates[0]

            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            current_tid = kernel32.GetCurrentThreadId()
            foreground = user32.GetForegroundWindow()
            target_tid = user32.GetWindowThreadProcessId(hwnd, None)
            foreground_tid = (
                user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
            )
            attached: list[int] = []
            for tid in {target_tid, foreground_tid}:
                if tid and tid != current_tid and                         user32.AttachThreadInput(current_tid, tid, True):
                    attached.append(tid)
            try:
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
                user32.SetFocus(hwnd)
            finally:
                for tid in attached:
                    user32.AttachThreadInput(current_tid, tid, False)
            time.sleep(0.2)
            now = user32.GetForegroundWindow()
            verified = int(now) == int(hwnd)
            log.info(
                "focus DSH title=%r hwnd=%s verified=%s foreground=%s",
                title[:60], hwnd, verified, now,
            )
            return verified
        except Exception:  # pragma: no cover - platform/edge
            log.exception("cannot focus the DSH window")
            return False

    @staticmethod
    def _foreground_window() -> int:
        try:
            import ctypes

            return int(ctypes.windll.user32.GetForegroundWindow())
        except Exception:  # pragma: no cover - non-Windows/edge
            return 0

    @staticmethod
    def _foreground_title() -> str:
        try:
            import ctypes

            user32 = ctypes.windll.user32
            handle = user32.GetForegroundWindow()
            length = user32.GetWindowTextLengthW(handle)
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(handle, buffer, length + 1)
            return buffer.value
        except Exception:  # pragma: no cover - non-Windows/edge
            return ""

    def _auto_paste_screenshot(self, previous_window: int, name: str) -> None:
        """Send Ctrl+V to a browser that just opened the image-search tab."""
        current = self._foreground_window()
        title = self._foreground_title()
        if not search.should_auto_paste(previous_window, current, title):
            log.info("auto-paste skipped (foreground=%r window=%s)", title[:40], current)
            if self._tray.isVisible():
                self._tray.showMessage(
                    "DeepPing",
                    "Screenshot copied \u2014 press Ctrl+V in the image-search tab.",
                    QSystemTrayIcon.Information,
                    5000,
                )
            return
        try:
            from pynput.keyboard import Controller, Key

            keyboard = Controller()
            with keyboard.pressed(Key.ctrl):
                keyboard.press("v")
                keyboard.release("v")
            log.info("auto-pasted the screenshot into %r", title[:40])
        except Exception:  # pragma: no cover - input backend edge
            log.exception("auto-paste failed")

    def _active_settings_dialog(self):
        """The modal Settings dialog, when one is open."""
        from PyQt5.QtWidgets import QApplication

        modal = QApplication.activeModalWidget()
        from .settings_dialog import SettingsDialog

        if isinstance(modal, SettingsDialog):
            return modal
        return None

    def _keep_settings_visible(self) -> None:
        """Do not let an overlay transition hide the modal Settings dialog."""
        settings = self._active_settings_dialog()
        if settings is not None and not settings.isVisible():
            settings.show()
            settings.raise_()

    def _start_capture_picker(
        self, name: str, point: QPoint, session_choice: str, action: str
    ) -> None:
        self._pending_dsh = (
            name, QPoint(point), session_choice, action, None
        )
        QTimer.singleShot(dsh_delay_ms(self._config), self._show_capture_picker)

    def _show_capture_picker(self) -> None:
        pending = getattr(self, "_pending_dsh", None)
        if not pending:
            return
        _name, point, _session_choice, _action, _picked = pending
        screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        if screen is None:
            self._pending_dsh = None
            return
        self._overlay.hide_all()
        # Freeze one full-screen image after the wheel is gone. The selector
        # then works on a still frame, like QQ's screenshot overlay, instead
        # of a live desktop that can change under the pointer.
        QTimer.singleShot(120, self._freeze_and_show_selector)

    def _freeze_and_show_selector(self) -> None:
        pending = getattr(self, "_pending_dsh", None)
        if not pending:
            return
        _name, point, _session_choice, _action, _picked = pending
        screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        if screen is None:
            self._pending_dsh = None
            return
        frozen = None
        try:
            shot = screen.grabWindow(0)
            if not shot.isNull():
                frozen = shot.toImage()
        except (RuntimeError, TypeError):
            frozen = None
        self._pending_frozen = frozen
        settings = self._active_settings_dialog()
        area = screen.geometry()
        width = max(160, int(self._config.capture_width))
        height = max(90, int(self._config.capture_height))
        local = QRect(
            point.x() - area.x() - width // 2,
            point.y() - area.y() - height // 2,
            width,
            height,
        )
        selector = CaptureAreaSelector(
            screen, local, frozen=frozen, parent=settings
        )
        selector.selected.connect(self._capture_area_selected)
        selector.cancelled.connect(self._capture_area_cancelled)
        self._capture_selector = selector
        selector.show_selector()

    def _capture_area_selected(self, rect: QRect) -> None:
        pending = getattr(self, "_pending_dsh", None)
        if not pending:
            self._drop_capture_selector()
            return
        name, point, session_choice, action, _picked = pending
        self._pending_dsh = (name, point, session_choice, action, QRect(rect))
        self._drop_capture_selector()
        self._begin_dsh_capture()

    def _capture_area_cancelled(self) -> None:
        self._pending_dsh = None
        self._pending_frozen = None
        self._drop_capture_selector()

    def _drop_capture_selector(self) -> None:
        selector = getattr(self, "_capture_selector", None)
        self._capture_selector = None
        if selector is not None:
            selector.hide()
            selector.deleteLater()

    def _begin_dsh_capture(self) -> None:
        if not getattr(self, "_pending_dsh", None):
            return
        # Only the overlay/auxiliary windows are hidden. The Settings dialog
        # is a normal window and must stay visible (and be captured) when the
        # user pings it.
        self._drop_capture_selector()
        self._keep_settings_visible()
        self._overlay.hide_all()
        self._keep_settings_visible()
        QTimer.singleShot(150, self._capture_dsh_region)

    def _write_dsh_intent(
        self, name: str, point: QPoint, action: str,
        region: tuple[int, int, int, int] | None = None,
        screenshot: str = "",
        text: str = "",
        score: int = 0,
        mode: str = "",
        session: str = "",
        prompt: str = "",
        prompt_source: str = "",
        window: dict[str, object] | None = None,
        window_context_level: str = "",
        context_screenshot: str = "",
        context_kind: str = "",
        dual_view: str = "",
    ) -> None:
        record = intent.make_record(
            sector=self._sector_index(name),
            name=name,
            action=action,
            x=point.x(),
            y=point.y(),
            region=region,
            screenshot=screenshot,
            text=text,
            score=score,
            mode=mode,
            session=session,
            prompt=prompt,
            prompt_source=prompt_source,
            window=window,
            window_context=window_context_level,
            context_screenshot=context_screenshot,
            context_kind=context_kind,
            dual_view=dual_view,
        )
        try:
            path = intent.append_intent(record)
        except OSError:
            log.exception("cannot append the DSH intent")
            return
        log.info("dsh intent %s -> %s", action, path)

    def _capture_dsh_region(self) -> None:
        pending = getattr(self, "_pending_dsh", None)
        self._pending_dsh = None
        if not pending:
            return
        name, point, session_choice, action, picked = pending
        frozen = getattr(self, "_pending_frozen", None)
        self._pending_frozen = None
        if action == actions.OPEN_SEARCH:
            self._dsh_open_search(name, point, picked, frozen)
            return
        screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        width = max(160, int(self._config.capture_width))
        height = max(90, int(self._config.capture_height))
        if picked is not None:
            region = (picked.x(), picked.y(), picked.width(), picked.height())
        else:
            region = (
                int(point.x() - width // 2),
                int(point.y() - height // 2),
                width,
                height,
            )
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        destination = intent.captures_dir(self._config.capture_cache_dir) / f"capture-{stamp}.png"
        settings = self._active_settings_dialog()
        settings_local = settings.mapFromGlobal(point) if settings is not None else None
        if picked is not None:
            if frozen is not None and not frozen.isNull():
                saved = intent.crop_frozen(screen, frozen, region, destination)
            else:
                saved = intent.capture_rect(screen, region, destination)
        elif settings is not None and settings.rect().contains(settings_local):
            # Capture the Settings dialog directly: wrapping the overlay away
            # must not remove the very window the user is pointing at.
            saved = intent.capture_widget_centered(
                settings, point, width, height, destination
            )
        else:
            saved = intent.capture_centered(screen, point, width, height, destination)
        level = str(getattr(self._config, "dsh_window_context", "off"))
        window = window_context.capture(point, level)
        geometry = window_context.geometry(point)
        template, source = prompting.template_for_sector(
            self._config, self._sector_index(name)
        )
        window_line = window_context.describe(window)
        if action == actions.DANGER_CAPTURE:
            prompt = prompting.resolve_followup_prompt(
                prompting.DEFAULT_DANGER_PROMPT, name, window_line
            )
        else:
            prompt = prompting.resolve_followup_prompt(
                template, name, window_line
            )
        screenshot = str(destination) if saved else ""
        dual_mode = str(getattr(self._config, "dsh_dual_view", "off"))
        context_screenshot = ""
        context_kind = ""
        if saved and dual_mode != "off":
            if dual_mode == "always" or image_info.low_information(destination):
                if picked is None and settings is not None and settings.rect().contains(settings_local):
                    context_path = intent.captures_dir(self._config.capture_cache_dir) / f"context-{stamp}.png"
                    if intent.capture_widget(settings, context_path):
                        context_screenshot = str(context_path)
                        context_kind = "dialog"
                else:
                    context_screenshot, context_kind = self._capture_dual_context(
                        screen, point, destination, geometry, stamp
                    )
        self._write_dsh_intent(
            name, point, actions.CAPTURE_REGION,
            region=region,
            screenshot=screenshot,
            session=session_choice,
            prompt=prompt,
            prompt_source=source,
            window=window,
            window_context_level=level,
            context_screenshot=context_screenshot,
            context_kind=context_kind,
            dual_view=dual_mode,
        )
        self._remember_context(
            name, point, prompt, source, window, level, screenshot,
            actions.CAPTURE_REGION,
            geometry=geometry,
            context_screenshot=context_screenshot,
            context_kind=context_kind,
            dual_view=dual_mode,
        )
        # The capture is written before the DSH window comes forward, so the
        # screenshot never contains DSH itself.
        QTimer.singleShot(150, lambda: self._activate_dsh_window(session_choice))

    def _capture_dual_context(
        self,
        screen,
        point: QPoint,
        focus_path: Path,
        geometry: dict[str, object] | None,
        stamp: str,
    ) -> tuple[str, str]:
        """Capture the target window (or the screen) for Dual View."""
        try:
            width = max(160, int(getattr(self._config, "capture_width", 640)))
            height = max(90, int(getattr(self._config, "capture_height", 360)))
            kind = "screen"
            left = top = 0
            right = bottom = 0
            rect = geometry.get("rect") if isinstance(geometry, dict) else None
            if isinstance(rect, (list, tuple)) and len(rect) == 4:
                dpr = float(geometry.get("dpr") or 1.0) or 1.0
                left, top = (int(round(float(rect[0]) / dpr)), int(round(float(rect[1]) / dpr)))
                right = left + int(round(float(rect[2]) / dpr))
                bottom = top + int(round(float(rect[3]) / dpr))
                kind = "window"
            if not (right > left and bottom > top):
                bounds = screen.geometry()
                left, top, right, bottom = (
                    bounds.left(),
                    bounds.top(),
                    bounds.right() + 1,
                    bounds.bottom() + 1,
                )
                kind = "screen"
            bounds = screen.geometry()
            left = max(bounds.left(), left)
            top = max(bounds.top(), top)
            right = min(bounds.right() + 1, right)
            bottom = min(bounds.bottom() + 1, bottom)
            width = max(1, right - left)
            height = max(1, bottom - top)
            focus = QImage(str(focus_path))
            if kind == "window" and not focus.isNull():
                focus_area = focus.width() * focus.height()
                if focus_area and width * height <= focus_area * 1.25:
                    return "", ""
            destination = intent.captures_dir(self._config.capture_cache_dir) / f"context-{stamp}.png"
            if not intent.capture_rect(screen, (left, top, width, height), destination):
                return "", ""
            image = QImage(str(destination))
            if image.isNull():
                return "", ""
            maximum = 1280
            if max(image.width(), image.height()) > maximum:
                image = image.scaled(
                    maximum,
                    maximum,
                    Qt.KeepAspectRatio,
                    Qt.SmoothTransformation,
                )
                image.save(str(destination), "PNG")
            return str(destination), kind
        except Exception:  # pragma: no cover - capture is optional
            log.exception("dual view capture failed")
            return "", ""

    # ---------------------------------------------------------- agent bridge
    def _start_agent_bridge(self) -> None:
        if self._bridge_server is not None:
            return
        try:
            bridge = agent_bridge.AgentBridge(
                app_data_dir(),
                version=__version__,
                context_provider=self._bridge_context,
                capture_provider=self._bridge_capture_sync,
                reply_provider=self._bridge_reply_sync,
                offset_limit=lambda: int(
                    getattr(self._config, "dsh_tool_offset_limit", 200) or 0
                ),
            )
            bridge.start()
            self._bridge_server = bridge
            self._bridge_timer.start()
            log.info("agent tools enabled on 127.0.0.1:%s", bridge.info.port)
        except Exception:
            log.exception("cannot start the agent bridge")
            self._bridge_server = None
            self._tray.showMessage(
                "DeepPing",
                "Agent tools could not start; the local bridge is unavailable.",
                QSystemTrayIcon.Warning,
                6000,
            )

    def _stop_agent_bridge(self) -> None:
        bridge, self._bridge_server = self._bridge_server, None
        self._bridge_timer.stop()
        if bridge is not None:
            try:
                bridge.stop()
            except Exception:  # pragma: no cover - defensive
                log.exception("stopping the agent bridge failed")

    def _remember_context(
        self,
        name: str,
        point: QPoint,
        prompt: str,
        source: str,
        window: dict[str, object] | None,
        level: str,
        screenshot: str,
        action: str,
        geometry: dict[str, object] | None = None,
        context_screenshot: str = "",
        context_kind: str = "",
        dual_view: str = "",
    ) -> None:
        context = {
            "contextId": secrets.token_hex(8),
            "label": name,
            "action": action,
            "prompt": prompt,
            "promptSource": source,
            "window": window,
            "windowContext": level,
            "windowGeometry": geometry or window_context.geometry(point),
            "screenshot": screenshot,
            "contextScreenshot": context_screenshot,
            "contextKind": context_kind,
            "dualView": dual_view,
            "point": [int(point.x()), int(point.y())],
            "created": time.monotonic(),
            "ttl": 300.0,
        }
        with self._context_lock:
            self._latest_context = context

    def _bridge_context(self) -> dict[str, object] | None:
        with self._context_lock:
            context = dict(self._latest_context) if self._latest_context else None
        if not context:
            return None
        age = time.monotonic() - float(context.get("created", 0.0))
        if age > float(context.get("ttl", 30.0)):
            return None
        context["ageSeconds"] = round(age, 2)
        context["ttlSeconds"] = int(context.get("ttl", 30.0))
        context["offsetLimit"] = int(
            getattr(self._config, "dsh_tool_offset_limit", 200) or 0
        )
        context["captureSize"] = [
            int(getattr(self._config, "capture_width", 640)),
            int(getattr(self._config, "capture_height", 360)),
        ]
        return context

    def _bridge_capture_sync(
        self, context_id: str, dx: int, dy: int, mode: str = "focus"
    ) -> dict[str, object]:
        response: queue.Queue = queue.Queue(maxsize=1)
        self._bridge_requests.put(("capture", (context_id, dx, dy, mode), response))
        try:
            status, payload = response.get(timeout=8.0)
        except queue.Empty as exc:
            raise agent_bridge.BridgeError("the screenshot timed out") from exc
        if status != "ok":
            raise agent_bridge.BridgeError(str(payload))
        return payload

    def _bridge_reply_sync(self, text: str, signal: str) -> None:
        self._bridge_requests.put(("reply", (text, signal), None))

    def _process_bridge_requests(self) -> None:
        while True:
            try:
                kind, payload, response = self._bridge_requests.get_nowait()
            except queue.Empty:
                return
            if kind == "capture":
                try:
                    result = self._gui_capture(*payload)
                    response.put(("ok", result))
                except Exception as exc:
                    response.put(("error", str(exc)))
            elif kind == "reply":
                text, signal = payload
                self._show_reply(text, signal)

    def _gui_capture(
        self, context_id: str, dx: int, dy: int, mode: str = "focus"
    ) -> dict[str, object]:
        with self._context_lock:
            context = dict(self._latest_context) if self._latest_context else None
        if not context or context.get("contextId") != context_id:
            raise agent_bridge.BridgeError("the ping context is no longer current")
        age = time.monotonic() - float(context.get("created", 0.0))
        if age > float(context.get("ttl", 30.0)):
            raise agent_bridge.BridgeError("the ping context expired")
        limit = max(0, int(getattr(self._config, "dsh_tool_offset_limit", 200) or 0))
        dx = max(-limit, min(limit, int(dx)))
        dy = max(-limit, min(limit, int(dy)))
        base_x, base_y = (int(value) for value in context.get("point", [0, 0]))  # type: ignore[arg-type]
        point = QPoint(base_x + dx, base_y + dy)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        destination = intent.captures_dir(self._config.capture_cache_dir) / f"agent-{stamp}.png"
        if mode == "focus":
            screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
            if screen is None:
                raise agent_bridge.BridgeError("no screen at the requested point")
            width = max(160, int(getattr(self._config, "capture_width", 640)))
            height = max(90, int(getattr(self._config, "capture_height", 360)))
            if not intent.capture_centered(screen, point, width, height, destination):
                raise agent_bridge.BridgeError("the screenshot could not be captured")
        else:
            geometry = context.get("windowGeometry")
            if not isinstance(geometry, dict):
                raise agent_bridge.BridgeError("no target window geometry for this ping")
            raw = geometry.get("rect")
            if not isinstance(raw, (list, tuple)) or len(raw) != 4:
                raise agent_bridge.BridgeError("invalid target window geometry")
            dpr = float(geometry.get("dpr") or 1.0) or 1.0
            wx, wy, ww, wh = (int(round(float(value) / dpr)) for value in raw)
            if mode == "titlebar":
                wh = 48
            screen = (
                QGuiApplication.screenAt(QPoint(wx + ww // 2, wy + wh // 2))
                or QGuiApplication.primaryScreen()
            )
            if screen is None:
                raise agent_bridge.BridgeError("no screen for the target window")
            bounds = screen.geometry()
            left = max(bounds.left(), wx)
            top = max(bounds.top(), wy)
            right = min(bounds.right(), wx + ww)
            bottom = min(bounds.bottom(), wy + wh)
            width = max(1, right - left)
            height = max(1, bottom - top)
            point = QPoint(left + width // 2, top + height // 2)
            if not intent.capture_rect(screen, (left, top, width, height), destination):
                raise agent_bridge.BridgeError("the window screenshot could not be captured")
        level = str(getattr(self._config, "dsh_window_context", "off"))
        window = window_context.capture(point, level)
        label = str(context.get("label", ""))
        template, source = prompting.template_for_sector(self._config, self._sector_index(label))
        prompt = prompting.resolve_followup_prompt(
            template, label, window_context.describe(window)
        )
        with self._context_lock:
            latest = self._latest_context
            if latest and latest.get("contextId") == context_id:
                latest.update(
                    {
                        "screenshot": str(destination),
                        "point": [point.x(), point.y()],
                        "window": window,
                        "prompt": prompt,
                        "promptSource": source,
                        "created": time.monotonic(),
                    }
                )
        return {
            "contextId": context_id,
            "path": str(destination),
            "width": width,
            "height": height,
            "point": [point.x(), point.y()],
            "mode": mode,
            "window": window,
            "prompt": prompt,
            "promptSource": source,
        }

    def _show_reply(self, text: str, signal: str) -> None:
        with self._context_lock:
            context = dict(self._latest_context) if self._latest_context else None
        if context:
            x, y = (int(value) for value in context.get("point", [0, 0]))  # type: ignore[arg-type]
            point = QPoint(x, y)
        else:
            point = QCursor.pos()
        self._reply_cards.show(point, text, signal)

    def _report_dsh_state(self) -> None:
        """Explain once per version when DSH mode is on but DSH is absent."""
        if dsh_environment.dsh_present():
            return
        if not bool(getattr(self._config, "dsh_mode", False)):
            return
        if getattr(self._config, "dsh_missing_notified", "") == __version__:
            return
        self._config.dsh_missing_notified = __version__
        try:
            self._config.save(self._config_file)
        except OSError:
            log.warning("cannot persist the DSH notice state", exc_info=True)
        log.info("DSH mode is on without DeepSeek Harness; keeping the normal wheel")
        self._tray.showMessage(
            "DeepPing",
            "DeepSeek Harness not found - DSH mode is inactive; "
            "the normal wheel is kept.",
            QSystemTrayIcon.Information,
            7000,
        )

    def _on_health(self, healthy: bool) -> None:
        if healthy:
            return
        log.error("input hook reported unhealthy")
        if self._tray.isVisible():
            self._tray.showMessage(
                "DeepPing",
                "Keyboard/mouse capture stopped and is being restarted.",
                QSystemTrayIcon.Warning,
                5000,
            )

    # ---------------------------------------------------------------- records
    def _append_ping(self, name: str, position: QPoint) -> None:
        record: dict[str, Any] = {
            "ts": dt.datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "sector": self._sector_index(name),
            "name": name,
            "x": position.x(),
            "y": position.y(),
        }
        try:
            with open(log_path(), "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            log.exception("cannot append to the ping log")

    def _record_latency(self, frame_ms: float | None, commit_ms: float) -> None:
        record = {
            "ts": dt.datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "frame_ms": round(frame_ms, 2) if frame_ms is not None else None,
            "commit_ms": round(commit_ms, 2),
        }
        try:
            with open(latency_path(), "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")
        except OSError:
            log.exception("cannot append to the latency log")
        log.info("latency frame_ms=%s commit_ms=%s", record["frame_ms"], record["commit_ms"])

    def _sector_index(self, name: str) -> int:
        try:
            return self._config.sectors.index(name)
        except ValueError:
            return -1

    # ------------------------------------------------------------------- tray
    def _build_menu(self) -> None:
        menu = QMenu()

        header = QAction(f"DeepPing {__version__}", menu)
        header.setEnabled(False)
        menu.addAction(header)
        menu.addSeparator()

        self._action_settings = QAction(i18n.tr("Settings\u2026"), menu)
        self._action_settings.setShortcut("")
        self._action_settings.triggered.connect(self._open_settings)
        menu.addAction(self._action_settings)

        self._action_pause = QAction(i18n.tr("Pause"), menu)
        self._action_pause.setCheckable(True)
        self._action_pause.toggled.connect(self._set_paused)
        menu.addAction(self._action_pause)

        menu.addSeparator()

        action_log = QAction(i18n.tr("Ping history log"), menu)
        action_log.triggered.connect(lambda: self._open_path(log_path()))
        menu.addAction(action_log)

        action_folder = QAction(i18n.tr("Open config folder"), menu)
        action_folder.triggered.connect(lambda: self._open_path(app_data_dir()))
        menu.addAction(action_folder)

        if self._latency_probe:
            action_latency = QAction(i18n.tr("Open latency log"), menu)
            action_latency.triggered.connect(lambda: self._open_path(latency_path()))
            menu.addAction(action_latency)

        menu.addSeparator()

        target = "zh" if i18n.language() == "en" else "en"
        language_action = QAction(i18n.LANGUAGES[target], menu)
        language_action.triggered.connect(
            lambda _checked=False, value=target: self._set_ui_language(value)
        )
        menu.addAction(language_action)

        action_quit = QAction(i18n.tr("Quit"), menu)
        action_quit.triggered.connect(self.quit)
        menu.addAction(action_quit)

        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)

    def _set_ui_language(self, code: str) -> None:
        self._config.ui_language = "zh" if str(code).lower().startswith("zh") else "en"
        i18n.set_language(self._config.ui_language)
        try:
            self._config.save(self._config_file)
        except OSError:
            log.warning("could not save the UI language")
        self._build_menu()
        self._tray.setToolTip(self._tooltip_text())

    def _on_tray_activated(self, reason: int) -> None:
        # Windows reports a double-click as Trigger first and DoubleClick second.
        # Opening the dialog on both events is what produced two stacked windows.
        if reason == QSystemTrayIcon.DoubleClick:
            self._open_settings()

    def _toggle_pause(self) -> None:
        """Flip the paused state; driven by the global hotkey and the tray menu."""
        self._action_pause.setChecked(not self._paused)

    def _set_trigger_enabled(self, enabled: bool) -> None:
        """Apply the settings switch to the run-time paused state."""
        if self._paused == (not enabled):
            return
        self._action_pause.setChecked(not enabled)

    def _set_paused(self, paused: bool) -> None:
        self._paused = bool(paused)
        self._action_pause.setText(i18n.tr("Resume") if self._paused else i18n.tr("Pause"))
        self._tray.setToolTip(self._tooltip_text())
        self._tray.showMessage(
            "DeepPing",
            "Pings paused." if self._paused else "Pings enabled.",
            QSystemTrayIcon.Information,
            2500,
        )
        log.info("paused=%s", self._paused)

    def _open_settings(self) -> None:
        if self._settings_open:
            # A queued second activation must not stack another modal dialog on
            # top of the first one.
            return
        self._settings_open = True
        try:
            SettingsDialog.edit(
                self._config,
                None,
                pause_state_getter=lambda: self._paused,
                pause_toggled=self._set_trigger_enabled,
                on_apply=self._apply_config,
                wheel_activity=self._overlay.wheel_active_changed,
            )
        finally:
            self._settings_open = False

    def _apply_config(self, edited: Config) -> None:
        """Apply settings from the dialog's Apply button (dialog stays open)."""
        if edited.start_with_windows != autostart.is_enabled():
            autostart.set_enabled(edited.start_with_windows)
        was_tools = bool(getattr(self._config, "dsh_agent_tools", False))
        i18n.set_language(str(getattr(edited, "ui_language", "en")))
        self._config = edited
        self._build_menu()
        want_tools = bool(getattr(edited, "dsh_agent_tools", False))
        if was_tools != want_tools:
            if want_tools:
                self._start_agent_bridge()
            else:
                self._stop_agent_bridge()
        try:
            edited.save(self._config_file)
        except OSError:
            log.exception("cannot save the configuration")
            self._tray.showMessage(
                "DeepPing", "Settings could not be saved to disk.", QSystemTrayIcon.Warning, 5000
            )
        # Pixmaps cache the old accent colour and icon size.
        assets.clear_caches()
        self._overlay.set_config(edited)
        self._hook.rebind(edited)
        self._tray.setToolTip(self._tooltip_text())
        log.info("settings applied")

    def _sync_autostart(self) -> None:
        want = self._config.start_with_windows
        if want != autostart.is_enabled():
            autostart.set_enabled(want)

    @staticmethod
    def _open_path(path: Path) -> None:
        try:
            import os

            os.startfile(str(path))  # noqa: S606 - opening a known local path
        except OSError:
            log.exception("cannot open %s", path)

    # ------------------------------------------------------------------ helpers
    def _trigger_hint(self) -> str:
        keys = format_hotkey(set(self._config.trigger_modifiers))
        return _TRIGGER_HINT.format(keys=keys, button=self._config.trigger_mouse_button)

    def _tooltip_text(self) -> str:
        state = "paused" if self._paused else "ready"
        return f"DeepPing {__version__} \u2014 {state} \u2014 {self._trigger_hint()}"


# --------------------------------------------------------------------- self test
def dsh_delay_ms(config) -> int:
    """How long to let the commit animation run before a DSH action fires."""
    ring_ms = getattr(overlay, "COMMIT_ANIMATION_MS", 450)
    mark_ms = int(getattr(config, "mark_duration_ms", 900)) + 50
    return max(ring_ms, mark_ms)


def run_self_test() -> int:
    """Headless smoke test used by tools/smoke_test.py and CI."""
    _apply_dpi_attributes()
    application = QApplication(sys.argv[:1])
    application.setApplicationName("DeepPing")
    application.setQuitOnLastWindowClosed(False)

    config = Config()
    # Frozen builds used to drop assets/jarvis (PyInstaller 6 keeps datas under
    # _internal); check the baked textures here so the build's self-test catches
    # a missing asset instead of users seeing bare rings.
    textures_ok = all(
        assets.jarvis_pixmap(name) is not None
        for name in ("contours", "isotherms", "frost")
    )
    overlay = OverlayManager(config)
    captured: dict[str, str] = {}
    overlay.committed.connect(lambda name, _pos: captured.setdefault("name", name))

    cursor = QCursor.pos()
    centre = QPoint(cursor.x() - 160, cursor.y() - 160)
    overlay.begin_at(centre)
    opened = overlay.is_open()

    QTimer.singleShot(120, overlay.commit)
    QTimer.singleShot(400, application.quit)
    application.exec_()
    overlay.shutdown()

    ok = bool(opened and captured and textures_ok)
    if ok:
        print(f"SELF-TEST OK sector={captured.get('name')} textures=ok")
        return 0
    print(
        f"SELF-TEST FAILED opened={opened} committed={captured} "
        f"textures={textures_ok}"
    )
    return 1


# -------------------------------------------------------------------------- cli
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="DeepPing",
        description="League of Legends style ping wheel for the Windows desktop.",
    )
    parser.add_argument("--config", type=Path, default=None, help="use a different config file")
    parser.add_argument(
        "--latency-probe", action="store_true", help="record trigger-to-paint latency"
    )
    parser.add_argument("--debug", action="store_true", help="verbose logging to stderr")
    parser.add_argument("--self-test", action="store_true", help="run a headless smoke test and exit")
    parser.add_argument("--version", action="version", version=f"DeepPing {__version__}")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    setup_logging(args.debug)
    install_excepthook()
    log.info("DeepPing %s", __version__)

    _apply_dpi_attributes()
    _set_app_user_model_id()

    application = QApplication(sys.argv[:1])
    application.setApplicationName("DeepPing")
    application.setApplicationDisplayName("DeepPing")
    application.setApplicationVersion(__version__)
    application.setQuitOnLastWindowClosed(False)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        log.warning("no system tray available; quitting will need the lock file release")

    instance = SingleInstance(app_data_dir() / "DeepPing.lock")
    if not instance.try_acquire():
        log.info("another instance is already running, exiting")
        return 0

    config = Config.load(args.config)
    if not config.sectors:
        config = Config()
    i18n.set_language(config.ui_language)

    controller = PingApp(
        application,
        config,
        args.config,
        instance,
        latency_probe=args.latency_probe,
        debug=args.debug,
    )

    # Keep Python's signal handling responsive while Qt owns the main loop.
    heartbeat = QTimer()
    heartbeat.start(250)
    heartbeat.timeout.connect(lambda: None)
    signal.signal(signal.SIGINT, lambda *_: controller.quit())

    try:
        return controller.run()
    except Exception:
        log.exception("fatal error in the main loop")
        return 1
    finally:
        instance.release()

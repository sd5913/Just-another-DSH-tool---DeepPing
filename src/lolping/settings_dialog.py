"""The lolping settings dialog.

``SettingsDialog`` is a plain modal ``QDialog`` that edits a :class:`Config`.
It never mutates the config it was given: :meth:`edited_config` builds a brand
new object with :func:`dataclasses.replace`, so a cancelled dialog leaves the
running application untouched.

Validation is inline (an error label at the bottom); the OK button refuses to
close the dialog while the form is invalid.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Callable

import time

from PyQt5.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QGuiApplication, QIntValidator, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QCheckBox,
    QPlainTextEdit,
    QComboBox,
    QDialog,
    QFileDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import dsh_environment
from .prompting import DEFAULT_DSH_FOLLOWUP_PROMPT
from .assets import ICON_IDS, resolve_icon
from .config import DEFAULT_SECTORS, MODIFIER_NAMES, SECTOR_COUNT, THEMES, Config
from . import i18n
from .hotkeys import parse_hotkey
from .overlay import OverlayWindow

log = logging.getLogger(__name__)

_SLIDER_QSS = """
QSlider::groove:horizontal { height: 4px; background: #8a8f98; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #3b9eff; border-radius: 2px; }
QSlider::add-page:horizontal { background: #8a8f98; border-radius: 2px; }
QSlider::handle:horizontal { width: 14px; margin: -7px 0; border-radius: 9px;
                             background: #3b9eff; border: 4px solid #2b3038; }
QSlider::handle:horizontal:hover { background: #63b3ff; }
QSlider::handle:horizontal:disabled { background: #6b7280; border-color: #24282e; }
QSlider::sub-page:horizontal:disabled { background: #4a515b; }
QSlider::add-page:horizontal:disabled { background: #3a4048; }
"""

_NIGHT_QSS = """
QDialog, QWidget { background-color: #14161b; color: #e6e9ef; }
QGroupBox { border: 1px solid #2b2f37; border-radius: 6px; margin-top: 10px;
            padding: 8px 6px 6px 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px;
                   color: #f0c987; }
QLabel { color: #e6e9ef; }
QLineEdit, QComboBox, QSpinBox { background: #1d2027; border: 1px solid #343a45;
                                 border-radius: 4px; padding: 3px 6px; color: #e6e9ef; }
QSlider::groove:horizontal { height: 4px; background: #2b2f37; border-radius: 2px; }
QSlider::handle:horizontal { width: 12px; margin: -5px 0; border-radius: 6px;
                             background: #f0c987; }
QPushButton { background: #232833; border: 1px solid #3a4150; border-radius: 5px;
              padding: 5px 14px; color: #e6e9ef; }
QPushButton:hover { background: #2c3340; }
QPushButton:default { border-color: #f0c987; }
QScrollArea { background: #14161b; }
QCheckBox { color: #e6e9ef; }
"""


class WheelPreview(QWidget):
    """Live wheel preview that loops: wake, idle, hover Enemy Missing, idle,
    back to no selection, exit."""

    SIZE = 280
    FRAME_MS = 33
    _STEPS = (
        ("wake", 0.45),
        ("idle", 1.0),
        ("select", 0.35),
        ("idle", 1.0),
        ("deselect", 1.0),
        ("exit", 1.0),
    )

    def __init__(
        self,
        config: Config,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFixedSize(self.SIZE, self.SIZE)
        self._config = config
        self._paused = False
        self._window: OverlayWindow | None = None
        self._background: QPixmap | None = None
        self._state_index = 0
        self._state_start = time.perf_counter()
        self._wheel_pixmap = QPixmap(self.SIZE, self.SIZE)
        self._preview_config: Config | None = None
        self._last_advance = time.perf_counter()
        self._anim = QTimer(self)
        self._anim.setInterval(self.FRAME_MS)
        self._anim.timeout.connect(self._advance)
        self._anim.start()
        self._timer = QTimer(self)
        self._timer.setInterval(600)
        self._timer.timeout.connect(self._refresh_background)
        self._timer.start()

    # ------------------------------------------------------------------ public
    def set_config(self, config: Config) -> None:
        self._config = config
        self._preview_config = None
        self.update()

    def shutdown(self) -> None:
        self._anim.stop()
        self._timer.stop()
        if self._window is not None:
            self._window.shutdown()
            self._window = None

    # ------------------------------------------------------------------ helpers
    def _screen(self):
        centre = self.mapToGlobal(self.rect().center())
        return QGuiApplication.screenAt(centre) or QGuiApplication.primaryScreen()

    def _miss_index(self) -> int:
        for index, name in enumerate(self._config.sectors):
            if "missing" in str(name).lower():
                return index
        return min(4, max(0, len(self._config.sectors) - 1))

    def set_wheel_active(self, active: bool) -> None:
        """Pause while the desktop wheel is up; resume once it hid."""
        now = time.perf_counter()
        if active:
            if not self._paused:
                self._paused = True
                self._anim.stop()
            return
        if self._paused:
            self._paused = False
            self._state_start = now
            self._last_advance = now
            self._anim.start()
            self.update()

    def _refresh_background(self) -> None:
        self.update()


    def _current_step(self) -> tuple[str, float, float]:
        name, duration = self._STEPS[self._state_index]
        elapsed = time.perf_counter() - self._state_start
        return name, duration, min(1.0, max(0.0, elapsed / max(duration, 1e-6)))

    def _advance(self) -> None:
        if self._paused:
            return
        now = time.perf_counter()
        dt = min(0.05, max(0.0, now - self._last_advance))
        self._last_advance = now
        name, duration, _ = self._current_step()
        if now - self._state_start >= duration:
            self._state_index = (self._state_index + 1) % len(self._STEPS)
            self._state_start = now
            self._enter_state(self._STEPS[self._state_index][0])
        if self._window is not None:
            self._window._jarvis_advance(now, dt)
        self.update()

    def _enter_state(self, name: str) -> None:
        window = self._window
        if window is None:
            return
        now = time.perf_counter()
        index = self._miss_index()
        if name == "wake":
            window._jarvis_mode = "open"
            window._jarvis.reset()
            window._hover = -1
            window._weights = [0.0] * window._count
            window._opened_at = now
        elif name == "select":
            window._jarvis_start_focus(now, index * 360.0 / max(1, window._count))
        elif name == "deselect":
            window._jarvis_start_restore(now)

    # ------------------------------------------------------------------ painting
    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.fillRect(self.rect(), QColor(9, 10, 12))
            if self._preview_config is None:
                preview_radius = 86
                scale = preview_radius / max(20.0, float(self._config.wheel_radius))
                self._preview_config = replace(
                    self._config,
                    wheel_radius=preview_radius,
                    dead_zone=max(6, int(self._config.dead_zone * scale)),
                    icon_size=max(6, int(self._config.icon_size * scale)),
                )
            preview_config = self._preview_config
            screen = self._screen()
            if self._window is None and screen is not None:
                self._window = OverlayWindow(screen, preview_config)
            window = self._window
            if window is None:
                return
            window.set_config(preview_config)
            window.setGeometry(0, 0, self.SIZE, self.SIZE)
            window._center = QPoint(self.SIZE // 2, self.SIZE // 2)
            window._open = True
            if self._state_index == 0:
                window._opened_at = self._state_start
            window._search_frames_alpha = 0.0
            name, _duration, progress = self._current_step()
            index = self._miss_index()
            if name == "select":
                weight = progress
            elif name == "idle" and self._state_index == 3:
                weight = 1.0
            elif name == "deselect":
                weight = 1.0 - progress
            else:
                weight = 0.0
            window._hover = index if weight > 0.01 else -1
            window._weights = [0.0] * window._count
            if 0 <= index < window._count:
                window._weights[index] = weight

            pixmap = self._wheel_pixmap
            pixmap.fill(Qt.transparent)
            wheel_painter = QPainter(pixmap)
            try:
                window._paint_wheel(wheel_painter, time.perf_counter())
            finally:
                wheel_painter.end()
            opacity = 1.0 - progress if name == "exit" else 1.0
            painter.setOpacity(max(0.0, opacity))
            painter.drawPixmap(0, 0, pixmap)
            painter.setOpacity(1.0)
            painter.setPen(QColor(255, 255, 255, 60))
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
            painter.setFont(QFont("Consolas", 8))
            painter.setPen(QColor(210, 216, 226, 170))
            painter.drawText(8, self.SIZE - 8, "live preview")
        finally:
            painter.end()


MODIFIER_LABELS: dict[str, str] = {
    "ctrl": "Ctrl",
    "alt": "Alt",
    "shift": "Shift",
    "win": "Win",
}

BUTTON_LABELS: dict[str, str] = {
    "left": "Left button",
    "right": "Right button",
    "middle": "Middle button",
    "x1": "Side button 1 (X1)",
    "x2": "Side button 2 (X2)",
}

THEME_LABELS: dict[str, str] = {"jarvis": "Jarvis"}  # v0.4.0: fixed look

_RADIUS_MIN = 60
_RADIUS_MAX = 400
_DEAD_MIN = 5
_DEAD_MARGIN = 20
_TAU_MIN_MS = 5
_TAU_MAX_MS = 200
_MARK_MIN_MS = 300
_MARK_MAX_MS = 4000
_SECTOR_MAX_LEN = 24
_ICON_SIZE_MIN = 12
_ICON_SIZE_MAX = 64
_VOLUME_MIN = 0
_VOLUME_MAX = 100


class ToggleSwitch(QCheckBox):
    """Pill-shaped on/off switch with an iOS-like blue track."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(46, 26)
        self.setToolTip(
            "Turn the ping wheel trigger on or off. This is the same state as the "
            "pause hotkey and the tray entry, and it applies immediately - Cancel "
            "does not undo it."
        )

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.Antialiasing, True)
            radius = self.height() / 2.0
            if self.isChecked():
                track = QColor(59, 158, 255)
                border = QColor(59, 158, 255)
                knob = QColor(28, 30, 34)
            else:
                track = QColor(30, 32, 36)
                border = QColor(190, 196, 204)
                knob = QColor(190, 196, 204)
            if not self.isEnabled():
                track.setAlpha(110)
                border.setAlpha(110)
                knob.setAlpha(110)
            painter.setPen(QPen(border, 1.2))
            painter.setBrush(track)
            painter.drawRoundedRect(
                QRectF(0.6, 0.6, float(self.width()) - 1.2, float(self.height()) - 1.2),
                radius,
                radius,
            )
            knob_radius = radius - 4.0
            centre = self.width() - radius if self.isChecked() else radius
            painter.setPen(Qt.NoPen)
            painter.setBrush(knob)
            painter.drawEllipse(QPointF(centre, radius), knob_radius, knob_radius)
        finally:
            painter.end()

    def hitButton(self, pos: QPoint) -> bool:  # noqa: N802 - Qt name
        return self.rect().contains(pos)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt name
        return QSize(46, 26)


class SettingsDialog(QDialog):
    """Edit every user-tunable field of :class:`~lolping.config.Config`."""

    def __init__(
        self,
        config: Config,
        parent: QWidget | None = None,
        pause_state_getter: Callable[[], bool] | None = None,
        pause_toggled: Callable[[bool], None] | None = None,
        on_apply: Callable[[Config], None] | None = None,
        wheel_activity=None,
    ) -> None:
        super().__init__(parent)
        self._base_config = config
        self._wheel_activity = wheel_activity
        self._on_apply = on_apply
        self._preview_config: Config | None = None
        self._night_mode = bool(getattr(config, "settings_night_mode", False))
        # The trigger switch shows run-time state, which lives in the
        # application rather than in the config, so it is read through a
        # callback and written back through another one.
        self._pause_state_getter = pause_state_getter
        self._pause_toggled = pause_toggled
        self._updating_switch = False
        self._modifier_boxes: dict[str, QCheckBox] = {}
        self._sector_edits: list[QLineEdit] = []
        self._sector_icon_combos: list[QComboBox] = []
        self._icon_widgets: list[QWidget] = []
        self._sector_prompts: dict[int, str] = {}
        self._sector_prompt_rows: dict[int, tuple[QLabel, QLabel]] = {}

        self.setWindowTitle("DeepPing settings")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setFixedSize(1010, 880)

        self._build_ui()
        self._connect_signals()
        self._load_config(config)
        self._preview_timer = QTimer(self)
        self._preview_timer.setInterval(200)
        self._preview_timer.timeout.connect(self._refresh_preview)
        self._preview_timer.start()

        if self._pause_state_getter is not None:
            # Poll instead of relying on a signal: the application can change
            # state from the hotkey thread while this modal dialog is open.
            self._switch_timer = QTimer(self)
            self._switch_timer.setInterval(200)
            self._switch_timer.timeout.connect(self._sync_trigger_switch)
            self._switch_timer.start()

    # ------------------------------------------------------------------ public
    def _refresh_sector_prompt_rows(self) -> None:
        names = list(getattr(self._base_config, "sectors", []) or [])
        for index, (name_label, preview) in self._sector_prompt_rows.items():
            label = names[index] if index < len(names) else f"Sector {index + 1}"
            name_label.setText(str(label))
            text = str(self._sector_prompts.get(index, "")).strip()
            if not text:
                preview.setText("uses default")
            else:
                flat = " ".join(text.split())
                preview.setText(flat[:52] + ("…" if len(flat) > 52 else ""))

    def _edit_sector_prompt(self, index: int) -> None:
        names = list(getattr(self._base_config, "sectors", []) or [])
        label = names[index] if index < len(names) else f"Sector {index + 1}"
        dialog = _SectorPromptDialog(
            label, self._sector_prompts.get(index, ""), self
        )
        if dialog.exec_() != QDialog.Accepted:
            return
        value = dialog.value().strip()
        if value:
            self._sector_prompts[index] = value
        else:
            self._sector_prompts.pop(index, None)
        self._refresh_sector_prompt_rows()

    def edited_config(self) -> Config:
        """Return a new :class:`Config` built from the current widget values.

        Only meaningful after :meth:`accept`: values are validated at that
        point, and sector names that are left blank fall back to the defaults.
        """
        sectors: list[str] = []
        for index, edit in enumerate(self._sector_edits):
            text = edit.text().strip()[:_SECTOR_MAX_LEN]
            sectors.append(text or DEFAULT_SECTORS[index % len(DEFAULT_SECTORS)])

        radius = int(self._radius_slider.value())
        dead_zone = int(min(self._dead_slider.value(), max(_DEAD_MIN, radius - _DEAD_MARGIN)))

        return replace(
            self._base_config,
            trigger_modifiers=[
                name for name in MODIFIER_NAMES if self._modifier_boxes[name].isChecked()
            ],
            trigger_mouse_button=str(
                self._button_combo.currentData() or self._base_config.trigger_mouse_button
            ),
            suppress_trigger_gesture=bool(self._suppress_check.isChecked()),
            click_places_ping=bool(self._click_ping_check.isChecked()),
            wheel_radius=radius,
            dead_zone=dead_zone,
            sector_count=SECTOR_COUNT,
            sectors=sectors,
            animation_tau=round(self._tau_slider.value() / 1000.0, 3),
            mark_duration_ms=int(self._mark_spin.value()),
            sound_enabled=bool(self._sound_check.isChecked()),
            sound_volume=round(self._volume_slider.value() / 100.0, 2),
            sound_hover_ticks=bool(self._hover_ticks_check.isChecked()),
            toggle_hotkey=self._toggle_hotkey_edit.text().strip().lower().replace(" ", ""),
            open_settings_on_start=bool(self._start_settings_check.isChecked()),
            ui_language=str(self._language_combo.currentData() or "en"),
            capture_cache_dir=str(self._cache_edit.text()).strip(),
            start_with_windows=bool(self._autostart_check.isChecked()),
            show_labels=bool(self._labels_check.isChecked()),
            show_icons=bool(self._icons_check.isChecked()),
            sector_icons=[
                str(combo.currentData() or resolve_icon(None, index))
                for index, combo in enumerate(self._sector_icon_combos)
            ],
            icon_size=int(self._icon_size_slider.value()),
            jarvis_backdrop=int(self._backdrop_slider.value()),
            capture_width=int(self._capture_w_spin.value()),
            capture_height=int(self._capture_h_spin.value()),
            pick_capture_area_enemy=bool(self._pick_enemy_check.isChecked()),
            pick_capture_area_search=bool(self._pick_search_check.isChecked()),
            pick_capture_area_danger=bool(self._pick_danger_check.isChecked()),
            dsh_mode=bool(self._dsh_check.isChecked()),
            dsh_auto_paste=bool(self._auto_paste_check.isChecked()),
            dsh_followup_prompt=(
                self._prompt_edit.toPlainText().strip()
                or DEFAULT_DSH_FOLLOWUP_PROMPT
            ),
            dsh_window_context=str(
                self._window_context_combo.currentData() or "off"
            ),
            dsh_sector_prompts=dict(self._sector_prompts),
            dsh_agent_tools=bool(self._agent_tools_check.isChecked()),
            dsh_dual_view=str(self._dual_view_combo.currentData() or "off"),
            dsh_tool_offset_limit=int(self._agent_offset_spin.value()),
            settings_night_mode=bool(self._night_check.isChecked()),
        )

    @staticmethod
    def edit(
        config: Config,
        parent: QWidget | None = None,
        pause_state_getter: Callable[[], bool] | None = None,
        pause_toggled: Callable[[bool], None] | None = None,
        on_apply: Callable[[Config], None] | None = None,
        wheel_activity=None,
    ) -> Config | None:
        """Show the dialog modally; Apply calls ``on_apply`` without closing."""
        dialog = SettingsDialog(
            config, parent, pause_state_getter, pause_toggled, on_apply, wheel_activity
        )
        try:
            accepted = dialog.exec_() == QDialog.Accepted
            return dialog.edited_config() if accepted else None
        finally:
            dialog.deleteLater()

    # -------------------------------------------------------------------- setup
    # ------------------------------------------------------------------ preview
    def _set_night_mode(self, enabled: bool) -> None:
        self._night_mode = bool(enabled)
        self.setStyleSheet((_NIGHT_QSS if self._night_mode else "") + _SLIDER_QSS)

    def _refresh_preview(self) -> None:
        try:
            config = self.edited_config()
        except (TypeError, ValueError):  # pragma: no cover - transient slider state
            return
        if self._preview_config is None or config != self._preview_config:
            self._preview_config = config
            self._preview.set_config(config)

    def _apply_values(self) -> None:
        """Apply the form to the running app without closing the dialog."""
        problem = self._validate()
        if problem is not None:
            self._show_error(problem)
            return
        self._clear_error()
        config = self.edited_config()
        self._base_config = config
        self._preview_config = config
        self._initial_language = str(config.ui_language)
        if self._on_apply is not None:
            self._on_apply(config)
        self._error_label.setText("Applied")
        self._error_label.setStyleSheet("color: #3f9a5b;")
        self._error_label.setVisible(True)

    def _close_dialog(self) -> None:
        self._preview.shutdown()
        self.reject()

    def reject(self) -> None:
        language = getattr(self, "_initial_language", "en")
        i18n.set_language(language)
        super().reject()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 12)
        outer.setSpacing(8)

        scroll = QScrollArea(self)
        self._scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget(scroll)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(2, 2, 8, 2)
        content_layout.setSpacing(8)

        content_layout.addWidget(self._build_trigger_group(content))
        content_layout.addWidget(self._build_wheel_group(content))
        content_layout.addWidget(self._build_sectors_group(content))
        content_layout.addWidget(self._build_feedback_group(content))
        content_layout.addWidget(self._build_system_group(content))
        content_layout.addStretch(1)

        scroll.setWidget(content)
        body = QHBoxLayout()
        preview_box = QGroupBox("Preview", self)
        preview_layout = QVBoxLayout(preview_box)
        self._preview = WheelPreview(self._base_config, preview_box)
        if self._wheel_activity is not None:
            self._wheel_activity.connect(self._preview.set_wheel_active)
        preview_layout.addWidget(self._preview, 0, Qt.AlignHCenter)
        hint = QLabel("Live preview — Apply to use it on the desktop", preview_box)
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignHCenter)
        preview_layout.addWidget(hint)
        preview_layout.addStretch(1)
        body.addWidget(preview_box, 0)
        body.addWidget(scroll, 1)
        outer.addLayout(body, 1)

        self._error_label = QLabel("", self)
        self._error_label.setWordWrap(True)
        self._error_label.setStyleSheet("color: #cc3333;")
        self._error_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._error_label.setVisible(False)
        outer.addWidget(self._error_label)

        for widget in self.findChildren((QSlider, QComboBox, QSpinBox)):
            widget.installEventFilter(self)

        self.setStyleSheet(_SLIDER_QSS)
        bottom_row = QHBoxLayout()
        self._reset_button = QPushButton("Reset to defaults", self)
        bottom_row.addWidget(self._reset_button)
        bottom_row.addStretch(1)

        self._apply_button = QPushButton("Apply", self)
        self._apply_button.setDefault(True)
        self._apply_button.clicked.connect(self._apply_values)
        self._close_button = QPushButton("Close", self)
        self._close_button.clicked.connect(self._close_dialog)
        bottom_row.addWidget(self._close_button)
        bottom_row.addWidget(self._apply_button)
        outer.addLayout(bottom_row)

    def _build_trigger_group(self, parent: QWidget) -> QGroupBox:
        group = QGroupBox("Trigger", parent)
        layout = QVBoxLayout(group)

        modifier_row = QHBoxLayout()
        modifier_row.addWidget(QLabel("Hold:", group))
        for name in MODIFIER_NAMES:
            box = QCheckBox(MODIFIER_LABELS.get(name, name.capitalize()), group)
            self._modifier_boxes[name] = box
            modifier_row.addWidget(box)
        modifier_row.addStretch(1)
        layout.addLayout(modifier_row)

        button_row = QHBoxLayout()
        button_row.addWidget(QLabel("Mouse button:", group))
        self._button_combo = QComboBox(group)
        for name in ("left", "right", "middle", "x1", "x2"):
            self._button_combo.addItem(BUTTON_LABELS.get(name, name.capitalize()), name)
        self._button_combo.setMinimumWidth(170)
        button_row.addWidget(self._button_combo, 1)
        layout.addLayout(button_row)

        self._suppress_check = QCheckBox("Reserve the trigger for DeepPing", group)
        self._suppress_check.setToolTip(
            "Withhold the gesture from other windows so that dragging over the "
            "desktop cannot start a selection or an icon drag. While this is on, "
            "the trigger combination (Alt + click by default) does nothing in "
            "other applications."
        )
        layout.addWidget(self._suppress_check)

        self._click_ping_check = QCheckBox("Click without dragging sends a basic ping", group)
        self._click_ping_check.setToolTip(
            "A press and release without moving places the centre ping. Turn this "
            "off if a click should always cancel the wheel instead."
        )
        layout.addWidget(self._click_ping_check)
        return group

    def _build_wheel_group(self, parent: QWidget) -> QGroupBox:
        group = QGroupBox("Wheel", parent)
        layout = QVBoxLayout(group)

        self._radius_slider = QSlider(Qt.Horizontal, group)
        self._radius_slider.setRange(_RADIUS_MIN, _RADIUS_MAX)
        self._radius_slider.setPageStep(10)
        self._radius_value = QLabel("", group)
        self._radius_value.setMinimumWidth(60)
        self._radius_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addLayout(
            self._slider_row("Radius:", self._radius_slider, self._radius_value, group)
        )

        self._dead_slider = QSlider(Qt.Horizontal, group)
        self._dead_slider.setRange(_DEAD_MIN, _RADIUS_MAX - _DEAD_MARGIN)
        self._dead_slider.setPageStep(5)
        self._dead_value = QLabel("", group)
        self._dead_value.setMinimumWidth(60)
        self._dead_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addLayout(
            self._slider_row("Dead zone:", self._dead_slider, self._dead_value, group)
        )
        self._dead_slider.setToolTip(
            "Clicks released inside the dead zone cancel the ping."
        )

        options_row = QHBoxLayout()
        options_row.addWidget(QLabel("Appearance:", group))
        fixed_label = QLabel(THEME_LABELS.get("jarvis", "Jarvis"), group)
        fixed_label.setToolTip("The v0.4.0 look is fixed; there is no theme selector.")
        options_row.addWidget(fixed_label)
        options_row.addSpacing(12)
        self._labels_check = QCheckBox("Show labels", group)
        options_row.addWidget(self._labels_check)
        options_row.addSpacing(8)
        self._icons_check = QCheckBox("Show icons", group)
        self._icons_check.setToolTip("Draw a vector icon (or your own image) on every slice.")
        options_row.addWidget(self._icons_check)
        options_row.addStretch(1)
        layout.addLayout(options_row)

        self._icon_size_slider = QSlider(Qt.Horizontal, group)
        self._icon_size_slider.setRange(_ICON_SIZE_MIN, _ICON_SIZE_MAX)
        self._icon_size_slider.setPageStep(4)
        self._icon_size_value = QLabel("", group)
        self._icon_size_value.setMinimumWidth(60)
        self._icon_size_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addLayout(
            self._slider_row(
                "Icon size:", self._icon_size_slider, self._icon_size_value, group
            )
        )

        self._backdrop_slider = QSlider(Qt.Horizontal, group)
        self._backdrop_slider.setRange(0, 100)
        self._backdrop_slider.setPageStep(10)
        self._backdrop_slider.setToolTip(
            "Opacity of the dark plate behind the jarvis rings (0-100 %)."
        )
        self._backdrop_value = QLabel("", group)
        self._backdrop_value.setMinimumWidth(60)
        self._backdrop_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addLayout(
            self._slider_row(
                "Jarvis backdrop:", self._backdrop_slider, self._backdrop_value, group
            )
        )

        capture_row = QHBoxLayout()
        capture_row.addWidget(QLabel("Screenshot size:", group))
        self._capture_w_spin = QSpinBox(group)
        self._capture_w_spin.setRange(160, 1920)
        self._capture_w_spin.setSuffix(" px")
        self._capture_h_spin = QSpinBox(group)
        self._capture_h_spin.setRange(90, 1080)
        self._capture_h_spin.setSuffix(" px")
        self._capture_w_spin.setToolTip(
            "Screenshot size used by both Enemy Missing and On My Way.\n"
            "The frame shows it while a slice is hovered for 0.5 s."
        )
        capture_row.addWidget(self._capture_w_spin)
        capture_row.addWidget(QLabel("x", group))
        capture_row.addWidget(self._capture_h_spin)
        capture_row.addStretch(1)
        layout.addLayout(capture_row)

        self._pick_enemy_check = QCheckBox(
            "Choose capture area for Enemy Missing", group
        )
        self._pick_enemy_check.setToolTip(
            "After choosing Enemy Missing, drag/resize a capture frame and press\n"
            "Enter to capture. Off uses the fixed 640x360 crop."
        )
        layout.addWidget(self._pick_enemy_check)

        self._pick_search_check = QCheckBox(
            "Choose capture area for On My Way", group
        )
        self._pick_search_check.setToolTip(
            "After choosing On My Way, drag/resize the area used for OCR and\n"
            "image search. Off uses the fixed centre crop."
        )
        layout.addWidget(self._pick_search_check)

        self._pick_danger_check = QCheckBox(
            "Reselect capture area after Danger release", group
        )
        self._pick_danger_check.setToolTip(
            "After Danger stops the wheel-initiated agent turn, drag/resize a\n"
            "fresh area and press Enter to send it as the correction context.\n"
            "Off keeps Danger as a pure stop."
        )
        layout.addWidget(self._pick_danger_check)
        return group

    def _build_sectors_group(self, parent: QWidget) -> QGroupBox:
        group = QGroupBox("Slices", parent)
        grid = QGridLayout(group)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        columns = 2
        for index in range(SECTOR_COUNT):
            edit = QLineEdit(group)
            edit.setMaxLength(_SECTOR_MAX_LEN)
            default = DEFAULT_SECTORS[index % len(DEFAULT_SECTORS)]
            edit.setPlaceholderText(default)
            self._sector_edits.append(edit)

            combo = QComboBox(group)
            combo.setToolTip(f"Icon for slice {index + 1}.")
            for icon_id in ICON_IDS:
                combo.addItem(icon_id.replace("_", " ").title(), icon_id)
            combo.setMinimumWidth(112)
            self._sector_icon_combos.append(combo)

            row = index // columns
            column = (index % columns) * 3
            grid.addWidget(QLabel(f"{index + 1}.", group), row, column)
            grid.addWidget(edit, row, column + 1)
            grid.addWidget(combo, row, column + 2)
            grid.setColumnStretch(column + 1, 1)
        return group

    def _build_feedback_group(self, parent: QWidget) -> QGroupBox:
        group = QGroupBox("Ping feedback", parent)
        layout = QVBoxLayout(group)

        self._tau_slider = QSlider(Qt.Horizontal, group)
        self._tau_slider.setRange(_TAU_MIN_MS, _TAU_MAX_MS)
        self._tau_slider.setPageStep(10)
        self._tau_value = QLabel("", group)
        self._tau_value.setMinimumWidth(60)
        self._tau_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addLayout(
            self._slider_row("Fade-in speed:", self._tau_slider, self._tau_value, group)
        )

        mark_row = QHBoxLayout()
        mark_row.addWidget(QLabel("Mark duration:", group))
        self._mark_spin = QSpinBox(group)
        self._mark_spin.setRange(_MARK_MIN_MS, _MARK_MAX_MS)
        self._mark_spin.setSingleStep(50)
        self._mark_spin.setSuffix(" ms")
        self._mark_spin.lineEdit().setValidator(
            QIntValidator(_MARK_MIN_MS, _MARK_MAX_MS, self._mark_spin)
        )
        self._mark_spin.setMinimumWidth(110)
        mark_row.addWidget(self._mark_spin)
        mark_row.addSpacing(10)
        mark_row.addWidget(QLabel("Volume:", group))
        self._volume_slider = QSlider(Qt.Horizontal, group)
        self._volume_slider.setRange(_VOLUME_MIN, _VOLUME_MAX)
        self._volume_slider.setPageStep(5)
        self._volume_value = QLabel("", group)
        self._volume_value.setMinimumWidth(50)
        self._volume_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        mark_row.addWidget(self._volume_slider, 1)
        mark_row.addWidget(self._volume_value)
        layout.addLayout(mark_row)

        sound_row = QHBoxLayout()
        self._sound_check = QCheckBox("Enable sounds", group)
        sound_row.addWidget(self._sound_check)
        sound_row.addSpacing(12)
        self._hover_ticks_check = QCheckBox("Hover ticks", group)
        self._hover_ticks_check.setToolTip(
            "Play a short tick when the highlighted slice changes."
        )
        sound_row.addWidget(self._hover_ticks_check)
        sound_row.addStretch(1)
        layout.addLayout(sound_row)
        return group

    def _on_language_changed(self, _index: int) -> None:
        i18n.set_language(str(self._language_combo.currentData() or "en"))
        i18n.apply_language(self)
        self._refresh_trigger_state()
        self._refresh_cache_hint()

    def _browse_cache_dir(self) -> None:
        start = self._cache_edit.text().strip()
        if not start:
            from .config import app_data_dir

            start = str(app_data_dir() / "captures")
        folder = QFileDialog.getExistingDirectory(
            self, "Choose capture cache folder", start
        )
        if folder:
            self._cache_edit.setText(folder)

    def _refresh_cache_hint(self) -> None:
        from .intent import capture_cache_path

        path = capture_cache_path(self._cache_edit.text())
        self._cache_hint.setText(f"{i18n.tr('Current cache:')} {path}")

    def _build_system_group(self, parent: QWidget) -> QGroupBox:
        group = QGroupBox("System", parent)
        layout = QVBoxLayout(group)

        trigger_row = QHBoxLayout()
        trigger_row.addWidget(QLabel("Ping wheel enabled", group))
        trigger_row.addStretch(1)
        self._trigger_state = QLabel("On", group)
        trigger_row.addWidget(self._trigger_state)
        self._trigger_switch = ToggleSwitch(group)
        trigger_row.addWidget(self._trigger_switch)
        layout.addLayout(trigger_row)

        hotkey_row = QHBoxLayout()
        hotkey_row.addWidget(QLabel("Pause hotkey:", group))
        self._toggle_hotkey_edit = QLineEdit(group)
        self._toggle_hotkey_edit.setPlaceholderText("Ctrl+Shift+Q")
        self._toggle_hotkey_edit.setMaxLength(64)
        hotkey_row.addWidget(self._toggle_hotkey_edit, 1)
        layout.addLayout(hotkey_row)
        self._toggle_hotkey_edit.setToolTip(
            "Modifiers plus one key, for example Ctrl+Shift+Q. Pressing it pauses "
            "or resumes pinging; quitting is done from the tray menu."
        )

        self._autostart_check = QCheckBox("Start with Windows", group)
        layout.addWidget(self._autostart_check)

        self._start_settings_check = QCheckBox("Open settings when DeepPing starts", group)
        layout.addWidget(self._start_settings_check)

        language_row = QHBoxLayout()
        language_row.addWidget(QLabel("Language:", group))
        self._language_combo = QComboBox(group)
        self._language_combo.addItem("English", "en")
        self._language_combo.addItem("中文", "zh")
        self._language_combo.currentIndexChanged.connect(self._on_language_changed)
        language_row.addWidget(self._language_combo, 1)
        layout.addLayout(language_row)

        cache_row = QHBoxLayout()
        cache_row.addWidget(QLabel("Capture cache folder:", group))
        self._cache_edit = QLineEdit(group)
        self._cache_edit.setPlaceholderText("Default: %APPDATA%\\DeepPing\\captures")
        self._cache_edit.setToolTip(
            "Folder for new capture/search/context PNGs. Leave blank for the\n"
            "default app-data folder. Existing files are not moved."
        )
        self._cache_browse = QPushButton("Browse…", group)
        self._cache_browse.clicked.connect(self._browse_cache_dir)
        cache_row.addWidget(self._cache_edit, 1)
        cache_row.addWidget(self._cache_browse)
        layout.addLayout(cache_row)
        self._cache_hint = QLabel("", group)
        self._cache_hint.setWordWrap(True)
        self._cache_hint.setStyleSheet("color: #9aa4b2; font-size: 9pt;")
        layout.addWidget(self._cache_hint)
        self._cache_edit.textChanged.connect(self._refresh_cache_hint)

        self._dsh_check = QCheckBox("DSH mode (only injected slices selectable)", group)
        self._dsh_check.setToolTip(
            "Slices without an injected function are dimmed and cannot be selected.\n"
            "Injected: Enemy Missing (region capture intent), On My Way (web search).\n"
            "Without DeepSeek Harness this option is saved but inactive."
        )
        layout.addWidget(self._dsh_check)
        self._dsh_status = QLabel(dsh_environment.status_text(), group)
        self._dsh_status.setWordWrap(True)
        self._dsh_status.setStyleSheet("color: #b9c2cf;")
        self._dsh_status.setToolTip(
            "DeepPing works without DeepSeek Harness; the DSH integration is optional."
        )
        layout.addWidget(self._dsh_status)

        level_row = QHBoxLayout()
        level_row.addWidget(QLabel("Include window context:", group))
        self._window_context_combo = QComboBox(group)
        self._agent_tools_check = QCheckBox("Allow agent tools (local bridge)", group)
        self._agent_tools_check.setToolTip(
            "Lets the optional DSH plugin request context, a fresh screenshot and a\n"            "short reverse-ping card. Read-only: no clicks or typing. Default off."
        )
        layout.addWidget(self._agent_tools_check)
        offset_row = QHBoxLayout()
        offset_row.addWidget(QLabel("Agent screenshot offset limit:", group))
        self._agent_offset_spin = QSpinBox(group)
        self._agent_offset_spin.setRange(0, 400)
        self._agent_offset_spin.setSuffix(" px")
        self._agent_offset_spin.setToolTip(
            "How far (0-400 px) the agent may shift a fresh screenshot from the ping point."
        )
        offset_row.addWidget(self._agent_offset_spin, 1)
        layout.addLayout(offset_row)

        dual_row = QHBoxLayout()
        dual_row.addWidget(QLabel("Dual View:", group))
        self._dual_view_combo = QComboBox(group)
        for data, label in (
            ("off", "Off"),
            ("auto", "Auto (only when the crop is uninformative)"),
            ("always", "Always (focus + window/screen)"),
        ):
            self._dual_view_combo.addItem(label, data)
        self._dual_view_combo.setToolTip(
            "Adds a second image: the target window, or the screen when there is no\n"
            "window. Auto only adds it when the focus crop is near-blank."
        )
        dual_row.addWidget(self._dual_view_combo, 1)
        layout.addLayout(dual_row)
        for data, label in (
            ("off", "Off (default)"),
            ("app", "App only"),
            ("app+title", "App + window title"),
            ("full", "Full — bounds + id (advanced)"),
        ):
            self._window_context_combo.addItem(label, data)
        self._window_context_combo.setToolTip(
            "Window titles can contain file names, URLs or account names.\n"
            "Off sends only the screenshot; Full adds bounds and the window id."
        )
        level_row.addWidget(self._window_context_combo, 1)
        layout.addLayout(level_row)

        self._auto_paste_check = QCheckBox(
            "Paste captures into the image search automatically", group
        )
        self._auto_paste_check.setToolTip(
            "On My Way copies the screenshot and opens the image-search tab; this\n"
            "sends Ctrl+V once the browser is in front. Turn it off to paste by hand."
        )
        layout.addWidget(self._auto_paste_check)

        prompt_label = QLabel("DSH follow-up prompt:", group)
        layout.addWidget(prompt_label)
        self._prompt_edit = QPlainTextEdit(group)
        self._prompt_edit.setPlaceholderText(DEFAULT_DSH_FOLLOWUP_PROMPT)
        self._prompt_edit.setToolTip(
            "Text sent with an Enemy Missing screenshot. {label} becomes the ping\n"
            "name. Leave blank to use the default. Applies to new pings only."
        )
        self._prompt_edit.setFixedHeight(110)
        layout.addWidget(self._prompt_edit)
        self._prompt_reset = QPushButton("Reset prompt", group)
        self._prompt_reset.setToolTip("Restore the built-in follow-up prompt.")
        self._prompt_reset.clicked.connect(
            lambda: self._prompt_edit.setPlainText(DEFAULT_DSH_FOLLOWUP_PROMPT)
        )
        layout.addWidget(self._prompt_reset)

        sector_title = QLabel("Per-sector prompts (blank = default):", group)
        layout.addWidget(sector_title)
        for index in range(SECTOR_COUNT):
            row = QHBoxLayout()
            name_label = QLabel("", group)
            preview = QLabel("uses default", group)
            preview.setStyleSheet("color: #9aa4b2;")
            edit = QPushButton("Edit…", group)
            edit.setToolTip("Edit this sector's follow-up prompt.")
            edit.clicked.connect(
                lambda _checked=False, i=index: self._edit_sector_prompt(i)
            )
            row.addWidget(name_label)
            row.addWidget(preview, 1)
            row.addWidget(edit)
            layout.addLayout(row)
            self._sector_prompt_rows[index] = (name_label, preview)

        self._night_check = QCheckBox("Night mode for this window", group)
        layout.addWidget(self._night_check)
        self._night_check.toggled.connect(self._set_night_mode)
        return group

    @staticmethod
    def _slider_row(
        label: str, slider: QSlider, value_label: QLabel, parent: QWidget
    ) -> QHBoxLayout:
        row = QHBoxLayout()
        caption = QLabel(label, parent)
        caption.setMinimumWidth(110)
        row.addWidget(caption)
        row.addWidget(slider, 1)
        row.addWidget(value_label)
        return row

    def _connect_signals(self) -> None:
        self._icon_widgets = [
            self._icon_size_slider,
            self._icon_size_value,
            *self._sector_icon_combos,
        ]

        self._radius_slider.valueChanged.connect(self._on_radius_changed)
        self._dead_slider.valueChanged.connect(self._on_dead_zone_changed)
        self._tau_slider.valueChanged.connect(self._on_tau_changed)
        self._icon_size_slider.valueChanged.connect(self._on_icon_size_changed)
        self._backdrop_slider.valueChanged.connect(self._on_backdrop_changed)
        self._volume_slider.valueChanged.connect(self._on_volume_changed)
        self._icons_check.toggled.connect(self._on_icons_toggled)

        for box in self._modifier_boxes.values():
            box.toggled.connect(self._clear_error)
        for edit in self._sector_edits:
            edit.textChanged.connect(self._clear_error)
        for combo in self._sector_icon_combos:
            combo.currentIndexChanged.connect(self._clear_error)
        self._toggle_hotkey_edit.textChanged.connect(self._clear_error)
        self._trigger_switch.toggled.connect(self._on_trigger_switch_toggled)
        self._button_combo.currentIndexChanged.connect(self._clear_error)
        self._sound_check.toggled.connect(self._clear_error)
        self._hover_ticks_check.toggled.connect(self._clear_error)
        self._autostart_check.toggled.connect(self._clear_error)
        self._labels_check.toggled.connect(self._clear_error)
        self._dsh_check.toggled.connect(self._clear_error)
        self._auto_paste_check.toggled.connect(self._clear_error)
        self._capture_w_spin.valueChanged.connect(self._clear_error)
        self._capture_h_spin.valueChanged.connect(self._clear_error)
        self._mark_spin.valueChanged.connect(self._clear_error)
        self._reset_button.clicked.connect(self._reset_to_defaults)

    # --------------------------------------------------------------- load/store
    def _load_config(self, config: Config) -> None:
        """Populate every widget from ``config``, clamping to widget ranges."""
        selected = {str(name).lower() for name in config.trigger_modifiers}
        for name, box in self._modifier_boxes.items():
            box.setChecked(name in selected)

        button_index = self._button_combo.findData(config.trigger_mouse_button)
        self._button_combo.setCurrentIndex(button_index if button_index >= 0 else 0)

        self._suppress_check.setChecked(bool(config.suppress_trigger_gesture))
        self._click_ping_check.setChecked(bool(config.click_places_ping))

        radius = min(max(int(config.wheel_radius), _RADIUS_MIN), _RADIUS_MAX)
        self._radius_slider.setValue(radius)
        self._dead_slider.setMaximum(max(_DEAD_MIN, radius - _DEAD_MARGIN))
        dead_zone = min(max(int(config.dead_zone), _DEAD_MIN), self._dead_slider.maximum())
        self._dead_slider.setValue(dead_zone)

        for index, edit in enumerate(self._sector_edits):
            if index < len(config.sectors):
                edit.setText(str(config.sectors[index]))
            else:
                edit.setText(DEFAULT_SECTORS[index % len(DEFAULT_SECTORS)])

        tau_ms = int(round(float(config.animation_tau) * 1000.0))
        self._tau_slider.setValue(min(max(tau_ms, _TAU_MIN_MS), _TAU_MAX_MS))

        self._mark_spin.setValue(
            min(max(int(config.mark_duration_ms), _MARK_MIN_MS), _MARK_MAX_MS)
        )
        self._sound_check.setChecked(bool(config.sound_enabled))
        self._toggle_hotkey_edit.setText(str(config.toggle_hotkey))
        self._sync_trigger_switch()
        self._refresh_trigger_state()
        self._autostart_check.setChecked(bool(config.start_with_windows))
        self._labels_check.setChecked(bool(config.show_labels))
        self._dsh_check.setChecked(bool(config.dsh_mode))
        self._auto_paste_check.setChecked(bool(config.dsh_auto_paste))
        self._prompt_edit.setPlainText(
            str(getattr(config, "dsh_followup_prompt", DEFAULT_DSH_FOLLOWUP_PROMPT))
        )
        self._sector_prompts = dict(getattr(config, "dsh_sector_prompts", {}) or {})
        index = self._window_context_combo.findData(
            str(getattr(config, "dsh_window_context", "off"))
        )
        self._window_context_combo.setCurrentIndex(index if index >= 0 else 0)
        self._agent_tools_check.setChecked(bool(getattr(config, "dsh_agent_tools", False)))
        dual_index = self._dual_view_combo.findData(
            str(getattr(config, "dsh_dual_view", "off"))
        )
        self._dual_view_combo.setCurrentIndex(dual_index if dual_index >= 0 else 0)
        self._agent_offset_spin.setValue(
            int(getattr(config, "dsh_tool_offset_limit", 200) or 0)
        )
        self._refresh_sector_prompt_rows()
        self._capture_w_spin.setValue(int(config.capture_width))
        self._capture_h_spin.setValue(int(config.capture_height))
        language_index = self._language_combo.findData(
            str(getattr(config, "ui_language", "en"))
        )
        self._language_combo.blockSignals(True)
        self._language_combo.setCurrentIndex(language_index if language_index >= 0 else 0)
        self._language_combo.blockSignals(False)
        self._cache_edit.setText(str(getattr(config, "capture_cache_dir", "")))
        i18n.set_language(str(self._language_combo.currentData() or "en"))
        self._initial_language = str(self._language_combo.currentData() or "en")
        self._refresh_cache_hint()
        i18n.apply_language(self)
        self._pick_enemy_check.setChecked(
            bool(getattr(config, "pick_capture_area_enemy", False))
        )
        self._pick_search_check.setChecked(
            bool(getattr(config, "pick_capture_area_search", False))
        )
        self._pick_danger_check.setChecked(
            bool(getattr(config, "pick_capture_area_danger", False))
        )
        self._night_check.setChecked(bool(config.settings_night_mode))
        self._set_night_mode(bool(config.settings_night_mode))
        self._icons_check.setChecked(bool(config.show_icons))

        icon_size = min(max(int(config.icon_size), _ICON_SIZE_MIN), _ICON_SIZE_MAX)
        self._icon_size_slider.setValue(icon_size)
        self._backdrop_slider.setValue(min(max(int(config.jarvis_backdrop), 0), 100))
        for index, combo in enumerate(self._sector_icon_combos):
            icon_id = resolve_icon(config.sector_icons, index)
            position = combo.findData(icon_id)
            combo.setCurrentIndex(position if position >= 0 else 0)

        volume = int(round(float(config.sound_volume) * 100.0))
        self._volume_slider.setValue(min(max(volume, _VOLUME_MIN), _VOLUME_MAX))
        self._hover_ticks_check.setChecked(bool(config.sound_hover_ticks))

        # Setting slider values above fires the handlers, but call them once more
        # so the labels are correct even when the value did not change.
        self._on_radius_changed(self._radius_slider.value())
        self._on_dead_zone_changed(self._dead_slider.value())
        self._on_tau_changed(self._tau_slider.value())
        self._on_icon_size_changed(self._icon_size_slider.value())
        self._on_backdrop_changed(self._backdrop_slider.value())
        self._on_volume_changed(self._volume_slider.value())
        self._on_icons_toggled(self._icons_check.isChecked())
        self._clear_error()

    def _reset_to_defaults(self) -> None:
        log.debug("resetting settings dialog to defaults")
        self._load_config(Config())

    # ------------------------------------------------------------------ handlers
    def _on_backdrop_changed(self, value: int) -> None:
        self._backdrop_value.setText(f"{int(value)} %")

    def _on_radius_changed(self, value: int) -> None:
        value = int(value)
        self._radius_value.setText(f"{value} px")
        max_dead = max(_DEAD_MIN, value - _DEAD_MARGIN)
        self._dead_slider.setMaximum(max_dead)
        if self._dead_slider.value() > max_dead:
            self._dead_slider.setValue(max_dead)
        self._clear_error()

    def _on_dead_zone_changed(self, value: int) -> None:
        self._dead_value.setText(f"{int(value)} px")
        self._clear_error()

    def _on_tau_changed(self, value: int) -> None:
        self._tau_value.setText(f"{int(value)} ms")
        self._clear_error()

    def _on_icon_size_changed(self, value: int) -> None:
        self._icon_size_value.setText(f"{int(value)} px")
        self._clear_error()

    def _on_volume_changed(self, value: int) -> None:
        self._volume_value.setText(f"{int(value)} %")
        self._clear_error()

    def _on_icons_toggled(self, checked: bool) -> None:
        for widget in self._icon_widgets:
            widget.setEnabled(bool(checked))
        self._clear_error()

    def _on_trigger_switch_toggled(self, enabled: bool) -> None:
        """Forward a user toggle to the application (ignoring programmatic ones)."""
        self._refresh_trigger_state()
        if self._updating_switch or self._pause_toggled is None:
            return
        self._pause_toggled(bool(enabled))

    def _refresh_trigger_state(self) -> None:
        if not hasattr(self, "_trigger_state"):
            return
        self._trigger_state.setText(
            i18n.tr("On" if self._trigger_switch.isChecked() else "Off")
        )

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if event.type() == QEvent.Wheel and isinstance(
            obj, (QSlider, QComboBox, QSpinBox)
        ):
            delta = event.angleDelta().y()
            if delta:
                bar = self._scroll.verticalScrollBar()
                bar.setValue(bar.value() - int(delta / 120.0 * 60))
            return True
        return super().eventFilter(obj, event)

    def _sync_trigger_switch(self) -> None:
        """Mirror the application's paused state without echoing a signal."""
        if self._pause_state_getter is None:
            return
        enabled = not bool(self._pause_state_getter())
        if self._trigger_switch.isChecked() == enabled:
            return
        self._updating_switch = True
        try:
            self._trigger_switch.setChecked(enabled)
        finally:
            self._updating_switch = False
        self._refresh_trigger_state()

    # ---------------------------------------------------------------- validation
    def _validate(self) -> str | None:
        """Return an error message, or ``None`` when the form is valid."""
        if not any(box.isChecked() for box in self._modifier_boxes.values()):
            return "Pick at least one trigger modifier (Ctrl, Alt, Shift or Win)."

        hotkey = self._toggle_hotkey_edit.text().strip()
        if not hotkey:
            return "Enter a pause hotkey, for example Ctrl+Shift+Q."
        try:
            keys = parse_hotkey(hotkey)
        except ValueError as exc:
            log.debug("rejected pause hotkey %r: %s", hotkey, exc)
            return f"Invalid pause hotkey: {exc}. Example: Ctrl+Shift+Q."
        except (TypeError, AttributeError):  # pragma: no cover - defensive
            log.exception("pause hotkey parser failed on %r", hotkey)
            return "The pause hotkey could not be validated. Example: Ctrl+Shift+Q."
        if not keys:
            return "Invalid pause hotkey. Example: Ctrl+Shift+Q."

        radius = int(self._radius_slider.value())
        if int(self._dead_slider.value()) > radius - _DEAD_MARGIN:
            return "The dead zone must be at least 20 px smaller than the wheel radius."
        return None

    def _show_error(self, message: str) -> None:
        self._error_label.setText(message)
        self._error_label.setVisible(True)

    def _clear_error(self, *_args: object) -> None:
        if self._error_label.isVisible() or self._error_label.text():
            self._error_label.clear()
            self._error_label.setStyleSheet("color: #cc3333;")
            self._error_label.setVisible(False)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt name
        self._preview.shutdown()
        super().closeEvent(event)

    def accept(self) -> None:
        """Only close the dialog when the current values are valid."""
        problem = self._validate()
        if problem is not None:
            self._show_error(problem)
            return
        self._clear_error()
        super().accept()


class _SectorPromptDialog(QDialog):
    """Small editor for one sector's prompt override."""

    def __init__(self, label: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._use_default = False
        self.setWindowTitle(f"{label} — follow-up prompt")
        self.resize(620, 420)
        layout = QVBoxLayout(self)
        hint = QLabel(
            "Leave blank to use the default prompt.\n"
            "Placeholders: {label} = ping name, {window} = one-line window context.",
            self,
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self._editor = QPlainTextEdit(self)
        self._editor.setPlaceholderText(DEFAULT_DSH_FOLLOWUP_PROMPT)
        self._editor.setPlainText(text)
        layout.addWidget(self._editor, 1)
        buttons = QHBoxLayout()
        default_button = QPushButton("Use default", self)
        default_button.setToolTip("Remove this sector's override.")
        default_button.clicked.connect(self._choose_default)
        cancel = QPushButton("Cancel", self)
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save", self)
        save.setDefault(True)
        save.clicked.connect(self.accept)
        buttons.addWidget(default_button)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def _choose_default(self) -> None:
        self._use_default = True
        self.accept()

    def value(self) -> str:
        return "" if self._use_default else self._editor.toPlainText()

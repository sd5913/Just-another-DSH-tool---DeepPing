"""Intent records for the DSH bridge.

Each committed slice with an injected action becomes one JSON line:

    {"ts": ..., "sector": 4, "name": "Enemy Missing", "action": "capture_region",
     "x": 812, "y": 430, "region": [x, y, w, h], "screenshot": "C:/...png"}

A DSH plugin can tail the file and act on the region; lolping itself never talks
to DSH directly, so either side can crash without taking the other down.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import logging
from pathlib import Path
from typing import Any

from PyQt5.QtCore import Qt

from .config import app_data_dir, legacy_data_dir

log = logging.getLogger(__name__)


def intents_path() -> Path:
    return app_data_dir() / "intents.jsonl"


def capture_cache_path(custom: str = "") -> Path:
    """Resolve the configured capture folder without creating it."""
    text = str(custom or "").strip()
    if text:
        return Path(os.path.expandvars(os.path.expanduser(text)))
    return app_data_dir() / "captures"


def captures_dir(custom: str = "") -> Path:
    path = capture_cache_path(custom)
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        path = app_data_dir() / "captures"
        path.mkdir(parents=True, exist_ok=True)
    return path


def regions_dir() -> Path:
    """Compatibility alias for older callers; new evidence goes to captures/."""
    return captures_dir()


def append_intent(record: dict[str, Any], path: Path | None = None) -> Path:
    """Append one intent record and return the file written."""
    target = Path(path) if path is not None else intents_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(record, ensure_ascii=False) + "\n"
    # Old plugin builds watch the legacy file. Mirror while it exists so a
    # routine upgrade does not silently break an installed lolping-intents.
    legacy = legacy_data_dir() / "intents.jsonl"
    if path is None and legacy != target and legacy.exists():
        try:
            with legacy.open("a", encoding="utf-8") as handle:
                handle.write(payload)
        except OSError:
            pass
    with open(target, "a", encoding="utf-8") as handle:
        handle.write(payload)
    return target


def make_record(
    *, sector: int, name: str, action: str, x: int, y: int,
    region: tuple[int, int, int, int] | None = None,
    screenshot: str = "",
    window_title: str = "",
    text: str = "",
    score: int = 0,
    mode: str = "",
    session: str = "",
    prompt: str = "",
    prompt_source: str = "",
    window: dict[str, Any] | None = None,
    window_context: str = "",
    context_screenshot: str = "",
    context_kind: str = "",
    dual_view: str = "",
) -> dict[str, Any]:
    return {
        "ts": dt.datetime.now().astimezone().isoformat(timespec="milliseconds"),
        "sector": int(sector),
        "name": str(name),
        "action": str(action),
        "x": int(x),
        "y": int(y),
        "region": list(region) if region else None,
        "screenshot": screenshot,
        "window_title": window_title,
        "text": text,
        "score": int(score),
        "mode": mode,
        "session": session,
        "prompt": prompt,
        "prompt_source": prompt_source,
        "window": window,
        "window_context": window_context,
        "context_screenshot": context_screenshot,
        "context_kind": context_kind,
        "dual_view": dual_view,
    }


def capture_rect(screen, rect: tuple[int, int, int, int], destination: Path) -> bool:
    """Grab a global logical rectangle and save it as a PNG."""
    from PyQt5.QtCore import QRect
    from PyQt5.QtGui import QGuiApplication

    x, y, width, height = (int(value) for value in rect)
    if screen is None or width <= 0 or height <= 0:
        return False
    origin = screen.geometry().topLeft()
    pixmap = screen.grabWindow(
        0, x - origin.x(), y - origin.y(), width, height
    )
    if pixmap.isNull():
        return False
    return pixmap.save(str(destination), "PNG")


def crop_frozen(screen, frozen, rect: tuple[int, int, int, int], destination: Path) -> bool:
    """Save a logical screen rectangle from a frozen full-screen QImage."""
    from PyQt5.QtGui import QImage

    if frozen is None or screen is None:
        return False
    if not isinstance(frozen, QImage) or frozen.isNull():
        return False
    x, y, width, height = (int(value) for value in rect)
    area = screen.geometry()
    dpr = max(1.0, float(screen.devicePixelRatio() or 1.0))
    left = int(round((x - area.x()) * dpr))
    top = int(round((y - area.y()) * dpr))
    right = int(round(left + width * dpr))
    bottom = int(round(top + height * dpr))
    left = max(0, min(left, frozen.width()))
    top = max(0, min(top, frozen.height()))
    right = max(left, min(right, frozen.width()))
    bottom = max(top, min(bottom, frozen.height()))
    if right <= left or bottom <= top:
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    return bool(frozen.copy(left, top, right - left, bottom - top).save(str(destination), "PNG"))


def capture_widget_centered(
    widget, point, width: int, height: int, destination: Path
) -> bool:
    """Grab a widget-rendered crop during a modal Settings dialog.

    Qt's screen grab can omit a dialog that was hidden when the overlay took
    focus; rendering the dialog directly keeps its contents in the evidence.
    """
    from PyQt5.QtCore import QRectF, Qt
    from PyQt5.QtGui import QImage, QPainter

    if widget is None or width <= 0 or height <= 0:
        return False
    try:
        local = widget.mapFromGlobal(point)
        shot = widget.grab()
    except (RuntimeError, TypeError):  # pragma: no cover - widget closed
        return False
    if shot.isNull():
        return False
    source = shot.toImage()
    dpr = max(1.0, float(source.devicePixelRatio() or widget.devicePixelRatioF() or 1.0))
    canvas_w = max(1, int(round(width * dpr)))
    canvas_h = max(1, int(round(height * dpr)))
    canvas = QImage(canvas_w, canvas_h, QImage.Format_ARGB32_Premultiplied)
    canvas.fill(Qt.black)
    sx = (local.x() - width / 2.0) * dpr
    sy = (local.y() - height / 2.0) * dpr
    src_x0 = max(0.0, sx)
    src_y0 = max(0.0, sy)
    src_x1 = min(float(source.width()), sx + canvas_w)
    src_y1 = min(float(source.height()), sy + canvas_h)
    if src_x1 > src_x0 and src_y1 > src_y0:
        painter = QPainter(canvas)
        try:
            painter.drawImage(
                QRectF(src_x0 - sx, src_y0 - sy, src_x1 - src_x0, src_y1 - src_y0),
                source,
                QRectF(src_x0, src_y0, src_x1 - src_x0, src_y1 - src_y0),
            )
        finally:
            painter.end()
    destination.parent.mkdir(parents=True, exist_ok=True)
    return bool(canvas.save(str(destination), "PNG"))


def capture_widget(widget, destination: Path, maximum: int = 1280) -> bool:
    """Save a full widget render, downscaling it to ``maximum`` if needed."""
    if widget is None:
        return False
    try:
        shot = widget.grab()
    except (RuntimeError, TypeError):  # pragma: no cover - widget closed
        return False
    if shot.isNull():
        return False
    image = shot.toImage()
    if max(image.width(), image.height()) > maximum:
        image = image.scaled(maximum, maximum, 1, 1)
    destination.parent.mkdir(parents=True, exist_ok=True)
    return bool(image.save(str(destination), "PNG"))


def capture_centered(
    screen, point, width: int, height: int, destination: Path
) -> bool:
    """Grab a ``width x height`` crop centred on ``point``, padding at edges.

    The plain clamp used to move the wheel centre towards the middle of the
    captured image whenever the wheel sat near a screen edge, so OCR read the
    wrong part of the screen. This keeps the wheel centre at the image centre
    and fills the off-screen margin with opaque black instead.
    """
    from PyQt5.QtCore import QRectF
    from PyQt5.QtGui import QImage, QPainter

    if screen is None:
        return False
    area = screen.geometry()
    try:
        dpr = max(1.0, float(screen.devicePixelRatio() or 1.0))
        shot = screen.grabWindow(0)
    except (RuntimeError, TypeError):  # pragma: no cover - platform edge case
        return False
    if shot.isNull():
        return False
    source = shot.toImage()
    canvas_w = max(1, int(round(width * dpr)))
    canvas_h = max(1, int(round(height * dpr)))
    canvas = QImage(canvas_w, canvas_h, QImage.Format_ARGB32_Premultiplied)
    canvas.fill(Qt.black)
    desired_x = point.x() - width / 2.0
    desired_y = point.y() - height / 2.0
    sx = (desired_x - area.x()) * dpr
    sy = (desired_y - area.y()) * dpr
    src_x0 = max(0.0, sx)
    src_y0 = max(0.0, sy)
    src_x1 = min(float(source.width()), sx + canvas_w)
    src_y1 = min(float(source.height()), sy + canvas_h)
    if src_x1 > src_x0 and src_y1 > src_y0:
        painter = QPainter(canvas)
        try:
            painter.drawImage(
                QRectF(src_x0 - sx, src_y0 - sy, src_x1 - src_x0, src_y1 - src_y0),
                source,
                QRectF(src_x0, src_y0, src_x1 - src_x0, src_y1 - src_y0),
            )
        finally:
            painter.end()
    destination.parent.mkdir(parents=True, exist_ok=True)
    return bool(canvas.save(str(destination), "PNG"))


def crop_center_half(source: Path, destination: Path) -> bool:
    """Crop the middle half of a screenshot (the OCR decision region)."""
    from PyQt5.QtGui import QImage

    image = QImage(str(source))
    if image.isNull():
        return False
    width = max(1, image.width() // 2)
    height = max(1, image.height() // 2)
    left = (image.width() - width) // 2
    top = (image.height() - height) // 2
    cropped = image.copy(left, top, width, height)
    destination.parent.mkdir(parents=True, exist_ok=True)
    return bool(cropped.save(str(destination), "PNG"))


def capture_region(screen, rect: tuple[int, int, int, int], destination: Path) -> bool:
    """Grab a screen region to ``destination``; ``False`` when unavailable."""
    if screen is None:
        return False
    x, y, width, height = (int(value) for value in rect)
    try:
        pixmap = screen.grabWindow(0, x, y, width, height)
    except (RuntimeError, TypeError):  # pragma: no cover - platform edge case
        return False
    if pixmap.isNull():
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not pixmap.save(str(destination), "PNG"):
        return False
    return True

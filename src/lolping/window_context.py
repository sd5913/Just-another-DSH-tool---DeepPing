"""Best-effort window identity for a ping, with privacy levels.

Levels:
    off       -> no context
    app       -> process name only (for example ``Code.exe``)
    app+title -> process name plus the window title
    full      -> also bounds and the window handle (advanced)

Everything is optional: a failed lookup returns ``None`` and never blocks the
ping. Titles are sanitised because they can contain file names or URLs.
"""

from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes

log = logging.getLogger(__name__)

LEVELS = ("off", "app", "app+title", "full")
GA_ROOT = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TITLE_LIMIT = 160


def sanitize_title(title: str) -> str:
    value = " ".join(str(title or "").split())
    return value[:TITLE_LIMIT]


def build_info(
    app: str,
    title: str,
    bounds: tuple[int, int, int, int] | None,
    hwnd: int,
    level: str,
) -> dict[str, object] | None:
    """Shape a window dict for one privacy level (pure, easy to test)."""
    if level not in LEVELS or level == "off":
        return None
    app_name = os.path.basename(str(app or "")).strip()
    clean_title = sanitize_title(title)
    if level == "app":
        if not app_name:
            return None
        return {"app": app_name}
    info: dict[str, object] = {"app": app_name, "title": clean_title}
    if level == "full":
        if bounds is not None:
            left, top, right, bottom = (int(v) for v in bounds)
            info["bounds"] = [left, top, max(0, right - left), max(0, bottom - top)]
        else:
            info["bounds"] = None
        info["id"] = hex(int(hwnd)) if hwnd else ""
    if not app_name and not clean_title:
        return None
    return info


def describe(window: dict[str, object] | None) -> str:
    """One-line context for the prompt ("Code.exe — app.py")."""
    if not isinstance(window, dict):
        return ""
    app = str(window.get("app") or "").strip()
    title = str(window.get("title") or "").strip()
    if app and title:
        return f"{app} — {title}"
    return app or title


def _read_window(hwnd: int) -> tuple[str, str, tuple[int, int, int, int] | None]:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(max(1, length + 1))
    user32.GetWindowTextW(hwnd, buffer, len(buffer))
    title = buffer.value

    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    app = ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if handle:
        try:
            size = wintypes.DWORD(1024)
            path_buffer = ctypes.create_unicode_buffer(size.value)
            if kernel32.QueryFullProcessImageNameW(
                handle, 0, path_buffer, ctypes.byref(size)
            ):
                app = path_buffer.value
        finally:
            kernel32.CloseHandle(handle)

    rect = wintypes.RECT()
    bounds = None
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        bounds = (rect.left, rect.top, rect.right, rect.bottom)
    return app, title, bounds


def geometry(point) -> dict[str, object] | None:
    """Physical rect + DPI for the window under ``point`` (privacy-free)."""
    try:
        import ctypes
        from ctypes import wintypes

        if not hasattr(ctypes, "windll"):
            return None
        user32 = ctypes.windll.user32
        position = wintypes.POINT(int(point.x()), int(point.y()))
        hwnd = int(user32.WindowFromPoint(position))
        if not hwnd:
            return None
        root = int(user32.GetAncestor(hwnd, GA_ROOT))
        if root:
            hwnd = root
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        dpr = 1.0
        try:
            from PyQt5.QtGui import QGuiApplication

            screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
            if screen is not None:
                dpr = float(screen.devicePixelRatio()) or 1.0
        except Exception:
            dpr = 1.0
        app, title, _bounds = _read_window(hwnd)
        return {
            "hwnd": hwnd,
            "rect": [rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top],
            "dpr": dpr,
            "app": app,
            "title": sanitize_title(title),
        }
    except Exception:  # pragma: no cover - platform/edge
        log.debug("cannot read window geometry", exc_info=True)
        return None


def capture(point, level: str) -> dict[str, object] | None:
    """Window under ``point`` (a QPoint), shaped for the privacy level."""
    if level not in LEVELS or level == "off":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        if not hasattr(ctypes, "windll"):
            return None
        user32 = ctypes.windll.user32
        position = wintypes.POINT(int(point.x()), int(point.y()))
        hwnd = int(user32.WindowFromPoint(position))
        if not hwnd:
            return None
        root = int(user32.GetAncestor(hwnd, GA_ROOT))
        if root:
            hwnd = root
        app, title, bounds = _read_window(hwnd)
        return build_info(app, title, bounds, hwnd, level)
    except Exception:  # pragma: no cover - platform/edge
        log.debug("cannot read the window under the cursor", exc_info=True)
        return None

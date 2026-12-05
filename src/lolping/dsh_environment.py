"""Detect whether DeepSeek Harness (DSH) is installed and ready for DeepPing.

DSH integration is optional. DeepPing must stay fully usable when DSH is not
installed, so this module only inspects local paths (no network, no process
scan) and never raises: every lookup degrades to ``None``/``False``.

Status values for the optional ``lolping-intents`` bundle:

* ``no-dsh``  - DeepSeek Harness is not installed; DSH mode stays inactive.
* ``missing`` - DSH found, but the bundle is not in the desktop profile.
* ``outdated``- bundle present, version older than :data:`PLUGIN_MIN_VERSION`.
* ``ok``      - bundle present and current.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

PLUGIN_PACKAGE = "lolping-intents"
PLUGIN_MIN_VERSION = "0.1.16"
PROFILE_NAME = "desktop"
STATUS_NO_DSH = "no-dsh"
STATUS_MISSING = "missing"
STATUS_OUTDATED = "outdated"
STATUS_OK = "ok"


# --------------------------------------------------------------------- paths
def dsh_home() -> Path:
    """The DSH data directory (``~/.dsh`` unless ``DSH_HOME`` overrides it)."""
    override = os.environ.get("DSH_HOME", "").strip()
    if override:
        return Path(override)
    return Path.home() / ".dsh"


def install_candidates() -> list[Path]:
    """Common DeepSeek Harness installation directories on Windows."""
    candidates: list[Path] = []
    for env in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(env, "").strip()
        if root:
            candidates.append(Path(root) / "Programs" / "DeepSeek Harness")
            candidates.append(Path(root) / "DeepSeek Harness")
    return candidates


def install_dir() -> Path | None:
    for candidate in install_candidates():
        try:
            if candidate.is_dir():
                return candidate
        except OSError:  # pragma: no cover - defensive
            continue
    return None


def cli_path() -> Path | None:
    """The ``dsh`` launcher, either on PATH or inside the install directory."""
    found = shutil.which("dsh")
    if found:
        return Path(found)
    install = install_dir()
    if install is not None:
        for rel in (
            ("resources", "runtime", "cli", "bin", "dsh.cmd"),
            ("resources", "runtime", "cli", "bin", "dsh.exe"),
        ):
            candidate = install.joinpath(*rel)
            try:
                if candidate.is_file():
                    return candidate
            except OSError:  # pragma: no cover - defensive
                continue
    return None


def dsh_present() -> bool:
    """True when DSH looks installed (install directory or a profile store)."""
    try:
        if install_dir() is not None:
            return True
        return (dsh_home() / "profiles").is_dir()
    except OSError:  # pragma: no cover - defensive
        return False


# -------------------------------------------------------------------- plugin
def profile_dir(profile: str = PROFILE_NAME) -> Path:
    return dsh_home() / "profiles" / profile


def plugin_dir(profile: str = PROFILE_NAME) -> Path:
    return profile_dir(profile) / "node_modules" / PLUGIN_PACKAGE


def plugin_version(profile: str = PROFILE_NAME) -> str | None:
    """Installed bundle version, or ``None`` when it is not installed."""
    manifest = plugin_dir(profile) / "package.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict) or data.get("name") != PLUGIN_PACKAGE:
        return None
    version = data.get("version")
    return version if isinstance(version, str) and version else None


def plugin_status(profile: str = PROFILE_NAME) -> str:
    if not dsh_present():
        return STATUS_NO_DSH
    version = plugin_version(profile)
    if version is None:
        return STATUS_MISSING
    if _version_tuple(version) < _version_tuple(PLUGIN_MIN_VERSION):
        return STATUS_OUTDATED
    return STATUS_OK


def status_text(profile: str = PROFILE_NAME) -> str:
    """One-line explanation for the settings window."""
    status = plugin_status(profile)
    if status == STATUS_NO_DSH:
        return (
            "DeepSeek Harness not detected - DSH mode is saved but inactive; "
            "the normal wheel stays available."
        )
    if status == STATUS_MISSING:
        return (
            "DeepSeek Harness detected. Optional plugin 'lolping-intents' is not "
            "installed; Enemy Missing captures stay local."
        )
    if status == STATUS_OUTDATED:
        return (
            f"DeepSeek Harness detected. Plugin {plugin_version(profile)} is older "
            f"than {PLUGIN_MIN_VERSION}; update it to enable the automatic follow-up."
        )
    return f"DeepSeek Harness detected. Plugin {plugin_version(profile)} ready."


def dsh_mode_active(config: Any) -> bool:
    """DSH mode only takes effect when DSH itself is available."""
    return bool(getattr(config, "dsh_mode", False)) and dsh_present()


def _version_tuple(text: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in text.strip().lstrip("v").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or (0,)

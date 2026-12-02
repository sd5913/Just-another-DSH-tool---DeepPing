"""Loopback HTTP bridge for the optional DeepPing DSH tools.

The DSH plugin (0.1.9+) reads ``bridge.json`` and may call:

    GET  /v1/context
    POST /v1/screenshot   {"contextId": "...", "dx": 0, "dy": 0}
    POST /v1/reply        {"text": "...", "signal": "onmyway"}

The bridge is read-only and only listens on 127.0.0.1 with a random token.
Screenshot and reply calls are marshalled to the GUI thread by the app; this
module only handles transport, auth and validation.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import queue
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)

BRIDGE_FILE = "bridge.json"
TOKEN_HEADER = "X-DeepPing-Token"
MAX_TEXT = 240
REPLY_MIN_INTERVAL_S = 0.8


class BridgeError(Exception):
    """A user-readable failure returned to the plugin."""


@dataclass
class BridgeInfo:
    port: int
    token: str
    pid: int
    version: str
    offset_limit: int
    started: float = field(default_factory=time.time)


class AgentBridge:
    def __init__(
        self,
        data_dir: Path,
        *,
        version: str,
        context_provider: Callable[[], dict[str, Any] | None],
        capture_provider: Callable[[str, int, int], dict[str, Any]],
        reply_provider: Callable[[str, str], None],
        offset_limit: Callable[[], int],
    ) -> None:
        self._data_dir = Path(data_dir)
        self._version = version
        self._context_provider = context_provider
        self._capture_provider = capture_provider
        self._reply_provider = reply_provider
        self._offset_limit = offset_limit
        self._token = secrets.token_urlsafe(24)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._replies: deque[float] = deque(maxlen=8)
        self._reply_lock = threading.Lock()
        self._port = 0
        self._info_path = self._data_dir / BRIDGE_FILE

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> int:
        if self._server is not None:
            return self._port
        bridge = self

        class Handler(_BridgeHandler):
            owner = bridge

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._port = int(self._server.server_address[1])
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="deepping-agent-bridge",
            daemon=True,
        )
        self._thread.start()
        self._write_info()
        log.info("agent bridge listening on 127.0.0.1:%s", self._port)
        return self._port

    def stop(self) -> None:
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        try:
            self._info_path.unlink(missing_ok=True)
        except OSError:
            log.debug("cannot remove the bridge file", exc_info=True)
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)
        if server is not None:
            log.info("agent bridge stopped")

    @property
    def running(self) -> bool:
        return self._server is not None

    @property
    def info(self) -> BridgeInfo:
        return BridgeInfo(
            port=self._port,
            token=self._token,
            pid=os.getpid(),
            version=self._version,
            offset_limit=int(self._offset_limit() or 0),
        )

    def _write_info(self) -> None:
        info = self.info
        payload = {
            "port": info.port,
            "token": info.token,
            "pid": info.pid,
            "version": info.version,
            "offset_limit": info.offset_limit,
            "started": info.started,
        }
        self._data_dir.mkdir(parents=True, exist_ok=True)
        target = self._info_path
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, target)

    # ------------------------------------------------------------------ handlers
    def get_context(self) -> dict[str, Any] | None:
        try:
            value = self._context_provider()
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("context provider failed")
            raise BridgeError(str(exc)) from exc
        if not isinstance(value, dict):
            return None
        value.setdefault("offsetLimit", int(self._offset_limit() or 0))
        return value

    def capture(
        self, context_id: str, dx: int, dy: int, mode: str = "focus"
    ) -> dict[str, Any]:
        if mode not in ("focus", "titlebar", "window"):
            raise BridgeError("unknown screenshot mode")
        limit = max(0, int(self._offset_limit() or 0))
        if mode == "focus":
            dx = max(-limit, min(limit, int(dx)))
            dy = max(-limit, min(limit, int(dy)))
        else:
            dx = 0
            dy = 0
        try:
            return self._capture_provider(context_id, dx, dy, mode)
        except BridgeError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("capture provider failed")
            raise BridgeError(str(exc)) from exc

    def reply(self, text: str, signal: str) -> None:
        cleaned = str(text or "").strip()
        if not cleaned:
            raise BridgeError("reply text is empty")
        if len(cleaned) > MAX_TEXT:
            raise BridgeError(f"reply text is longer than {MAX_TEXT} characters")
        if signal not in ("", "onmyway", "allin", "missing"):
            raise BridgeError("unknown signal")
        now = time.monotonic()
        with self._reply_lock:
            if self._replies and now - self._replies[-1] < REPLY_MIN_INTERVAL_S:
                raise BridgeError("replies are rate limited")
            self._replies.append(now)
        self._reply_provider(cleaned, signal)


class _BridgeHandler(BaseHTTPRequestHandler):
    owner: AgentBridge

    server_version = "DeepPingBridge/1"

    def log_message(self, fmt: str, *args: object) -> None:  # noqa: A003
        log.debug("bridge: " + fmt, *args)

    # ------------------------------------------------------------------ helpers
    def _authorized(self) -> bool:
        if self.headers.get("Origin"):
            return False
        token = self.headers.get(TOKEN_HEADER, "")
        return hmac.compare_digest(token, self.owner.info.token)

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:  # pragma: no cover - client went away
            pass

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > 32768:
            raise BridgeError("bad request body")
        raw = self.rfile.read(length)
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BridgeError("bad JSON") from exc
        if not isinstance(value, dict):
            raise BridgeError("bad JSON")
        return value

    def _reject(self, exc: BridgeError, status: int = 400) -> None:
        self._send(status, {"ok": False, "error": str(exc)})

    # ------------------------------------------------------------------ routes
    def do_GET(self) -> None:  # noqa: N802
        if not self._authorized():
            self._send(403, {"ok": False, "error": "forbidden"})
            return
        if self.path.split("?")[0] == "/v1/status":
            self._send(200, {"ok": True, "running": True, "version": self.owner.info.version})
            return
        if self.path.split("?")[0] == "/v1/context":
            try:
                context = self.owner.get_context()
            except BridgeError as exc:
                self._reject(exc, 500)
                return
            if context is None:
                self._send(409, {"ok": False, "error": "no recent ping context"})
                return
            self._send(200, {"ok": True, "context": context})
            return
        self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._send(403, {"ok": False, "error": "forbidden"})
            return
        route = self.path.split("?")[0]
        try:
            body = self._read_json()
            if route == "/v1/screenshot":
                context_id = str(body.get("contextId") or "")
                if not context_id:
                    raise BridgeError("contextId is required")
                dx = int(body.get("dx") or 0)
                dy = int(body.get("dy") or 0)
                mode = str(body.get("mode") or "focus")
                result = self.owner.capture(context_id, dx, dy, mode)
                self._send(200, {"ok": True, "screenshot": result})
                return
            if route == "/v1/reply":
                self.owner.reply(str(body.get("text") or ""), str(body.get("signal") or ""))
                self._send(200, {"ok": True})
                return
            self._send(404, {"ok": False, "error": "not found"})
        except (BridgeError, ValueError) as exc:
            self._reject(BridgeError(str(exc)))
        except Exception:  # pragma: no cover - defensive
            log.exception("bridge request failed")
            self._send(500, {"ok": False, "error": "internal error"})

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send(403, {"ok": False, "error": "forbidden"})

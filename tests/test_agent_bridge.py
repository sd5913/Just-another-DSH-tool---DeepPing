"""Tests for the local agent bridge (transport/auth) and reply-card layout."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from PyQt5.QtCore import QPoint, QRect, QSize

from lolping import agent_bridge
from lolping.config import Config
from lolping.reply_card import card_position


class AgentBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        parent = Path(__file__).resolve().parents[1] / ".testtmp"
        parent.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=parent))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.context = {
            "contextId": "abc123",
            "label": "Enemy Missing",
            "point": [400, 300],
            "ttl": 30.0,
        }
        self.captures: list[tuple[str, int, int]] = []
        self.replies: list[tuple[str, str]] = []
        self.bridge = agent_bridge.AgentBridge(
            self.root,
            version="0.5.5",
            context_provider=lambda: dict(self.context),
            capture_provider=self._capture,
            reply_provider=lambda text, signal: self.replies.append((text, signal)),
            offset_limit=lambda: 100,
        )
        # The sandbox blocks ad-hoc temp writes; transport tests do not need the
        # on-disk bridge file. Production still writes it in AppData.
        self.bridge._write_info = lambda: None
        self.port = self.bridge.start()
        self.addCleanup(self.bridge.stop)

    def _capture(self, context_id: str, dx: int, dy: int, mode: str = "focus") -> dict:
        self.captures.append((context_id, dx, dy, mode))
        return {
            "contextId": context_id,
            "path": "shot.png",
            "width": 640,
            "height": 360,
            "mode": mode,
        }

    def _request(self, method: str, path: str, body=None, token=True, origin=None):
        headers = {}
        if token:
            headers["X-DeepPing-Token"] = self.bridge.info.token
        if origin:
            headers["Origin"] = origin
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_bridge_info(self) -> None:
        self.assertEqual(self.bridge.info.port, self.port)
        self.assertTrue(self.bridge.info.token)

    def test_context_requires_token(self) -> None:
        status, payload = self._request("GET", "/v1/context", token=False)
        self.assertEqual(status, 403)
        self.assertFalse(payload["ok"])

    def test_context_with_token(self) -> None:
        status, payload = self._request("GET", "/v1/context")
        self.assertEqual(status, 200)
        self.assertEqual(payload["context"]["contextId"], "abc123")
        self.assertEqual(payload["context"]["offsetLimit"], 100)

    def test_origin_is_rejected(self) -> None:
        status, _ = self._request("GET", "/v1/context", origin="https://example.com")
        self.assertEqual(status, 403)

    def test_capture_offsets_are_clamped(self) -> None:
        status, payload = self._request(
            "POST", "/v1/screenshot", {"contextId": "abc123", "dx": 999, "dy": -999}
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(self.captures, [("abc123", 100, -100, "focus")])

    def test_reply_validation_and_rate_limit(self) -> None:
        status, payload = self._request("POST", "/v1/reply", {"text": "hello"})
        self.assertEqual((status, payload["ok"]), (200, True))
        self.assertEqual(self.replies, [("hello", "")])
        status, payload = self._request("POST", "/v1/reply", {"text": "again"})
        self.assertEqual(status, 400)
        self.assertIn("rate limited", payload["error"])

    def test_reply_too_long(self) -> None:
        status, payload = self._request("POST", "/v1/reply", {"text": "x" * 300})
        self.assertEqual(status, 400)
        self.assertIn("240", payload["error"])

    def test_stop_is_idempotent(self) -> None:
        self.bridge.stop()
        self.assertFalse(self.bridge.running)


class ReplyCardLayoutTests(unittest.TestCase):
    def test_left_point_places_the_card_on_the_right(self) -> None:
        screen = QRect(0, 0, 1920, 1080)
        position = card_position(QPoint(100, 500), screen, QSize(330, 108))
        self.assertGreater(position.x(), 100)
        self.assertGreaterEqual(position.x() + 330, 0)

    def test_right_point_places_the_card_on_the_left(self) -> None:
        screen = QRect(0, 0, 1920, 1080)
        position = card_position(QPoint(1800, 500), screen, QSize(330, 108))
        self.assertLess(position.x(), 1800)

    def test_card_is_clamped_to_the_screen(self) -> None:
        screen = QRect(0, 0, 800, 600)
        for point in (QPoint(2, 2), QPoint(798, 598), QPoint(400, 300)):
            position = card_position(point, screen, QSize(330, 108))
            self.assertGreaterEqual(position.x(), 12)
            self.assertGreaterEqual(position.y(), 12)
            self.assertLessEqual(position.x() + 330, 800 - 12 + 1)
            self.assertLessEqual(position.y() + 108, 600 - 12 + 1)


class AgentConfigTests(unittest.TestCase):
    def test_agent_tools_round_trip(self) -> None:
        config = Config.from_dict({"dsh_agent_tools": True, "dsh_tool_offset_limit": 320})
        self.assertTrue(config.dsh_agent_tools)
        self.assertEqual(config.dsh_tool_offset_limit, 320)
        self.assertFalse(Config().dsh_agent_tools)

    def test_offset_is_clamped(self) -> None:
        self.assertEqual(Config.from_dict({"dsh_tool_offset_limit": 999}).dsh_tool_offset_limit, 400)
        self.assertEqual(Config.from_dict({"dsh_tool_offset_limit": -5}).dsh_tool_offset_limit, 0)


if __name__ == "__main__":
    unittest.main()

"""Tests for the optional window context and prompt resolution."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from lolping import prompting, window_context
from lolping.config import Config

NL = chr(10)
DASH = chr(0x2014)


class WindowContextTests(unittest.TestCase):
    def test_sanitize_title(self) -> None:
        value = "  a" + chr(13) + NL + "  b" + chr(9) + " c  "
        self.assertEqual(window_context.sanitize_title(value), "a b c")
        self.assertEqual(len(window_context.sanitize_title("x" * 400)), 160)

    def test_off_returns_nothing(self) -> None:
        self.assertIsNone(
            window_context.build_info("Code.exe", "app.py", (0, 0, 100, 100), 5, "off")
        )

    def test_app_level_sends_only_the_process(self) -> None:
        info = window_context.build_info(
            "C:/Apps/Code.exe", "app.py - secret", (0, 0, 100, 100), 5, "app"
        )
        self.assertEqual(info, {"app": "Code.exe"})

    def test_app_and_title(self) -> None:
        info = window_context.build_info(
            "Code.exe", "app.py - workspace", (0, 0, 100, 100), 5, "app+title"
        )
        self.assertEqual(info, {"app": "Code.exe", "title": "app.py - workspace"})

    def test_full_adds_bounds_and_id(self) -> None:
        info = window_context.build_info(
            "Code.exe", "app.py", (10, 20, 110, 220), 0x120A3C, "full"
        )
        self.assertEqual(info["bounds"], [10, 20, 100, 200])
        self.assertEqual(info["id"], "0x120a3c")

    def test_empty_window_is_skipped(self) -> None:
        self.assertIsNone(window_context.build_info("", "", None, 0, "app+title"))

    def test_describe(self) -> None:
        expected = "Code.exe " + DASH + " app.py"
        self.assertEqual(
            window_context.describe({"app": "Code.exe", "title": "app.py"}),
            expected,
        )
        self.assertEqual(window_context.describe(None), "")

    def test_capture_off_does_not_touch_win32(self) -> None:
        self.assertIsNone(window_context.capture(None, "off"))


class PromptingTests(unittest.TestCase):
    def test_default_has_label_and_placeholders(self) -> None:
        text = prompting.resolve_followup_prompt(None, "Enemy Missing")
        self.assertIn("[DeepPing ping: Enemy Missing]", text)
        self.assertNotIn("{label}", text)
        self.assertNotIn("{window}", text)

    def test_window_placeholder_is_replaced(self) -> None:
        template = "[DeepPing ping: {label}]" + NL + "Window: {window}" + NL + "Go."
        text = prompting.resolve_followup_prompt(
            template, "Push", "Code.exe " + DASH + " x.py"
        )
        self.assertIn("Window: Code.exe " + DASH + " x.py", text)

    def test_window_line_is_appended_when_placeholder_missing(self) -> None:
        template = "[DeepPing ping: {label}]" + NL + "Go."
        text = prompting.resolve_followup_prompt(template, "Push", "Code.exe")
        self.assertTrue(text.endswith("Go." + NL + "Window: Code.exe"))

    def test_no_window_removes_the_placeholder(self) -> None:
        template = "[DeepPing ping: {label}]" + NL + "{window}" + NL + "Go."
        text = prompting.resolve_followup_prompt(template, "Push", "")
        self.assertNotIn("Window:", text)

    def test_sector_override_beats_global(self) -> None:
        config = SimpleNamespace(
            dsh_sector_prompts={3: "Sector text"},
            dsh_followup_prompt="Global text",
        )
        self.assertEqual(
            prompting.template_for_sector(config, 3), ("Sector text", "sector")
        )
        self.assertEqual(
            prompting.template_for_sector(config, 4), ("Global text", "default")
        )

    def test_builtin_fallback(self) -> None:
        config = SimpleNamespace(dsh_sector_prompts={}, dsh_followup_prompt="")
        template, source = prompting.template_for_sector(config, 0)
        self.assertEqual(source, "builtin")
        self.assertIn("DeepPing ping", template)


class ConfigWindowPromptTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        config = Config.from_dict(
            {
                "dsh_window_context": "app+title",
                "dsh_sector_prompts": {"4": "custom", "7": "other"},
            }
        )
        self.assertEqual(config.dsh_window_context, "app+title")
        self.assertEqual(config.dsh_sector_prompts, {4: "custom", 7: "other"})
        self.assertEqual(config.to_dict()["dsh_window_context"], "app+title")

    def test_invalid_values_fall_back(self) -> None:
        config = Config.from_dict(
            {
                "dsh_window_context": "everything",
                "dsh_sector_prompts": {"99": "x", "bad": "y"},
            }
        )
        self.assertEqual(config.dsh_window_context, "off")
        self.assertEqual(config.dsh_sector_prompts, {})


if __name__ == "__main__":
    unittest.main()

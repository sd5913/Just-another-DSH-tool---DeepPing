"""Tests for the optional DSH environment detection (no real DSH required)."""

from __future__ import annotations

import unittest
from unittest import mock

from lolping import dsh_environment as env


class DshEnvironmentTests(unittest.TestCase):
    def test_no_dsh(self) -> None:
        with mock.patch.object(env, "dsh_present", return_value=False):
            self.assertEqual(env.plugin_status(), env.STATUS_NO_DSH)
            self.assertIn("not detected", env.status_text())

    def test_missing_plugin(self) -> None:
        with (
            mock.patch.object(env, "dsh_present", return_value=True),
            mock.patch.object(env, "plugin_version", return_value=None),
        ):
            self.assertEqual(env.plugin_status(), env.STATUS_MISSING)
            self.assertIn("not installed", env.status_text())

    def test_outdated_plugin(self) -> None:
        with (
            mock.patch.object(env, "dsh_present", return_value=True),
            mock.patch.object(env, "plugin_version", return_value="0.1.4"),
        ):
            self.assertEqual(env.plugin_status(), env.STATUS_OUTDATED)
            self.assertIn("older", env.status_text())

    def test_current_and_newer_plugin(self) -> None:
        for version in ("0.1.14", "0.2.0"):
            with (
                mock.patch.object(env, "dsh_present", return_value=True),
                mock.patch.object(env, "plugin_version", return_value=version),
            ):
                self.assertEqual(env.plugin_status(), env.STATUS_OK)
                self.assertIn("ready", env.status_text())

    def test_dsh_mode_requires_dsh(self) -> None:
        config = mock.Mock(dsh_mode=True)
        with mock.patch.object(env, "dsh_present", return_value=False):
            self.assertFalse(env.dsh_mode_active(config))
        with mock.patch.object(env, "dsh_present", return_value=True):
            self.assertTrue(env.dsh_mode_active(config))
        config.dsh_mode = False
        self.assertFalse(env.dsh_mode_active(config))

    def test_version_tuple(self) -> None:
        self.assertEqual(env._version_tuple("0.1.5"), (0, 1, 5))
        self.assertEqual(env._version_tuple("v0.5.1"), (0, 5, 1))
        self.assertEqual(env._version_tuple("bogus"), (0,))

    def test_install_candidates_cover_localappdata(self) -> None:
        with mock.patch.dict(
            "os.environ",
            {"LOCALAPPDATA": r"C:\Users\someone\AppData\Local"},
            clear=False,
        ):
            candidates = env.install_candidates()
        self.assertTrue(any("DeepSeek Harness" in str(path) for path in candidates))


if __name__ == "__main__":
    unittest.main()

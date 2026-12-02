"""Tests for Dual View image classification and config."""

from __future__ import annotations

import shutil
import unittest
from pathlib import Path

from PyQt5.QtGui import QColor, QImage

from lolping import image_info
from lolping.config import Config


class ImageInfoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).resolve().parent / ".tmp-image-info"
        self.root.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, self.root, True)

    def _save(self, name: str, fill) -> Path:
        image = QImage(64, 64, QImage.Format_RGB32)
        for y in range(64):
            for x in range(64):
                image.setPixelColor(x, y, fill(x, y))
        path = self.root / name
        image.save(str(path), "PNG")
        return path

    def test_solid_image_is_low_information(self) -> None:
        path = self._save("solid.png", lambda x, y: QColor(20, 22, 26))
        self.assertTrue(image_info.low_information(path))

    def test_checkerboard_is_informative(self) -> None:
        path = self._save(
            "checker.png",
            lambda x, y: QColor(240, 240, 240) if ((x // 8) + (y // 8)) % 2 else QColor(10, 10, 10),
        )
        self.assertFalse(image_info.low_information(path))

    def test_missing_file_is_low_information(self) -> None:
        self.assertTrue(image_info.low_information(self.root / "missing.png"))


class DualViewConfigTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        for mode in ("off", "auto", "always"):
            config = Config.from_dict({"dsh_dual_view": mode})
            self.assertEqual(config.dsh_dual_view, mode)
            self.assertEqual(config.to_dict()["dsh_dual_view"], mode)
        self.assertEqual(Config().dsh_dual_view, "off")

    def test_invalid_mode_falls_back(self) -> None:
        self.assertEqual(Config.from_dict({"dsh_dual_view": "everything"}).dsh_dual_view, "off")


if __name__ == "__main__":
    unittest.main()

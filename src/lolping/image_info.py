"""Cheap "is this crop informative?" check for Dual View's auto mode."""

from __future__ import annotations

from PyQt5.QtGui import QImage


def low_information(path: str | Path) -> bool:
    """True for near-solid/blank crops where a window context image helps."""
    image = QImage(str(path))
    if image.isNull():
        return True
    sample = image.scaled(32, 32, 1, 1)  # KeepAspectRatio, SmoothTransformation
    values: list[float] = []
    colours: set[int] = set()
    for y in range(sample.height()):
        for x in range(sample.width()):
            colour = sample.pixel(x, y)
            colours.add(colour & 0x00FFFFFF)
            values.append(
                0.2126 * ((colour >> 16) & 0xFF)
                + 0.7152 * ((colour >> 8) & 0xFF)
                + 0.0722 * (colour & 0xFF)
            )
    if len(values) < 2:
        return True
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    return variance < 25.0

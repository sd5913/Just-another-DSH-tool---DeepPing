"""Floating reverse-ping card shown when the agent replies."""

from __future__ import annotations

import time
from collections import deque

from PyQt5.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PyQt5.QtWidgets import QWidget

CARD_WIDTH = 330
CARD_HEIGHT = 108
CARD_SECONDS = 6.0
MARGIN = 12

SIGNAL_TITLES = {
    "": "Message",
    "onmyway": "On my way",
    "allin": "All in",
    "missing": "Missing",
}


def card_position(point: QPoint, screen_rect: QRect, size: QSize = QSize(CARD_WIDTH, CARD_HEIGHT)) -> QPoint:
    """Place the card opposite the ping point and clamp it to the screen."""
    left = point.x() + 70
    if point.x() >= screen_rect.center().x():
        left = point.x() - size.width() - 70
    top = point.y() - size.height() - 70
    max_left = screen_rect.right() - size.width() - MARGIN
    max_top = screen_rect.bottom() - size.height() - MARGIN
    left = min(max(left, screen_rect.left() + MARGIN), max(left, max_left))
    top = min(max(top, screen_rect.top() + MARGIN), max(top, max_top))
    return QPoint(int(left), int(top))


class ReplyCard(QWidget):
    dismissed = pyqtSignal()

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(CARD_WIDTH, CARD_HEIGHT)
        self._text = ""
        self._signal = ""
        self._remaining = CARD_SECONDS
        self._last = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    def show_message(self, point: QPoint, text: str, signal: str) -> None:
        self._text = " ".join(str(text or "").split())
        self._signal = signal
        self._remaining = CARD_SECONDS
        self._last = time.monotonic()
        screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        geometry = screen.availableGeometry() if screen is not None else QRect(0, 0, 1920, 1080)
        self.move(card_position(point, geometry))
        self.show()
        self.raise_()
        self._timer.start()
        self.update()

    def _tick(self) -> None:
        now = time.monotonic()
        self._remaining -= max(0.0, now - self._last)
        self._last = now
        self.update()
        if self._remaining <= 0:
            self._finish()

    def _finish(self) -> None:
        self._timer.stop()
        self.hide()
        self.dismissed.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._finish()
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setOpacity(0.97)
        painter.setPen(QPen(QColor(240, 201, 135, 220), 1.6))
        painter.setBrush(QColor(12, 14, 18, 238))
        painter.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 9, 9)

        painter.setOpacity(1.0)
        painter.setPen(QColor(240, 201, 135))
        painter.setFont(QFont("Consolas", 15, QFont.Bold))
        painter.drawText(QRect(14, 12, 26, 26), Qt.AlignCenter, "?" if self._signal else "!")
        painter.setPen(QColor(236, 240, 246))
        painter.setFont(QFont("Consolas", 10, QFont.Bold))
        painter.drawText(QRect(46, 10, self.width() - 60, 20), Qt.AlignLeft | Qt.AlignVCenter,
                         SIGNAL_TITLES.get(self._signal, "Message"))
        painter.setPen(QColor(200, 208, 220))
        painter.setFont(QFont("Consolas", 9))
        metrics = QFontMetrics(painter.font())
        clipped = metrics.elidedText(self._text, Qt.ElideRight, self.width() - 60)
        painter.drawText(QRect(46, 32, self.width() - 60, 40), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, clipped)

        fraction = max(0.0, min(1.0, self._remaining / CARD_SECONDS))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(44, 49, 58))
        painter.drawRoundedRect(QRectF(14, 92, self.width() - 28, 5), 2.5, 2.5)
        painter.setBrush(QColor(240, 201, 135))
        painter.drawRoundedRect(QRectF(14, 92, (self.width() - 28) * fraction, 5), 2.5, 2.5)
        painter.setPen(QColor(150, 160, 176))
        painter.setFont(QFont("Consolas", 8))
        painter.drawText(QRect(14, 100, self.width() - 28, 10), Qt.AlignRight, "click to dismiss")


class ReplyCardManager:
    """One card, serial queue: replies never overlap."""

    def __init__(self) -> None:
        self._card: ReplyCard | None = None
        self._queue: deque[tuple[QPoint, str, str]] = deque()
        self._visible = False
        self._last_point = QPoint()

    def _ensure_card(self) -> ReplyCard:
        if self._card is None:
            self._card = ReplyCard()
            self._card.dismissed.connect(self._next)
        return self._card

    def show(self, point: QPoint, text: str, signal: str) -> None:
        self._queue.append((QPoint(point), text, signal))
        if not self._visible:
            self._next()

    def _next(self) -> None:
        if not self._queue:
            self._visible = False
            return
        point, text, signal = self._queue.popleft()
        self._visible = True
        self._last_point = point
        self._ensure_card().show_message(point, text, signal)

    def shutdown(self) -> None:
        self._queue.clear()
        if self._card is not None:
            self._card._timer.stop()
            self._card.hide()

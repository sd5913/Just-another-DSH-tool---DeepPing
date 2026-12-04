"""A drag-to-select capture area shown after a ping is committed."""

from __future__ import annotations

from PyQt5.QtCore import QPoint, QRect, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QImage, QPainter, QPen
from PyQt5.QtWidgets import QPushButton, QWidget

from . import i18n


class CaptureAreaSelector(QWidget):
    """Full-screen dim layer with a draggable/resizable capture rectangle."""

    selected = pyqtSignal(QRect)  # global logical rectangle
    cancelled = pyqtSignal()

    HANDLE = 10
    MIN_WIDTH = 40
    MIN_HEIGHT = 30

    def __init__(
        self, screen, initial_rect: QRect, frozen: QImage | None = None,
        parent=None,
    ) -> None:
        super().__init__(
            parent,
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self._screen = screen
        self._frozen = frozen
        self._area = screen.geometry()
        self.setGeometry(self._area)
        self._rect = self._clamp(initial_rect)
        self._mode = ""
        self._start_pos = QPoint()
        self._start_rect = QRect()
        self._anchor = QPoint()
        self._done = False

        self._capture_button = QPushButton("✓", self)
        self._capture_button.setObjectName("captureButton")
        self._capture_button.setFixedSize(40, 40)
        self._capture_button.setToolTip("Capture (Enter)")
        self._cancel_button = QPushButton("✕", self)
        self._cancel_button.setObjectName("cancelButton")
        self._cancel_button.setFixedSize(40, 40)
        self._cancel_button.setToolTip("Cancel (Esc / right click)")
        self.setStyleSheet(
            """
            QPushButton#captureButton {
                background: #ffbe60; color: #08100f; border: 1px solid #ffdf9d;
                border-radius: 20px; font: bold 17pt "Segoe UI Symbol";
            }
            QPushButton#captureButton:hover { background: #ffd58b; }
            QPushButton#cancelButton {
                background: rgba(40, 12, 12, 180); color: #ff7a6b;
                border: 2px solid #ff7a6b; border-radius: 20px;
                font: bold 15pt "Segoe UI Symbol";
            }
            QPushButton#cancelButton:hover { background: rgba(70, 18, 18, 220); }
            """
        )
        self._capture_button.clicked.connect(self._accept)
        self._cancel_button.clicked.connect(self._cancel)

    # ------------------------------------------------------------------ public
    def selection(self) -> QRect:
        """Current selection in global logical coordinates."""
        origin = self._area.topLeft()
        return QRect(origin + self._rect.topLeft(), self._rect.size())

    def show_selector(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.OtherFocusReason)

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        try:
            if self._frozen is not None and not self._frozen.isNull():
                painter.drawImage(self.rect(), self._frozen)
                painter.fillRect(self.rect(), QColor(2, 8, 14, 150))
                painter.save()
                painter.setClipRect(self._rect)
                painter.drawImage(self.rect(), self._frozen)
                painter.restore()
            else:
                painter.fillRect(self.rect(), QColor(2, 8, 14, 150))
                painter.setCompositionMode(QPainter.CompositionMode_Clear)
                painter.fillRect(self._rect, Qt.transparent)
                painter.setCompositionMode(QPainter.CompositionMode_SourceOver)

            painter.setPen(QPen(QColor(255, 190, 96, 245), 2))
            painter.drawRect(self._rect.adjusted(1, 1, -1, -1))

            painter.setPen(QPen(QColor(255, 190, 96, 220), 1))
            painter.setBrush(QColor(9, 20, 30, 235))
            for rect in self._handle_rects().values():
                painter.drawRect(rect)

            painter.setFont(QFont("Consolas", 9))
            painter.setPen(QColor(220, 240, 255, 240))
            size = f"{self._rect.width()} × {self._rect.height()}"
            label_rect = QRect(
                self._rect.left(), self._rect.top() - 24,
                max(120, self._rect.width()), 20,
            )
            painter.drawText(label_rect, Qt.AlignLeft | Qt.AlignVCenter, size)

            strip = self._strip_rect()
            painter.setBrush(QColor(6, 12, 16, 235))
            painter.setPen(QPen(QColor(255, 190, 96, 150), 1))
            painter.drawRoundedRect(strip, 5, 5)
            painter.setFont(QFont("Consolas", 8))
            painter.setPen(QColor(170, 220, 235, 170))
            painter.drawText(
                QRect(strip.left() + 18, strip.top() + 14, 280, 16),
                Qt.AlignVCenter,
                i18n.tr("DEEP PING // AREA CAPTURE"),
            )
            painter.setPen(QColor(150, 225, 255, 110))
            painter.drawText(
                QRect(strip.left() + 18, strip.top() + 38, 280, 16),
                Qt.AlignVCenter,
                i18n.tr("DRAG  ·  RESIZE"),
            )
            painter.setPen(QPen(QColor(150, 225, 255, 45), 1))
            painter.drawLine(
                strip.left() + 305, strip.top() + 12,
                strip.left() + 305, strip.bottom() - 12,
            )
            check_center, cross_center = self._button_centers()
            painter.setFont(QFont("Consolas", 8, QFont.Bold))
            painter.setPen(QColor(255, 190, 96))
            painter.drawText(
                QRect(check_center.x() - 50, check_center.y() + 24, 100, 14),
                Qt.AlignCenter,
                i18n.tr("CAPTURE"),
            )
            painter.setPen(QColor(255, 122, 107))
            painter.drawText(
                QRect(cross_center.x() - 50, cross_center.y() + 24, 100, 14),
                Qt.AlignCenter,
                i18n.tr("CANCEL"),
            )
            painter.setFont(QFont("Consolas", 7))
            painter.setPen(QColor(170, 220, 235, 170))
            painter.drawText(
                QRect(check_center.x() - 50, strip.bottom() - 17, 100, 12),
                Qt.AlignCenter,
                i18n.tr("ENTER"),
            )
            painter.drawText(
                QRect(cross_center.x() - 50, strip.bottom() - 17, 100, 12),
                Qt.AlignCenter,
                i18n.tr("ESC"),
            )
        finally:
            painter.end()

    # --------------------------------------------------------------- geometry
    def _clamp(self, rect: QRect) -> QRect:
        width = max(self.MIN_WIDTH, min(rect.width(), self._area.width()))
        height = max(self.MIN_HEIGHT, min(rect.height(), self._area.height()))
        left = max(0, min(rect.left(), self._area.width() - width))
        top = max(0, min(rect.top(), self._area.height() - height))
        rect = QRect(left, top, width, height)
        # Publish first: _position_controls reads self._rect, and on a fast drag
        # the caller has not assigned the return value yet.
        self._rect = rect
        self._position_controls()
        return rect

    def _strip_rect(self) -> QRect:
        height = 86
        width = max(self._rect.width(), 460)
        area = self._area
        left = self._rect.center().x() - width // 2
        left = max(8, min(left, area.width() - width - 8))
        top = self._rect.bottom() + 12
        if top + height > area.height() - 8:
            top = self._rect.top() - 12 - height
        top = max(8, min(top, area.height() - height - 8))
        return QRect(left, top, width, height)

    def _button_centers(self) -> tuple[QPoint, QPoint]:
        strip = self._strip_rect()
        y = strip.top() + 28
        cross = QPoint(strip.right() - 60, y)
        check = QPoint(strip.right() - 150, y)
        return check, cross

    def _position_controls(self) -> None:
        if not hasattr(self, "_capture_button"):
            return
        check, cross = self._button_centers()
        self._capture_button.move(check.x() - 20, check.y() - 20)
        self._cancel_button.move(cross.x() - 20, cross.y() - 20)
        self._capture_button.raise_()
        self._cancel_button.raise_()

    def _handle_rects(self) -> dict[str, QRect]:
        rect = self._rect
        half = self.HANDLE // 2
        points = {
            "tl": rect.topLeft(),
            "t": QPoint(rect.center().x(), rect.top()),
            "tr": rect.topRight(),
            "r": QPoint(rect.right(), rect.center().y()),
            "br": rect.bottomRight(),
            "b": QPoint(rect.center().x(), rect.bottom()),
            "bl": rect.bottomLeft(),
            "l": QPoint(rect.left(), rect.center().y()),
        }
        return {
            name: QRect(point.x() - half, point.y() - half, self.HANDLE, self.HANDLE)
            for name, point in points.items()
        }

    def _handle_at(self, pos: QPoint) -> str:
        for name, rect in self._handle_rects().items():
            if rect.contains(pos):
                return name
        return ""

    def _resize(self, mode: str, pos: QPoint) -> None:
        left, top, right, bottom = (
            self._start_rect.left(),
            self._start_rect.top(),
            self._start_rect.right(),
            self._start_rect.bottom(),
        )
        if "l" in mode:
            left = min(pos.x(), right - self.MIN_WIDTH + 1)
        if "r" in mode:
            right = max(pos.x(), left + self.MIN_WIDTH - 1)
        if "t" in mode:
            top = min(pos.y(), bottom - self.MIN_HEIGHT + 1)
        if "b" in mode:
            bottom = max(pos.y(), top + self.MIN_HEIGHT - 1)
        self._rect = self._clamp(QRect(left, top, right - left + 1, bottom - top + 1))
        self.update()

    # ------------------------------------------------------------------ input
    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.RightButton:
            self._cancel()
            return
        if event.button() != Qt.LeftButton:
            return
        pos = event.pos()
        handle = self._handle_at(pos)
        if handle:
            self._mode = handle
            self._start_pos = pos
            self._start_rect = QRect(self._rect)
            return
        if self._rect.contains(pos):
            self._mode = "move"
            self._start_pos = pos
            self._start_rect = QRect(self._rect)
            return
        self._mode = "new"
        self._anchor = pos
        self._rect = self._clamp(QRect(pos, pos))
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt name
        pos = event.pos()
        if self._mode == "move":
            delta = pos - self._start_pos
            self._rect = self._clamp(self._start_rect.translated(delta))
            self.update()
            return
        if self._mode in ("tl", "t", "tr", "r", "br", "b", "bl", "l"):
            self._resize(self._mode, pos)
            return
        if self._mode == "new":
            self._rect = self._clamp(QRect(self._anchor, pos).normalized())
            self.update()
            return
        handle = self._handle_at(pos)
        if handle in ("tl", "br"):
            self.setCursor(Qt.SizeFDiagCursor)
        elif handle in ("tr", "bl"):
            self.setCursor(Qt.SizeBDiagCursor)
        elif handle in ("t", "b"):
            self.setCursor(Qt.SizeVerCursor)
        elif handle in ("l", "r"):
            self.setCursor(Qt.SizeHorCursor)
        elif self._rect.contains(pos):
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.setCursor(Qt.CrossCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.LeftButton:
            if self._mode == "new" and self._rect.width() < self.MIN_WIDTH:
                self._rect = self._clamp(
                    QRect(self._rect.left(), self._rect.top(), self.MIN_WIDTH, self.MIN_HEIGHT)
                )
            self._mode = ""
            self.update()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.LeftButton and self._rect.contains(event.pos()):
            self._accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._accept()
            return
        if event.key() == Qt.Key_Escape:
            self._cancel()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self._position_controls()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().showEvent(event)
        self._position_controls()
        self.setFocus(Qt.OtherFocusReason)

    # ------------------------------------------------------------------ result
    def _accept(self) -> None:
        if self._done:
            return
        self._done = True
        rect = self.selection()
        self.hide()
        self.selected.emit(rect)

    def _cancel(self) -> None:
        if self._done:
            return
        self._done = True
        self.hide()
        self.cancelled.emit()

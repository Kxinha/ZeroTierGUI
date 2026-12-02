"""The two static tray icons, using the geometry of the application artwork."""

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

from .config import ZT_ORANGE


def logo_pixmap(size: int, running: bool) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(size / 128, size / 128)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(ZT_ORANGE if running else "#909090"))
    painter.drawRoundedRect(QRectF(0, 0, 128, 128), 14.7, 14.7)
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(Qt.black, 3.38, Qt.SolidLine, Qt.FlatCap))
    painter.drawLine(QPointF(20.07, 23.67), QPointF(107.93, 23.67))
    painter.drawLine(QPointF(63.66, 23.67), QPointF(63.66, 109.28))
    painter.drawEllipse(QPointF(63.66, 65.69), 27.37, 27.37)
    painter.end()
    return pixmap


@lru_cache(maxsize=2)
def service_icon(running: bool) -> QIcon:
    icon = QIcon()
    for size in (22, 32, 48, 64, 128):
        icon.addPixmap(logo_pixmap(size, running))
    return icon


def app_icon() -> QIcon:
    return service_icon(True)

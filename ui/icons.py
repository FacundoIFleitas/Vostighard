"""Small vector icons drawn with QPainter, so they look crisp at any scale."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

_cache = {}


def icon(name, color, size=20):
    key = (name, color, size)
    if key not in _cache:
        _cache[key] = QIcon(_draw(name, QColor(color), size))
    return _cache[key]


def _triangle(path, x, y, w, h):
    path.moveTo(x, y)
    path.lineTo(x + w, y + h / 2)
    path.lineTo(x, y + h)
    path.closeSubpath()


def _draw(name, color, size):
    ratio = 2   # drawn at double resolution for HiDPI screens
    pm = QPixmap(size * ratio, size * ratio)
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(ratio)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    s = size
    path = QPainterPath()
    if name == "play":
        _triangle(path, s * 0.30, s * 0.20, s * 0.52, s * 0.60)
    elif name == "pause":
        path.addRoundedRect(QRectF(s * 0.26, s * 0.20, s * 0.17, s * 0.60), 1.5, 1.5)
        path.addRoundedRect(QRectF(s * 0.57, s * 0.20, s * 0.17, s * 0.60), 1.5, 1.5)
    elif name == "next":
        _triangle(path, s * 0.20, s * 0.24, s * 0.44, s * 0.52)
        path.addRoundedRect(QRectF(s * 0.66, s * 0.24, s * 0.12, s * 0.52), 1, 1)
    elif name == "previous":
        path.moveTo(s * 0.80, s * 0.24)
        path.lineTo(s * 0.36, s * 0.50)
        path.lineTo(s * 0.80, s * 0.76)
        path.closeSubpath()
        path.addRoundedRect(QRectF(s * 0.22, s * 0.24, s * 0.12, s * 0.52), 1, 1)
    elif name == "queue":
        for i, width in enumerate((0.60, 0.60, 0.38)):
            path.addRoundedRect(QRectF(s * 0.20, s * (0.26 + i * 0.20), s * width, s * 0.09), 1, 1)
        _triangle(path, s * 0.64, s * 0.64, s * 0.18, s * 0.20)
    elif name == "plus":
        path.addRoundedRect(QRectF(s * 0.44, s * 0.20, s * 0.12, s * 0.60), 1, 1)
        path.addRoundedRect(QRectF(s * 0.20, s * 0.44, s * 0.60, s * 0.12), 1, 1)
    elif name == "library":
        for i in range(3):
            path.addRoundedRect(QRectF(s * (0.18 + i * 0.17), s * 0.22, s * 0.11, s * 0.58), 1, 1)
        p.save()
        p.translate(s * 0.72, s * 0.24)
        p.rotate(15)
        r = QPainterPath()
        r.addRoundedRect(QRectF(0, 0, s * 0.11, s * 0.56), 1, 1)
        p.drawPath(r)
        p.restore()
    elif name == "collection":
        pen = QPen(color, max(1.4, s * 0.08))
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.30, s * 0.30)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        path.addEllipse(QPointF(s * 0.5, s * 0.5), s * 0.09, s * 0.09)
    elif name == "search":
        pen = QPen(color, max(1.4, s * 0.09))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(s * 0.44, s * 0.44), s * 0.22, s * 0.22)
        p.drawLine(QPointF(s * 0.61, s * 0.61), QPointF(s * 0.80, s * 0.80))
    elif name == "refresh":
        pen = QPen(color, max(1.4, s * 0.09))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(s * 0.22, s * 0.22, s * 0.56, s * 0.56), 100 * 16, 280 * 16)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        _triangle(path, s * 0.44, s * 0.10, s * 0.20, s * 0.24)
    elif name == "settings":
        p.translate(s * 0.5, s * 0.5)
        for _ in range(8):
            tooth = QPainterPath()
            tooth.addRoundedRect(QRectF(-s * 0.07, -s * 0.40, s * 0.14, s * 0.16), 1, 1)
            p.drawPath(tooth)
            p.rotate(45)
        ring = QPainterPath()
        ring.addEllipse(QPointF(0, 0), s * 0.29, s * 0.29)
        ring.addEllipse(QPointF(0, 0), s * 0.12, s * 0.12)
        p.drawPath(ring)
    elif name == "chart":
        for i, height in enumerate((0.30, 0.56, 0.42)):
            path.addRoundedRect(QRectF(s * (0.20 + i * 0.22), s * (0.80 - height), s * 0.14, s * height), 1, 1)
    elif name == "volume":
        path.addRect(QRectF(s * 0.16, s * 0.38, s * 0.16, s * 0.24))
        path.moveTo(s * 0.30, s * 0.38)
        path.lineTo(s * 0.52, s * 0.20)
        path.lineTo(s * 0.52, s * 0.80)
        path.lineTo(s * 0.30, s * 0.62)
        path.closeSubpath()
        p.drawPath(path)
        path = QPainterPath()
        pen = QPen(color, max(1.2, s * 0.07))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(s * 0.40, s * 0.30, s * 0.30, s * 0.40), -60 * 16, 120 * 16)
        p.drawArc(QRectF(s * 0.40, s * 0.16, s * 0.46, s * 0.68), -60 * 16, 120 * 16)
    p.drawPath(path)
    p.end()
    return pm

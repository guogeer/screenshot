"""Vector toolbar icons drawn with QPainter (no external assets)."""

from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF


def draw_icon(p: QPainter, name: str, rect: QRectF, color: QColor) -> None:
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(color)
    pen.setWidthF(1.7)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    cx, cy = rect.center().x(), rect.center().y()
    s = min(rect.width(), rect.height())

    if name == "rect":
        p.drawRoundedRect(QRectF(cx - s * 0.34, cy - s * 0.27, s * 0.68, s * 0.54), 2, 2)
    elif name == "ellipse":
        p.drawEllipse(QRectF(cx - s * 0.34, cy - s * 0.27, s * 0.68, s * 0.54))
    elif name == "arrow":
        x1, y1 = cx - s * 0.32, cy + s * 0.32
        x2, y2 = cx + s * 0.32, cy - s * 0.32
        p.drawLine(QPointF(x1, y1), QPointF(x2 - s * 0.06, y2 + s * 0.06))
        poly = QPolygonF(
            [
                QPointF(x2, y2),
                QPointF(x2 - s * 0.31, y2 + s * 0.05),
                QPointF(x2 - s * 0.05, y2 + s * 0.31),
            ]
        )
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPolygon(poly)
    elif name == "pen":
        path = QPainterPath()
        path.moveTo(cx - s * 0.34, cy + s * 0.12)
        path.cubicTo(cx - s * 0.2, cy - s * 0.34, cx - s * 0.06, cy + s * 0.32, cx + s * 0.05, cy - s * 0.05)
        path.cubicTo(cx + s * 0.14, cy - s * 0.27, cx + s * 0.25, cy + s * 0.05, cx + s * 0.34, cy + s * 0.2)
        p.drawPath(path)
    elif name == "mosaic":
        cell = s * 0.19
        gap = s * 0.045
        total = cell * 3 + gap * 2
        ox = cx - total / 2.0
        oy = cy - total / 2.0
        for row in range(3):
            for col in range(3):
                r = QRectF(ox + col * (cell + gap), oy + row * (cell + gap), cell, cell)
                if (row + col) % 2 == 0:
                    p.setPen(Qt.NoPen)
                    p.setBrush(color)
                    p.drawRect(r)
                else:
                    p.setPen(QPen(color, 1.2))
                    p.setBrush(Qt.NoBrush)
                    p.drawRect(r)
    elif name == "text":
        p.drawLine(QPointF(cx - s * 0.29, cy - s * 0.28), QPointF(cx + s * 0.29, cy - s * 0.28))
        p.drawLine(QPointF(cx, cy - s * 0.28), QPointF(cx, cy + s * 0.30))
    elif name == "undo":
        r = s * 0.27
        arc_rect = QRectF(cx - r + s * 0.02, cy - r, 2 * r, 2 * r)
        p.drawArc(arc_rect, -20 * 16, 200 * 16)
        tip = QPointF(arc_rect.left(), cy + s * 0.02)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(tip.x() - s * 0.02, tip.y() + s * 0.22),
                    QPointF(tip.x() - s * 0.17, tip.y() - s * 0.03),
                    QPointF(tip.x() + s * 0.15, tip.y() - s * 0.03),
                ]
            )
        )
    elif name == "save":
        p.drawLine(QPointF(cx, cy - s * 0.34), QPointF(cx, cy + s * 0.08))
        p.drawLine(QPointF(cx - s * 0.17, cy - s * 0.08), QPointF(cx, cy + s * 0.09))
        p.drawLine(QPointF(cx + s * 0.17, cy - s * 0.08), QPointF(cx, cy + s * 0.09))
        path = QPainterPath()
        path.moveTo(cx - s * 0.3, cy + s * 0.1)
        path.lineTo(cx - s * 0.3, cy + s * 0.3)
        path.lineTo(cx + s * 0.3, cy + s * 0.3)
        path.lineTo(cx + s * 0.3, cy + s * 0.1)
        p.drawPath(path)
    elif name == "cancel":
        p.drawLine(QPointF(cx - s * 0.22, cy - s * 0.22), QPointF(cx + s * 0.22, cy + s * 0.22))
        p.drawLine(QPointF(cx - s * 0.22, cy + s * 0.22), QPointF(cx + s * 0.22, cy - s * 0.22))
    elif name == "ok":
        pen2 = QPen(color)
        pen2.setWidthF(2.1)
        pen2.setCapStyle(Qt.RoundCap)
        pen2.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen2)
        p.drawPolyline(
            QPolygonF(
                [
                    QPointF(cx - s * 0.26, cy + s * 0.02),
                    QPointF(cx - s * 0.06, cy + s * 0.22),
                    QPointF(cx + s * 0.28, cy - s * 0.2),
                ]
            )
        )
    p.restore()

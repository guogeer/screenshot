"""Rendering of annotations and final cropped screenshots."""

from __future__ import annotations

import math

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPolygonF,
)

MOSAIC_BLOCK = 14
MOSAIC_WIDTH = 20.0


def make_mosaic(src: QImage, block: int = MOSAIC_BLOCK) -> QImage:
    """Build a pixelated copy of ``src`` for mosaic strokes."""
    w, h = src.width(), src.height()
    if w <= 0 or h <= 0:
        return src.copy()
    small = src.scaled(
        max(1, w // block),
        max(1, h // block),
        Qt.IgnoreAspectRatio,
        Qt.SmoothTransformation,
    )
    return small.scaled(w, h, Qt.IgnoreAspectRatio, Qt.FastTransformation)


def _pen(a, width_scale: float = 1.0) -> QPen:
    pen = QPen(QColor(a.color))
    pen.setWidthF(a.width * width_scale)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def mosaic_path(a) -> QPainterPath:
    points = [QPointF(x, y) for x, y in a.points]
    path = QPainterPath()
    if not points:
        return path
    if len(points) == 1:
        path.addEllipse(points[0], MOSAIC_WIDTH / 2.0, MOSAIC_WIDTH / 2.0)
        return path
    path.moveTo(points[0])
    for pt in points[1:]:
        path.lineTo(pt)
    stroker = QPainterPathStroker()
    stroker.setWidth(MOSAIC_WIDTH)
    stroker.setCapStyle(Qt.RoundCap)
    stroker.setJoinStyle(Qt.RoundJoin)
    return stroker.createStroke(path)


def _draw_arrow(p: QPainter, a) -> None:
    dx, dy = a.x2 - a.x1, a.y2 - a.y1
    length = math.hypot(dx, dy)
    if length < 1.0:
        return
    ux, uy = dx / length, dy / length
    head = min(14.0 + a.width * 1.5, length * 0.7)
    shaft_end = QPointF(a.x2 - ux * head, a.y2 - uy * head)
    p.setPen(_pen(a))
    p.setBrush(Qt.NoBrush)
    p.drawLine(QPointF(a.x1, a.y1), shaft_end)
    px, py = -uy, ux
    half = head * 0.45
    poly = QPolygonF(
        [
            QPointF(a.x2, a.y2),
            QPointF(a.x2 - ux * head + px * half, a.y2 - uy * head + py * half),
            QPointF(a.x2 - ux * head - px * half, a.y2 - uy * head - py * half),
        ]
    )
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(a.color))
    p.drawPolygon(poly)


def draw_vector_annotation(p: QPainter, a) -> None:
    kind = a.kind
    if kind == "rect":
        p.setPen(_pen(a))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(QPointF(a.x1, a.y1), QPointF(a.x2, a.y2)).normalized())
    elif kind == "ellipse":
        p.setPen(_pen(a))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(QPointF(a.x1, a.y1), QPointF(a.x2, a.y2)).normalized())
    elif kind == "arrow":
        _draw_arrow(p, a)
    elif kind == "pen":
        if len(a.points) >= 2:
            p.setPen(_pen(a))
            p.setBrush(Qt.NoBrush)
            p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in a.points]))
        elif len(a.points) == 1:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(a.color))
            p.drawEllipse(QPointF(*a.points[0]), a.width / 2.0, a.width / 2.0)
    elif kind == "text":
        font = QFont()
        font.setPixelSize(a.font_size)
        p.setFont(font)
        p.setPen(QColor(a.color))
        p.drawText(
            QRectF(a.x1, a.y1, 4000, 400),
            int(Qt.AlignLeft | Qt.AlignTop),
            a.text,
        )


def paint_annotations(
    p: QPainter,
    annotations,
    mosaic: QImage | None,
    logical_w: float,
    logical_h: float,
) -> None:
    """Paint annotations in logical overlay coordinates."""
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, False)
    for a in annotations:
        if a.kind == "mosaic":
            if mosaic is None:
                continue
            path = mosaic_path(a)
            if path.isEmpty():
                continue
            p.save()
            p.setClipPath(path, Qt.IntersectClip)
            p.drawImage(QRectF(0, 0, logical_w, logical_h), mosaic)
            p.restore()
        else:
            p.save()
            draw_vector_annotation(p, a)
            p.restore()


def render_crop(
    src: QImage,
    sel: QRectF,
    logical_w: float,
    logical_h: float,
    annotations,
    mosaic: QImage | None = None,
) -> QImage:
    """Flatten ``annotations`` and crop ``src`` to ``sel`` (logical coords)."""
    sx = src.width() / logical_w
    sy = src.height() / logical_h
    sel = sel.normalized()
    px0 = max(0, int(round(sel.left() * sx)))
    py0 = max(0, int(round(sel.top() * sy)))
    px1 = min(src.width(), int(round((sel.left() + sel.width()) * sx)))
    py1 = min(src.height(), int(round((sel.top() + sel.height()) * sy)))
    out_w = max(1, px1 - px0)
    out_h = max(1, py1 - py0)
    out = src.copy(px0, py0, out_w, out_h).convertToFormat(QImage.Format_ARGB32)
    if annotations:
        if mosaic is None and any(a.kind == "mosaic" for a in annotations):
            mosaic = make_mosaic(src)
        p = QPainter(out)
        p.translate(-px0, -py0)
        p.scale(sx, sy)
        paint_annotations(p, annotations, mosaic, logical_w, logical_h)
        p.end()
    return out

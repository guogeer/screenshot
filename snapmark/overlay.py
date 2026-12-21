"""Fullscreen screenshot selection + annotation overlay."""

from __future__ import annotations

import math
import os
import time

from PyQt5.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QStandardPaths,
    Qt,
    QTimer,
)
from PyQt5.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QImage,
    QPainter,
    QPen,
)
from PyQt5.QtWidgets import QApplication, QFileDialog, QLineEdit, QWidget

from .icons import draw_icon
from .model import Annotation
from .render import make_mosaic, paint_annotations, render_crop

COLORS = [
    "#ff3b30",
    "#ff9500",
    "#ffcc00",
    "#34c759",
    "#0a84ff",
    "#af52de",
    "#ffffff",
]
TOOLS = [
    ("rect", "矩形"),
    ("ellipse", "椭圆"),
    ("arrow", "箭头"),
    ("pen", "画笔"),
    ("mosaic", "马赛克"),
    ("text", "文字"),
]
HANDLE_CURSORS = {
    "tl": Qt.SizeFDiagCursor,
    "br": Qt.SizeFDiagCursor,
    "tr": Qt.SizeBDiagCursor,
    "bl": Qt.SizeBDiagCursor,
    "t": Qt.SizeVerCursor,
    "b": Qt.SizeVerCursor,
    "l": Qt.SizeHorCursor,
    "r": Qt.SizeHorCursor,
}
ACCENT = QColor("#18c7f2")
TOOLBAR_H = 46
TOOLBAR_GAP = 6


class OverlayWindow(QWidget):
    def __init__(
        self,
        image: QImage,
        logical_size: QSize | None = None,
        fullscreen: bool = True,
        screen_geometry: QRect | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.bg = image.convertToFormat(QImage.Format_ARGB32)
        self._logical_size = logical_size or image.size()
        self._fullscreen = fullscreen
        self._screen_geometry = screen_geometry

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("SnapMark")
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)

        self.sel: QRect | None = None
        self.annotations: list[Annotation] = []
        self.tool: str | None = None
        self.color = COLORS[0]

        self._drag_mode: str | None = None  # select | resize | move | draw
        self._drag_origin = QPoint()
        self._drag_handle = ""
        self._orig_sel: QRect | None = None
        self._current: Annotation | None = None
        self._cursor_pos = QPoint(-1000, -1000)

        self._text_edit: QLineEdit | None = None
        self._text_pos = QPoint()
        self._text_color = self.color

        self._mosaic: QImage | None = None
        self._toolbar_bg: QRect | None = None
        self._toolbar_items: list[tuple[str, object, QRect]] = []

        self._result: str | None = None
        self._saved_path: str | None = None
        self._finished = False

    # ------------------------------------------------------------------ run
    def run(self) -> str | None:
        app = QApplication.instance()
        if self._fullscreen:
            if self._screen_geometry is not None:
                self.setGeometry(self._screen_geometry)
            self.showFullScreen()
        else:
            self.resize(self._logical_size)
            scr = QGuiApplication.primaryScreen()
            if scr is not None:
                g = scr.geometry()
                self.move(
                    g.x() + (g.width() - self.width()) // 2,
                    g.y() + (g.height() - self.height()) // 2,
                )
            self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()
        QTimer.singleShot(80, self._grab_focus)
        if app is not None:
            app.exec_()
        return self._result

    def _grab_focus(self) -> None:
        if self._finished:
            return
        self.raise_()
        self.activateWindow()
        self.setFocus()

    # -------------------------------------------------------------- helpers
    def _get_mosaic(self) -> QImage:
        if self._mosaic is None:
            self._mosaic = make_mosaic(self.bg)
        return self._mosaic

    def _handle_points(self, sel: QRect) -> dict[str, QPoint]:
        l, t = sel.left(), sel.top()
        r, b = sel.left() + sel.width() - 1, sel.top() + sel.height() - 1
        cx, cy = (l + r) // 2, (t + b) // 2
        return {
            "tl": QPoint(l, t),
            "t": QPoint(cx, t),
            "tr": QPoint(r, t),
            "r": QPoint(r, cy),
            "br": QPoint(r, b),
            "b": QPoint(cx, b),
            "bl": QPoint(l, b),
            "l": QPoint(l, cy),
        }

    def _hit_handle(self, pos: QPoint) -> str | None:
        if self.sel is None:
            return None
        for name, pt in self._handle_points(self.sel).items():
            if QRect(pt.x() - 6, pt.y() - 6, 13, 13).contains(pos):
                return name
        return None

    def _toolbar_layout(self) -> tuple[QRect, list[tuple[str, object, QRect]]]:
        pad = 8
        x = pad
        raw: list[tuple[str, object, int, int]] = []

        def add(kind: str, val: object, w: int) -> None:
            nonlocal x
            raw.append((kind, val, x, w))
            x += w + TOOLBAR_GAP

        for c in COLORS:
            add("color", c, 20)
        add("sep", None, 2)
        for tid, _label in TOOLS:
            add("tool", tid, 32)
        add("sep", None, 2)
        add("action", "undo", 32)
        add("sep", None, 2)
        add("action", "save", 32)
        add("action", "cancel", 32)
        add("action", "ok", 32)
        width = x - TOOLBAR_GAP + pad
        height = TOOLBAR_H

        sel = self.sel or QRect(0, 0, 1, 1)
        w_canv, h_canv = self.width(), self.height()
        bx = max(8, min(sel.left(), w_canv - width - 8))
        below = sel.top() + sel.height() + 8
        if below + height <= h_canv - 8:
            by = below
        else:
            above = sel.top() - 8 - height
            by = above if above >= 8 else max(8, h_canv - height - 8)
        bg = QRect(bx, by, width, height)
        items: list[tuple[str, object, QRect]] = []
        for kind, val, rx, rw in raw:
            items.append((kind, val, QRect(bx + rx, by, rw, height)))
        return bg, items

    def _update_cursor(self, pos: QPoint) -> None:
        if self._drag_mode in ("resize", "move"):
            return
        if self._drag_mode == "draw":
            return
        if self.sel is not None:
            handle = self._hit_handle(pos)
            if handle:
                self.setCursor(HANDLE_CURSORS[handle])
                return
            if self._toolbar_bg is not None and self._toolbar_bg.contains(pos):
                self.setCursor(Qt.PointingHandCursor)
                return
            if self.sel.contains(pos):
                if self.tool is None:
                    self.setCursor(Qt.SizeAllCursor)
                elif self.tool == "text":
                    self.setCursor(Qt.IBeamCursor)
                else:
                    self.setCursor(Qt.CrossCursor)
                return
        self.setCursor(Qt.CrossCursor)

    # --------------------------------------------------------------- actions
    def _finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def cancel(self) -> None:
        self._result = "cancel"
        self._finish()

    def _finalize(self) -> QImage | None:
        self._commit_text()
        if self.sel is None or self.sel.width() < 2 or self.sel.height() < 2:
            return None
        has_mosaic = any(a.kind == "mosaic" for a in self.annotations)
        return render_crop(
            self.bg,
            QRectF(self.sel),
            float(self.width()),
            float(self.height()),
            self.annotations,
            self._get_mosaic() if has_mosaic else None,
        )

    def _do_copy(self) -> None:
        img = self._finalize()
        if img is None:
            return
        clip = QGuiApplication.clipboard()
        clip.setImage(img)
        self._result = "copy"
        self.hide()
        # Keep the process alive briefly so GNOME's clipboard manager can
        # fetch the image before the X11 selection owner disappears.
        QTimer.singleShot(300, self._finish)

    def _do_save(self) -> None:
        img = self._finalize()
        if img is None:
            return
        pics = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation)
        if not pics:
            pics = os.path.expanduser("~")
        default = os.path.join(pics, time.strftime("snapmark_%Y%m%d_%H%M%S.png"))
        path, _flt = QFileDialog.getSaveFileName(
            self,
            "保存截图",
            default,
            "PNG 图片 (*.png)",
            options=QFileDialog.DontUseNativeDialog,
        )
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        if img.save(path, "PNG"):
            self._saved_path = path
            self._result = "save"
            self._finish()

    def _undo(self) -> None:
        if self._text_edit is not None:
            self._cancel_text()
            return
        if self._drag_mode == "draw" and self._current is not None:
            self._current = None
            self._drag_mode = None
            self.update()
            return
        if self.annotations:
            self.annotations.pop()
            self.update()

    def _handle_toolbar_item(self, kind: str, val: object) -> None:
        if kind == "color":
            self.color = str(val)
        elif kind == "tool":
            self.tool = None if self.tool == val else str(val)
        elif kind == "action":
            if val == "undo":
                self._undo()
            elif val == "save":
                self._do_save()
            elif val == "cancel":
                self.cancel()
            elif val == "ok":
                self._do_copy()
        self.update()

    def _cancel_drag(self) -> None:
        mode = self._drag_mode
        if mode == "select":
            self.sel = None
        elif mode in ("resize", "move") and self._orig_sel is not None:
            self.sel = QRect(self._orig_sel)
        self._drag_mode = None
        self._current = None
        self._orig_sel = None
        self.update()

    # ------------------------------------------------------------ text input
    def _begin_text(self, pos: QPoint) -> None:
        self._commit_text()
        edit = QLineEdit(self)
        edit.setFrame(False)
        edit.setPlaceholderText("输入文字，Enter 确认")
        font = QFont()
        font.setPixelSize(18)
        edit.setFont(font)
        self._text_color = self.color
        edit.setStyleSheet(
            "QLineEdit { background: transparent; color: %s;"
            " border: 1px dashed %s; padding: 0px 2px; }"
            "QLineEdit { selection-background-color: %s; selection-color: #ffffff; }"
            % (self._text_color, self._text_color, self._text_color)
        )
        fm = QFontMetrics(font)
        height = fm.height() + 4
        x = max(0, min(pos.x(), self.width() - 120))
        y = max(0, min(pos.y(), self.height() - height))
        edit.resize(160, height)
        edit.move(x, y)
        edit.installEventFilter(self)
        edit.textChanged.connect(self._on_text_changed)
        edit.show()
        edit.setFocus()
        self._text_edit = edit
        self._text_pos = QPoint(x, y)

    def _on_text_changed(self, text: str) -> None:
        edit = self._text_edit
        if edit is None:
            return
        fm = QFontMetrics(edit.font())
        width = max(140, min(560, fm.horizontalAdvance(text) + 32))
        edit.resize(width, edit.height())

    def _commit_text(self) -> None:
        edit = self._text_edit
        if edit is None:
            return
        self._text_edit = None
        text = edit.text()
        pos = self._text_pos
        color = self._text_color
        edit.removeEventFilter(self)
        try:
            edit.textChanged.disconnect(self._on_text_changed)
        except TypeError:
            pass
        edit.hide()
        edit.deleteLater()
        if text.strip() and not self._finished:
            self.annotations.append(
                Annotation(
                    kind="text",
                    color=color,
                    x1=float(pos.x()),
                    y1=float(pos.y()),
                    text=text,
                    font_size=18,
                )
            )
        self.update()

    def _cancel_text(self) -> None:
        edit = self._text_edit
        if edit is None:
            return
        self._text_edit = None
        edit.removeEventFilter(self)
        try:
            edit.textChanged.disconnect(self._on_text_changed)
        except TypeError:
            pass
        edit.hide()
        edit.deleteLater()
        self.setFocus()
        self.update()

    def eventFilter(self, obj, event):
        if obj is self._text_edit:
            if event.type() == QEvent.KeyPress:
                if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                    self._commit_text()
                    return True
                if event.key() == Qt.Key_Escape:
                    self._cancel_text()
                    return True
            elif event.type() == QEvent.FocusOut:
                if self._text_edit is obj:
                    self._commit_text()
        return super().eventFilter(obj, event)

    # ---------------------------------------------------------------- events
    def mousePressEvent(self, event) -> None:
        pos = event.pos()
        self._cursor_pos = pos
        if event.button() == Qt.RightButton:
            if self._text_edit is not None:
                self._cancel_text()
                return
            if self._drag_mode is not None:
                self._cancel_drag()
                return
            self.cancel()
            return
        if event.button() != Qt.LeftButton:
            return

        if self._text_edit is not None and not self._text_edit.geometry().contains(pos):
            self._commit_text()

        if self.sel is not None:
            bg, items = self._toolbar_layout()
            self._toolbar_bg = bg
            self._toolbar_items = items
            if bg.contains(pos):
                for kind, val, rect in items:
                    if rect.contains(pos):
                        self._handle_toolbar_item(kind, val)
                        return
                return
            handle = self._hit_handle(pos)
            if handle:
                self._drag_mode = "resize"
                self._drag_handle = handle
                self._drag_origin = pos
                self._orig_sel = QRect(self.sel)
                return
            if self.sel.contains(pos):
                if self.tool is None:
                    self._drag_mode = "move"
                    self._drag_origin = pos
                    self._orig_sel = QRect(self.sel)
                elif self.tool == "text":
                    self._begin_text(pos)
                else:
                    self._start_annotation(pos)
                return
            # clicked outside the selection: start a brand-new selection
            self.annotations.clear()
            self.sel = QRect(pos, pos)
            self._drag_mode = "select"
            self._drag_origin = pos
            self.update()
            return

        self.annotations.clear()
        self.sel = QRect(pos, pos)
        self._drag_mode = "select"
        self._drag_origin = pos
        self.update()

    def _start_annotation(self, pos: QPoint) -> None:
        self._drag_origin = pos
        t = self.tool
        if t in ("rect", "ellipse", "arrow"):
            self._current = Annotation(
                kind=str(t),
                color=self.color,
                width=3.0,
                x1=float(pos.x()),
                y1=float(pos.y()),
                x2=float(pos.x()),
                y2=float(pos.y()),
            )
        elif t in ("pen", "mosaic"):
            if t == "mosaic":
                self._get_mosaic()
            self._current = Annotation(
                kind=str(t),
                color=self.color,
                width=3.0,
                points=[(float(pos.x()), float(pos.y()))],
            )
        self._drag_mode = "draw"

    def mouseMoveEvent(self, event) -> None:
        pos = event.pos()
        self._cursor_pos = pos
        if self._drag_mode is None:
            self._update_cursor(pos)
            return
        if self._drag_mode == "select":
            x1, y1 = self._drag_origin.x(), self._drag_origin.y()
            x2 = max(0, min(pos.x(), self.width() - 1))
            y2 = max(0, min(pos.y(), self.height() - 1))
            self.sel = QRect(QPoint(x1, y1), QPoint(x2, y2)).normalized()
        elif self._drag_mode == "resize":
            self._resize_sel(pos)
        elif self._drag_mode == "move" and self._orig_sel is not None:
            delta = pos - self._drag_origin
            r = self._orig_sel.translated(delta)
            nl = max(0, min(r.left(), self.width() - r.width()))
            nt = max(0, min(r.top(), self.height() - r.height()))
            self.sel = QRect(nl, nt, r.width(), r.height())
        elif self._drag_mode == "draw" and self._current is not None:
            a = self._current
            if a.kind in ("rect", "ellipse", "arrow"):
                a.x2, a.y2 = float(pos.x()), float(pos.y())
            else:
                last = a.points[-1]
                if abs(pos.x() - last[0]) >= 2 or abs(pos.y() - last[1]) >= 2:
                    a.points.append((float(pos.x()), float(pos.y())))
        self.update()

    def _resize_sel(self, pos: QPoint) -> None:
        if self._orig_sel is None:
            return
        r = self._orig_sel
        left, top = r.left(), r.top()
        right, bottom = r.left() + r.width() - 1, r.top() + r.height() - 1
        h = self._drag_handle
        if "l" in h:
            left = pos.x()
        if "r" in h:
            right = pos.x()
        if "t" in h:
            top = pos.y()
        if "b" in h:
            bottom = pos.y()
        left = max(0, min(left, self.width() - 1))
        right = max(0, min(right, self.width() - 1))
        top = max(0, min(top, self.height() - 1))
        bottom = max(0, min(bottom, self.height() - 1))
        x = min(left, right)
        y = min(top, bottom)
        self.sel = QRect(x, y, max(1, abs(right - left) + 1), max(1, abs(bottom - top) + 1))

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        pos = event.pos()
        mode = self._drag_mode
        if mode == "select":
            self._drag_mode = None
            if self.sel is None or self.sel.width() < 4 or self.sel.height() < 4:
                self.sel = None
                self.annotations.clear()
            self._update_cursor(pos)
        elif mode == "draw" and self._current is not None:
            a = self._current
            self._current = None
            self._drag_mode = None
            ok = True
            if a.kind in ("rect", "ellipse"):
                ok = abs(a.x2 - a.x1) >= 3 and abs(a.y2 - a.y1) >= 3
            elif a.kind == "arrow":
                ok = math.hypot(a.x2 - a.x1, a.y2 - a.y1) >= 5
            elif a.kind in ("pen", "mosaic"):
                ok = bool(a.points)
            if ok:
                self.annotations.append(a)
            self._update_cursor(pos)
        elif mode in ("resize", "move"):
            self._drag_mode = None
            self._orig_sel = None
            self._update_cursor(pos)
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        if (
            event.button() == Qt.LeftButton
            and self.sel is not None
            and self.sel.contains(event.pos())
            and self.tool is None
            and self._text_edit is None
        ):
            self._do_copy()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()
        if key == Qt.Key_Escape:
            if self._drag_mode is not None:
                self._cancel_drag()
            else:
                self.cancel()
            return
        if key in (Qt.Key_Return, Qt.Key_Enter):
            if self.sel is not None and self.sel.width() >= 2 and self.sel.height() >= 2:
                self._do_copy()
            return
        if key == Qt.Key_C and (mods & Qt.ControlModifier):
            if self.sel is not None:
                self._do_copy()
            return
        if key == Qt.Key_S and (mods & Qt.ControlModifier):
            if self.sel is not None:
                self._do_save()
            return
        if key == Qt.Key_Z and (mods & Qt.ControlModifier):
            self._undo()
            return
        super().keyPressEvent(event)

    # --------------------------------------------------------------- painting
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        w_canv, h_canv = self.width(), self.height()
        p.drawImage(QRect(0, 0, w_canv, h_canv), self.bg)

        dim = QColor(0, 0, 0, 110)
        sel = self.sel
        has_sel = sel is not None and sel.width() > 1 and sel.height() > 1
        if has_sel:
            assert sel is not None
            p.fillRect(QRect(0, 0, w_canv, sel.top()), dim)
            p.fillRect(QRect(0, sel.top() + sel.height(), w_canv, h_canv - sel.top() - sel.height()), dim)
            p.fillRect(QRect(0, sel.top(), sel.left(), sel.height()), dim)
            p.fillRect(QRect(sel.left() + sel.width(), sel.top(), w_canv - sel.left() - sel.width(), sel.height()), dim)
        else:
            p.fillRect(0, 0, w_canv, h_canv, dim)

        anns: list[Annotation] = list(self.annotations)
        if self._current is not None:
            anns.append(self._current)
        if anns:
            p.save()
            if has_sel:
                assert sel is not None
                p.setClipRect(sel)
            paint_annotations(p, anns, self._get_mosaic(), float(w_canv), float(h_canv))
            p.restore()

        if has_sel:
            assert sel is not None
            self._paint_selection(p, sel)
            self._paint_toolbar(p)
        else:
            self._toolbar_bg = None
            self._toolbar_items = []

        if self._drag_mode in ("select", "resize", "move") and self._cursor_pos.x() >= 0:
            self._paint_magnifier(p)

        if not has_sel:
            self._paint_hint(p)
        p.end()

    def _paint_selection(self, p: QPainter, sel: QRect) -> None:
        w_canv, h_canv = self.width(), self.height()
        p.save()
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(QPen(ACCENT, 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawRect(sel.adjusted(0, 0, -1, -1))

        sx = self.bg.width() / max(1, w_canv)
        sy = self.bg.height() / max(1, h_canv)
        label = f"{int(round(sel.width() * sx))} × {int(round(sel.height() * sy))}"
        font = QFont()
        font.setPixelSize(12)
        p.setFont(font)
        fm = QFontMetrics(font)
        lw = fm.horizontalAdvance(label) + 12
        lh = 20
        lx = max(0, min(sel.left(), w_canv - lw))
        ly = sel.top() - lh - 4 if sel.top() >= lh + 4 else sel.top() + 4
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 165))
        p.drawRoundedRect(QRectF(lx, ly, lw, lh), 4, 4)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(lx, ly, lw, lh), int(Qt.AlignCenter), label)

        for pt in self._handle_points(sel).values():
            hr = QRectF(pt.x() - 4, pt.y() - 4, 8, 8)
            p.setPen(QPen(ACCENT, 1.2))
            p.setBrush(QColor("#ffffff"))
            p.drawRect(hr)
        p.restore()

    def _paint_toolbar(self, p: QPainter) -> None:
        if self.sel is None or self.sel.width() < 4 or self.sel.height() < 4:
            self._toolbar_bg = None
            self._toolbar_items = []
            return
        bg, items = self._toolbar_layout()
        self._toolbar_bg = bg
        self._toolbar_items = items
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(43, 43, 46, 242))
        p.drawRoundedRect(QRectF(bg), 8, 8)

        has_undo = bool(self.annotations) or self._current is not None
        for kind, val, r in items:
            if kind == "sep":
                p.setPen(QPen(QColor(255, 255, 255, 45), 1))
                p.drawLine(r.center().x(), r.top() + 12, r.center().x(), r.bottom() - 12)
                continue
            if kind == "color":
                col = QColor(str(val))
                active = str(val).lower() == self.color.lower()
                cr = QRectF(r.center().x() - 7, r.center().y() - 7, 14, 14)
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawEllipse(cr)
                if active:
                    p.setPen(QPen(QColor("#ffffff"), 1.6))
                    p.setBrush(Qt.NoBrush)
                    p.drawEllipse(QRectF(r.center().x() - 9.5, r.center().y() - 9.5, 19, 19))
                continue

            active = kind == "tool" and self.tool == val
            disabled = kind == "action" and val == "undo" and not has_undo
            if active:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#0a84ff"))
                p.drawRoundedRect(QRectF(r.adjusted(1, 7, -1, -7)), 6, 6)

            text_col = QColor(255, 255, 255, 255)
            if disabled:
                text_col = QColor(255, 255, 255, 80)

            icon_name = str(val)
            if kind == "action" and val == "ok":
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#0a84ff"))
                p.drawEllipse(QRectF(r.center().x() - 13, r.center().y() - 13, 26, 26))
                text_col = QColor("#ffffff")
            icon_rect = QRectF(r.center().x() - 10, r.center().y() - 10, 20, 20)
            draw_icon(p, icon_name, icon_rect, text_col)
        p.restore()

    def _paint_magnifier(self, p: QPainter) -> None:
        w_canv, h_canv = self.width(), self.height()
        cur = self._cursor_pos
        zoom = 6
        box = 124
        half = box // 2
        x = cur.x() + 20
        y = cur.y() + 20
        if x + box + 8 > w_canv:
            x = cur.x() - 20 - box
        if y + box + 26 > h_canv:
            y = cur.y() - 20 - box - 26
        x = max(0, x)
        y = max(0, y)

        sx = self.bg.width() / max(1, w_canv)
        sy = self.bg.height() / max(1, h_canv)
        cx_bg = cur.x() * sx
        cy_bg = cur.y() * sy
        src_w = box / zoom * sx
        src_h = box / zoom * sy
        src = QRectF(cx_bg - src_w / 2.0, cy_bg - src_h / 2.0, src_w, src_h)
        target = QRectF(x, y, box, box)
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.fillRect(target, QColor("#000000"))
        p.drawImage(target, self.bg, src)

        px = max(0, min(self.bg.width() - 1, int(cx_bg)))
        py = max(0, min(self.bg.height() - 1, int(cy_bg)))
        col = self.bg.pixelColor(px, py)

        # highlight the center pixel block + cross lines
        block = zoom / max(1.0, sx)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(QPen(ACCENT, 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(x + half - block / 2.0, y + half - block / 2.0, block, block))
        p.setPen(QPen(QColor(24, 199, 242, 130), 1))
        p.drawLine(int(x + half), int(y), int(x + half), int(y + half - block / 2.0))
        p.drawLine(int(x + half), int(y + half + block / 2.0), int(x + half), int(y + box))
        p.drawLine(int(x), int(y + half), int(x + half - block / 2.0), int(y + half))
        p.drawLine(int(x + half + block / 2.0), int(y + half), int(x + box), int(y + half))
        p.setPen(QPen(ACCENT, 2))
        p.drawRect(target)

        info = f"#{col.red():02x}{col.green():02x}{col.blue():02x}  {px},{py}"
        font = QFont()
        font.setPixelSize(11)
        p.setFont(font)
        fm = QFontMetrics(font)
        iw = fm.horizontalAdvance(info) + 12
        ih = 20
        ix = max(0, min(x, w_canv - iw))
        iy = y + box + 4 if y + box + 4 + ih <= h_canv else y - 4 - ih
        p.fillRect(QRectF(ix, iy, iw, ih), QColor(20, 20, 20, 225))
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(ix, iy, iw, ih), int(Qt.AlignCenter), info)
        p.restore()

    def _paint_hint(self, p: QPainter) -> None:
        w_canv, h_canv = self.width(), self.height()
        text = "按住鼠标左键拖动选择区域 · Esc / 右键取消"
        font = QFont()
        font.setPixelSize(13)
        p.setFont(font)
        fm = QFontMetrics(font)
        tw = fm.horizontalAdvance(text) + 28
        th = 30
        x = (w_canv - tw) // 2
        y = 24 if h_canv > 80 else 4
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 20, 20, 210))
        p.drawRoundedRect(QRectF(x, y, tw, th), 15, 15)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(x, y, tw, th), int(Qt.AlignCenter), text)
        p.restore()

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PyQt5.QtCore import QEvent, QPoint, QPointF, QRect, QSize, Qt  # noqa: E402
from PyQt5.QtGui import QColor, QImage, QKeyEvent, QMouseEvent  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from snapmark.overlay import OverlayWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def make_image(w: int = 400, h: int = 300) -> QImage:
    img = QImage(w, h, QImage.Format_ARGB32)
    for y in range(0, h, 4):
        for x in range(0, w, 4):
            c = QColor((x * 5 + y * 3) % 256, (x * 2 + y * 7) % 256, (x * 11 + y) % 256)
            for yy in range(y, min(h, y + 4)):
                for xx in range(x, min(w, x + 4)):
                    img.setPixelColor(xx, yy, c)
    return img


def make_overlay() -> OverlayWindow:
    w = OverlayWindow(make_image(), QSize(400, 300), fullscreen=False)
    w.resize(400, 300)
    w.show()
    QApplication.processEvents()
    w.repaint()
    QApplication.processEvents()
    return w


def press(w, x, y):
    ev = QMouseEvent(QEvent.MouseButtonPress, QPointF(x, y), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(w, ev)


def move(w, x, y):
    ev = QMouseEvent(QEvent.MouseMove, QPointF(x, y), Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(w, ev)


def release(w, x, y):
    ev = QMouseEvent(QEvent.MouseButtonRelease, QPointF(x, y), Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
    QApplication.sendEvent(w, ev)


def key(w, k, mods=Qt.NoModifier):
    QApplication.sendEvent(w, QKeyEvent(QEvent.KeyPress, k, mods))


def drag(w, x1, y1, x2, y2):
    press(w, x1, y1)
    move(w, (x1 + x2) // 2, (y1 + y2) // 2)
    move(w, x2, y2)
    release(w, x2, y2)


def toolbar_item(w: OverlayWindow, kind: str, val):
    w.repaint()
    QApplication.processEvents()
    for k, v, r in w._toolbar_items:
        if k == kind and v == val:
            return r
    raise AssertionError(f"toolbar item not found: {kind}/{val}")


def click(w, x, y):
    press(w, x, y)
    release(w, x, y)


def test_select_and_toolbar(qapp):
    w = make_overlay()
    assert w.sel is None
    drag(w, 20, 30, 220, 180)
    assert w.sel == QRect(20, 30, 201, 151)
    r = toolbar_item(w, "tool", "rect")
    click(w, r.center().x(), r.center().y())
    assert w.tool == "rect"
    w.close()


def test_draw_rect_and_undo(qapp):
    w = make_overlay()
    drag(w, 20, 30, 220, 180)
    r = toolbar_item(w, "tool", "rect")
    click(w, r.center().x(), r.center().y())
    drag(w, 50, 60, 150, 120)
    assert len(w.annotations) == 1
    assert w.annotations[0].kind == "rect"
    assert (w.annotations[0].x1, w.annotations[0].y1) == (50.0, 60.0)
    assert (w.annotations[0].x2, w.annotations[0].y2) == (150.0, 120.0)
    key(w, Qt.Key_Z, Qt.ControlModifier)
    assert len(w.annotations) == 0
    w.close()


def test_ellipse_pen_mosaic_and_color(qapp):
    w = make_overlay()
    drag(w, 20, 30, 220, 180)

    r = toolbar_item(w, "color", "#34c759")
    click(w, r.center().x(), r.center().y())
    assert w.color == "#34c759"

    r = toolbar_item(w, "tool", "ellipse")
    click(w, r.center().x(), r.center().y())
    drag(w, 40, 50, 140, 110)
    assert w.annotations[-1].kind == "ellipse"
    assert w.annotations[-1].color == "#34c759"

    r = toolbar_item(w, "tool", "pen")
    click(w, r.center().x(), r.center().y())
    press(w, 60, 70)
    move(w, 80, 90)
    move(w, 100, 75)
    release(w, 100, 75)
    assert w.annotations[-1].kind == "pen"
    assert len(w.annotations[-1].points) >= 2

    r = toolbar_item(w, "tool", "mosaic")
    click(w, r.center().x(), r.center().y())
    press(w, 70, 100)
    move(w, 120, 100)
    release(w, 120, 100)
    assert w.annotations[-1].kind == "mosaic"
    assert w._mosaic is not None

    out = w._finalize()
    assert out is not None
    assert (out.width(), out.height()) == (201, 151)
    w.close()


def test_text_tool_creates_annotation(qapp):
    w = make_overlay()
    drag(w, 20, 30, 220, 180)
    r = toolbar_item(w, "tool", "text")
    click(w, r.center().x(), r.center().y())
    press(w, 60, 80)
    release(w, 60, 80)
    edit = w._text_edit
    assert edit is not None
    edit.setText("你好 SnapMark")
    QApplication.sendEvent(edit, QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
    QApplication.processEvents()
    assert w._text_edit is None
    assert len(w.annotations) == 1
    assert w.annotations[0].kind == "text"
    assert w.annotations[0].text == "你好 SnapMark"
    w.close()


def test_resize_move_and_new_selection(qapp):
    w = make_overlay()
    drag(w, 20, 30, 220, 180)
    assert w.sel == QRect(20, 30, 201, 151)
    # drag bottom-right handle
    drag(w, 220, 180, 280, 230)
    assert w.sel == QRect(20, 30, 261, 201)
    # move inside (tool is None)
    drag(w, 100, 100, 110, 100)
    assert w.sel == QRect(30, 30, 261, 201)
    # drag outside -> brand new selection, annotations reset
    drag(w, 380, 10, 300, 60)
    assert w.sel == QRect(300, 10, 81, 51)
    assert w.annotations == []
    w.close()


def test_esc_cancels_and_right_click_cancels(qapp):
    w = make_overlay()
    drag(w, 20, 30, 220, 180)
    assert w._finished is False
    key(w, Qt.Key_Escape)
    assert w._finished is True
    assert w._result == "cancel"

    w2 = make_overlay()
    ev = QMouseEvent(
        QEvent.MouseButtonPress,
        QPointF(100, 100),
        Qt.RightButton,
        Qt.RightButton,
        Qt.NoModifier,
    )
    QApplication.sendEvent(w2, ev)
    assert w2._finished is True
    assert w2._result == "cancel"


def test_save_writes_png(qapp, tmp_path, monkeypatch):
    import snapmark.overlay as overlay_mod

    class FakeDialog:
        DontUseNativeDialog = 0

        @staticmethod
        def getSaveFileName(*args, **kwargs):
            return str(tmp_path / "saved_shot"), "PNG 图片 (*.png)"

    monkeypatch.setattr(overlay_mod, "QFileDialog", FakeDialog)
    w = make_overlay()
    drag(w, 20, 30, 220, 180)
    r = toolbar_item(w, "action", "save")
    click(w, r.center().x(), r.center().y())
    out = tmp_path / "saved_shot.png"
    assert out.exists()
    assert w._saved_path == str(out)
    assert w._result == "save"
    img = QImage(str(out))
    assert (img.width(), img.height()) == (201, 151)


def test_confirm_with_enter_sets_result(qapp):
    from PyQt5.QtTest import QTest

    w = make_overlay()
    drag(w, 20, 30, 220, 180)
    key(w, Qt.Key_Return)
    assert w._result == "copy"
    QTest.qWait(400)
    assert w._finished is True

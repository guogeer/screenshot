"""Screen capture orchestration: portal first, permission helper, X11 fallback."""

from __future__ import annotations

import os

from PyQt5.QtCore import QRect, QSize, Qt
from PyQt5.QtGui import QCursor, QGuiApplication, QImage
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel, QWidget

from .portal import portal_screenshot


class _PermissionWindow(QWidget):
    """Small focused window shown on first run so the system dialog can associate."""

    def __init__(self) -> None:
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("SnapMark 截图授权")
        self.resize(430, 150)
        self.setStyleSheet("background:#1f2023; color:#ffffff; font-size:15px;")
        label = QLabel(
            "首次使用 SnapMark 需要系统截图权限。\n请在随后弹出的系统对话框中点击“允许”。",
            self,
        )
        label.setGeometry(20, 22, 390, 106)
        label.setWordWrap(True)
        scr = QGuiApplication.primaryScreen()
        if scr is not None:
            g = scr.geometry()
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)

    def parent_handle(self) -> str:
        return f"x11:{int(self.winId()):x}"


def _load_and_cleanup(path: str) -> QImage | None:
    img = QImage(path)
    try:
        os.unlink(path)
    except OSError:
        pass
    return None if img.isNull() else img


def capture_screen(app: QApplication, timeout: float = 8.0) -> QImage | None:
    code, path = portal_screenshot("", timeout=timeout)
    if code == 0 and path:
        img = _load_and_cleanup(path)
        if img is not None:
            return img

    # First run (or permission reset): bring up a focused window so the system
    # access dialog can be associated, then retry the portal request.
    win = _PermissionWindow()
    win.show()
    win.raise_()
    win.activateWindow()
    for _ in range(4):
        app.processEvents()
        QTest.qWait(120)
    parent = win.parent_handle() if app.platformName() == "xcb" else ""
    code, path = portal_screenshot(parent, timeout=60.0)
    win.close()
    app.processEvents()
    if code == 0 and path:
        img = _load_and_cleanup(path)
        if img is not None:
            return img

    # Plain X11 session without a working portal: grab the root window.
    if os.environ.get("XDG_SESSION_TYPE") == "x11" or not os.environ.get("WAYLAND_DISPLAY"):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is not None:
            pix = screen.grabWindow(0)
            if not pix.isNull():
                return pix.toImage()
    return None


def crop_for_screen(img: QImage, screen) -> tuple[QImage, QSize]:
    """Map the portal screenshot to the active screen (best effort for multi-monitor)."""
    if screen is None:
        return img, img.size()
    geo = screen.geometry()
    screens = QGuiApplication.screens()
    if len(screens) <= 1:
        return img, geo.size()
    virtual = QRect()
    for s in screens:
        virtual = virtual.united(s.geometry())
    if virtual.width() <= 0 or virtual.height() <= 0:
        return img, geo.size()
    sx = img.width() / virtual.width()
    sy = img.height() / virtual.height()
    px = int(round((geo.x() - virtual.x()) * sx))
    py = int(round((geo.y() - virtual.y()) * sy))
    pw = int(round(geo.width() * sx))
    ph = int(round(geo.height() * sy))
    crop = img.copy(px, py, pw, ph)
    if crop.isNull():
        return img, geo.size()
    return crop, geo.size()

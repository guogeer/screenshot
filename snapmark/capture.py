"""Screen capture orchestration: portal first, permission helper, X11 fallback."""

from __future__ import annotations

import os
import re

from PyQt5.QtCore import QEventLoop, QRect, QSize, Qt
from PyQt5.QtGui import QCursor, QGuiApplication, QImage
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from .portal import portal_screenshot, reset_screenshot_permission, screenshot_permission

_SCOPE_RE = re.compile(r"^app-(?:[A-Za-z0-9]+-)?(.+?)(?:-[A-Za-z0-9]*)(?:\.scope|\.slice)$")
_SERVICE_RE = re.compile(
    r"^app-(?:[A-Za-z0-9]+-)?(.+?)(?:@[A-Za-z0-9]*|-autostart)?\.service$"
)
_ESCAPE_RE = re.compile(r"\\x([0-9A-Fa-f]{2})")


def app_id_from_unit(unit: str) -> str:
    """Derive the portal host app id from a systemd unit name like xdg-desktop-portal."""
    match = _SCOPE_RE.match(unit) or _SERVICE_RE.match(unit)
    if not match:
        return ""
    return _ESCAPE_RE.sub(lambda m: chr(int(m.group(1), 16)), match.group(1))


def _desktop_entry_exists(app_id: str) -> bool:
    try:
        from gi.repository import GioUnix
        info_cls = GioUnix.DesktopAppInfo
    except (ImportError, ValueError):
        from gi.repository import Gio
        info_cls = Gio.DesktopAppInfo
    try:
        return info_cls.new(f"{app_id}.desktop") is not None
    except TypeError:
        return False


def current_app_id() -> str:
    unit = ""
    try:
        with open("/proc/self/cgroup", encoding="utf-8") as fh:
            cgroup = fh.read()
    except OSError:
        return ""
    for line in cgroup.splitlines():
        name = line.rsplit("/", 1)[-1]
        if name.startswith("app-"):
            unit = name
            break
    app_id = app_id_from_unit(unit)
    # The portal falls back to the anonymous "" app id when no desktop entry
    # with that name is installed, so mirror that check here.
    if not app_id or not _desktop_entry_exists(app_id):
        return ""
    return app_id


class _PermissionWindow(QWidget):
    """Guidance window kept on screen while requesting the screenshot permission."""

    WAITING_TEXT = "首次使用 SnapMark 需要系统截图权限。\n请在随后弹出的系统对话框中点击“允许”。"
    FAILED_TEXT = (
        "未获得截图权限：系统未弹出授权框，或刚才没有点击“允许”。\n"
        "点击“重新请求授权”可再次弹出系统授权对话框。"
    )

    def __init__(self) -> None:
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("SnapMark 截图授权")
        self.resize(460, 204)
        self.setStyleSheet(
            "background:#1f2023; color:#ffffff; font-size:15px;"
            "QPushButton { background:#3a3d42; color:#ffffff; border:1px solid #555a62;"
            " border-radius:4px; padding:6px 14px; font-size:14px; }"
            "QPushButton:hover { background:#4a4e56; }"
        )
        self._label = QLabel(self.WAITING_TEXT, self)
        self._label.setGeometry(20, 20, 420, 112)
        self._label.setWordWrap(True)
        self._retry = QPushButton("重新请求授权", self)
        self._retry.setGeometry(290, 152, 150, 36)
        self._retry.clicked.connect(lambda: self._choose("retry"))
        self._cancel = QPushButton("取消", self)
        self._cancel.setGeometry(208, 152, 72, 36)
        self._cancel.clicked.connect(lambda: self._choose("cancel"))
        self._set_failed(False)
        self._loop: QEventLoop | None = None
        self._decision = ""
        scr = QGuiApplication.primaryScreen()
        if scr is not None:
            g = scr.geometry()
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)

    def parent_handle(self) -> str:
        return f"x11:{int(self.winId()):x}"

    def _set_failed(self, failed: bool) -> None:
        self._label.setText(self.FAILED_TEXT if failed else self.WAITING_TEXT)
        self._retry.setVisible(failed)
        self._cancel.setVisible(failed)
        if failed:
            self._retry.setDefault(True)
            self._retry.setFocus()

    def show_waiting(self) -> None:
        self._set_failed(False)

    def show_failed(self) -> None:
        self._set_failed(True)

    def wait_decision(self) -> str:
        self._decision = ""
        self._loop = QEventLoop(self)
        self._loop.exec_()
        self._loop = None
        return self._decision or "cancel"

    def _choose(self, decision: str) -> None:
        self._decision = decision
        if self._loop is not None:
            self._loop.quit()

    def closeEvent(self, event) -> None:
        self._choose("cancel")
        super().closeEvent(event)


def _load_and_cleanup(path: str) -> QImage | None:
    img = QImage(path)
    try:
        os.unlink(path)
    except OSError:
        pass
    return None if img.isNull() else img


def _pump(app: QApplication, rounds: int = 4) -> None:
    for _ in range(rounds):
        app.processEvents()
        QTest.qWait(120)


def _request_permission(app: QApplication, win: _PermissionWindow, app_id: str) -> QImage | None:
    parent = win.parent_handle() if app.platformName() == "xcb" else ""
    while True:
        if screenshot_permission(app_id) == "no":
            # The portal remembers a denial (including a dismissed dialog) and
            # then fails instantly without prompting; clear it so it asks again.
            reset_screenshot_permission(app_id)
        code, path = portal_screenshot(parent, timeout=60.0)
        if code == 0 and path:
            img = _load_and_cleanup(path)
            if img is not None:
                return img
        win.show_failed()
        if win.wait_decision() != "retry":
            return None
        win.show_waiting()
        win.show()
        win.raise_()
        win.activateWindow()
        _pump(app, rounds=2)


def capture_screen(app: QApplication, timeout: float = 8.0) -> QImage | None:
    app_id = current_app_id()
    if screenshot_permission(app_id) == "yes":
        code, path = portal_screenshot("", timeout=timeout)
        if code == 0 and path:
            img = _load_and_cleanup(path)
            if img is not None:
                return img

    # First run, or a previously denied/dismissed prompt: show a focused guidance
    # window first so the user knows why the system dialog is about to appear,
    # and so the dialog can be associated with an app window.
    win = _PermissionWindow()
    win.show()
    win.raise_()
    win.activateWindow()
    _pump(app)
    img = _request_permission(app, win, app_id)
    win.close()
    app.processEvents()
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

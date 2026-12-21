"""Command line entry point."""

from __future__ import annotations

import argparse
import os
import shutil
import sys

from . import __version__


def _ensure_app_scope() -> None:
    """Re-exec inside an ``app-gnome-snapmark-*.scope`` so the portal sees app id ``snapmark``."""
    if os.environ.get("SNAPMARK_NO_SCOPE") == "1":
        return
    try:
        with open("/proc/self/cgroup", encoding="utf-8") as fh:
            cgroup = fh.read()
    except OSError:
        return
    if "app-gnome-snapmark-" in cgroup:
        return
    if not shutil.which("systemd-run") or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paths = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    if root not in paths:
        paths.insert(0, root)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(paths)
    env["SNAPMARK_NO_SCOPE"] = "1"
    unit = f"app-gnome-snapmark-{os.getpid()}"
    os.execvpe(
        "systemd-run",
        [
            "systemd-run",
            "--user",
            "--scope",
            "--quiet",
            "--unit",
            unit,
            sys.executable,
            "-m",
            "snapmark",
            *sys.argv[1:],
        ],
        env,
    )


def _new_application():
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    from PyQt5.QtWidgets import QApplication

    QApplication.setApplicationName("snapmark")
    QApplication.setApplicationDisplayName("SnapMark")
    app = QApplication(sys.argv[:1])
    app.setDesktopFileName("snapmark")
    return app


def _run_capture() -> int:
    from PyQt5.QtGui import QCursor, QGuiApplication

    app = _new_application()
    from .capture import capture_screen, crop_for_screen
    from .overlay import OverlayWindow

    img = capture_screen(app)
    if img is None:
        print("snapmark: 截图失败（未获得截图权限或系统截图服务不可用）", file=sys.stderr)
        return 1
    screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    shot, logical = crop_for_screen(img, screen)
    overlay = OverlayWindow(
        shot,
        logical,
        fullscreen=True,
        screen_geometry=screen.geometry() if screen is not None else None,
    )
    overlay.run()
    return 0


def _run_image_mode(path: str) -> int:
    from PyQt5.QtCore import QSize
    from PyQt5.QtGui import QGuiApplication, QImage

    app = _new_application()
    from .overlay import OverlayWindow

    img = QImage(path)
    if img.isNull():
        print(f"snapmark: 无法打开图片 {path}", file=sys.stderr)
        return 1
    max_w, max_h = 1600, 900
    scr = QGuiApplication.primaryScreen()
    if scr is not None:
        g = scr.geometry()
        max_w = int(g.width() * 0.9)
        max_h = int(g.height() * 0.85)
    scale = min(1.0, max_w / img.width(), max_h / img.height())
    logical = QSize(max(1, round(img.width() * scale)), max(1, round(img.height() * scale)))
    overlay = OverlayWindow(img, logical, fullscreen=False)
    overlay.run()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="snapmark",
        description="轻量截图与标注工具（GNOME Wayland portal / X11）",
    )
    parser.add_argument("--image", metavar="PATH", help="在已有图片上进入标注界面")
    parser.add_argument("--install", action="store_true", help="安装桌面入口并绑定 GNOME 快捷键")
    parser.add_argument("--uninstall", action="store_true", help="移除桌面入口与快捷键")
    parser.add_argument("--shortcut", default="<Alt>a", help="安装使用的快捷键，默认 <Alt>a")
    parser.add_argument("--version", action="version", version=f"snapmark {__version__}")
    args = parser.parse_args(argv)

    if args.install or args.uninstall:
        from . import desktop

        return desktop.install(args.shortcut) if args.install else desktop.uninstall()
    if args.image:
        return _run_image_mode(args.image)
    _ensure_app_scope()
    return _run_capture()

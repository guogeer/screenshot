"""Desktop entry and GNOME custom shortcut installation."""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
from pathlib import Path

APP_ID = "snapmark"
SHORTCUT_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/snapmark/"
MEDIA_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def launcher_path() -> Path:
    return project_root() / "bin" / "snapmark"


def desktop_file_path() -> Path:
    data_home = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return data_home / "applications" / f"{APP_ID}.desktop"


def _write_desktop_file() -> Path:
    path = desktop_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=SnapMark 截图\n"
        "Comment=轻量截图与标注工具\n"
        f"Exec={launcher_path()}\n"
        "Icon=applets-screenshooter\n"
        "Terminal=false\n"
        "Categories=Utility;Graphics;\n"
        "StartupNotify=false\n"
        f"StartupWMClass={APP_ID}\n"
    )
    path.write_text(content, encoding="utf-8")
    return path


def _run_gsettings(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gsettings", *args], capture_output=True, text=True, check=False)


def _get_str(schema: str, key: str) -> str:
    out = _run_gsettings("get", schema, key).stdout.strip()
    if len(out) >= 2 and out[0] == "'" and out[-1] == "'":
        return out[1:-1]
    return out


def _parse_list(raw: str) -> list[str]:
    try:
        value = ast.literal_eval(raw)
        if isinstance(value, list):
            return [str(item) for item in value]
    except (ValueError, SyntaxError):
        pass
    return []


def install(shortcut: str = "<Alt>a") -> int:
    desktop = _write_desktop_file()
    print(f"已写入桌面入口: {desktop}")
    if not shutil.which("gsettings"):
        print("未找到 gsettings，请手动在系统设置中绑定快捷键。")
        return 0

    current = _parse_list(_run_gsettings("get", MEDIA_KEYS, "custom-keybindings").stdout.strip())
    for path in current:
        if path == SHORTCUT_PATH:
            continue
        schema = f"{CUSTOM_SCHEMA}:{path}"
        binding = _get_str(schema, "binding")
        if binding and binding.lower() == shortcut.lower():
            name = _get_str(schema, "name")
            print(f"提示: 快捷键 {shortcut} 已被其他自定义快捷键占用（{name or path}）。")

    if SHORTCUT_PATH not in current:
        current.append(SHORTCUT_PATH)
        arr = ", ".join(f"'{p}'" for p in current)
        res = _run_gsettings("set", MEDIA_KEYS, "custom-keybindings", f"[{arr}]")
        if res.returncode != 0:
            print(f"写入快捷键列表失败: {res.stderr.strip()}")
            return 1

    reloc = f"{CUSTOM_SCHEMA}:{SHORTCUT_PATH}"
    for key, value in (
        ("name", "SnapMark 截图"),
        ("command", str(launcher_path())),
        ("binding", shortcut),
    ):
        res = _run_gsettings("set", reloc, key, value)
        if res.returncode != 0:
            print(f"设置快捷键 {key} 失败: {res.stderr.strip()}")
            return 1

    print(f"已绑定 GNOME 快捷键 {shortcut} -> {launcher_path()}")
    print("首次触发时系统会弹出一次截图授权，请点“允许”；之后即可静默截屏。")
    return 0


def uninstall() -> int:
    desktop = desktop_file_path()
    if desktop.exists():
        desktop.unlink()
        print(f"已移除桌面入口: {desktop}")
    if shutil.which("gsettings"):
        raw = _run_gsettings("get", MEDIA_KEYS, "custom-keybindings").stdout.strip()
        current = _parse_list(raw)
        if SHORTCUT_PATH in current:
            current = [p for p in current if p != SHORTCUT_PATH]
            arr = ", ".join(f"'{p}'" for p in current)
            _run_gsettings("set", MEDIA_KEYS, "custom-keybindings", f"[{arr}]")
        reloc = f"{CUSTOM_SCHEMA}:{SHORTCUT_PATH}"
        for key in ("name", "command", "binding"):
            _run_gsettings("reset", reloc, key)
        print(f"已移除 GNOME 快捷键 {SHORTCUT_PATH}")
    return 0

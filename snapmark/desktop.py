"""Desktop entry and GNOME custom shortcut installation."""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
from pathlib import Path

APP_ID = "snapmark"
SHORTCUT_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/snapmark/"
PRINT_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/snapmark-print/"
MEDIA_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
SHELL_KEYBINDINGS = "org.gnome.shell.keybindings"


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


def _is_print_key(binding: str) -> bool:
    return binding.strip().lower() in ("print", "printscreen")


def _set_custom_list(paths: list[str]) -> subprocess.CompletedProcess:
    arr = ", ".join(f"'{p}'" for p in paths)
    return _run_gsettings("set", MEDIA_KEYS, "custom-keybindings", f"[{arr}]")


def _write_custom_binding(path: str, name: str, command: str, binding: str) -> subprocess.CompletedProcess:
    reloc = f"{CUSTOM_SCHEMA}:{path}"
    for key, value in (("name", name), ("command", command), ("binding", binding)):
        res = _run_gsettings("set", reloc, key, value)
        if res.returncode != 0:
            return res
    return subprocess.CompletedProcess([], 0, "", "")


def install(shortcut: str = "<Alt>a") -> int:
    desktop = _write_desktop_file()
    print(f"已写入桌面入口: {desktop}")
    if not shutil.which("gsettings"):
        print("未找到 gsettings，请手动在系统设置中绑定快捷键。")
        return 0

    bindings: list[tuple[str, str, str]] = [(SHORTCUT_PATH, "SnapMark 截图", shortcut)]
    if not _is_print_key(shortcut):
        bindings.append((PRINT_PATH, "SnapMark 截图 (PrintScreen)", "Print"))
    own_paths = {path for path, _, _ in bindings}

    current = _parse_list(_run_gsettings("get", MEDIA_KEYS, "custom-keybindings").stdout.strip())
    for path in current:
        if path in own_paths:
            continue
        schema = f"{CUSTOM_SCHEMA}:{path}"
        binding = _get_str(schema, "binding")
        if binding and any(binding.lower() == b[2].lower() for b in bindings):
            name = _get_str(schema, "name")
            print(f"提示: 快捷键 {binding} 已被其他自定义快捷键占用（{name or path}）。")

    # Plain PrintScreen is bound to GNOME's built-in screenshot UI by default;
    # release it so the custom keybinding below can take over.
    shell_list = _parse_list(
        _run_gsettings("get", SHELL_KEYBINDINGS, "show-screenshot-ui").stdout.strip()
    )
    if any(_is_print_key(b) for b in shell_list):
        filtered = [b for b in shell_list if not _is_print_key(b)]
        arr = ", ".join(f"'{b}'" for b in filtered)
        res = _run_gsettings("set", SHELL_KEYBINDINGS, "show-screenshot-ui", f"[{arr}]")
        if res.returncode != 0:
            print(f"提示: 无法释放系统截图 UI 的 PrintScreen 绑定: {res.stderr.strip()}")
        else:
            print("已释放系统截图 UI 的 PrintScreen 快捷键")

    missing = [path for path, _, _ in bindings if path not in current]
    if missing:
        current.extend(missing)
        res = _set_custom_list(current)
        if res.returncode != 0:
            print(f"写入快捷键列表失败: {res.stderr.strip()}")
            return 1

    for path, name, binding in bindings:
        res = _write_custom_binding(path, name, str(launcher_path()), binding)
        if res.returncode != 0:
            print(f"设置快捷键 {binding} 失败: {res.stderr.strip()}")
            return 1

    labels = "、".join(binding for _, _, binding in bindings)
    print(f"已绑定 GNOME 快捷键 {labels} -> {launcher_path()}")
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
        own_paths = (SHORTCUT_PATH, PRINT_PATH)
        kept = [p for p in current if p not in own_paths]
        if len(kept) != len(current):
            _set_custom_list(kept)
        for path in own_paths:
            reloc = f"{CUSTOM_SCHEMA}:{path}"
            for key in ("name", "command", "binding"):
                _run_gsettings("reset", reloc, key)
        shell_list = _parse_list(
            _run_gsettings("get", SHELL_KEYBINDINGS, "show-screenshot-ui").stdout.strip()
        )
        if not shell_list:
            _run_gsettings("set", SHELL_KEYBINDINGS, "show-screenshot-ui", "['Print']")
        print("已移除 GNOME 快捷键")
    return 0

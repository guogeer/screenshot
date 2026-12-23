# SnapMark

轻量 Linux 截图与标注工具（GNOME Wayland / X11），复制到剪贴板的图片是标准 `image/png`，可直接粘贴进 Qoder、浏览器、聊天软件等。

## 功能

- 全局快捷键 `PrintScreen` 与 `Alt+A` 触发，先冻结全屏画面再框选区域
- 框选时显示放大镜（6× 像素取色/坐标）、选区尺寸、8 个拖拽手柄，可移动/调整选区
- 标注工具条：矩形、椭圆、箭头、画笔、马赛克、文字、撤销，7 种颜色
- `Enter` / `Ctrl+C` / 双击选区 / 点 ✓ 复制到剪贴板；`Ctrl+S` / 保存按钮存为 PNG；`Esc` / 右键取消
- 标注支持 `Ctrl+Z` 撤销；重新框选会清空已有标注
- 支持对已有图片进入标注界面：`snapmark --image path/to/pic.png`

## 运行环境

- Python 3 + PyQt5 + PyGObject（`gi`），Ubuntu 自带包即可：
  `python3-pyqt5`、`python3-gi`、`python3-gi-cairo`
- GNOME Wayland 通过 XDG Desktop Portal 截屏（`org.freedesktop.portal.Screenshot`）

## 安装快捷键

```bash
~/development/snapmark/bin/snapmark --install              # 绑定 PrintScreen 与 <Alt>a
~/development/snapmark/bin/snapmark --install --shortcut '<Super>a'
~/development/snapmark/bin/snapmark --uninstall            # 移除桌面入口与快捷键
```

安装会写入 `~/.local/share/applications/snapmark.desktop`，并在 GNOME 自定义快捷键中绑定 `PrintScreen` 与 `--shortcut`（默认 `<Alt>a`）两条快捷键；若 `PrintScreen` 被 GNOME 自带截图 UI 占用，会自动从 `org.gnome.shell.keybindings show-screenshot-ui` 中移除。命令行工具 `gsettings` 需可用。

## 使用

1. 按 `PrintScreen` 或 `Alt+A`（或执行 `~/development/snapmark/bin/snapmark`）：
   - 首次使用（或上次授权被拒绝/关闭）会先显示授权引导窗口，随后弹出系统授权对话框，点“允许”；之后静默截屏，约 0.5 秒出图
   - 若未获得权限（系统没弹框，或点了拒绝/关闭），引导窗口会保留并提供“重新请求授权 / 取消”按钮；点“重新请求授权”会再次弹出系统授权框
   - 进入全屏冻结画面，拖动鼠标框选区域，顶部提示条显示操作说明
2. 在选区内绘制标注（工具栏出现在选区下方，空间不足时在上方）
3. 按 `Enter` / `Ctrl+C` / 点 ✓ 复制，或 `Ctrl+S` / 点保存图标存 PNG；`Esc` / 右键取消

### 快捷键

| 按键 | 作用 |
| --- | --- |
| `Enter` / `Ctrl+C` / 双击选区 | 复制选区到剪贴板并退出 |
| `Ctrl+S` | 另存为 PNG |
| `Ctrl+Z` | 撤销上一步标注 |
| `Esc` | 取消当前拖拽/文字输入，否则取消截图 |
| 右键 | 取消文字输入/拖拽，否则取消截图 |

## 为什么能直接粘贴到 Qoder

部分应用在 Wayland/XWayland 下投递给 X11 剪贴板的可能是 BMP 字节（却声称 `image/png`），而 Qoder 发送时会校验真实 PNG/JPG/GIF/WebP 文件头。SnapMark 在 X11（xcb）下通过 Qt 写入剪贴板，`TARGETS` 中提供真实的 `image/png`（PNG 签名 `89 50 4e 47`），并在退出前等待 GNOME 剪贴板管理器接管，进程退出后剪贴板仍保留，Qoder 可直接粘贴。

## 工作原理

- **截屏**：`snapmark/portal.py` 调用 XDG portal `Screenshot`（非交互、静默），portal 把 PNG 暂存到 `~/Pictures/Screenshot-N.png`，读取后立即删除该临时文件。
- **应用身份**：`snapmark/cli.py` 启动时用 `systemd-run --user --scope --unit=app-gnome-snapmark-<pid>` 重新执行自身，使 portal 识别 app id 为 `snapmark`，从而复用已授予的截图权限；首次授权流程通过一个聚焦的小窗口 + `parent_window` 关联系统授权对话框。app id 需要当前 `XDG_DATA_HOME`（默认 `~/.local/share`）下存在 `applications/snapmark.desktop` 才生效，改过 `XDG_DATA_HOME` 后请重新执行一次 `--install`，否则 portal 会把 app id 视为空、权限记到匿名应用上。
- **权限恢复**：GNOME 权限库会把“拒绝/关闭授权对话框”记为永久 `no`，之后 portal 不再弹框而是直接失败。`snapmark/portal.py` 通过 `org.freedesktop.impl.portal.PermissionStore` 查询并删除该记录（`DeletePermission`），`snapmark/capture.py` 在每次重新请求前自动清掉 `no`，并在引导窗口提供“重新请求授权”重试；`capture.current_app_id()` 与 portal 使用相同的 cgroup/unit 规则推导 app id 并校验 desktop 文件。
- **标注界面**：`snapmark/overlay.py` 在 `QT_QPA_PLATFORM=xcb` 下显示无边框全屏置顶窗口，显示冻结截图；所有坐标用逻辑像素，导出时按背景图物理像素比例映射（兼容 HiDPI）。
- **渲染导出**：`snapmark/render.py` 按选区裁剪原图并绘制矢量标注/马赛克，输出真 PNG；`snapmark/icons.py` 用 QPainter 绘制工具条图标。
- **文字输入**：使用内嵌 `QLineEdit`，支持中文输入法、光标和 Backspace，`Enter` 确认、`Esc` 取消。

## 目录结构

```
snapmark/
  __init__.py      版本号
  __main__.py      python3 -m snapmark 入口
  cli.py           命令行参数、systemd scope 重启、截图/图片模式流程
  capture.py       portal 截屏 + 授权引导/重试 + app id 推导 + 多屏裁剪 + X11 回退
  portal.py        XDG Portal Screenshot DBus 客户端 + 截图权限库查询/清除
  overlay.py       全屏选区/标注界面（工具条、放大镜、文字输入、复制/保存/取消）
  render.py        裁剪 + 标注渲染 + 马赛克
  icons.py         工具条矢量图标
  model.py         Annotation 数据类
  desktop.py       .desktop 入口与 GNOME 自定义快捷键安装/卸载
bin/snapmark       启动脚本（设置 PYTHONPATH 并调用 python3 -m snapmark）
tests/             pytest 单元测试（offscreen）
pyproject.toml
```

## 测试

```bash
cd ~/development/snapmark
QT_QPA_PLATFORM=offscreen SNAPMARK_NO_SCOPE=1 python3 -m pytest -q
```

覆盖裁剪/像素映射、矩形/椭圆/箭头/画笔/文字渲染、马赛克、标注裁剪、选区拖拽/缩放/移动、工具条、文字输入、撤销、保存、复制与取消，以及 app id 推导与授权被拒后的重置/重试流程（portal 调用均用 monkeypatch 模拟）。

## 已知限制

- 依赖 GNOME 的 XDG Desktop Portal 截屏；非 GNOME / 无 portal 的纯 X11 会话会回退到 `screen.grabWindow(0)`（仅单屏可靠）。
- 多显示器为尽力而为裁剪出鼠标所在屏幕；混合缩放多屏未做逐屏缩放校正。
- 马赛克块大小固定 14 物理像素，缩放显示时块大小按比例变化。
- 终端/固定 Wayland 应用可能收不到 xcb 剪贴板，但 Qoder（Chromium）、浏览器、聊天软件经 XWayland / GNOME 剪贴板均可粘贴。

# AGENTS.md（SnapMark）

轻量 Linux 截图与标注工具：GNOME Wayland（XDG Desktop Portal）+ X11（Qt xcb）双路径，复制到剪贴板的是真 `image/png`，可直接粘贴进 Qoder 等应用。纯 Python 源文件与一个 bash 启动脚本，**不提交二进制文件**。

## 仓库信息

- 远端：`git@github.com:guogeer/screenshot.git`，分支 `main`
- **对象格式为 SHA-256**（GitHub 新建仓库时的选项）：本地仓库也是 `sha256`。重建仓库时必须用 `git init --object-format=sha256 -b main`，否则 push 会报 `receiving end does not support this repository's hash algorithm`
- 许可证：GPLv3（根目录 `LICENSE` 来自远端初始提交，保留不动）
- `bin/snapmark` 是 bash 启动脚本（设置 `PYTHONPATH` 后 `exec /usr/bin/python3 -m snapmark`），不是二进制

## 常用命令

```bash
cd ~/development/snapmark

# 单元测试（offscreen，不需要真实桌面）
QT_QPA_PLATFORM=offscreen SNAPMARK_NO_SCOPE=1 python3 -m pytest -q

# 运行（跳过 scope 以便直接调试界面时可加 SNAPMARK_NO_SCOPE=1）
./bin/snapmark                         # 截屏 → 选区/标注界面
./bin/snapmark --image path/to/pic.png # 对已有图片标注
./bin/snapmark --install               # 写桌面入口 + 绑定 PrintScreen 与 <Alt>a
./bin/snapmark --install --shortcut '<Super>a'
./bin/snapmark --uninstall
./bin/snapmark --version
```

依赖系统自带的 `python3-pyqt5`、`python3-gi`、`python3-gi-cairo`、`gsettings`、`systemd-run`，没有 venv/requirements。

## 目录与职责

| 文件 | 职责 |
| --- | --- |
| `snapmark/cli.py` | argparse 入口；`_ensure_app_scope()` 用 `systemd-run --user --scope --unit=app-gnome-snapmark-<pid>` 重启自身拿到 portal app id `snapmark`；`_run_capture()` / `_run_image_mode()` |
| `snapmark/capture.py` | `capture_screen()`：权限库记录为 `yes` 时直接静默 portal 截屏；否则弹出 `_PermissionWindow` 引导窗口（焦点窗口 + `parent_window="x11:<winId>"` + `modal`），`_request_permission()` 在请求前若权限为 `no` 先 `reset_screenshot_permission()` 清掉再请求，失败时窗口保留“重新请求授权 / 取消”按钮等待用户决定；`current_app_id()` 按 portal 规则从 `/proc/self/cgroup` 的 unit 名推导 app id 并校验 desktop 文件存在（否则返回 `""`）；`_load_and_cleanup()` 读后即删 `~/Pictures/Screenshot-N.png`；`crop_for_screen()` 多屏裁剪 |
| `snapmark/portal.py` | XDG Portal `org.freedesktop.portal.Screenshot.Screenshot` DBus 客户端（`handle_token` + `Request.Response` 信号 + 超时关闭）；`screenshot_permission(app_id)` / `reset_screenshot_permission(app_id)` 读写 `org.freedesktop.impl.portal.PermissionStore`（table/id 均为 `screenshot`，`GetPermission` / `DeletePermission`） |
| `snapmark/overlay.py` | 全屏冻结画面 overlay：选区拖拽/8 手柄缩放/移动、放大镜、尺寸标签、工具条、颜色、文字 `QLineEdit`、撤销、复制/保存/取消、键盘事件 |
| `snapmark/render.py` | `render_crop()` 按选区裁剪并绘制标注（rect/ellipse/arrow/pen/mosaic/text）；`make_mosaic()` 马赛克底图 |
| `snapmark/icons.py` | 工具条矢量图标（QPainter 绘制） |
| `snapmark/model.py` | `Annotation` 数据类（坐标均为逻辑像素） |
| `snapmark/desktop.py` | `.desktop` 文件与 GNOME `custom-keybindings` 的安装/卸载 |
| `bin/snapmark` | bash 启动包装 |
| `tests/` | pytest（offscreen）；`conftest.py` 提供全局 `QApplication` |

## 关键约束与坑

- **剪贴板必须为真 PNG**：`_do_copy()` 用 `QGuiApplication.clipboard().setImage(img)`，在 xcb 下 `TARGETS` 提供真 `image/png`（PNG 签名 `89504e47`）。背景：部分应用在 Wayland/XWayland 下投递的可能是 BMP 字节，Qoder 发送时会校验真实文件头并报 `CHAT_SESSION_ATTACHMENT_INVALID`，所以绝不能改成 QImage 以外的格式或改走文本剪贴板。
- **复制后延迟 300ms 再退出**：`_do_copy()` 先 `hide()`，`QTimer.singleShot(300, self._finish)`，给 GNOME 剪贴板管理器时间接管 X11 selection owner；同步 `app.quit()` 会导致进程退出后剪贴板丢失（已实测）。
- **portal 权限与 app id**：GNOME 只允许聚焦应用弹授权框，app id 从 cgroup scope 名 `app-gnome-snapmark-*` 推导为 `snapmark`，且要求当前 `XDG_DATA_HOME`（默认 `~/.local/share`）下存在 `applications/snapmark.desktop`，否则 portal 把 app id 视为空（按匿名应用记权限）。**`XDG_DATA_HOME` 被 `.profile` 等改过之后必须重新执行 `--install`**（desktop 文件按当前 `XDG_DATA_HOME` 写入），否则 `~/.local/share/applications/snapmark.desktop` 不可见、授权会落到匿名 `""` 名下。权限库在 `$XDG_DATA_HOME/flatpak/db/screenshot`，`snapmark=yes` 后静默截屏约 0.5s；GNOME 会把拒绝/关闭授权框记成永久 `no`，之后 portal 静默直接返回 code 2、不再弹框、无日志；`capture.py` 在重新请求前用 `PermissionStore.DeletePermission` 清掉 `no` 再请求，引导窗口保留“重新请求授权 / 取消”按钮（`PermissionStore` 查询/清除在 `portal.py`）。手动写 live 测试脚本时要放进 `systemd-run --user --scope --unit=app-gnome-snapmark-<数字>` 里；测试不要随意触发授权弹窗或改动该权限库。
- **清理临时截图**：portal 每次把截图写到 `~/Pictures/Screenshot-N.png`，`_load_and_cleanup()` 读取后 `os.unlink`，务必保持这一行为，避免污染用户图片目录。
- **坐标体系**：widget/选区/标注全部用逻辑像素；背景图 `self.bg` 是物理像素，绘制/裁剪时按 `sx = bg.width()/widget.width()`、`sy` 映射（HiDPI 兼容）。选区 QRect 宽高含端点（`QRect(QPoint, QPoint).normalized()`）。
- **裁剪与渲染**：`render_crop()` 先裁剪背景再 `painter.translate(-px0,-py0)` + `painter.scale(sx,sy)` 画标注；马赛克按笔画路径 clip 后叠加马赛克底图；标注在 overlay 与导出中绘制逻辑必须一致（`paint_annotations`）。
- **测试环境**：offscreen 测试必须已创建 `QApplication` 才能调用 `QFontDatabase`/`drawText`，否则段错误；`tests/conftest.py` 已用 session 级 autouse fixture 提供。
- **保存路径**：`_do_save()` 用非原生 `QFileDialog`（`DontUseNativeDialog`），默认 `~/Pictures/snapmark_YYYYmmdd_HHMMSS.png`，自动补 `.png` 后缀。
- **不提交二进制/产物**：`.gitignore` 已忽略 `__pycache__`、`*.pyc`、缓存、构建产物、`*.so/*.bin/*.whl/*.zip` 等二进制与 `Screenshot-*.png`、`snapmark_*.png` 运行产物。新增文档配图等确实需要入库的二进制须先与维护者确认。
- **系统副作用**：`--install` / `--uninstall` 会修改 `~/.local/share/applications/snapmark.desktop`、GNOME `org.gnome.settings-daemon.plugins.media-keys custom-keybindings`（`snapmark/` 绑定 `--shortcut`，`snapmark-print/` 绑定 `Print`），并可能从 `org.gnome.shell.keybindings show-screenshot-ui` 中移除 `Print` 以让出 PrintScreen 键；验证时不要留下测试进程/窗口，不要改动其他应用的自定义快捷键。
- **git 提交**：提交信息用 Conventional Commits 中文 subject（如 `feat: ...`、`docs: ...`）；不要 `--no-verify`，不要 force push；远端已配置 `origin`，收尾时按 `auto-commit-push` 技能提交并推送。

## 验证方式

1. 改动代码后必跑：`QT_QPA_PLATFORM=offscreen SNAPMARK_NO_SCOPE=1 python3 -m pytest -q`（当前 18 个用例，含 `tests/test_capture.py` 的 app id 推导与授权重置/重试流程，portal 调用用 monkeypatch 模拟）。
2. 涉及 overlay/portal/剪贴板的改动，除单测外应在真实桌面用 `systemd-run --user --scope --unit=app-gnome-snapmark-<数字>` 跑一遍：portal 截屏 → 显示 overlay → 合成 `QMouseEvent`/`QKeyEvent` 完成选区、绘制、复制 → 用 `GDK_BACKEND=x11` 的 Gtk3 脚本读 `CLIPBOARD` 的 `TARGETS` 与 `image/png` 字节，确认 PNG 签名、尺寸和像素与 `_finalize()` 输出一致，且进程退出后仍在。
3. 临时验证脚本与输出放 `/tmp` 并在结束后清理；不要留下测试产生的 `~/Pictures/Screenshot-*.png` 或后台窗口进程。

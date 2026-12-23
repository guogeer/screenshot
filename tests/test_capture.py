from PyQt5.QtGui import QImage

import snapmark.capture as capture


def test_app_id_from_unit():
    assert capture.app_id_from_unit("app-gnome-snapmark-12345.scope") == "snapmark"
    assert capture.app_id_from_unit("app-snapmark-12345.scope") == "snapmark"
    assert (
        capture.app_id_from_unit("app-gnome-org.gnome.Nautilus-42.scope")
        == "org.gnome.Nautilus"
    )
    assert capture.app_id_from_unit("app-gnome-snapmark-12345.slice") == "snapmark"
    assert capture.app_id_from_unit("app-org.gnome.Terminal@1234.service") == "org.gnome.Terminal"
    assert (
        capture.app_id_from_unit(
            "app-gnome-org.gnome.Evolution\\x2dalarm\\x2dnotify-2437.scope"
        )
        == "org.gnome.Evolution-alarm-notify"
    )
    assert capture.app_id_from_unit("session-3.scope") == ""


def test_capture_silent_when_permission_granted(qapp, tmp_path, monkeypatch):
    shot_path = tmp_path / "shot.png"
    img = QImage(40, 30, QImage.Format_RGB32)
    img.fill(0x336699)
    assert img.save(str(shot_path))

    monkeypatch.setattr(capture, "current_app_id", lambda: "snapmark")
    monkeypatch.setattr(capture, "screenshot_permission", lambda app_id: "yes")
    monkeypatch.setattr(capture, "portal_screenshot", lambda parent="", timeout=8.0: (0, str(shot_path)))

    result = capture.capture_screen(qapp)
    assert result is not None and result.width() == 40
    assert not shot_path.exists()


def test_denied_permission_is_reset_and_retried(qapp, tmp_path, monkeypatch):
    shot_path = tmp_path / "shot.png"
    img = QImage(40, 30, QImage.Format_RGB32)
    img.fill(0x336699)
    assert img.save(str(shot_path))

    store = {"snapmark": "no"}
    events: list[str] = []

    def fake_reset(app_id):
        events.append(f"reset:{app_id}")
        store.pop(app_id, None)
        return True

    def fake_portal(parent_window, timeout=8.0):
        events.append("portal")
        if store.get("snapmark") == "no":
            return 2, None
        store["snapmark"] = "yes"
        return 0, str(shot_path)

    monkeypatch.setattr(capture, "screenshot_permission", lambda app_id: store.get(app_id))
    monkeypatch.setattr(capture, "reset_screenshot_permission", fake_reset)
    monkeypatch.setattr(capture, "portal_screenshot", fake_portal)

    win = capture._PermissionWindow()
    win.show()
    result = capture._request_permission(qapp, win, "snapmark")
    win.close()

    assert result is not None and result.height() == 30
    assert events == ["reset:snapmark", "portal"]
    assert store == {"snapmark": "yes"}
    assert not shot_path.exists()


def test_failed_request_shows_guidance_and_allows_retry(qapp, monkeypatch):
    store = {"snapmark": "no"}
    calls: list[str] = []
    resets: list[str] = []

    def fake_reset(app_id):
        resets.append(app_id)
        store.pop(app_id, None)
        return True

    def fake_portal(parent_window, timeout=8.0):
        calls.append(parent_window)
        store["snapmark"] = "no"
        return 2, None

    monkeypatch.setattr(capture, "screenshot_permission", lambda app_id: store.get(app_id))
    monkeypatch.setattr(capture, "reset_screenshot_permission", fake_reset)
    monkeypatch.setattr(capture, "portal_screenshot", fake_portal)

    win = capture._PermissionWindow()
    win.show()
    decisions = iter(["retry", "cancel"])
    monkeypatch.setattr(win, "wait_decision", lambda: next(decisions))

    result = capture._request_permission(qapp, win, "snapmark")
    assert result is None
    assert len(calls) == 2
    assert resets == ["snapmark", "snapmark"]
    assert win._label.text() == win.FAILED_TEXT
    assert win._retry.isVisible() and win._cancel.isVisible()
    win.close()

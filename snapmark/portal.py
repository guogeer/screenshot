"""XDG Desktop Portal screenshot client (GNOME Wayland)."""

from __future__ import annotations

import os
import time

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

PORTAL_BUS = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
PERMISSION_STORE_BUS = "org.freedesktop.impl.portal.PermissionStore"
PERMISSION_STORE_PATH = "/org/freedesktop/impl/portal/PermissionStore"
PERMISSION_STORE_IFACE = "org.freedesktop.impl.portal.PermissionStore"
SCREENSHOT_PERMISSION_TABLE = "screenshot"
SCREENSHOT_PERMISSION_ID = "screenshot"


def screenshot_permission(app_id: str) -> str | None:
    """Return the permission store verdict for ``app_id`` ('yes'/'no'/'ask'), or None."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        reply = bus.call_sync(
            PERMISSION_STORE_BUS,
            PERMISSION_STORE_PATH,
            PERMISSION_STORE_IFACE,
            "GetPermission",
            GLib.Variant(
                "(sss)",
                (SCREENSHOT_PERMISSION_TABLE, SCREENSHOT_PERMISSION_ID, app_id),
            ),
            GLib.VariantType.new("(as)"),
            0,
            1500,
            None,
        )
    except GLib.Error:
        return None
    permissions = reply.unpack()[0]
    return str(permissions[0]) if permissions else None


def reset_screenshot_permission(app_id: str) -> bool:
    """Drop a stored permission verdict so the portal asks the user again."""
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(
            PERMISSION_STORE_BUS,
            PERMISSION_STORE_PATH,
            PERMISSION_STORE_IFACE,
            "DeletePermission",
            GLib.Variant(
                "(sss)",
                (SCREENSHOT_PERMISSION_TABLE, SCREENSHOT_PERMISSION_ID, app_id),
            ),
            None,
            0,
            1500,
            None,
        )
    except GLib.Error:
        return False
    return True


def portal_screenshot(parent_window: str = "", timeout: float = 8.0) -> tuple[int, str | None]:
    """Take a full-screen screenshot through the portal.

    Returns ``(code, file_path)``: code 0 = success, 1 = cancelled, 2 = error.
    """
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error:
        return 2, None

    state: dict[str, object] = {"done": False, "code": 2, "uri": None, "handle": None}
    loop = GLib.MainLoop.new(None, False)
    token = f"snapmark_{os.getpid()}_{int(time.time() * 1000) % 1000000}"

    def on_response(_conn, _sender, _path, _iface, _signal, params):
        code, results = params.unpack()
        state["done"] = True
        state["code"] = int(code)
        state["uri"] = results.get("uri")
        loop.quit()

    sub = bus.signal_subscribe(
        PORTAL_BUS,
        "org.freedesktop.portal.Request",
        "Response",
        None,
        None,
        0,
        on_response,
    )
    options: dict[str, GLib.Variant] = {
        "handle_token": GLib.Variant("s", token),
        "interactive": GLib.Variant("b", False),
    }
    if parent_window:
        options["modal"] = GLib.Variant("b", True)
    try:
        reply = bus.call_sync(
            PORTAL_BUS,
            PORTAL_PATH,
            "org.freedesktop.portal.Screenshot",
            "Screenshot",
            GLib.Variant("(sa{sv})", (parent_window, options)),
            None,
            0,
            -1,
            None,
        )
        state["handle"] = reply.unpack()[0]
    except GLib.Error:
        bus.signal_unsubscribe(sub)
        return 2, None

    timeout_id = GLib.timeout_add(int(timeout * 1000), loop.quit)
    if not state["done"]:
        loop.run()
    if not state["done"] and state["handle"]:
        try:
            bus.call_sync(
                PORTAL_BUS,
                str(state["handle"]),
                "org.freedesktop.portal.Request",
                "Close",
                None,
                None,
                0,
                -1,
                None,
            )
        except GLib.Error:
            pass
    try:
        GLib.source_remove(timeout_id)
    except Exception:
        pass
    bus.signal_unsubscribe(sub)

    if state["code"] == 0 and state["uri"]:
        try:
            path, _host = GLib.filename_from_uri(str(state["uri"]))
            return 0, path
        except Exception:
            return 2, None
    return int(state["code"]) if state["done"] else 2, None

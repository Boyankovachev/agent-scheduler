"""The desktop's own file picker, through the desktop portal.

Uses PyGObject, which Omarchy ships. Without it the panel still takes typed paths.
"""

from __future__ import annotations

import os
from urllib.parse import unquote, urlparse


def pick(folder: bool, title: str, start: str = "") -> list[str]:
    from gi.repository import Gio, GLib  # noqa: PLC0415  (optional dependency)

    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    loop = GLib.MainLoop()
    picked: list[str] = []
    token = f"agent_scheduler_{os.getpid()}"
    sender = bus.get_unique_name().lstrip(":").replace(".", "_")
    handle = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"

    def answered(_bus, _sender, _path, _interface, _signal, parameters):
        code, results = parameters.unpack()
        if code == 0:
            for uri in results.get("uris", []):
                parsed = urlparse(uri)
                if parsed.scheme == "file":
                    picked.append(unquote(parsed.path))
        loop.quit()

    bus.signal_subscribe("org.freedesktop.portal.Desktop", "org.freedesktop.portal.Request", "Response", handle, None,
                         Gio.DBusSignalFlags.NONE, answered)
    options = {"handle_token": GLib.Variant("s", token), "modal": GLib.Variant("b", True)}
    if folder:
        options["directory"] = GLib.Variant("b", True)
    else:
        options["multiple"] = GLib.Variant("b", True)
    if start and os.path.isdir(start):
        options["current_folder"] = GLib.Variant("ay", os.fsencode(start) + b"\0")
    bus.call_sync("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                  "org.freedesktop.portal.FileChooser", "OpenFile", GLib.Variant("(ssa{sv})", ("", title, options)),
                  None, Gio.DBusCallFlags.NONE, -1, None)
    GLib.timeout_add_seconds(600, loop.quit)
    loop.run()
    return picked

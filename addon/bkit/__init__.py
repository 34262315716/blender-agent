"""bkit add-on: loopback command server driven by the main-thread timer."""

from __future__ import annotations

bl_info = {
    "name": "bkit Bridge",
    "author": "bkit",
    "version": (0, 1, 0),
    "blender": (5, 0, 0),
    "location": "Edit > Preferences > Add-ons",
    "description": "Loopback JSON command bridge for agent control",
    "category": "Development",
}

import bpy

from bkit.executor import Executor
from bkit.server import Server

_executor = Executor()
_server: Server | None = None
_pump_handle = None


def _pump() -> float:
    _executor.pump()
    return 0.02


def register() -> None:
    global _server, _pump_handle
    from bkit import commands, prefs, txn

    for cls in prefs.CLASSES + txn.CLASSES:
        try:
            bpy.utils.register_class(cls)
        except RuntimeError:
            pass
    commands.register(_executor)
    entry = bpy.context.preferences.addons.get(__package__)
    port = 9878
    token = ""
    if entry is not None:
        options = entry.preferences
        port = int(getattr(options, "port", port) or port)
        token = str(getattr(options, "token", "") or "")
    _server = Server(_executor, port=port, token=token)
    _server.start()
    _pump_handle = bpy.app.timers.register(_pump, first_interval=0.05, persistent=True)


def unregister() -> None:
    global _server, _pump_handle
    if _pump_handle is not None:
        try:
            bpy.app.timers.unregister(_pump_handle)
        except (ValueError, RuntimeError):
            pass
        _pump_handle = None
    if _server is not None:
        _server.stop()
        _server = None
    from bkit import prefs, txn
    for cls in reversed(prefs.CLASSES + txn.CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass


if __name__ == "__main__":
    register()

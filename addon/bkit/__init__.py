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


_last_blend = ""
_pump_ticks = 0


def _sync_instance_file() -> None:
    """Keep the registry entry's blend path current (checked every ~5 s)."""
    global _last_blend
    if _server is None:
        return
    try:
        blend = bpy.data.filepath
    except Exception:  # noqa: BLE001 - bpy can be torn down mid-timer
        return
    if blend == _last_blend:
        return
    _last_blend = blend
    from bkit import instances

    try:
        instances.update(_server.port, {"blend": blend})
    except OSError:
        pass


def _pump() -> float:
    global _pump_ticks
    _executor.pump()
    _pump_ticks += 1
    if _pump_ticks % 250 == 0:
        _sync_instance_file()
    return 0.02


def register() -> None:
    global _server, _pump_handle
    from bkit import commands, prefs, txn

    for cls in prefs.CLASSES + txn.CLASSES:
        try:
            bpy.utils.register_class(cls)
        except (RuntimeError, ValueError):
            # Hot reload: the class is already registered; carry on.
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
    from bkit import instances

    # bpy.data is a _RestrictData proxy while the add-on registers, so even
    # reading .filepath raises; the registry is best effort and must never
    # abort registration (an aborted register leaves a server with no pump).
    try:
        blend_path = bpy.data.filepath
    except Exception:  # noqa: BLE001 - restricted data during register
        blend_path = ""
    try:
        instances.register(_server.port, {"blend": blend_path})
    except Exception:  # noqa: BLE001 - registry is best effort
        pass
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
    from bkit import instances, prefs, txn

    try:
        instances.unregister()
    except OSError:
        pass
    for cls in reversed(prefs.CLASSES + txn.CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass


if __name__ == "__main__":
    register()

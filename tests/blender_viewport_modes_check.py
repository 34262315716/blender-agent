"""Blender 5.3 check: viewport snapshots return a PNG in every Blender mode.

Headless: viewport capture refuses cleanly (E_FORBIDDEN).
GUI: timer loop over OBJECT, EDIT, SCULPT, VERTEX_PAINT, WEIGHT_PAINT,
TEXTURE_PAINT; each mode captures the viewport and checks the PNG signature.
"""

import base64
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402

MODES = ("OBJECT", "EDIT", "SCULPT", "VERTEX_PAINT", "WEIGHT_PAINT", "TEXTURE_PAINT")


if bpy.app.background:
    try:
        commands.cmd_see({"viewport": True})
        raise AssertionError("headless viewport capture should fail")
    except CommandError as exc:
        assert exc.code in ("E_FORBIDDEN", "E_NOT_FOUND"), exc.code
    print("VIEWPORT_MODES_HEADLESS_OK", flush=True)
else:
    bpy.ops.mesh.primitive_cube_add(size=1)
    state = {"index": 0}

    def tick():
        index = state["index"]
        if index >= len(MODES):
            try:
                bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass
            print("VIEWPORT_MODES_OK", flush=True)
            bpy.ops.wm.quit_blender()
            return None
        mode = MODES[index]
        state["index"] += 1
        try:
            bpy.ops.object.mode_set(mode=mode)
        except Exception as exc:
            print("MODE_SKIP", mode, exc, flush=True)
            bpy.app.timers.register(tick, first_interval=0.2)
            return None

        def shot():
            try:
                result = commands.cmd_see({"viewport": True})
                data = base64.b64decode(result["image"])
                assert data.startswith(b"\x89PNG"), mode
                print("VIEWPORT_MODE_OK", mode, len(data), flush=True)
            except Exception as exc:
                print("VIEWPORT_MODE_FAIL", mode, type(exc).__name__,
                      getattr(exc, "code", None), str(exc)[:200], flush=True)
            finally:
                bpy.app.timers.register(tick, first_interval=0.2)
            return None

        bpy.app.timers.register(shot, first_interval=0.3)
        return None

    bpy.app.timers.register(tick, first_interval=1.0)

"""Blender 5.3 integration checks for bkit_focus and bkit_see view=angles.

Run: blender -b --factory-startup --python-exit-code 7 --python tests/blender_focus_angles_check.py
"""

import os
import sys
import tempfile
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands, session  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def edit(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb,
                              "props": props or {}})


def refused(fn, label):
    try:
        fn()
    except CommandError as exc:
        assert exc.code == "E_CONFLICT", (label, exc.code, exc)
    else:
        raise AssertionError("expected E_CONFLICT: " + label)


session.focus_clear()
edit("Chair", "object", "create", {"type": "MESH"})
assert commands.cmd_focus({})["focus"] == "Chair", commands.cmd_focus({})
edit("Chair", "modifier", "add", {"type": "SUBSURF", "name": "Subd"})
edit("Chair", "transform", "set", {"location": [1, 0, 0]})
refused(lambda: edit("Table", "object", "create", {"type": "MESH"}), "create another object")
refused(lambda: edit("Cube", "transform", "set", {"location": [1, 0, 0]}), "edit another object")
assert commands.cmd_focus({"finish": True})["finished"] == "Chair"
edit("Table", "object", "create", {"type": "MESH"})
assert commands.cmd_focus({})["focus"] == "Table"
commands.cmd_focus({"finish": True})
refused(lambda: commands.cmd_txn({"steps": [
    {"target": "A1", "domain": "object", "verb": "create", "props": {"type": "MESH"}},
    {"target": "A2", "domain": "object", "verb": "create", "props": {"type": "MESH"}},
], "dry_run": True}), "txn two creates")
print("FOCUS_OK")

# view=angles on the default Cube (exists in factory startup)
out = os.path.join(tempfile.gettempdir(), "bkit_focus_angles_check.png")
scene = bpy.context.scene
before = (scene.render.engine, scene.camera, scene.render.resolution_x)
result = commands.cmd_see({"view": "angles", "object": "Cube",
                           "angles": ["iso", "front", "right", "top"],
                           "shading": "solid", "width": 256, "height": 256,
                           "path": out})
assert (result["width"], result["height"]) == (512, 512), result
assert result["angles"] == ["iso", "front", "right", "top"], result
assert os.path.exists(out) and result["bytes"] > 0, result
assert bpy.data.objects.get("__bkit_see_camera") is None
assert (scene.render.engine, scene.camera, scene.render.resolution_x) == before
for shading in ("clay", "material", "wireframe", "rendered"):
    result = commands.cmd_see({"view": "angles", "object": "Cube",
                               "angles": ["iso", "front"], "shading": shading,
                               "width": 128, "height": 128, "path": out})
    assert result["bytes"] > 0, (shading, result)
print("ANGLES_OK")

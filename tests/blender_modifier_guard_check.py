"""Blender 5.3 integration checks for the modifier view gate and bkit_see auto-framing.

Run: blender -b --factory-startup --python-exit-code 7 --python tests/blender_modifier_guard_check.py
"""

import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def edit(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb,
                              "props": props or {}})


def make_cube(name="GuardCube"):
    mesh = bpy.data.meshes.new(name + "Mesh")
    mesh.from_pydata(
        [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
         (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)], [],
        [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
         (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def refused(name):
    try:
        edit("GuardCube", "modifier", "apply", {"name": name})
    except CommandError as exc:
        assert exc.code == "E_CONFLICT", exc.code
        assert "bkit_see" in str(exc), str(exc)
    else:
        raise AssertionError(f"modifier.apply {name!r} should be refused before viewing")


cube = make_cube()
scene = bpy.context.scene
original_camera = scene.camera
scene.camera = None  # auto-framing must not require a scene camera

edit("GuardCube", "modifier", "add",
     {"type": "SUBSURF", "name": "Subd", "levels": 1, "render_levels": 1})
refused("Subd")

photo = commands.cmd_see({"object": "GuardCube", "width": 128, "height": 128, "samples": 1})
assert photo.get("object") == "GuardCube", photo
assert photo.get("camera") == "__bkit_see_camera", photo
assert photo.get("bytes", 0) > 0, photo
assert bpy.data.objects.get("__bkit_see_camera") is None
assert scene.camera is None, scene.camera
assert (photo["width"], photo["height"]) == (128, 128), photo

assert edit("GuardCube", "modifier", "apply", {"name": "Subd"}).get("applied") is True
assert len(cube.modifiers) == 0

# A later stack change requires another look.
edit("GuardCube", "modifier", "add",
     {"type": "BEVEL", "name": "Edge", "width": 0.05, "segments": 1})
refused("Edge")
photo = commands.cmd_see({"object": "GuardCube", "width": 128, "height": 128, "samples": 1})
assert photo.get("object") == "GuardCube", photo
assert edit("GuardCube", "modifier", "apply", {"name": "Edge"}).get("applied") is True

scene.camera = original_camera
print("MODIFIER_GUARD_OK 5.3")

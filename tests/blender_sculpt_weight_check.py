"""Blender 5.3 integration checks for script-based sculpt brushes and weight painting.

Run: blender -b --factory-startup --python-exit-code 7 --python tests/blender_sculpt_weight_check.py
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


def make_cube(name="CheckCube"):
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


cube = make_cube("CheckCube")

# sculpt named brushes
result = edit("CheckCube", "sculpt", "brush",
              {"brush": "Draw", "center": [1, 1, 1], "radius": 0.5, "strength": 0.1})
assert result["brush"] == "Draw" and result["moved"] > 0, result
result = edit("CheckCube", "sculpt", "stroke",
              {"brush": "Crease", "points": [[1, 1, 1], [1, 1, 0.5]],
               "radius": 0.5, "strength": 0.1})
assert result["points"] == 2 and result["moved"] > 0, result
try:
    edit("CheckCube", "sculpt", "brush", {"brush": "Nope", "center": [0, 0, 0], "radius": 0.5})
    raise AssertionError("unknown brush should fail")
except CommandError as exc:
    assert exc.code == "E_BAD_ARGS", exc.code
print("SCULPT_BRUSH_OK")

# weight painting verbs
edit("CheckCube", "data", "vgroup_add", {"name": "Group"})
result = edit("CheckCube", "data", "weight_brush",
              {"name": "Group", "center": [1, 1, 1], "radius": 0.5,
               "weight": 1.0, "strength": 1.0, "falloff": "constant"})
assert result["changed"] > 0, result
group = cube.vertex_groups.get("Group")
assert group.weight(6) > 0.0, group.weight(6)
result = edit("CheckCube", "data", "weight_normalize", {"lock_active": False})
assert result["done"] == "weight_normalize", result
result = edit("CheckCube", "data", "weight_clean", {"limit": 0.01, "keep_single": False})
assert result["done"] == "weight_clean", result
result = edit("CheckCube", "data", "weight_limit_total", {"limit": 4})
assert result["done"] == "weight_limit_total", result
result = edit("CheckCube", "data", "weight_smooth",
              {"name": "Group", "factor": 0.5, "repeat": 1, "expand": 0.0})
assert result["smoothed"] is True, result
print("WEIGHT_PAINT_OK")

print("SCULPT_WEIGHT_OK 5.3")

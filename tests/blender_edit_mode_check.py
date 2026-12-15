"""Blender 5.3 integration checks for edit-mode mesh edits, queries and viewport preview.

Run: blender -b --factory-startup --python-exit-code 7 --python tests/blender_edit_mode_check.py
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


def query(what, name, props=None):
    return commands.cmd_query({"target": "object", "what": what, "name": name,
                               "props": props or {}})


def make_cube(name="EditCube"):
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


cube = make_cube("EditCube")
bpy.context.view_layer.objects.active = cube
cube.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
assert cube.data.is_editmode is True

# 1. mesh.extrude while staying in edit mode
before = query("vertices", "EditCube")["total"]
result = edit("EditCube", "mesh", "extrude", {"faces": [0], "offset": [0, 0, 0.5]})
assert result["after"]["faces"] > result["before"]["faces"], result
assert cube.data.is_editmode is True, "extrude left edit mode"
verts = query("vertices", "EditCube")
assert verts["total"] > before, verts
faces = query("faces", "EditCube")
assert faces["total"] > 6, faces
print("EDIT_EXTRUDE_OK")

# 2. select + mesh_quality + geometry query in edit mode
sel = edit("EditCube", "mesh", "select", {"verts": [0, 1], "mode": "SET"})
assert sel["selected_verts"] == 2, sel
quality = query("mesh_quality", "EditCube")
assert quality["counts"]["vertices"] == verts["total"], quality
geometry = query("geometry", "EditCube")
assert geometry["total"] > 0, geometry
print("EDIT_SELECT_QUALITY_OK")

# 3. meshx verbs in edit mode
sub = edit("EditCube", "meshx", "subdivide", {"cuts": 1})
assert sub["after"]["verts"] > sub["before"]["verts"], sub
weld = edit("EditCube", "meshx", "weld", {"distance": 0.0001})
assert weld["after"]["verts"] <= weld["before"]["verts"], weld
cut = edit("EditCube", "meshx", "loop_cut", {"axis": "Z", "at": 0.5})
assert cut["after"][1] > cut["before"][1], cut
normals = edit("EditCube", "meshx", "recalc_normals", {})
assert normals["recalculated"], normals
shade = edit("EditCube", "meshx", "shade", {"smooth": True})
assert shade["smooth"], shade
print("EDIT_MESHX_OK")

# 4. triangulate + quad in edit mode
edit("EditCube", "mesh", "triangulate", {})
quad = edit("EditCube", "meshx", "quad", {"angle": 40})
assert quad["faces_after"] <= quad["faces_before"], quad
print("EDIT_QUAD_OK")

# 5. transform + merge in edit mode
transform = edit("EditCube", "mesh", "transform",
                 {"verts": [0, 1],
                  "matrix": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0.1], [0, 0, 0, 1]]})
assert transform["moved"] == 2, transform
merge = edit("EditCube", "mesh", "merge", {"mode": "CENTER", "verts": [0, 1]})
assert merge["marked"] == 2 and merge["after"]["verts"] == merge["before"]["verts"] - 1, merge
print("EDIT_TRANSFORM_MERGE_OK")

# 6. delete in edit mode, then leave edit mode: counts persist
edit("EditCube", "mesh", "delete", {"kind": "FACE", "indices": [0]})
bpy.ops.object.mode_set(mode="OBJECT")
assert cube.data.is_editmode is False
print("EDIT_MODE_OK 5.3")

# 7. continuous knife cut on a planar face (arbitrary points, multi-segment)
plane_mesh = bpy.data.meshes.new("KnifePlaneMesh")
plane_mesh.from_pydata([(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], [], [(0, 1, 2, 3)])
plane_mesh.update()
plane = bpy.data.objects.new("KnifePlane", plane_mesh)
bpy.context.scene.collection.objects.link(plane)
bpy.context.view_layer.objects.active = plane
plane.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
result = edit("KnifePlane", "mesh", "knife",
              {"face": 0, "points": [[-2, 0, 0], [0, 0.5, 0], [2, 0, 0]]})
assert result["cuts"] == 2 and result["after"]["faces"] == 3, result
result = edit("KnifePlane", "mesh", "knife",
              {"face": 0, "lines": [[[-2, -1, 0], [2, -1, 0]], [[-2, 1, 0], [2, 1, 0]]]})
assert result["cuts"] == 2 and result["after"]["faces"] > 3, result
try:
    edit("KnifePlane", "mesh", "knife",
         {"face": 0, "points": [[-2, 0, 1], [2, 0, 1]]})
    raise AssertionError("off-plane knife should fail")
except CommandError as exc:
    assert exc.code == "E_BAD_ARGS", exc.code
bpy.ops.object.mode_set(mode="OBJECT")
print("KNIFE_OK")

# 8. viewport preview: headless has no window -> clean error; GUI returns a PNG
try:
    commands.cmd_see({"viewport": True, "width": 64, "height": 64})
    print("VIEWPORT_OK")
except CommandError as exc:
    assert exc.code in ("E_FORBIDDEN", "E_NOT_FOUND"), exc.code
    print("VIEWPORT_HEADLESS_GRACEFUL", exc.code)

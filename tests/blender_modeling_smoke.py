"""Cross-batch real-Blender smoke test.

Run with:
    blender -b --factory-startup -noaudio --python tests/blender_modeling_smoke.py
"""
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "addon"))

from bkit import commands, session  # noqa: E402

FAILED = 0


def check(label, cond, detail=""):
    global FAILED
    if cond:
        print("  ok   %s %s" % (label, detail))
    else:
        FAILED += 1
        print("  FAIL %s %s" % (label, detail))


def call(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain,
                              "verb": verb, "props": props or {}})


def tx(target, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": "transform",
                              "verb": verb, "props": props or {}})


print("== P0: apply transform ==")
bpy.ops.mesh.primitive_cube_add(size=2)
cube = bpy.context.active_object
cube.name = "SmokeCube"
cube.scale = (2.0, 1.0, 0.5)
bpy.context.view_layer.update()
before = tuple(cube.dimensions)
r = tx("SmokeCube", "apply", {"scale": True})
after = tuple(cube.dimensions)
check("scale applied", abs(cube.scale[0] - 1.0) < 1e-6, "scale=%s" % (tuple(cube.scale),))
check("dimensions kept", all(abs(a - b) < 1e-4 for a, b in zip(before, after)),
      "%s -> %s" % (before, after))

print("== P0: apply modifier ==")
v0 = len(cube.data.vertices)
call("SmokeCube", "modifier", "add", {"type": "SUBSURF", "levels": 1, "render_levels": 1})
session.modifier_seen(cube)  # the bkit_see path is covered by blender_modifier_guard_check.py
r = call("SmokeCube", "modifier", "apply", {"name": r_name} if False else {"name": cube.modifiers[0].name if len(cube.modifiers) else "Subdivision"})
v1 = len(cube.data.vertices)
check("subsurf applied", v1 > v0, "verts %d -> %d" % (v0, v1))
check("modifier popped", len(cube.modifiers) == 0, "stack=%d" % len(cube.modifiers))

print("== P0: parent ==")
bpy.ops.object.empty_add(location=(5, 0, 0))
parent = bpy.context.active_object
parent.name = "SmokeParent"
world_before = tuple(cube.matrix_world.translation)
r = call("SmokeCube", "object", "parent", {"parent": "SmokeParent", "keep_transform": True})
world_after = tuple(cube.matrix_world.translation)
check("parented", cube.parent is not None and cube.parent.name == "SmokeParent")
check("world kept", all(abs(a - b) < 1e-4 for a, b in zip(world_before, world_after)),
      "%s -> %s" % (world_before, world_after))
r = call("SmokeCube", "object", "parent_clear", {"keep_transform": True})

print("== P1: texture -> DISPLACE ==")
tex = bpy.data.textures.new("SmokeClouds", type="CLOUDS")
bpy.ops.mesh.primitive_plane_add(size=4)
plane = bpy.context.active_object
plane.name = "SmokePlane"
call("SmokePlane", "meshx", "subdivide", {"cuts": 8})
call("SmokePlane", "modifier", "add", {"type": "DISPLACE"})
r = call("SmokePlane", "modifier", "set", {"name": "Displace", "texture": "SmokeClouds", "strength": 0.5})
mod = plane.modifiers[0]
z0 = max(abs(v.co.z) for v in plane.data.vertices)
bpy.context.view_layer.update()
deps = bpy.context.evaluated_depsgraph_get()
ev = plane.evaluated_get(deps)
me = ev.to_mesh()
z1 = max(abs(v.co.z) for v in me.vertices) if len(me.vertices) else 0.0
check("texture bound", mod.texture is not None and mod.texture.name == "SmokeClouds",
      "texture=%s" % (mod.texture.name if mod.texture else None))
check("vertices displaced", z1 > z0 + 1e-4, "z %0.4f -> %0.4f" % (z0, z1))
ev.to_mesh_clear()

print("== P1: SKIN ==")
bpy.ops.mesh.primitive_cube_add(size=1)
sk = bpy.context.active_object
sk.name = "SmokeSkin"
call("SmokeSkin", "modifier", "add", {"type": "SKIN"})
r = call("SmokeSkin", "mesh", "set_skin_vertex", {"verts": [0, 1], "radius": [0.2, 0.3]})
layer = sk.data.skin_vertices[0].data
check("skin layer exists", layer is not None, "data=%d" % len(layer))
print("== P1: lattice ==")
r = call("LatticeCage", "lattice", "create", {"resolution": [3, 3, 3]})
r = call("LatticeCage", "lattice", "set", {"resolution_u": 5, "resolution_v": 5, "resolution_w": 5})
lat = bpy.data.objects.get("LatticeCage")
check("lattice is LATTICE", lat is not None and lat.type == "LATTICE", "type=%s" % (lat.type if lat else None))
print("== P1: curve bevel_object ==")
r = call("SmokePath", "curve", "create", {"points": [[-2, 0, 0], [0, 2, 0], [2, 0, 0]]})
r = call("SmokeProfile", "curve", "create", {"points": [[0, 0, 0], [0.3, 0, 0], [0.3, 0.2, 0], [0, 0.2, 0]]})
r = call("SmokePath", "curve", "bevel", {"bevel_mode": "OBJECT", "bevel_object": "SmokeProfile"})
path = bpy.data.objects.get("SmokePath")
check("bevel_object bound", path is not None and getattr(path.data, "bevel_object", None) is not None,
      "obj=%s" % (getattr(path.data, "bevel_object", None).name if path and getattr(path.data, "bevel_object", None) else None))

print("== mesh editing: delete + fill + bridge ==")
bpy.ops.mesh.primitive_cube_add(size=2)
mc = bpy.context.active_object
mc.name = "SmokeMesh"
faces0 = len(mc.data.polygons)
r = call("SmokeMesh", "mesh", "delete", {"kind": "FACE", "indices": [0]})
faces1 = len(mc.data.polygons)
check("face deleted", faces1 == faces0 - 1, "%d -> %d" % (faces0, faces1))

print()
if FAILED:
    print("SMOKE FAILED %d" % FAILED)
    sys.exit(1)
print("SMOKE OK")

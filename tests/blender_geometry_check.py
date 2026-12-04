"""Real-Blender check for the geometry gaps; run inside Blender.

    blender -b --factory-startup --python tests/blender_geometry_check.py

tests/test_domains.py covers the same code paths against a fake bpy. This
script is the ground truth for the parts the fake cannot model: bmesh
topology ops, the real OBJ importer and wm.save_as_mainfile.
"""

import json
import os
import sys
import tempfile

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "addon")))

from bkit import commands  # noqa: E402


def call(domain, verb, target, props=None):
    return commands.cmd_edit({"target": target, "domain": domain,
                              "verb": verb, "props": props or {}})


def step(label, function):
    try:
        value = function()
        print(label, "OK", json.dumps(value, default=str)[:400])
        return value
    except Exception as exc:  # noqa: BLE001 - the point is to report it
        print(label, "ERR", getattr(exc, "code", "?"), str(exc)[:240])
        return None


BOX_VERTS = [
    [-0.3, -0.2, 0.0], [0.3, -0.2, 0.0], [0.3, 0.2, 0.0], [-0.3, 0.2, 0.0],
    [-0.3, -0.2, 0.04], [0.3, -0.2, 0.04], [0.3, 0.2, 0.04], [-0.3, 0.2, 0.04],
]
BOX_FACES = [[0, 1, 2, 3], [4, 7, 6, 5], [0, 4, 5, 1],
             [1, 5, 6, 2], [2, 6, 7, 3], [3, 7, 4, 0]]

workdir = tempfile.mkdtemp(prefix="bkit_geometry_")

print("BLENDER", bpy.app.version_string)

step("MESH_BUILD", lambda: call("object", "create", "WavePanel", {
    "verts": BOX_VERTS, "faces": BOX_FACES, "location": [0.0, 0.0, 1.0]}))

step("QUERY_FACES", lambda: commands.cmd_query(
    {"target": "object", "what": "faces", "name": "WavePanel", "limit": 3}))

step("MESH_INSET_ONE", lambda: call("mesh", "inset", "WavePanel",
                                    {"thickness": 0.01, "faces": [0]}))

step("MESH_BEVEL_EDGES", lambda: call("mesh", "bevel", "WavePanel",
                                      {"width": 0.002, "segments": 2, "edges": [0, 1]}))

step("CUTTER", lambda: call("object", "create", "Cutter",
                            {"shape": "cube", "size": 0.2, "location": [0.0, 0.0, 1.0]}))

step("BOOLEAN_REF", lambda: call("modifier", "add", "WavePanel", {
    "name": "Cut", "type": "BOOLEAN", "object": "Cutter", "operation": "DIFFERENCE"}))

step("MIRROR_REF", lambda: call("modifier", "add", "WavePanel", {
    "name": "Mirror", "type": "MIRROR", "mirror_object": "Cutter"}))

step("COLLECTION", lambda: [
    call("collection", "create", "Rack", {}),
    call("collection", "assign", "Rack", {"objects": ["WavePanel", "Cutter"]}),
    call("collection", "set_visible", "Rack", {"viewport": True}),
    call("collection", "list", "", {}),
][-1])

step("MATERIAL", lambda: call("material", "create", "Paint",
                              {"color": [0.8, 0.2, 0.1], "metallic": 0.8,
                               "roughness": 0.3}))

step("NODE_SET", lambda: call("node", "set", "Paint",
                              {"name": "Principled BSDF", "Roughness": 0.25}))

obj_path = os.path.join(workdir, "wave.obj")
step("EXPORT", lambda: call("io", "export", "", {"format": "obj", "path": obj_path}))

step("IMPORT_AXIS", lambda: call("io", "import", "", {
    "format": "obj", "path": obj_path, "axis_forward": "-Z", "axis_up": "Y"}))


def check_import_rotation():
    imported = [item for item in bpy.data.objects if item.name.startswith("wave")]
    return {"objects": [item.name for item in imported],
            "rotations": [list(item.rotation_euler) for item in imported],
            "verts": [len(item.data.vertices) for item in imported
                      if item.type == "MESH"]}


step("IMPORT_STATE", check_import_rotation)

blend_path = os.path.join(workdir, "geometry_check.blend")
step("SAVE_AS", lambda: call("file", "save_as", "", {"path": blend_path}))

step("SCENE_CREATE", lambda: call("scene", "create", "Scratch", {"activate": False}))
step("SCENE_LIST", lambda: call("scene", "list", "", {}))


def render_check():
    target = os.path.join(workdir, "frame.png")
    if bpy.context.scene.camera is None:
        return {"skipped": "scene has no camera"}
    return commands.cmd_see({"width": 320, "height": 240, "path": target})


step("SEE_PATH", render_check)

print("WORKDIR", workdir)
print("GEOMETRY_CHECK_DONE")

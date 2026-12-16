"""Blender 5.3 check: edit-mode mesh verbs default to the current selection."""

import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands  # noqa: E402

CUBE_VERTS = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
              (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
CUBE_FACES = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
              (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]


def edit(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb,
                              "props": props or {}})


def query(what, name, props=None):
    return commands.cmd_query({"target": "object", "what": what, "name": name,
                               "props": props or {}})


def make(name):
    commands.cmd_focus({"finish": True})
    edit(name, "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
    obj = bpy.data.objects.get(name)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    edit(name, "meshx", "mode", {"mode": "EDIT"})
    return obj


# 1. selection query in edit mode + transform default
make("SelCube")
edit("SelCube", "mesh", "select", {"verts": [0, 1], "mode": "SET"})
selection = query("selection", "SelCube")
assert selection["mode"] == "EDIT", selection
assert selection["selected"]["verts"] == [0, 1], selection
result = edit("SelCube", "mesh", "transform", {"offset": [0, 0, 1]})
assert result["moved"] == 2, result
print("SEL_TRANSFORM_OK", flush=True)

# 2. delete uses selected verts when indices are omitted
result = edit("SelCube", "mesh", "delete", {"kind": "VERT"})
assert result["deleted"] == 2, result
assert result["after"]["verts"] == 6, result
print("SEL_DELETE_OK", flush=True)

# 3. spin uses selected faces when faces are omitted
make("SelSpin")
edit("SelSpin", "mesh", "select", {"faces": [0], "mode": "SET"})
result = edit("SelSpin", "mesh", "spin", {"angle": 90, "steps": 2, "axis": "Z",
                                         "center": [0, 0, 0]})
assert result["faces"] == 1, result
print("SEL_SPIN_OK", flush=True)

# 4. rip uses selected edges when edges/verts are omitted
make("SelRip")
edit("SelRip", "mesh", "select", {"edges": [0, 1], "mode": "SET"})
result = edit("SelRip", "mesh", "rip", {})
assert result["edges"] == 2, result
print("SEL_RIP_OK", flush=True)

# 5. fill uses selected edges when edges are omitted
commands.cmd_focus({"finish": True})
edit("SelFill", "object", "create", {"verts": [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)],
                                     "edges": [(0, 1), (1, 2), (2, 3), (3, 0)]})
obj = bpy.data.objects.get("SelFill")
bpy.context.view_layer.objects.active = obj
obj.select_set(True)
edit("SelFill", "meshx", "mode", {"mode": "EDIT"})
edit("SelFill", "mesh", "select", {"edges": [0, 1, 2, 3], "mode": "SET"})
result = edit("SelFill", "mesh", "fill", {})
assert result["filled"] == 1, result
print("SEL_FILL_OK", flush=True)

# 6. set_skin_vertex uses selected verts (OBJECT mode selection flags)
commands.cmd_focus({"finish": True})
edit("SelSkin", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
edit("SelSkin", "modifier", "add", {"type": "SKIN", "name": "Skin"})
edit("SelSkin", "mesh", "select", {"verts": [0, 1], "mode": "SET"})
result = edit("SelSkin", "mesh", "set_skin_vertex", {"radius": [0.5, 0.5]})
assert result["vertices"] == 2, result
print("SEL_SKIN_OK", flush=True)

# 7. separate SELECTED reads the live edit-mode face selection
make("SelSep")
edit("SelSep", "mesh", "select", {"faces": [0], "mode": "SET"})
before = len(bpy.data.objects)
result = edit("SelSep", "meshx", "separate", {"type": "SELECTED"})
assert len(result["parts"]) == 1, result
assert len(bpy.data.objects) == before + 1, result
print("SEL_SEPARATE_OK", flush=True)
print("SELECTION_DEFAULTS_OK", flush=True)

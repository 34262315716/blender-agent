"""Real-Blender regression for the P1 verbs (extrude modes, rip, object
visibility, 3D cursor). Run with:

    blender -b --factory-startup -noaudio --python tests/blender_p1_check.py

Prints one line per case and a final FAILED count; 0 means everything held.
"""

import os
import sys
import time

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "addon"))

from bkit import commands  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402

FAILED = 0


def call(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain,
                              "verb": verb, "props": props or {}})


def show(label, fn):
    global FAILED
    started = time.perf_counter()
    try:
        value = fn()
        print(label, "OK", f"{(time.perf_counter() - started) * 1000.0:.1f} ms",
              repr(value)[:240])
        return value
    except Exception as exc:  # noqa: BLE001 - report every failure
        FAILED += 1
        print(label, "ERR", type(exc).__name__, str(exc)[:240])
        return None


def expect_error(label, fn, code_name):
    global FAILED
    try:
        fn()
    except CommandError as exc:
        if getattr(exc, "code", None) == code_name:
            print(label, "OK", "expected", code_name)
        else:
            FAILED += 1
            print(label, "ERR", "wrong code", getattr(exc, "code", None))
    except Exception as exc:  # noqa: BLE001
        FAILED += 1
        print(label, "ERR", type(exc).__name__, str(exc)[:160])
    else:
        FAILED += 1
        print(label, "ERR", "no error raised")


def make(name, verts, faces=None, edges=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, edges or [], faces or [])
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


CUBE_V = [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5), (-0.5, 0.5, -0.5),
          (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5), (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)]
CUBE_F = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]

bpy.ops.wm.read_factory_settings(use_empty=True)


def rounded(co):
    return tuple(round(float(value), 6) for value in co)


def added_verts(name, original):
    obj = bpy.data.objects[name]
    return [rounded(vert.co) for vert in obj.data.vertices[original:]]


print("== extrude modes ==")
make("E_region", CUBE_V, CUBE_F)
region = show("EXTRUDE_REGION", lambda: call("E_region", "mesh", "extrude",
                                             {"faces": [1], "offset": [0, 0, 0.5]}))
if region and region["after"]["verts"] != 12:
    FAILED += 1
    print("EXTRUDE_REGION", "ERR", "expected 12 verts", region["after"])

make("E_normal", CUBE_V, CUBE_F)
normal = show("EXTRUDE_ALONG_NORMAL", lambda: call(
    "E_normal", "mesh", "extrude",
    {"faces": [1, 3], "mode": "ALONG_NORMAL", "offset": [0, 0, 0.25]}))
if normal:
    verts = added_verts("E_normal", 8)
    plus_z = sum(1 for co in verts if co[2] == 0.75)
    plus_x = sum(1 for co in verts if co[0] == 0.75)
    print("ALONG_NORMAL", "CAPS", plus_z, plus_x)
    if plus_z != 4 or plus_x != 4:
        FAILED += 1
        print("ALONG_NORMAL", "ERR", "expected 4 verts at z=0.75 and 4 at x=0.75", verts)

make("E_individual", CUBE_V, CUBE_F)
individual = show("EXTRUDE_INDIVIDUAL", lambda: call(
    "E_individual", "mesh", "extrude",
    {"faces": [1, 3], "mode": "INDIVIDUAL", "offset": [0, 0, 0.5]}))
if individual and region and individual["after"]["verts"] <= region["after"]["verts"]:
    FAILED += 1
    print("EXTRUDE_INDIVIDUAL", "ERR", "expected more verts than REGION",
          individual["after"], region["after"])

expect_error("EXTRUDE_BAD_MODE", lambda: call("E_region", "mesh", "extrude",
                                             {"faces": [1], "mode": "SIDEWAYS"}),
             "E_BAD_ARGS")

print("== rip ==")
make("R_seam", CUBE_V, CUBE_F)


def rip_seam():
    return call("R_seam", "mesh", "rip", {"edges": [0, 8, 4]})


seam = show("RIP_SEAM", rip_seam)
if seam and seam["before"]["verts"] == seam["after"]["verts"]:
    FAILED += 1
    print("RIP_SEAM", "ERR", "seam rip did not split", seam)

make("R_single", CUBE_V, CUBE_F)
single = show("RIP_SINGLE_EDGE", lambda: call("R_single", "mesh", "rip", {"edges": [0]}))
if single is not None and single.get("split") is not False:
    FAILED += 1
    print("RIP_SINGLE_EDGE", "ERR", "expected split=false on a lone edge", single)

make("R_vert", CUBE_V, CUBE_F)
by_vert = show("RIP_BY_VERTEX", lambda: call("R_vert", "mesh", "rip", {"verts": [6]}))
if by_vert and by_vert["after"]["verts"] <= by_vert["before"]["verts"]:
    FAILED += 1
    print("RIP_BY_VERTEX", "ERR", "vertex rip did not split", by_vert)

expect_error("RIP_NO_SELECTION", lambda: call("R_vert", "mesh", "rip", {}), "E_BAD_ARGS")

print("== object visibility ==")
show("VIS_CREATE", lambda: call("Box", "object", "create", {"type": "MESH"}))
visible = show("VIS_SET", lambda: call("Box", "object", "set_visible",
                                       {"viewport": False, "render": False}))
if visible:
    obj = bpy.data.objects["Box"]
    if not (obj.hide_viewport and obj.hide_render) or obj.hide_select:
        FAILED += 1
        print("VIS_SET", "ERR", "flags not written",
              obj.hide_viewport, obj.hide_render, obj.hide_select)

show("VIS_CLEAR", lambda: call("Box", "object", "set_visible", {"viewport": True}))

show("VIS_EMPTY", lambda: call("Pivot", "object", "create", {"type": "EMPTY"}))
empty = show("VIS_EMPTY_HIDE", lambda: call("Pivot", "object", "set_visible",
                                            {"selectable": False}))
if empty and not bpy.data.objects["Pivot"].hide_select:
    FAILED += 1
    print("VIS_EMPTY_HIDE", "ERR", "EMPTY hide_select not written")

expect_error("VIS_NO_FLAG", lambda: call("Box", "object", "set_visible", {}), "E_BAD_ARGS")

print("== 3D cursor ==")
cursor = show("CURSOR_SET", lambda: call("", "scene", "cursor",
                                         {"location": [2, 0, 0], "rotation": [0, 0, 0.5]}))
if cursor:
    location = [round(value, 6) for value in bpy.context.scene.cursor.location]
    if location != [2.0, 0.0, 0.0]:
        FAILED += 1
        print("CURSOR_SET", "ERR", "location not written", location)

make("OriginBox", CUBE_V, [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
                           (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
origin = show("CURSOR_SET_ORIGIN", lambda: call("OriginBox", "meshx", "set_origin",
                                                {"type": "CURSOR"}))
if origin:
    world = [round(value, 6) for value in bpy.data.objects["OriginBox"].location]
    if world != [2.0, 0.0, 0.0]:
        FAILED += 1
        print("CURSOR_SET_ORIGIN", "ERR", "origin did not land on the cursor", world)

expect_error("CURSOR_EMPTY", lambda: call("", "scene", "cursor", {}), "E_BAD_ARGS")

print("FAILED", FAILED)
print("P1_CHECK_DONE" if FAILED == 0 else "P1_CHECK_FAILED")

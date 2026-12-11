"""Real-Blender regression for the P2 verbs (snap, linked duplicate,
reference-image empty, spin). Run with:

    blender -b --factory-startup -noaudio --python tests/blender_p2_check.py

Prints one line per case and a final FAILED count; 0 means everything held.
"""

import base64
import os
import sys
import tempfile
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


def make(name, verts, faces=None, location=(0, 0, 0)):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces or [])
    data.update()
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    return obj


def near(actual, expected, tolerance=1e-6):
    return all(abs(float(a) - float(e)) <= tolerance for a, e in zip(actual, expected))


CUBE_V = [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5), (-0.5, 0.5, -0.5),
          (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5), (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)]
CUBE_F = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]

bpy.ops.wm.read_factory_settings(use_empty=True)

print("== transform.snap ==")
make("S1", CUBE_V, CUBE_F, location=(1.4, 2.6, 0.2))
grid = show("SNAP_GRID", lambda: call("S1", "transform", "snap", {"mode": "GRID"}))
if grid and not near(bpy.data.objects["S1"].location, (1.0, 3.0, 0.0)):
    FAILED += 1
    print("SNAP_GRID", "ERR", "expected (1,3,0)", list(bpy.data.objects["S1"].location))

call("", "scene", "cursor", {"location": [2.0, 0.0, 0.0]})
cursor = show("SNAP_CURSOR", lambda: call("S1", "transform", "snap", {"mode": "CURSOR"}))
if cursor and not near(bpy.data.objects["S1"].location, (2.0, 0.0, 0.0)):
    FAILED += 1
    print("SNAP_CURSOR", "ERR", list(bpy.data.objects["S1"].location))

make("Ref", CUBE_V, CUBE_F, location=(5.0, 5.0, 5.0))
first_vertex = tuple(bpy.data.objects["Ref"].matrix_world @ bpy.data.objects["Ref"].data.vertices[0].co)
bpy.data.objects["S1"].location = (4.9, 4.9, 4.9)
vertex_snap = show("SNAP_VERTEX", lambda: call("S1", "transform", "snap",
                                               {"mode": "VERTEX", "to": "Ref"}))
if vertex_snap:
    landed = list(bpy.data.objects["S1"].location)
    best = min((tuple(matrix_pt) for matrix_pt in
                [bpy.data.objects["Ref"].matrix_world @ v.co
                 for v in bpy.data.objects["Ref"].data.vertices]),
               key=lambda p: sum((p[i] - 4.9) ** 2 for i in range(3)))
    if not near(landed, best, 1e-4):
        FAILED += 1
        print("SNAP_VERTEX", "ERR", "not on the nearest vertex", landed, best)

bpy.data.objects["S1"].location = (6.0, 0.0, 0.0)
surface = show("SNAP_SURFACE", lambda: call("S1", "transform", "snap",
                                            {"mode": "SURFACE", "to": "Ref"}))
if surface:
    landed = list(bpy.data.objects["S1"].location)
    if abs(landed[0] - 5.5) > 1e-4:
        FAILED += 1
        print("SNAP_SURFACE", "ERR", "expected x=5.5 on the cube face", landed)

bpy.data.objects["S1"].location = (1.4, 2.6, 0.2)
axis_snap = show("SNAP_AXIS_X", lambda: call("S1", "transform", "snap",
                                             {"mode": "GRID", "axis": "X"}))
if axis_snap and not near(bpy.data.objects["S1"].location, (1.0, 2.6, 0.2)):
    FAILED += 1
    print("SNAP_AXIS_X", "ERR", list(bpy.data.objects["S1"].location))

expect_error("SNAP_NO_TO", lambda: call("S1", "transform", "snap", {"mode": "VERTEX"}),
             "E_BAD_ARGS")
expect_error("SNAP_INF_GRID", lambda: call("S1", "transform", "snap",
                                           {"mode": "GRID", "grid_size": float("inf")}),
             "E_BAD_ARGS")

print("== linked duplicate ==")
show("LINK_CREATE", lambda: call("L1", "object", "create", {"type": "MESH", "shape": "cube"}))
linked = show("LINK_DUP", lambda: call("L1", "object", "duplicate", {"linked": True}))
if linked:
    source = bpy.data.objects["L1"]
    copy = bpy.data.objects[linked["duplicated"]]
    if source.data != copy.data:
        FAILED += 1
        print("LINK_DUP", "ERR", "datablocks are not shared")
    source.data.vertices[0].co = (2.0, 2.0, 2.0)
    if not near(copy.data.vertices[0].co, (2.0, 2.0, 2.0)):
        FAILED += 1
        print("LINK_DUP", "ERR", "edit did not propagate", list(copy.data.vertices[0].co))

hard = show("HARD_DUP", lambda: call("L1", "object", "duplicate", {}))
if hard:
    source = bpy.data.objects["L1"]
    clone = bpy.data.objects[hard["duplicated"]]
    if source.data == clone.data:
        FAILED += 1
        print("HARD_DUP", "ERR", "hard copy shares the datablock")

print("== reference-image empty ==")
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
image_path = os.path.join(tempfile.gettempdir(), "bkit_ref_check.png")
with open(image_path, "wb") as handle:
    handle.write(PNG)
empty = show("IMG_EMPTY", lambda: call("RefImg", "object", "empty_image",
                                       {"path": image_path, "size": 3.0,
                                        "opacity": 0.4, "location": [0, -4, 0]}))
if empty:
    obj = bpy.data.objects["RefImg"]
    checks = [
        ("display", obj.empty_display_type, "IMAGE"),
        ("size", round(float(obj.empty_display_size), 6), 3.0),
        ("alpha", round(float(obj.color[3]), 6), 0.4),
        ("front", obj.show_in_front, True),
        ("alpha_flag", obj.use_empty_image_alpha, True),
    ]
    for label, actual, expected in checks:
        if actual != expected:
            FAILED += 1
            print("IMG_EMPTY", "ERR", label, actual, "!=", expected)
    if not isinstance(obj.data, bpy.types.Image):
        FAILED += 1
        print("IMG_EMPTY", "ERR", "object data is not an Image", type(obj.data))

expect_error("IMG_MISSING", lambda: call("RefImg2", "object", "empty_image",
                                         {"path": os.path.join(tempfile.gettempdir(), "nope.png")}),
             "E_NOT_FOUND")

print("== mesh.spin ==")
profile = make("Spin", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)],
               [(0, 1, 2, 3)], location=(0, 0, 0))
before_faces = len(profile.data.polygons)
spun = show("SPIN_RING", lambda: call("Spin", "mesh", "spin",
                                      {"steps": 7, "angle": 350}))
if spun:
    after_faces = len(bpy.data.objects["Spin"].data.polygons)
    if after_faces <= before_faces * 3:
        FAILED += 1
        print("SPIN_RING", "ERR", "not enough geometry", before_faces, after_faces)
    verts = bpy.data.objects["Spin"].data.vertices
    if not any(abs(v.co.x) > 0.9 and abs(v.co.y) > 0.3 for v in verts):
        FAILED += 1
        print("SPIN_RING", "ERR", "no vertex swept around Z")

make("Spin2", [(0, 0, 0), (1, 0, 0), (1, 1, 0)], [(0, 1, 2)])
axis_spin = show("SPIN_AXIS_X", lambda: call("Spin2", "mesh", "spin",
                                             {"steps": 1, "angle": 90, "axis": "X"}))
if axis_spin:
    moved = [v.co for v in bpy.data.objects["Spin2"].data.vertices
             if abs(v.co.z) > 0.9]
    if not moved:
        FAILED += 1
        print("SPIN_AXIS_X", "ERR", "no vertex swept around X")

expect_error("SPIN_BAD_STEPS", lambda: call("Spin2", "mesh", "spin", {"steps": 0}),
             "E_BAD_ARGS")

try:
    os.remove(image_path)
except OSError:
    pass

print("FAILED", FAILED)
print("P2_CHECK_DONE" if FAILED == 0 else "P2_CHECK_FAILED")

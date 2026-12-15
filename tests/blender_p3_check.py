"""Real-Blender check for the P3 mesh verbs (bisect / circle / transform falloff).

Run with:

    blender -b --factory-startup -noaudio --python tests/blender_p3_mesh_check.py

The unit tests run against the fake bpy layer, which deliberately does not
split faces on bisect and cannot select vertices; this script is the authority
on real bmesh behaviour: split faces, cleared sides and the selected-vertex
path of circle.
"""

import math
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


def check(label, condition, detail=""):
    global FAILED
    if condition:
        print(label, "OK", repr(detail)[:220])
    else:
        FAILED += 1
        print(label, "ERR", repr(detail)[:220])


def show(label, fn):
    global FAILED
    started = time.perf_counter()
    try:
        value = fn()
        print(label, "OK", f"{(time.perf_counter() - started) * 1000.0:.1f} ms",
              repr(value)[:220])
        return value
    except Exception as exc:  # noqa: BLE001 - report every failure
        FAILED += 1
        print(label, "ERR", type(exc).__name__, str(exc)[:220])
        return None


def expect_error(label, fn, code_name):
    global FAILED
    try:
        fn()
    except CommandError as exc:
        if getattr(exc, "code", None) == code_name:
            print(label, "OK", "expected", code_name, str(exc)[:120])
        else:
            FAILED += 1
            print(label, "ERR", "wrong error code", getattr(exc, "code", None),
                  str(exc)[:120])
    except Exception as exc:  # noqa: BLE001
        FAILED += 1
        print(label, "ERR", type(exc).__name__, str(exc)[:120])


def distance(point, center):
    return math.sqrt(sum((point[axis] - center[axis]) ** 2 for axis in range(3)))


def make_mesh(name, verts, faces=None, edges=None):
    data = bpy.data.meshes.new(name + "Data")
    data.from_pydata(verts, edges or [], faces or [])
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    return obj


# ------------------------------------------------------------------ bisect

bpy.ops.mesh.primitive_cube_add(size=1.0)
cube = bpy.context.object
cube.name = "BisectCube"
before = (len(cube.data.vertices), len(cube.data.polygons))
cut = show("BISECT", lambda: call("BisectCube", "mesh", "bisect",
                                  {"plane_co": [0.0, 0.0, 0.0],
                                   "plane_no": [0.0, 0.0, 1.0]}))
after = (len(cube.data.vertices), len(cube.data.polygons))
print("BISECT_COUNTS", before, after)
check("BISECT_CUT_VERTS", cut is not None and cut["cut_verts"] == 4,
      cut and cut["cut_verts"])
check("BISECT_VERT_READBACK", after[0] == 12, after[0])
# Real bmesh splits the four side faces, so the face count grows.
check("BISECT_FACES_SPLIT", after[1] > before[1], (before[1], after[1]))
if cut is not None:
    ring_z = [vertex.co[2] for vertex in cube.data.vertices[before[0]:]]
    check("BISECT_RING_ON_PLANE", all(abs(value) < 1e-6 for value in ring_z), ring_z)

bpy.ops.mesh.primitive_cube_add(size=1.0)
half = bpy.context.object
half.name = "BisectHalf"
cleared = show("BISECT_CLEAR_INNER",
               lambda: call("BisectHalf", "mesh", "bisect",
                            {"plane_co": [0.0, 0.0, 0.0], "plane_no": [0.0, 0.0, 1.0],
                             "clear_inner": True}))
check("BISECT_CLEAR_INNER_SIDE", len(half.data.vertices) == 8,
      len(half.data.vertices))

expect_error("BISECT_ZERO_NORMAL",
             lambda: call("BisectCube", "mesh", "bisect",
                          {"plane_co": [0, 0, 0], "plane_no": [0, 0, 0]}),
             "E_BAD_ARGS")

# ------------------------------------------------------------------ circle

ring_points = []
for index in range(8):
    angle = 2.0 * math.pi * index / 8.0
    radius = 0.5 if index % 2 == 0 else 1.0
    ring_points.append((radius * math.cos(angle), radius * math.sin(angle), 0.0))
ring = make_mesh("Ring", ring_points)
circled = show("CIRCLE", lambda: call("Ring", "mesh", "circle",
                                      {"verts": list(range(8)), "radius": 1.0}))
if circled is not None:
    center = circled["center"]
    radii = [distance(tuple(vertex.co), center) for vertex in ring.data.vertices]
    check("CIRCLE_RADIUS", all(abs(value - 1.0) < 1e-5 for value in radii), radii)
    angles = sorted(math.atan2(vertex.co[1] - center[1], vertex.co[0] - center[0])
                    for vertex in ring.data.vertices)
    gaps = [(angles[(index + 1) % 8] - angles[index]) % (2.0 * math.pi)
            for index in range(8)]
    check("CIRCLE_EVEN_SPACING",
          all(abs(gap - math.pi / 4.0) < 1e-4 for gap in gaps), gaps)

# The selected-vertex path: no verts prop, selection read from the mesh.
selected = make_mesh("SelectedRing", ring_points)
for vertex in selected.data.vertices:
    vertex.select = True
selected.data.update()
select_result = show("CIRCLE_SELECTED",
                     lambda: call("SelectedRing", "mesh", "circle",
                                  {"radius": 2.0}))
if select_result is not None:
    distances = [distance(tuple(vertex.co), select_result["center"])
                 for vertex in selected.data.vertices]
    check("CIRCLE_SELECTED_RADIUS",
          all(abs(value - 2.0) < 1e-5 for value in distances), distances)

expect_error("CIRCLE_FEW_VERTICES",
             lambda: call("Ring", "mesh", "circle",
                          {"verts": [0, 1, 2, 3], "radius": 0.0}),
             "E_BAD_ARGS")

# ---------------------------------------------------------------- falloff

cross = make_mesh("Cross", [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 2.0, 0.0),
                            (-3.0, 0.0, 0.0), (0.0, -4.0, 0.0)])
lift = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0.5], [0, 0, 0, 1]]
falloff = show("FALLOFF", lambda: call("Cross", "mesh", "transform",
                                       {"verts": [0, 1, 2, 3, 4],
                                        "center": [0, 0, 0],
                                        "falloff_radius": 5.0,
                                        "falloff_type": "LINEAR",
                                        "matrix": lift}))
expected_heights = [0.5, 0.4, 0.3, 0.2, 0.1]
if falloff is not None:
    heights = [vertex.co[2] for vertex in cross.data.vertices]
    check("FALLOFF_HEIGHTS",
          all(abs(height - want) < 1e-6 for height, want in zip(heights, expected_heights)),
          heights)
    check("FALLOFF_AFFECTED", falloff["affected"] == 5, falloff["affected"])

bpy.ops.mesh.primitive_grid_add(x_subdivisions=2, y_subdivisions=2, size=2.0)
top = bpy.context.object
top.name = "TopFace"
# x_subdivisions=2 gives a 3x3 grid; vertex 4 is the centre on this layout.
centre_index = 4
raised = show("FALLOFF_GRID", lambda: call("TopFace", "mesh", "transform",
                                           {"verts": list(range(9)),
                                            "center": [0.0, 0.0, 0.0],
                                            "falloff_radius": 2.0,
                                            "falloff_type": "SMOOTH",
                                            "matrix": lift}))
if raised is not None:
    heights = [vertex.co[2] for vertex in top.data.vertices]
    check("FALLOFF_GRID_CENTRE", abs(heights[centre_index] - 0.5) < 1e-6,
          heights[centre_index])
    others = [value for index, value in enumerate(heights)
              if index != centre_index]
    check("FALLOFF_GRID_RINGS",
          all(0.0 < value < heights[centre_index] for value in others), heights)

expect_error("FALLOFF_BAD_RADIUS",
             lambda: call("Cross", "mesh", "transform",
                          {"verts": [0], "falloff_radius": 0.0, "matrix": lift}),
             "E_BAD_ARGS")
expect_error("FALLOFF_BAD_TYPE",
             lambda: call("Cross", "mesh", "transform",
                          {"verts": [0], "falloff_radius": 1.0,
                           "falloff_type": "SHARP", "matrix": lift}),
             "E_BAD_ARGS")

print("== object.set_display ==")
show("DISP_CREATE", lambda: call("Pivot", "object", "create", {"type": "EMPTY"}))
displayed = show("DISP_SPHERE", lambda: call("Pivot", "object", "set_display",
                                             {"empty_display_type": "SPHERE",
                                              "empty_display_size": 2.0}))
if displayed is not None:
    pivot = bpy.data.objects["Pivot"]
    check("DISP_SPHERE_STATE",
          pivot.empty_display_type == "SPHERE"
          and abs(float(pivot.empty_display_size) - 2.0) < 1e-6,
          (pivot.empty_display_type, float(pivot.empty_display_size)))

expect_error("DISP_BAD_TYPE",
             lambda: call("Pivot", "object", "set_display",
                          {"empty_display_type": "BLOB"}),
             "E_BAD_ARGS")

print("== scene random colours ==")
show("RAND_CREATE_A", lambda: (commands.cmd_focus({"finish": True}), call("RandA", "object", "create", {"type": "MESH"}))[1])
show("RAND_CREATE_B", lambda: (commands.cmd_focus({"finish": True}), call("RandB", "object", "create", {"type": "MESH"}))[1])
random_on = show("RAND_ON", lambda: call("", "scene", "set", {"random_colors": True}))
if random_on is not None:
    colours = [tuple(round(float(value), 6) for value in bpy.data.objects[name].color)
               for name in ("RandA", "RandB")]
    check("RAND_COUNT", random_on["objects"] >= 2, random_on["objects"])
    check("RAND_COLOR_TYPE",
          bpy.context.scene.display.shading.color_type == "OBJECT",
          bpy.context.scene.display.shading.color_type)
    check("RAND_DISTINCT", colours[0] != colours[1], colours)

random_off = show("RAND_OFF", lambda: call("", "scene", "set", {"random_colors": False}))
if random_off is not None:
    check("RAND_OFF_TYPE",
          bpy.context.scene.display.shading.color_type == "MATERIAL",
          bpy.context.scene.display.shading.color_type)

expect_error("FALLOFF_NAN_RADIUS",
             lambda: call("Cross", "mesh", "transform",
                          {"verts": [0], "falloff_radius": "nan", "matrix": lift}),
             "E_BAD_ARGS")
expect_error("FALLOFF_INF_CENTER",
             lambda: call("Cross", "mesh", "transform",
                          {"verts": [0], "center": ["inf", 0, 0],
                           "falloff_radius": 1.0, "matrix": lift}),
             "E_BAD_ARGS")
expect_error("BISECT_BOTH_SIDES",
             lambda: call("BisectCube", "mesh", "bisect",
                          {"plane_co": [0, 0, 0], "plane_no": [0, 0, 1],
                           "clear_inner": True, "clear_outer": True}),
             "E_BAD_ARGS")
expect_error("BISECT_NAN_PLANE",
             lambda: call("BisectCube", "mesh", "bisect",
                          {"plane_co": [0, 0, 0], "plane_no": ["nan", 0, 1]}),
             "E_BAD_ARGS")

# irregular angles must still land on a regular octagon around the verb's centre
import math as _math
irregular = [(_math.cos(_math.radians(angle)), _math.sin(_math.radians(angle)), 0.0)
             for angle in (3, 41, 77, 130, 168, 205, 262, 330)]
ring_data = bpy.data.meshes.new("IrregularRing")
ring_data.from_pydata(irregular, [], [])
ring_obj = bpy.data.objects.new("IrregularRing", ring_data)
bpy.context.scene.collection.objects.link(ring_obj)
even = show("CIRCLE_UNEVEN_INPUT", lambda: call("IrregularRing", "mesh", "circle",
                                                   {"verts": list(range(8)), "radius": 1.0}))
if even is not None:
    centre = even["center"]
    probe = sorted(_math.degrees(_math.atan2(vertex.co[1] - centre[1],
                                             vertex.co[0] - centre[0])) % 360.0
                   for vertex in ring_data.vertices)
    gaps = [(probe[(index + 1) % 8] - probe[index]) % 360.0 for index in range(8)]
    check("CIRCLE_UNEVEN_GAPS", all(abs(gap - 45.0) < 1e-4 for gap in gaps), gaps)

expect_error("CIRCLE_INF_RADIUS",
             lambda: call("IrregularRing", "mesh", "circle",
                          {"verts": list(range(8)), "radius": "inf"}),
             "E_BAD_ARGS")

print("FAILED", FAILED)
print("P3_CHECK_DONE" if FAILED == 0 else "P3_CHECK_FAILED")

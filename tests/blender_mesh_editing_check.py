"""Real-Blender check for the mesh editing layer (selection / topology / delete /
fill / bridge / transform / merge). Run with:

    blender -b --factory-startup -noaudio --python tests/blender_mesh_editing_check.py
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


def q(name, what, props=None, **extra):
    args = {"target": "object", "what": what, "name": name, "props": props or {}}
    args.update(extra)
    return commands.cmd_query(args)


def show(label, fn):
    global FAILED
    started = time.perf_counter()
    try:
        value = fn()
        elapsed = (time.perf_counter() - started) * 1000.0
        print(label, "OK", f"{elapsed:.1f} ms", repr(value)[:220])
        return value
    except Exception as exc:  # noqa: BLE001 - report every failure
        FAILED += 1
        print(label, "ERR", f"{(time.perf_counter() - started) * 1000.0:.1f} ms",
              type(exc).__name__, str(exc)[:220])
        return None


def expect_error(label, fn, code_name):
    global FAILED
    started = time.perf_counter()
    try:
        fn()
    except CommandError as exc:
        if getattr(exc, "code", None) == code_name:
            print(label, "OK", f"{(time.perf_counter() - started) * 1000.0:.1f} ms",
                  "expected", code_name, str(exc)[:120])
        else:
            FAILED += 1
            print(label, "ERR", "wrong error code", getattr(exc, "code", None), str(exc)[:120])
    except Exception as exc:  # noqa: BLE001
        FAILED += 1
        print(label, "ERR", type(exc).__name__, str(exc)[:120])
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


def grid_mesh(name="Grid", segments=3, size=2.0):
    verts = []
    for row in range(segments + 1):
        for column in range(segments + 1):
            verts.append((-size / 2 + size * column / segments,
                          -size / 2 + size * row / segments, 0.0))
    faces = []
    stride = segments + 1
    for row in range(segments):
        for column in range(segments):
            a = row * stride + column
            faces.append((a, a + 1, a + stride + 1, a + stride))
    return make(name, verts, faces)


# A. selection
make("Cube", CUBE_V, CUBE_F)
show("SELECT_SET", lambda: call("Cube", "mesh", "select", {"faces": [1]}))
show("SELECT_ADD", lambda: call("Cube", "mesh", "select",
                                {"mode": "ADD", "faces": [2]}))
show("SELECT_INVERT", lambda: call("Cube", "mesh", "select", {"mode": "INVERT"}))
show("SELECT_NONE", lambda: call("Cube", "mesh", "select", {"mode": "NONE"}))
show("SELECT_EDGE_LOOP", lambda: call("Cube", "mesh", "select", {"edges": [0]}))

# B. topology
grid_mesh("Grid", 3)
show("Q_NEIGHBORS_VERT", lambda: q("Grid", "neighbors", {"element": "vert", "index": 0}))
show("Q_NEIGHBORS_EDGE", lambda: q("Grid", "neighbors", {"element": "edge", "index": 0}))
show("Q_NEIGHBORS_FACE", lambda: q("Grid", "neighbors", {"element": "face", "index": 4}))
show("Q_LOOPS", lambda: q("Grid", "loops", {"edge": 10}))
show("Q_CONNECTED", lambda: q("Grid", "connected"))
show("Q_PATH", lambda: q("Grid", "path", {"from": 0, "to": 15}))
expect_error("Q_BAD_INDEX", lambda: q("Grid", "neighbors", {"element": "vert", "index": 999}), "E_BAD_ARGS")

# C/D. cube: delete top face, fill it back, then bridge two rings
make("Cube2", CUBE_V, CUBE_F)
show("DELETE_FACE_ONLY", lambda: call("Cube2", "mesh", "delete",
                                      {"kind": "FACE", "indices": [1], "context": "ONLY"}))


def refill():
    listing = q("Cube2", "edges")["items"]
    top = {(4, 5), (5, 6), (6, 7), (4, 7)}
    edges = [item["index"] for item in listing
             if tuple(sorted(item["vertices"])) in top]
    result = call("Cube2", "mesh", "fill", {"edges": edges})
    readback = len(bpy.data.objects["Cube2"].data.polygons)
    return {"filled": result["filled"], "faces": readback}


show("FILL_READBACK", refill)
show("DELETE_EDGE", lambda: call("Cube2", "mesh", "delete", {"kind": "EDGE", "indices": [0]}))
show("DELETE_VERT", lambda: call("Cube2", "mesh", "delete", {"kind": "VERT", "indices": [0]}))
expect_error("DELETE_BAD_CONTEXT", lambda: call("Cube2", "mesh", "delete",
                                             {"kind": "FACE", "indices": [0], "context": "NOPE"}),
             "E_BAD_ARGS")

# bridge two rings (as two separate objects would be; here one mesh, two loops)
make("Bridge", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
                (0, 0, 2), (1, 0, 2), (1, 1, 2), (0, 1, 2)],
     edges=[(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4)])
show("BRIDGE", lambda: call("Bridge", "mesh", "bridge",
                            {"edges_a": [0, 1, 2, 3], "edges_b": [4, 5, 6, 7]}))
show("BRIDGE_READBACK", lambda: (len(bpy.data.objects["Bridge"].data.polygons),
                                 len(bpy.data.objects["Bridge"].data.edges)))

make("BridgeSeg", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
                   (0, 0, 2), (1, 0, 2), (1, 1, 2), (0, 1, 2)],
     edges=[(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4)])
show("BRIDGE_SEGMENTS", lambda: call("BridgeSeg", "mesh", "bridge",
                                     {"edges_a": [0, 1, 2, 3], "edges_b": [4, 5, 6, 7],
                                      "segments": 2}))

# grid fill: hexagonal hole and a 6-edge hole from two deleted quad faces
make("Hex", [(1, 0, 0), (0.5, 0.866, 0), (-0.5, 0.866, 0), (-1, 0, 0),
             (-0.5, -0.866, 0), (0.5, -0.866, 0)],
     edges=[(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 0)])
show("GRID_FILL", lambda: call("Hex", "mesh", "grid_fill", {"edges": list(range(6))}))
show("GRID_FILL_SPAN", lambda: call("Hex2", "mesh", "grid_fill",
                                    {"edges": list(range(6)), "span": 2, "offset": 1})
     if make("Hex2", [(1, 0, 0), (0.5, 0.866, 0), (-0.5, 0.866, 0), (-1, 0, 0),
                      (-0.5, -0.866, 0), (0.5, -0.866, 0)],
              edges=[(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 0)]) else None)

tri = make("Tri", [(0, 0, 0), (1, 0, 0), (0, 1, 0)], edges=[(0, 1), (1, 2), (2, 0)])
expect_error("GRID_FILL_ODD", lambda: call("Tri", "mesh", "grid_fill", {"edges": [0, 1, 2]}),
             "E_BAD_ARGS")

# E. transform
make("Move", CUBE_V, CUBE_F)
show("TRANSFORM", lambda: call("Move", "mesh", "transform",
                               {"verts": [0], "matrix": [
                                   [1, 0, 0, 0], [0, 1, 0, 0],
                                   [0, 0, 1, 3], [0, 0, 0, 1]]}))
show("TRANSFORM_READBACK", lambda: tuple(bpy.data.objects["Move"].data.vertices[0].co))

# F. normals / geometry
make("Norm", CUBE_V, CUBE_F)


def flip_normal():
    before = q("Norm", "faces", {"geometry": True})["faces"][1]["normal"]
    call("Norm", "meshx", "recalc_normals", {"flip": True})
    after = q("Norm", "faces", {"geometry": True})["faces"][1]["normal"]
    return {"before": before, "after": after}


show("RECALC_FLIP", flip_normal)
show("FACE_GEOMETRY", lambda: q("Norm", "faces", {"geometry": True})["faces"][1])
show("EDGE_GEOMETRY", lambda: q("Norm", "edges", {"geometry": True})["edges"][0])
show("GEOMETRY_WHAT", lambda: q("Norm", "geometry"))

# G. merge
make("MergeCenter", CUBE_V, CUBE_F)
show("MERGE_CENTER", lambda: call("MergeCenter", "mesh", "merge",
                                  {"mode": "CENTER", "verts": [4, 5, 6, 7]}))
show("MERGE_CENTER_READBACK", lambda: len(bpy.data.objects["MergeCenter"].data.vertices))

make("MergeCursor", CUBE_V, CUBE_F)
bpy.context.scene.cursor.location = (0.0, 0.0, 5.0)
show("MERGE_CURSOR", lambda: call("MergeCursor", "mesh", "merge",
                                  {"mode": "CURSOR", "verts": [4, 5, 6, 7]}))
show("MERGE_CURSOR_READBACK", lambda: [tuple(v.co) for v in
                                       bpy.data.objects["MergeCursor"].data.vertices])


def distance_merge():
    make("Doubles", [(0, 0, 0), (1, 0, 0), (1, 1, 0),
                     (0, 0, 0.00001), (0, 1, 0), (-1, 1, 0)],
         [(0, 1, 2), (3, 4, 5)])
    return call("Doubles", "mesh", "merge", {"mode": "DISTANCE", "distance": 0.001})


show("MERGE_DISTANCE", distance_merge)

make("MergeCollapse", CUBE_V, CUBE_F)
show("MERGE_COLLAPSE", lambda: call("MergeCollapse", "mesh", "merge",
                                    {"mode": "COLLAPSE", "verts": [0, 1]}))

# H. catalog
show("CATALOG", lambda: sorted(commands.cmd_catalog({})["domains"]
                               if False else commands.cmd_catalog({}).get("domains", [])[0].keys()
                               if False else [d["name"] for d in commands.cmd_catalog({})["domains"]
                                              if d["name"] == "mesh"]))
show("MESH_VERBS", lambda: sorted(commands.cmd_catalog({"domain": "mesh"})["verbs"]))

# End-to-end demo: cube -> delete top face -> fill it back -> bridge two rings
print("DEMO_BEGIN")
demo = make("Demo", CUBE_V, CUBE_F)
before_faces = len(demo.data.polygons)
call("Demo", "mesh", "delete", {"kind": "FACE", "indices": [1], "context": "ONLY"})
after_delete = len(demo.data.polygons)
top_edges = [item["index"] for item in q("Demo", "edges")["items"]
             if tuple(sorted(item["vertices"])) in {(4, 5), (5, 6), (6, 7), (4, 7)}]
filled = call("Demo", "mesh", "fill", {"edges": top_edges})
after_fill = len(demo.data.polygons)
ring = make("RingBridge",
            [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
             (0, 0, 2), (1, 0, 2), (1, 1, 2), (0, 1, 2)],
            edges=[(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4)])
bridged = call("RingBridge", "mesh", "bridge",
               {"edges_a": [0, 1, 2, 3], "edges_b": [4, 5, 6, 7]})
print("DEMO", {"cube_faces": (before_faces, after_delete, after_fill),
               "fill_created": filled["filled"],
               "bridge_faces": bridged["created"],
               "bridge_readback": len(ring.data.polygons)})
print("DEMO_END")

# I. performance: 320x320 grid = 102400 faces
bpy.ops.mesh.primitive_grid_add(x_subdivisions=320, y_subdivisions=320, size=20.0)
bpy.context.view_layer.objects.active = bpy.context.object
big = bpy.context.object
big.name = "BigGrid"
print("BIG_GRID", len(big.data.vertices), len(big.data.edges), len(big.data.polygons))


def timed(label, fn):
    started = time.perf_counter()
    value = fn()
    elapsed = time.perf_counter() - started
    print(label, "PERF", f"{elapsed:.3f} s", repr(value)[:140])
    return elapsed


t1 = timed("BIG_CONNECTED", lambda: q("BigGrid", "connected")["count"])
t2 = timed("BIG_NEIGHBORS", lambda: q("BigGrid", "neighbors",
                                      {"element": "face", "index": 50000}))
t3 = timed("BIG_PATH", lambda: q("BigGrid", "path", {"from": 0, "to": 51521})["length"])
t4 = timed("BIG_LOOP", lambda: q("BigGrid", "loops", {"edge": 100000})["length"])
if max(t1, t2, t3, t4) >= 1.0:
    FAILED += 1
    print("PERF_OVER_1S", max(t1, t2, t3, t4))

print("FAILED", FAILED)
print("ALL_DONE")

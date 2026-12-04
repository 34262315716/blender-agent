"""Real-Blender check for the geometry_nodes / sculpt / meshx domains.

    blender -b --factory-startup -noaudio --python tests/blender_geometry_domains_check.py

Independent process with factory startup: it does not load the user's add-ons
and does not touch a running GUI Blender. The fake-bpy tests cover argument
handling; this script is the ground truth for bmesh topology, operator context
(mode_set / join / modifier_apply), geometry-node evaluation and bake timing.

One "LABEL OK|ERR ..." line per step; the JSON summary at the end is the
evidence behind the headless capability report.
"""

import json
import os
import sys
import time

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "addon")))

from bkit import commands  # noqa: E402

RESULTS = {}


def call(domain, verb, target="", props=None):
    return commands.cmd_edit({"target": target, "domain": domain,
                              "verb": verb, "props": props or {}})


def step(label, function):
    started = time.perf_counter()
    try:
        value = function()
        elapsed = round((time.perf_counter() - started) * 1000.0, 1)
        RESULTS[label] = {"ok": True, "ms": elapsed, "value": value}
        print(label, "OK", elapsed, "ms", json.dumps(value, default=str)[:280])
        return value
    except Exception as exc:  # noqa: BLE001 - the point is to report it
        elapsed = round((time.perf_counter() - started) * 1000.0, 1)
        RESULTS[label] = {"ok": False, "ms": elapsed,
                          "error": type(exc).__name__ + ": " + str(exc)[:300]}
        print(label, "ERR", elapsed, "ms", type(exc).__name__, str(exc)[:300])
        return None


bpy.ops.wm.read_factory_settings(use_empty=True)
print("BLENDER", bpy.app.version_string)

# ------------------------------------------------------------------ geometry
step("GN_CREATE_GROUP", lambda: call("geometry_nodes", "create_group",
                                     props={"name": "CheckTree",
                                            "description": "headless probe"}))
step("GN_INTERFACE_IN", lambda: call("geometry_nodes", "add_interface", props={
    "group": "CheckTree", "name": "Density", "socket_type": "NodeSocketFloat",
    "in_out": "INPUT", "default": 0.5}))
step("GN_INTERFACE_GEOMETRY_IN", lambda: call("geometry_nodes", "add_interface", props={
    "group": "CheckTree", "name": "Geometry", "socket_type": "NodeSocketGeometry",
    "in_out": "INPUT"}))
step("GN_INTERFACE_OUT", lambda: call("geometry_nodes", "add_interface", props={
    "group": "CheckTree", "name": "Geometry", "socket_type": "NodeSocketGeometry",
    "in_out": "OUTPUT"}))
step("GN_NODE_SCATTER", lambda: call("geometry_nodes", "add_node", props={
    "group": "CheckTree", "type": "GeometryNodeDistributePointsOnFaces",
    "name": "Scatter"}))
step("GN_NODE_CUBE", lambda: call("geometry_nodes", "add_node", props={
    "group": "CheckTree", "type": "GeometryNodeMeshCube", "name": "SmallCube"}))
step("GN_NODE_INSTANCE", lambda: call("geometry_nodes", "add_node", props={
    "group": "CheckTree", "type": "GeometryNodeInstanceOnPoints", "name": "Inst"}))
step("GN_LINK_INPUT", lambda: call("geometry_nodes", "link", props={
    "group": "CheckTree", "from_node": "Group Input", "from_socket": "Geometry",
    "to_node": "Scatter", "to_socket": "Mesh"}))
step("GN_LINK_SCATTER", lambda: call("geometry_nodes", "link", props={
    "group": "CheckTree", "from_node": "Scatter", "from_socket": "Points",
    "to_node": "Inst", "to_socket": "Points"}))
step("GN_LINK_INSTANCE", lambda: call("geometry_nodes", "link", props={
    "group": "CheckTree", "from_node": "SmallCube", "from_socket": "Mesh",
    "to_node": "Inst", "to_socket": "Instance"}))
step("GN_LINK_OUTPUT", lambda: call("geometry_nodes", "link", props={
    "group": "CheckTree", "from_node": "Inst", "from_socket": "Instances",
    "to_node": "Group Output", "to_socket": "Geometry"}))


def gn_identifier_address():
    node = bpy.data.node_groups["CheckTree"].nodes["Scatter"]
    identifier = node.inputs["Density"].identifier
    result = call("geometry_nodes", "set_node", props={
        "group": "CheckTree", "name": "Scatter", identifier: 123.0})
    return {"identifier": identifier, "set": result["set"],
            "value": node.inputs["Density"].default_value}


step("GN_SET_BY_IDENTIFIER", gn_identifier_address)


def gn_list():
    detail = call("geometry_nodes", "list", "CheckTree")
    return {"nodes": [(item["name"], item["type"]) for item in detail["nodes"]],
            "links": len(detail["links"]),
            "interface": [(item["name"], item["identifier"], item["in_out"])
                          for item in detail["interface"]]}


step("GN_LIST", gn_list)
step("GN_BAD_NODE_TYPE", lambda: call("geometry_nodes", "add_node", props={
    "group": "CheckTree", "type": "NoSuchGeometryNode"}))

# --------------------------------------------------------------- bake timing
def gn_bake_graph(name, vertices):
    call("geometry_nodes", "create_group", props={"name": name})
    call("geometry_nodes", "add_interface", props={
        "group": name, "name": "Geometry", "socket_type": "NodeSocketGeometry",
        "in_out": "OUTPUT"})
    call("geometry_nodes", "add_node", props={
        "group": name, "type": "GeometryNodeMeshGrid", "name": "Grid"})
    call("geometry_nodes", "add_node", props={
        "group": name, "type": "GeometryNodeSubdivisionSurface", "name": "Subd"})
    call("geometry_nodes", "set_node", props={
        "group": name, "name": "Grid", "Size X": 2.0, "Size Y": 2.0,
        "Vertices X": vertices, "Vertices Y": vertices})
    call("geometry_nodes", "set_node", props={
        "group": name, "name": "Subd", "Level": 1})
    call("geometry_nodes", "link", props={
        "group": name, "from_node": "Grid", "from_socket": "Mesh",
        "to_node": "Subd", "to_socket": "Mesh"})
    return call("geometry_nodes", "link", props={
        "group": name, "from_node": "Subd", "from_socket": "Mesh",
        "to_node": "Group Output", "to_socket": "Geometry"})


step("GN_BAKE_GRAPH_300", lambda: gn_bake_graph("BakeTree300", 300))
step("GN_BAKE_OBJECT", lambda: call("meshx", "primitives", props={
    "shape": "plane", "name": "BakeTarget", "size": 1.0}))
step("GN_BAKE_ASSIGN", lambda: call("geometry_nodes", "assign", "BakeTarget",
                                    props={"group": "BakeTree300"}))
step("GN_BAKE_APPLY", lambda: call("geometry_nodes", "apply", "BakeTarget"))


def gn_after_bake():
    obj = bpy.data.objects["BakeTarget"]
    return {"verts": len(obj.data.vertices), "faces": len(obj.data.polygons),
            "modifiers": [modifier.type for modifier in obj.modifiers]}


step("GN_BAKE_RESULT", gn_after_bake)
step("GN_BAKE_GRAPH_600", lambda: gn_bake_graph("BakeTree600", 600))
step("GN_BAKE_HEAVY_ASSIGN", lambda: call("geometry_nodes", "assign", "BakeTarget",
                                          props={"group": "BakeTree600"}))
step("GN_BAKE_HEAVY_APPLY", lambda: call("geometry_nodes", "apply", "BakeTarget"))
step("GN_DELETE_GROUP", lambda: call("geometry_nodes", "delete_group", "CheckTree",
                                    props={"force": True}))

# --------------------------------------------------------------------- meshx
step("MESHX_MODE_EDIT", lambda: call("meshx", "mode", props={"mode": "EDIT"}))
step("MESHX_MODE_OBJECT", lambda: call("meshx", "mode", props={"mode": "OBJECT"}))
step("MESHX_MODE_SCULPT", lambda: call("meshx", "mode", props={"mode": "SCULPT"}))
step("MESHX_MODE_BACK", lambda: call("meshx", "mode", props={"mode": "OBJECT"}))


def sculpt_brush_poll():
    call("meshx", "mode", props={"mode": "SCULPT"})
    value = {"poll": bpy.ops.sculpt.brush_stroke.poll(),
             "mode": bpy.context.mode}
    call("meshx", "mode", props={"mode": "OBJECT"})
    return value


step("SCULPT_BRUSH_POLL", sculpt_brush_poll)

step("PRIM_UV_SPHERE", lambda: call("meshx", "primitives", props={
    "shape": "uv_sphere", "name": "Ball", "segments": 32, "rings": 16}))
step("PRIM_ICO", lambda: call("meshx", "primitives", props={
    "shape": "ico_sphere", "name": "Ico", "subdivisions": 2}))
step("PRIM_TORUS", lambda: call("meshx", "primitives", props={
    "shape": "torus", "name": "Donut", "segments": 24, "rings": 12}))
step("PRIM_GRID", lambda: call("meshx", "primitives", props={
    "shape": "grid", "name": "Sheet", "segments": 4}))
step("PRIM_CONE", lambda: call("meshx", "primitives", props={
    "shape": "cone", "name": "Spike", "segments": 12, "radius2": 0.1}))
step("PRIM_CIRCLE", lambda: call("meshx", "primitives", props={
    "shape": "circle", "name": "Ring", "segments": 12}))
step("PRIM_PLANE", lambda: call("meshx", "primitives", props={
    "shape": "plane", "name": "Quad"}))

# sculpt on the sphere
step("SCULPT_INFLATE", lambda: call("sculpt", "inflate", "Ball", props={
    "center": [0.0, 0.0, 0.5], "radius": 0.4, "strength": 0.1}))
step("SCULPT_SMOOTH", lambda: call("sculpt", "smooth", "Ball", props={
    "center": [0.0, 0.0, 0.5], "radius": 0.4, "iterations": 2, "strength": 0.5}))
step("SCULPT_FLATTEN", lambda: call("sculpt", "flatten", "Ball", props={
    "center": [0.0, 0.0, 0.5], "normal": [0.0, 0.0, 1.0], "radius": 0.4,
    "strength": 0.5}))
step("SCULPT_GRAB", lambda: call("sculpt", "grab", "Ball", props={
    "center": [0.0, 0.0, 0.5], "delta": [0.05, 0.0, 0.0], "radius": 0.4}))
step("SCULPT_LIST", lambda: call("sculpt", "list_brushes"))


def sculpt_displace():
    texture = bpy.data.textures.new("ProbeTex", type="CLOUDS")
    call("sculpt", "displace", "Ball", props={
        "texture": texture.name, "strength": 0.2, "mid_level": 0.5})
    modifier = bpy.data.objects["Ball"].modifiers[0]
    bpy.context.view_layer.objects.active = bpy.data.objects["Ball"]
    bpy.data.objects["Ball"].select_set(True)
    started = time.perf_counter()
    applied = bpy.ops.object.modifier_apply(modifier=modifier.name)
    seconds = round(time.perf_counter() - started, 4)
    return {"apply": str(applied), "seconds": seconds,
            "modifiers_left": len(bpy.data.objects["Ball"].modifiers),
            "verts": len(bpy.data.objects["Ball"].data.vertices)}


step("SCULPT_DISPLACE", sculpt_displace)


def sculpt_performance():
    call("meshx", "primitives", props={
        "shape": "grid", "name": "BigSheet", "segments": 256})
    count = len(bpy.data.objects["BigSheet"].data.vertices)
    started = time.perf_counter()
    inflate = call("sculpt", "inflate", "BigSheet", props={
        "center": [0.0, 0.0, 0.0], "radius": 0.5, "strength": 0.01})
    inflate_s = round(time.perf_counter() - started, 3)
    started = time.perf_counter()
    smooth = call("sculpt", "smooth", "BigSheet", props={
        "center": [0.0, 0.0, 0.0], "radius": 0.5, "iterations": 1, "strength": 0.5})
    smooth_s = round(time.perf_counter() - started, 3)
    return {"verts": count, "inflate_seconds": inflate_s,
            "inflate_moved": inflate["moved"],
            "smooth_seconds": smooth_s, "smooth_moved": smooth["moved"]}


step("SCULPT_PERFORMANCE", sculpt_performance)

# topology verbs
step("MESHX_SUBDIVIDE", lambda: call("meshx", "subdivide", "Quad", props={"cuts": 1}))
step("MESHX_RECALC", lambda: call("meshx", "recalc_normals", "Quad"))
step("MESHX_SHADE", lambda: call("meshx", "shade", "Quad", props={"smooth": True}))
step("MESHX_ORIGIN", lambda: call("meshx", "set_origin", "Donut",
                                  props={"type": "GEOMETRY"}))


def weld_check():
    call("object", "create", target="WeldMesh", props={
        "verts": [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                  [1, 0, 0], [2, 0, 0], [2, 1, 0], [1, 1, 0]],
        "faces": [[0, 1, 2, 3], [4, 5, 6, 7]]})
    return call("meshx", "weld", "WeldMesh", props={"distance": 1e-6})


step("MESHX_WELD", weld_check)


def join_check():
    call("object", "create", target="JoinA", props={"shape": "cube", "size": 1.0})
    call("object", "create", target="JoinB", props={
        "shape": "cube", "size": 1.0, "location": [2.0, 0.0, 0.0]})
    result = call("meshx", "join", props={"objects": ["JoinA", "JoinB"],
                                          "name": "Joined"})
    return {"result": result,
            "objects": sorted(obj.name for obj in bpy.data.objects)}


step("MESHX_JOIN", join_check)


def two_islands(name):
    call("object", "create", target=name, props={
        "verts": [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                  [5, 0, 0], [6, 0, 0], [6, 1, 0], [5, 1, 0]],
        "faces": [[0, 1, 2, 3], [4, 5, 6, 7]]})


def separate_loose():
    two_islands("Islands")
    result = call("meshx", "separate", "Islands", props={"type": "LOOSE"})
    return {"result": result,
            "objects": {obj.name: len(obj.data.vertices)
                        for obj in bpy.data.objects if obj.type == "MESH"
                        and obj.name.startswith("Islands")}}


step("MESHX_SEPARATE_LOOSE", separate_loose)


def separate_selected():
    two_islands("SelectedMesh")
    # fresh meshes have every polygon selected, so name the faces explicitly
    result = call("meshx", "separate", "SelectedMesh",
                  props={"type": "SELECTED", "faces": [1]})
    return {"result": result,
            "objects": {obj.name: (len(obj.data.vertices), len(obj.data.polygons))
                        for obj in bpy.data.objects if obj.type == "MESH"
                        and obj.name.startswith("SelectedMesh")}}


step("MESHX_SEPARATE_SELECTED", separate_selected)

print("GEOMETRY_DOMAINS_CHECK_DONE")
print("PROBE_JSON_BEGIN")
print(json.dumps(RESULTS, ensure_ascii=False, indent=1, default=str))
print("PROBE_JSON_END")

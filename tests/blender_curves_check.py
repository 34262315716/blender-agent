"""Real-Blender check for curves and the other non-mesh object types.

    blender -b --factory-startup --python tests/blender_curves_check.py

tests/test_domains_curves.py runs the same code against a fake bpy.  This
script is the ground truth for what the fake cannot model: real spline points,
the depsgraph evaluation that turns CURVE/FONT/META into meshes, the real
font loader, volume_import and the hair-curve datablock.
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
        print(label, "OK", json.dumps(value, default=str)[:600])
        return value
    except Exception as exc:  # noqa: BLE001 - the point is to report it
        print(label, "ERR", getattr(exc, "code", type(exc).__name__), str(exc)[:300])
        return None


def mesh_stats(name):
    obj = bpy.data.objects.get(name)
    return {"type": obj.type if obj else None,
            "verts": len(obj.data.vertices) if obj and obj.type == "MESH" else None,
            "polys": len(obj.data.polygons) if obj and obj.type == "MESH" else None}


workdir = tempfile.mkdtemp(prefix="bkit_curves_")
print("BLENDER", bpy.app.version_string)

# ------------------------------------------------------------------ curve
step("CURVE_CREATE_BEZIER", lambda: call("curve", "create", "BezierPath", {
    "kind": "BEZIER",
    "points": [[0.0, 0.0, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 2.0]],
}))
step("CURVE_SET_POINT", lambda: call("curve", "set_point", "BezierPath", {
    "index": 1, "co": [0.0, 0.5, 1.0],
    "handle_left": [-0.2, 0.5, 1.0], "handle_right": [0.2, 0.5, 1.0],
    "radius": 0.8, "tilt": 0.1,
}))
step("CURVE_ADD_POINT", lambda: call("curve", "add_point", "BezierPath", {"index": 1}))
step("CURVE_REMOVE_POINT", lambda: call("curve", "remove_point", "BezierPath", {"index": 1}))
step("CURVE_BEVEL", lambda: call("curve", "bevel", "BezierPath",
                                 {"depth": 0.1, "resolution": 2, "fill_mode": "FULL"}))
step("CURVE_CYCLIC", lambda: call("curve", "cyclic", "BezierPath", {"closed": True}))
step("CURVE_LIST", lambda: call("curve", "list", ""))
step("CURVE_CONVERT", lambda: call("curve", "convert_to_mesh", "BezierPath"))
step("CURVE_CONVERT_STATE", lambda: mesh_stats("BezierPath"))

step("CURVE_POLY_CREATE", lambda: call("curve", "create", "PolyPath", {
    "kind": "POLY", "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
}))
step("CURVE_POLY_EXTRUDE", lambda: call("curve", "extrude", "PolyPath", {"value": 0.05}))
step("CURVE_POLY_CONVERT", lambda: call("curve", "convert_to_mesh", "PolyPath"))
step("CURVE_POLY_STATE", lambda: mesh_stats("PolyPath"))

step("CURVE_NURBS_CREATE", lambda: call("curve", "create", "NurbsPath", {
    "kind": "NURBS", "points": [[0, 0, 0], [0, 1, 0], [1, 1, 0], [1, 0, 0]],
}))
step("CURVE_NURBS_BEVEL", lambda: call("curve", "bevel", "NurbsPath", {"depth": 0.05}))
step("CURVE_NURBS_CONVERT", lambda: call("curve", "convert_to_mesh", "NurbsPath"))
step("CURVE_NURBS_STATE", lambda: mesh_stats("NurbsPath"))

step("CURVE_NO_SURFACE", lambda: call("curve", "create", "Bare",
                                      {"kind": "POLY", "points": [[0, 0, 0], [1, 0, 0]]}))
step("CURVE_NO_SURFACE_CONVERT", lambda: call("curve", "convert_to_mesh", "Bare"))
step("CURVE_NO_SURFACE_STATE", lambda: mesh_stats("Bare"))

step("CURVE_2D_CREATE", lambda: call("curve", "create", "Flat", {
    "kind": "POLY", "dimensions": "2D",
    "points": [[0, 0, 0], [1, 0, 0], [1, 1, 0]],
}))
step("CURVE_2D_BAD_FILL", lambda: call("curve", "bevel", "Flat", {"fill_mode": "FULL"}))
step("CURVE_2D_FILL", lambda: call("curve", "bevel", "Flat", {"fill_mode": "BOTH"}))
step("CURVE_2D_CONVERT", lambda: call("curve", "convert_to_mesh", "Flat"))
step("CURVE_2D_STATE", lambda: mesh_stats("Flat"))

# ------------------------------------------------------------- text_object
step("TEXT_CREATE", lambda: call("text_object", "create", "Caption", {
    "body": "bkit 5.3", "size": 0.5, "extrude": 0.02,
    "location": [0.0, 0.0, 2.0], "rotation": [0.0, 0.0, 0.3],
    "align_x": "CENTER", "align_y": "CENTER",
}))
step("TEXT_SET_BODY", lambda: call("text_object", "set_body", "Caption",
                                   {"body": "curve domain"}))
step("TEXT_SET", lambda: call("text_object", "set", "Caption", {
    "size": 0.6, "bevel_depth": 0.005, "space_character": 1.1,
    "space_line": 1.2, "align_x": "LEFT",
}))
step("TEXT_FONT", lambda: call("text_object", "set_font", "Caption",
                               {"path": "C:/Windows/Fonts/arial.ttf"}))
step("TEXT_LIST", lambda: call("text_object", "list", ""))
step("TEXT_CLEAR_BODY", lambda: call("text_object", "set", "Caption", {"body": ""}))
step("TEXT_RESTORE_BODY", lambda: call("text_object", "set", "Caption",
                                       {"body": "curve domain"}))
step("TEXT_CONVERT", lambda: call("text_object", "convert_to_mesh", "Caption"))
step("TEXT_CONVERT_STATE", lambda: mesh_stats("Caption"))

# ---------------------------------------------------------------- metaball
step("META_CREATE", lambda: call("metaball", "create", "Blob",
                                 {"resolution": 0.2, "location": [0.0, 0.0, 3.0]}))
step("META_ADD_BALL", lambda: call("metaball", "add_element", "Blob",
                                   {"co": [0.0, 0.0, 0.0], "radius": 1.0}))
step("META_ADD_ELLIPSOID", lambda: call("metaball", "add_element", "Blob", {
    "co": [1.2, 0.0, 0.0], "radius": 0.8, "stiffness": 3.0,
    "type": "ELLIPSOID", "size": [1.0, 2.0, 0.5],
}))
step("META_SET_ELEMENT", lambda: call("metaball", "set_element", "Blob",
                                      {"index": 0, "co": [0.0, 0.0, 0.4], "radius": 1.2}))
step("META_LIST", lambda: call("metaball", "list", ""))
step("META_CONVERT", lambda: call("metaball", "convert_to_mesh", "Blob"))
step("META_CONVERT_STATE", lambda: mesh_stats("Blob"))

# ------------------------------------------------------------------ volume
step("VOLUME_CREATE", lambda: call("volume", "create", "Fog", {"location": [0.0, 0.0, 4.0]}))
step("VOLUME_SET_DENSITY", lambda: call("volume", "set", "Fog",
                                        {"density": 2.5, "frame_start": 3}))
step("VOLUME_LIST", lambda: call("volume", "list", ""))
step("VOLUME_LOAD_MISSING", lambda: call("volume", "load_vdb", "Fog",
                                         {"path": os.path.join(workdir, "missing.vdb")}))
fake_vdb = os.path.join(workdir, "broken.vdb")
with open(fake_vdb, "wb") as stream:
    stream.write(b"not a vdb")
step("VOLUME_LOAD_BROKEN", lambda: call("volume", "load_vdb", "Fog", {"path": fake_vdb}))
real_vdb = os.environ.get("BKIT_VDB", "")
if real_vdb:
    step("VOLUME_LOAD_REAL", lambda: call("volume", "load_vdb", "Fog",
                                          {"path": real_vdb}))
step("VOLUME_DENSITY_STATE", lambda: {
    "materials": [material.name for material in bpy.data.objects["Fog"].data.materials],
    "density": [socket.default_value
                for material in bpy.data.objects["Fog"].data.materials
                for node in material.node_tree.nodes
                if getattr(node, "type", "") == "PRINCIPLED_VOLUME"
                for socket in node.inputs if socket.name == "Density"],
})

# --------------------------------------------------------------- pointcloud
step("POINTCLOUD_CREATE", lambda: call("pointcloud", "create", "Dust", {
    "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
               [0.0, 0.0, 1.0], [0.5, 0.5, 0.5]],
    "radius": 0.02,
}))
step("POINTCLOUD_ADD", lambda: call("pointcloud", "add_points", "Dust",
                                    {"points": [[2.0, 2.0, 2.0], [-1.0, 0.0, 0.0]]}))
step("POINTCLOUD_LIST", lambda: call("pointcloud", "list", ""))
step("POINTCLOUD_STATE", lambda: {
    "points": len(bpy.data.objects["Dust"].data.points),
    "radius": bpy.data.objects["Dust"].data.points[0].radius,
    "type": bpy.data.objects["Dust"].type,
})
big = [[float(index), 0.0, 0.0] for index in range(200000)]
_started = __import__("time").time()
step("POINTCLOUD_200K", lambda: call("pointcloud", "create", "Big", {"points": big}))
step("POINTCLOUD_200K_SECONDS", lambda: round(__import__("time").time() - _started, 3))
step("POINTCLOUD_OVER_LIMIT", lambda: call("pointcloud", "add_points", "Big",
                                           {"points": [[0.0, 0.0, 0.0]]}))

# -------------------------------------------------------------- hair_curves
hair_points = []
for strand in range(3):
    for index in range(4):
        hair_points.extend([float(strand), float(index) * 0.1, 0.0])
step("HAIR_CREATE", lambda: call("hair_curves", "create", "Fur", {
    "strands": 3, "points_per_strand": 4, "points": hair_points, "radius": 0.01,
}))
step("HAIR_SET_POINTS", lambda: call("hair_curves", "set_points", "Fur",
                                     {"data": hair_points}))
step("HAIR_LIST", lambda: call("hair_curves", "list", ""))
step("HAIR_STATE", lambda: {
    "type": bpy.data.objects["Fur"].type,
    "strands": len(bpy.data.objects["Fur"].data.curves),
    "points": len(bpy.data.objects["Fur"].data.points),
    "point0": list(bpy.data.objects["Fur"].data.points[0].position),
})

# ------------------------------------------------------------- 5.3 API facts
spline = bpy.data.objects["Dust"] if False else None
curve = bpy.data.curves.new("api_probe", "CURVE")
poly = curve.splines.new("POLY")
cloud = bpy.data.pointclouds.new("api_cloud")
cloud.resize(2)
volume = bpy.data.volumes.new("api_volume")
step("API_FACTS", lambda: {
    "spline_points_remove": hasattr(poly.points, "remove"),
    "spline_beziers_remove": hasattr(curve.splines.new("BEZIER").bezier_points, "remove"),
    "pointcloud_points_add": hasattr(cloud.points, "add"),
    "pointcloud_resize": hasattr(cloud, "resize"),
    "hair_add_curves": hasattr(bpy.data.hair_curves.new("api_hair"), "add_curves"),
    "volume_has_density": hasattr(volume, "density"),
    "volume_import_op": hasattr(bpy.ops.object, "volume_import"),
    "volume_node_type": hasattr(bpy.types, "ShaderNodeVolumePrincipled"),
    "curve_fill_mode_3d_enum": [item.identifier for item in
                                curve.bl_rna.properties["fill_mode"].enum_items],
})

print("WORKDIR", workdir)
print("CURVES_CHECK_DONE")

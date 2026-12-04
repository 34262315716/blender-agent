"""Real-Blender check for the curve bevel parameters, NURBS weight and the
lattice domain.

    blender -b --factory-startup --python tests/blender_curve_lattice_check.py

tests/test_curve_lattice.py covers the same code with fake datablocks.  This
script is the ground truth for what the fake cannot model: the CurveProfile
sweep, the evaluated mesh of a bevel-object curve and the LATTICE modifier.
"""

import json
import os
import sys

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
        print(label, "OK", json.dumps(value, default=str)[:700])
        return value
    except Exception as exc:  # noqa: BLE001 - the point is to report it
        print(label, "ERR", getattr(exc, "code", type(exc).__name__), str(exc)[:300])
        return None


def evaluated_vertices(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph))
    return [tuple(round(component, 4) for component in vertex.co)
            for vertex in mesh.vertices]


def mesh_stats(obj):
    if obj is None or obj.type != "MESH":
        return {"type": obj.type if obj else None}
    return {"type": obj.type, "verts": len(obj.data.vertices),
            "polys": len(obj.data.polygons),
            "bounds": [[round(min(vertex.co[i] for vertex in obj.data.vertices), 4),
                        round(max(vertex.co[i] for vertex in obj.data.vertices), 4)]
                       for i in range(3)]}


bpy.ops.wm.read_factory_settings(use_empty=True)
print("BLENDER", bpy.app.version_string)

# ------------------------------------------------------- 1. bevel object
step("PATH_CREATE", lambda: call("curve", "create", "Path", {
    "kind": "POLY", "dimensions": "3D",
    "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]],
}))
step("SECTION_CREATE", lambda: call("curve", "create", "Section", {
    "kind": "POLY", "dimensions": "2D",
    "points": [[-0.2, -0.1, 0.0], [0.2, -0.1, 0.0],
               [0.2, 0.1, 0.0], [-0.2, 0.1, 0.0]],
}))
step("SECTION_CYCLIC", lambda: call("curve", "cyclic", "Section", {"closed": True}))
step("BEVEL_OBJECT", lambda: call("curve", "bevel", "Path", {"bevel_object": "Section"}))
step("BEVEL_OBJECT_STATE", lambda: {
    "mode": bpy.data.objects["Path"].data.bevel_mode,
    "object": bpy.data.objects["Path"].data.bevel_object.name,
})
step("BEVEL_OBJECT_CONVERT", lambda: call("curve", "convert_to_mesh", "Path"))
step("BEVEL_OBJECT_MESH", lambda: mesh_stats(bpy.data.objects["Path"]))
step("BEVEL_OBJECT_VERTS", lambda: evaluated_vertices(bpy.data.objects["Path"])[:8])

import math  # noqa: E402
step("CIRCLE_CREATE", lambda: call("curve", "create", "Loop", {
    "kind": "POLY", "dimensions": "3D",
    "points": [[round(math.cos(index * math.pi / 4.0), 4),
                round(math.sin(index * math.pi / 4.0), 4), 0.0]
               for index in range(8)],
}))
step("CIRCLE_CYCLIC", lambda: call("curve", "cyclic", "Loop", {"closed": True}))
step("CIRCLE_BEVEL_OBJECT", lambda: call("curve", "bevel", "Loop",
                                         {"bevel_object": "Section"}))
step("CIRCLE_CONVERT", lambda: call("curve", "convert_to_mesh", "Loop"))
step("CIRCLE_MESH", lambda: mesh_stats(bpy.data.objects["Loop"]))

# ------------------------------------------------------- 2. bevel profile
step("PROFILE_PATH_A", lambda: call("curve", "create", "ProfileA", {
    "kind": "POLY", "dimensions": "3D",
    "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]],
}))
step("PROFILE_025", lambda: call("curve", "bevel", "ProfileA", {"bevel_profile": 0.25}))
step("PROFILE_A_CONVERT", lambda: call("curve", "convert_to_mesh", "ProfileA"))
step("PROFILE_A_VERTS", lambda: evaluated_vertices(bpy.data.objects["ProfileA"])[:6])

step("PROFILE_PATH_B", lambda: call("curve", "create", "ProfileB", {
    "kind": "POLY", "dimensions": "3D",
    "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]],
}))
step("PROFILE_075", lambda: call("curve", "bevel", "ProfileB", {"bevel_profile": 0.75}))
step("PROFILE_B_CONVERT", lambda: call("curve", "convert_to_mesh", "ProfileB"))
step("PROFILE_B_VERTS", lambda: evaluated_vertices(bpy.data.objects["ProfileB"])[:6])
step("PROFILE_DIFFERS", lambda: (
    evaluated_vertices(bpy.data.objects["ProfileA"]) !=
    evaluated_vertices(bpy.data.objects["ProfileB"])))

# ------------------------------------------------------- 3. NURBS weight
step("NURBS_CREATE", lambda: call("curve", "create", "Nurbs", {
    "kind": "NURBS",
    "points": [[0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [1.0, 1.0, 0.0]],
}))
step("NURBS_WEIGHT", lambda: call("curve", "set_point", "Nurbs", {"index": 1, "weight": 2.5}))
step("NURBS_WEIGHT_READBACK", lambda: {
    "weight": bpy.data.objects["Nurbs"].data.splines[0].points[1].weight,
    "weight_softbody": bpy.data.objects["Nurbs"].data.splines[0].points[1].weight_softbody,
})
step("BEZIER_CREATE", lambda: call("curve", "create", "Bez", {
    "kind": "BEZIER", "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
}))
step("BEZIER_WEIGHT_REJECTED", lambda: call("curve", "set_point", "Bez",
                                            {"index": 0, "weight": 2.0}))

# ------------------------------------------------------- 4. lattice
step("LATTICE_CREATE", lambda: call("lattice", "create", "Cage", {
    "resolution": [3, 3, 3], "location": [0.0, 0.0, 0.0],
}))
step("LATTICE_RESOLUTION", lambda: call("lattice", "set", "Cage", {
    "resolution_u": 5, "resolution_v": 5, "resolution_w": 5,
    "interpolation_type": "KEY_LINEAR", "use_outside": True,
}))
step("LATTICE_SET_POINT", lambda: call("lattice", "set_point", "Cage", {
    "index": [2, 2, 2], "co": [0.25, 0.5, 0.75], "radius": 1.0,
}))
step("LATTICE_LIST", lambda: call("lattice", "list", "Cage"))
step("LATTICE_LIST_ALL", lambda: call("lattice", "list", ""))

step("LATTICE_RESET_CENTER", lambda: call("lattice", "set_point", "Cage", {
    "index": [0, 0, 0], "co": [-0.5, -0.5, -0.5],
}))
step("LATTICE_OUTSIDE_OFF", lambda: call("lattice", "set", "Cage", {"use_outside": False}))
bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0.0, 0.0, 0.0))
cube = bpy.context.object
step("LATTICE_BIND", lambda: (
    cube.modifiers.new("Cage Deform", "LATTICE"),
    setattr(cube.modifiers[0], "object", bpy.data.objects["Cage"]),
    setattr(bpy.data.objects["Cage"], "scale", (3.0, 3.0, 3.0)),
    bpy.context.view_layer.update(),
    (cube.modifiers[0].type, cube.modifiers[0].object.name))[-1])
step("CUBE_BEFORE", lambda: evaluated_vertices(cube))
step("LATTICE_MOVE_CORNER", lambda: call("lattice", "set_point", "Cage", {
    "index": [0, 0, 0], "co": [-1.0, -1.0, -1.0],
}))
step("CUBE_AFTER", lambda: evaluated_vertices(cube))
step("LATTICE_INFO", lambda: call("lattice", "info", "Cage"))

# ------------------------------------------------------- 5. API facts
step("API_FACTS", lambda: {
    "curve_default_dimensions": bpy.data.curves.new("probe", "CURVE").dimensions,
    "bevel_profile_class": type(bpy.data.curves["ProfileA"].bevel_profile).__name__
    if "ProfileA" in bpy.data.curves else None,
    "lattice_point_has_radius": hasattr(bpy.data.lattices["Cage"].points[0], "radius"),
    "lattice_interpolation_props": [prop for prop in
                                    bpy.data.lattices["Cage"].bl_rna.properties.keys()
                                    if "interpolation" in prop],
    "lattice_no_single_interpolation": hasattr(bpy.data.lattices["Cage"],
                                               "interpolation_type"),
    "lattice_point_order_spot": [round(value, 2) for value in
                                 bpy.data.lattices["Cage"].points[12].co],
})

print("CURVE_LATTICE_CHECK_DONE")

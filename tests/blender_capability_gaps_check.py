"""Blender 5.3 integration checks for new query and surface relation APIs."""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands


def box(name, low, high):
    x0, y0, z0 = low
    x1, y1, z1 = high
    vertices = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
             (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    mesh = bpy.data.meshes.new(name + "Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def verify_vertices_and_quality():
    cube = box("GapCube", (0, 0, 0), (2, 2, 2))
    vertices = commands.cmd_query({
        "target": "object", "what": "vertices", "name": cube.name,
        "props": {"source": "ORIGINAL", "space": "WORLD", "axis": "X",
                  "min": 1, "max": 2}, "limit": 20,
    })
    assert vertices["total"] == 4 and len(vertices["items"]) == 4, vertices
    assert vertices["editable"] is True, vertices
    cube.modifiers.new("Repeat", "ARRAY").count = 2
    q = dict(target="object", name=cube.name, what="vertices", props=dict(source="EVALUATED"))
    batch = commands.cmd_query(dict(queries=[dict(q, limit=8, offset=offset) for offset in (0, 8)]
                                    + [dict(q, what="mesh_quality")]))["results"]
    assert all(not page["editable"] for page in batch)
    assert batch[2]["counts"]["vertices"] == 16, batch
    assert [item["index"] for page in batch[:2] for item in page["items"]] == list(range(16))
    quality = commands.cmd_query({
        "target": "object", "what": "mesh_quality", "name": cube.name,
    })
    assert all(quality[key]["count"] == 0 for key in (
        "boundary_edges", "non_manifold_edges", "loose_edges",
        "isolated_vertices", "zero_area_faces")), quality
    assert commands.cmd_verify({"checks": [{
        "kind": "mesh_quality", "target": cube.name,
    }]})["passed"]


def verify_surface_relation():
    outer = box("Outer", (-2, -2, -2), (2, 2, 2))
    inner = box("Inner", (-0.5, -0.5, -0.5), (0.5, 0.5, 0.5))
    nested = commands.cmd_query({
        "target": "object", "what": "surface_relation", "name": inner.name,
        "props": {"other": outer.name},
    })
    assert nested["surface_distance"] > 0, nested
    assert nested["containment"]["other_contains_target"] is True, nested
    assert nested["containment"]["target_contains_other"] is False, nested

    crossing = box("Crossing", (1, -0.5, -0.5), (3, 0.5, 0.5))
    crossing_relation = commands.cmd_query({
        "target": "object", "what": "surface_relation", "name": outer.name,
        "props": {"other": crossing.name},
    })
    assert crossing_relation["intersects"] is True, crossing_relation
    assert crossing_relation["surface_distance"] <= 1e-12, crossing_relation
    assert crossing_relation["containment"]["target_contains_other"] is False, crossing_relation

    table = box("Table", (-2, -2, 0), (2, 2, 0.2))
    foot = box("Foot", (-0.4, -0.4, 0.21), (0.4, 0.4, 1))
    supported = commands.cmd_query({
        "target": "object", "what": "surface_relation", "name": foot.name,
        "props": {"other": table.name, "direction": [0, 0, -1],
                  "support_tolerance": 0.02, "support_fraction": 0.9},
    })
    assert supported["support"]["supported"] is True, supported
    assert abs(supported["surface_distance"] - 0.01) < 1e-6, supported

    # A real tabletop opening must remain unsupported when the foot sits over it.
    bpy.data.objects.remove(table, do_unlink=True)
    box("RingLeft", (-2, -2, 0), (-0.5, 2, 0.2))
    box("RingRight", (0.5, -2, 0), (2, 2, 0.2))
    box("RingFront", (-0.5, -2, 0), (0.5, -0.5, 0.2))
    box("RingBack", (-0.5, 0.5, 0), (0.5, 2, 0.2))
    supports = [bpy.data.objects[name] for name in
                ("RingLeft", "RingRight", "RingFront", "RingBack")]
    bpy.ops.object.select_all(action="DESELECT")
    for support in supports:
        support.select_set(True)
    bpy.context.view_layer.objects.active = supports[0]
    bpy.ops.object.join()
    combined = supports[0]
    combined.name = "Ring"
    gap_relation = commands.cmd_query({
        "target": "object", "what": "surface_relation", "name": foot.name,
        "props": {"other": combined.name, "direction": [0, 0, -1],
                  "support_tolerance": 0.02, "support_fraction": 0.9},
    })
    assert gap_relation["support"]["supported"] is False, gap_relation



def verify_slope():
    slope = box("Slope", (-2, -2, -0.2), (2, 2, 0))
    for v in slope.data.vertices:
        v.co.z += v.co.x
    slope.scale = (-2, 1, 1)
    normal = Vector((1, 0, 2)).normalized()
    parent = box("Scaled", (-1, -1, -1), (1, 1, 1))
    parent.scale = (1, 3, 2)
    parent.rotation_euler.z = 0.5
    pin = box("Pin", (0, 0, 0), (1, 1, 1))
    pin.parent = parent
    pin.location = (0, 0, 0.1)
    for mode in ("XYZ", "QUATERNION", "AXIS_ANGLE"):
        pin.rotation_mode = mode
        pin.rotation_euler = (0.2, 0.4, 0.6)
        result = commands.cmd_edit(dict(target="Pin", domain="transform", verb="snap",
                                       props=dict(mode="SURFACE", to="Slope", align_axis="-X")))
        direction = pin.matrix_world.to_3x3() @ Vector((-1, 0, 0))
        assert direction.normalized().dot(normal) > 0.99999, (mode, direction, result)
        assert abs(pin.matrix_world.translation.dot(normal)) < 1e-5
    pad = box("Pad", (-0.2,-0.2,0), (0.2,0.2,0.1))
    pad.rotation_euler.y = 0.463647609
    pad.location = normal * 0.0005
    test = dict(kind="surface_relation", target="Pad", other="Slope", direction=list(-normal),
                tolerance=1e-5, expected=dict(surface_distance=0.0005, supported=True, intersects=False))
    result = commands.cmd_verify(dict(checks=[test]))
    assert result["passed"], result


assert bpy.app.background and bpy.app.version[:2] == (5, 3)
verify_vertices_and_quality()
verify_surface_relation()
verify_slope()
print("BLENDER_53_CAPABILITY_GAPS_OK", bpy.app.version_string)

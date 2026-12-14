"""Blender 5.3 integration checks for free polyline cuts and manifold extrusion."""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands
from bkit.protocol import CommandError


def mesh_object(name, vertices, faces):
    mesh = bpy.data.meshes.new(name + "Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def check_polyline_cut():
    panel = mesh_object("Panel",
                        [(0, 0, 0), (2, 0, 0), (2, 2, 0), (0, 2, 0)],
                        [(0, 1, 2, 3)])
    result = commands.cmd_edit({
        "target": panel.name, "domain": "mesh", "verb": "free_cut",
        "props": {"face": 0, "start_vert": 0, "end_vert": 2,
                  "points": [[0.5, 0.4, 0], [1.4, 0.7, 0]]},
    })
    assert result["after"]["faces"] == 2, result
    assert len(panel.data.vertices) == 6, len(panel.data.vertices)
    assert len(panel.data.edges) == 7, len(panel.data.edges)
    assert all(abs(vertex.co.z) < 1e-7 for vertex in panel.data.vertices)
    before = (len(panel.data.vertices), len(panel.data.edges), len(panel.data.polygons))
    try:
        commands.cmd_edit({
            "target": panel.name, "domain": "mesh", "verb": "free_cut",
            "props": {"face": 0, "start_vert": 0, "end_vert": 2,
                      "points": [[1, 0.5, 0.25]]},
        })
    except CommandError as exc:
        assert exc.code == "E_BAD_ARGS", exc
    else:
        raise AssertionError("non-coplanar cut path was accepted")
    assert before == (len(panel.data.vertices), len(panel.data.edges), len(panel.data.polygons))


def check_manifold_extrusion():
    cube = mesh_object("Solid", [
        (-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
        (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1),
    ], [
        (0, 3, 2, 1), (0, 1, 5, 4), (1, 2, 6, 5),
        (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7),
    ])
    result = commands.cmd_edit({
        "target": cube.name, "domain": "mesh", "verb": "extrude",
        "props": {"faces": [5], "offset": [0, 0, 1], "mode": "MANIFOLD"},
    })
    assert result["after"]["faces"] == 10, result
    assert result["after"]["verts"] == 12, result
    import bmesh
    bm = bmesh.new()
    try:
        bm.from_mesh(cube.data)
        assert all(len(edge.link_faces) == 2 for edge in bm.edges), [
            len(edge.link_faces) for edge in bm.edges if len(edge.link_faces) != 2]
    finally:
        bm.free()

    two_faces = mesh_object("TwoFaces", [
        (-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
        (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1),
    ], [
        (0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
        (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7),
    ])
    result = commands.cmd_edit({
        "target": two_faces.name, "domain": "mesh", "verb": "extrude",
        "props": {"faces": [1, 2], "offset": [0, -1, 1], "mode": "MANIFOLD"},
    })
    import bmesh
    bm = bmesh.new()
    try:
        bm.from_mesh(two_faces.data)
        assert all(len(edge.link_faces) == 2 for edge in bm.edges), [
            len(edge.link_faces) for edge in bm.edges if len(edge.link_faces) != 2]
    finally:
        bm.free()

    before = (len(cube.data.vertices), len(cube.data.edges), len(cube.data.polygons))
    try:
        commands.cmd_edit({
            "target": cube.name, "domain": "mesh", "verb": "extrude",
            "props": {"faces": [0, 5], "mode": "MANIFOLD"},
        })
    except CommandError as exc:
        assert exc.code == "E_BAD_ARGS", exc
    else:
        raise AssertionError("disconnected face region was accepted")
    assert before == (len(cube.data.vertices), len(cube.data.edges), len(cube.data.polygons))

    disconnected = mesh_object("Disconnected", [
        (-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
        (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1),
        (4, -1, -1), (6, -1, -1), (6, 1, -1), (4, 1, -1),
        (4, -1, 1), (6, -1, 1), (6, 1, 1), (4, 1, 1),
    ], [
        (0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
        (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7),
        (8, 11, 10, 9), (12, 13, 14, 15), (8, 9, 13, 12),
        (9, 10, 14, 13), (10, 11, 15, 14), (11, 8, 12, 15),
    ])
    try:
        commands.cmd_edit({
            "target": disconnected.name, "domain": "mesh", "verb": "extrude",
            "props": {"faces": [0, 6], "offset": [0, 0, 1], "mode": "MANIFOLD"},
        })
    except CommandError as exc:
        assert exc.code == "E_BAD_ARGS", exc
    else:
        raise AssertionError("disconnected face regions were accepted")


def check_slide():
    obj = mesh_object("Slide", [(0, 0, 0), (2, 0, 0), (2, 1, 0)], [(0, 1, 2)])
    result = commands.cmd_edit({
        "target": obj.name, "domain": "mesh", "verb": "slide",
        "props": {"edge": 1, "verts": [0], "factor": 0.25},
    })
    assert result["before"] == [0.0, 0.0, 0.0], result
    assert result["after"] == [0.5, 0.0, 0.0], result
    assert [round(value, 6) for value in obj.data.vertices[0].co] == [0.5, 0.0, 0.0]
    try:
        commands.cmd_edit({
            "target": obj.name, "domain": "mesh", "verb": "slide",
            "props": {"edge": 1, "verts": [0], "factor": 1.2},
        })
    except CommandError as exc:
        assert exc.code == "E_BAD_ARGS", exc
    else:
        raise AssertionError("factor outside 0..1 was accepted")


check_polyline_cut()
check_manifold_extrusion()
check_slide()
catalog = commands.cmd_catalog({"domain": "mesh", "verb": "free_cut"})
assert set(("face", "start_vert", "end_vert", "points")) <= set(catalog["parameters"]), catalog
extrude_catalog = commands.cmd_catalog({"domain": "mesh", "verb": "extrude"})
assert "MANIFOLD" in extrude_catalog["parameters"]["mode"]["enum"], extrude_catalog
print("POLYLINE_EXTRUSION_OK")

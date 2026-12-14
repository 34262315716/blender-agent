"""Blender 5.3 integration checks for uv_quality, meshx.lod, meshx.collision_proxy.

Run: blender -b --factory-startup --python-exit-code 7 --python tests/blender_uv_lod_proxy_check.py
"""

import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def edit(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb,
                              "props": props or {}})


def make_cube(name="CheckCube"):
    mesh = bpy.data.meshes.new(name + "Mesh")
    verts = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
             (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    faces = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
             (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def set_uv_squares(mesh, origin_list):
    layer = mesh.uv_layers.active or mesh.uv_layers.new(name="UVMap")
    for face_index, polygon in enumerate(mesh.polygons):
        x, y = origin_list[face_index]
        coords = [(x, y), (x + 0.1, y), (x + 0.1, y + 0.1), (x, y + 0.1)]
        for corner, loop_index in enumerate(polygon.loop_indices):
            layer.data[loop_index].uv = coords[corner]


def check_uv_quality():
    cube = make_cube("UVCheck")
    cube.data.uv_layers.new(name="UVMap")
    set_uv_squares(cube.data, [(0.02 + i * 0.15, 0.1) for i in range(6)])
    result = commands.cmd_query({"target": "object", "what": "uv_quality", "name": cube.name})
    assert result["islands"] == 6, result
    assert result["overlaps"]["face_pairs"] == 0, result
    assert result["texel_density"] and result["texel_density"]["mean"] > 0, result
    assert abs(result["uv_area"] - 0.06) < 1e-6, result

    set_uv_squares(cube.data, [(0.1, 0.1)] * 6)
    result = commands.cmd_query({"target": "object", "what": "uv_quality", "name": cube.name})
    assert result["overlaps"]["face_pairs"] >= 1, result
    assert result["overlaps"]["faces"] == 6, result
    print("UV_QUALITY_OK", result["overlaps"]["face_pairs"])

    plain = make_cube("PlainCheck")
    try:
        commands.cmd_query({"target": "object", "what": "uv_quality", "name": plain.name})
        raise AssertionError("expected E_BAD_ARGS for missing UV layer")
    except CommandError as exc:
        assert exc.code == "E_BAD_ARGS", exc.code


def check_lod():
    make_cube("LodSource")
    edit("LodSource", "meshx", "subdivide", {"cuts": 2})
    source = bpy.data.objects.get("LodSource")
    source_faces = len(source.data.polygons)
    result = edit("LodSource", "meshx", "lod", {"levels": 2})
    lods = result["lods"]
    assert [item["name"] for item in lods] == ["LodSource_LOD1", "LodSource_LOD2"], lods
    assert 0 < lods[0]["faces"] <= source_faces, (lods, source_faces)
    assert 0 < lods[1]["faces"] <= lods[0]["faces"], lods
    for item in lods:
        obj = bpy.data.objects.get(item["name"])
        assert obj is not None and len(obj.modifiers) == 0, item
    original = bpy.data.objects.get("LodSource")
    assert original is not None and len(original.modifiers) == 0
    assert len(original.data.polygons) == source_faces, (len(original.data.polygons), source_faces)
    print("LOD_OK", source_faces, lods[0]["faces"], lods[1]["faces"])


def check_collision_proxy():
    source = bpy.data.objects.get("LodSource")
    hull = edit("LodSource", "meshx", "collision_proxy", {"mode": "HULL"})
    assert hull["proxy"] == "LodSource_COL", hull
    assert 0 < hull["faces"] <= len(source.data.polygons), hull
    assert hull["collection"] == "COL_Collision"
    collection = bpy.data.collections.get("COL_Collision")
    assert collection is not None and hull["proxy"] in collection.objects, hull

    other = make_cube("ProxyDec")
    edit("ProxyDec", "meshx", "subdivide", {"cuts": 2})
    before = len(other.data.polygons)
    dec = edit("ProxyDec", "meshx", "collision_proxy", {"mode": "DECIMATE", "ratio": 0.4})
    assert dec["proxy"] == "ProxyDec_COL" and 0 < dec["faces"] < before, (dec, before)
    print("PROXY_OK", hull["faces"], dec["faces"])


check_uv_quality()
check_lod()
check_collision_proxy()
print("UV_LOD_PROXY_OK 5.3")

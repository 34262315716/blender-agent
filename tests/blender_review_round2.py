"""Recheck the six findings of the 2026-12-13 existing-feature review.

    blender -b --factory-startup --python-exit-code 7 --python tests/blender_review_round2.py

Every assertion is about the scene state after the call, not about the reply:
a command that reports an error must leave the datablocks untouched.
"""

import math
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def edit(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb,
                              "props": props or {}})


def rejects(code, func, *args):
    try:
        func(*args)
    except CommandError as exc:
        assert exc.code == code, (code, exc.code, str(exc))
        return exc
    raise AssertionError("expected " + code)


def run():
    # 1. modifier.set: a rejected property must not leave the earlier one applied.
    bpy.ops.mesh.primitive_cube_add(location=(0, 0, 0))
    bpy.context.object.name = "Base"
    edit("Base", "modifier", "add", {"type": "BEVEL", "width": 0.02, "segments": 2})
    bevel = bpy.data.objects["Base"].modifiers["Bevel"]
    assert abs(bevel.width - 0.02) < 1e-9, bevel.width
    rejects("E_BAD_ARGS", edit, "Base", "modifier", "set",
            {"name": "Bevel", "width": 0.1, "not_a_modifier_property": 1})
    assert abs(bevel.width - 0.02) < 1e-9, "width was overwritten: " + repr(bevel.width)
    assert bevel.segments == 2, bevel.segments
    print("SET_PROPS_ATOMIC", bevel.width, bevel.segments)

    # 2. object.geometry: pages cover every face and edge exactly once.
    mesh = bpy.data.objects["Base"].data
    total = len(mesh.polygons) + len(mesh.edges)
    seen = []
    offset = 0
    while True:
        page = commands.cmd_query({"target": "object", "what": "geometry",
                                   "name": "Base", "limit": 4, "offset": offset})
        chunk = [("faces", item["index"]) for item in page["faces"]]
        chunk += [("edges", item["index"]) for item in page["edges"]]
        if not chunk:
            break
        seen.extend(chunk)
        offset += len(chunk)
    assert len(seen) == total, (len(seen), total)
    assert len(set(seen)) == total, "paging repeated an element"
    tail = commands.cmd_query({"target": "object", "what": "geometry",
                               "name": "Base", "limit": 4, "offset": total})
    assert tail["faces"] == [] and tail["edges"] == [], tail
    print("GEOMETRY_PAGING", total, len(seen))

    # 3. scene.list honours offset and reports the next page.
    names = [obj.name for obj in bpy.context.scene.objects]
    assert len(names) >= 3, names
    for index in range(3):
        page = commands.cmd_query({"target": "scene", "what": "list",
                                   "limit": 1, "offset": index})
        assert [item["name"] for item in page["objects"]] == [names[index]], (index, page)
    end = commands.cmd_query({"target": "scene", "what": "list",
                              "limit": 1, "offset": len(names)})
    assert end["objects"] == [] and end["next_offset"] is None, end
    print("SCENE_LIST_OFFSET", names[:3])

    # 4. SURFACE snap: the world nearest point, not the local one.
    bpy.ops.mesh.primitive_cube_add(location=(0, 0, 0))
    slab = bpy.context.object
    slab.name = "Slab"
    slab.scale = (10, 1, 1)
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(8, 0.2, 0))
    mover = bpy.context.object
    mover.name = "Mover"
    bpy.context.view_layer.update()
    result = edit("Mover", "transform", "snap", {"mode": "SURFACE", "to": "Slab"})
    after = [round(value, 6) for value in result["after"]["location"]]
    assert after == [8.0, 1.0, 0.0], after
    assert abs(result["delta"][1] - 0.8) < 1e-6, result["delta"]
    print("SURFACE_SNAP", after, round(result["delta"][1], 6))

    # 5. transform.snap: the axis limit names its frame.
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0.4, 0, 0))
    pivot = bpy.context.object
    pivot.name = "Pivot"
    pivot.rotation_euler = (0, 0, math.pi / 2)
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0, 0, 0))
    rider = bpy.context.object
    rider.name = "Rider"
    rider.parent = pivot
    bpy.context.scene.cursor.location = (2, 3, 0)
    bpy.context.view_layer.update()
    local = edit("Rider", "transform", "snap", {"mode": "CURSOR", "axis": "X"})
    assert local["space"] == "LOCAL", local["space"]
    local_world = [round(value, 6) for value in rider.matrix_world.translation]
    assert local_world == [0.4, 3.0, 0.0], local_world
    rider.location = (0, 0, 0)
    bpy.context.view_layer.update()
    world = edit("Rider", "transform", "snap",
                 {"mode": "CURSOR", "axis": "X", "space": "WORLD"})
    assert world["space"] == "WORLD", world["space"]
    world_after = [round(value, 6) for value in rider.matrix_world.translation]
    assert world_after == [2.0, 0.0, 0.0], world_after
    print("SNAP_SPACE", local_world, world_after)

    # 6. object.create: a rejected shape must not allocate a mesh datablock.
    meshes_before = len(bpy.data.meshes)
    rejects("E_BAD_ARGS", edit, "Bad", "object", "create", {"shape": "typo"})
    assert len(bpy.data.meshes) == meshes_before, (len(bpy.data.meshes), meshes_before)
    assert bpy.data.objects.get("Bad") is None
    print("CREATE_SHAPE", meshes_before)

    print("REVIEW_ROUND2_OK")


run()

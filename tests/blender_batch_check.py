"""Run with blender -b --factory-startup --python-exit-code 7 --python ..."""
import sys
from pathlib import Path
from time import perf_counter

import bpy
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands

assert bpy.app.background and not bpy.data.filepath
for key in ("object.create", "transform.set", "transform.snap", "modifier.add",
            "modifier.set", "material.create", "material.assign", "meshx.primitives"):
    domain, verb = key.split(".")
    example = commands.cmd_catalog(dict(domain=domain, verb=verb))["example"]
    commands.cmd_edit(example)
    commands.cmd_focus({"finish": True})  # the focus lock lets one object be built at a time
assert bpy.data.objects["Cube"].material_slots[-1].material.name == "Clay"
assert abs(bpy.data.objects["Cube"].modifiers["Rim"].width - 0.03) < 1e-6


def grid(n, name):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=n, y_subdivisions=n, size=2)
    obj = bpy.context.object
    obj.name = name
    return obj


large = grid(316, "Grid")
base = dict(target="object", name=large.name)
queries = [dict(base, what="neighbors", props={"index": 42}),
           dict(base, what="loops", props={"edge": 0}),
           dict(base, what="path", props={"from": 0, "to": 500}),
           dict(base, what="connected")]
start = perf_counter()
single = [commands.cmd_query(item) for item in queries]
middle = perf_counter()
batch = commands.cmd_query(dict(queries=queries))
end = perf_counter()
assert single == batch["results"]
print("TOPOLOGY", len(large.data.polygons), "faces", round(middle-start, 3),
      "seconds single", round(end-middle, 3), "seconds batch")


def reference(obj):
    data = obj.data
    return BVHTree.FromPolygons([obj.matrix_world @ v.co for v in data.vertices],
                                [tuple(t.vertices) for t in data.loop_triangles],
                                all_triangles=True)


a, b = grid(70, "A"), grid(70, "B")
b.rotation_euler.x = 1.57
b.location = (.007, .013, .009)
bpy.context.view_layer.update()
assert len(a.data.loop_triangles) * len(b.data.loop_triangles) > 64_000_000
expected = sorted({(a.data.loop_triangles[i].polygon_index, b.data.loop_triangles[j].polygon_index)
                   for i, j in reference(a).overlap(reference(b))})
assert expected
cross = dict(kind="surface_overlap", target="A", other="B", expected=True)
check = commands.cmd_verify({"checks": [cross, dict(cross, expected=False),
                                        dict(cross, target="B", other="A")]})
first, second, reverse = check["results"]
assert first["status"] == "pass" and second["status"] == "fail", check
assert first["face_pairs"] == len(expected) and first["samples"] == list(map(list, expected[:8]))
assert reverse["samples"] == sorted([[j, i] for i, j in expected])[:8]
b.location.y = 10
bpy.context.view_layer.update()
assert commands.cmd_verify({"checks": [dict(cross, expected=False)]})["passed"]
print("BATCH_OK", bpy.app.version_string, len(expected), "face pairs")

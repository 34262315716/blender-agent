"""Large-mesh performance benchmark for uv_quality, meshx.lod and collision_proxy.

Run: blender -b --factory-startup --python-exit-code 7 --python tests/blender_perf_bench.py
"""

import sys
import time
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands  # noqa: E402


def edit(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb,
                              "props": props or {}})


def query(what, name, props=None):
    return commands.cmd_query({"target": "object", "what": what, "name": name,
                               "props": props or {}})


def timed(label, fn):
    started = time.perf_counter()
    result = fn()
    elapsed = time.perf_counter() - started
    print(f"PERF {label} {elapsed:.3f}s")
    return result, elapsed


bpy.ops.mesh.primitive_grid_add(x_subdivisions=316, y_subdivisions=316, size=2)
grid = bpy.context.object
grid.name = "PerfGrid"
faces = len(grid.data.polygons)
print(f"PERF faces {faces}")
assert faces >= 90000, faces
assert len(grid.data.uv_layers) > 0, "grid has no UV layer"

uv, uv_s = timed("uv_quality", lambda: query("uv_quality", "PerfGrid"))
assert uv["what"] == "uv_quality" and uv["polygons"] == faces, uv
print(f"PERF uv_quality islands={uv['islands']} overlaps={uv['overlaps']['face_pairs']}")

lod, lod_s = timed("meshx.lod", lambda: edit("PerfGrid", "meshx", "lod", {"levels": 2}))
assert len(lod["lods"]) == 2, lod
print(f"PERF lod faces {lod['lods'][0]['faces']} -> {lod['lods'][1]['faces']}")

proxy, proxy_s = timed("collision_proxy_decimate",
                       lambda: edit("PerfGrid", "meshx", "collision_proxy",
                                    {"mode": "DECIMATE", "ratio": 0.2}))
assert proxy["proxy"] == "PerfGrid_COL", proxy
print(f"PERF proxy_decimate faces={proxy['faces']}")

edit("PerfGrid_COL", "object", "delete", {})
hull, hull_s = timed("collision_proxy_hull",
                     lambda: edit("PerfGrid", "meshx", "collision_proxy",
                                  {"mode": "HULL"}))
assert hull["proxy"] == "PerfGrid_COL", hull
print(f"PERF proxy_hull faces={hull['faces']}")
print("PERF_OK 5.3")

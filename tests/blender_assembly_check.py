"""Check world-space measurements in a fresh process and again after reopening."""
import json
import math
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands
from bkit.protocol import CommandError


def create(name, **props):
    commands.cmd_focus({"finish": True})
    commands.cmd_edit(dict(domain="object", verb="create", target=name, props=props))
    commands.cmd_focus({"finish": True})
    return bpy.data.objects[name]


def build():
    parent = create("Support", type="EMPTY", location=[4, 0, 1.0005], scale=[2, 1, 1])
    foot = create("Foot", size=2)
    foot.parent = parent
    foot.rotation_euler.z = math.pi / 4
    array = foot.modifiers.new("Pair", "ARRAY")
    array.count = 2
    array.relative_offset_displace = [2, 0, 0]
    create("Horizontal", verts=[[-1,-1,0],[1,-1,0],[1,1,0],[-1,1,0]], faces=[[0,1,2,3]])
    create("Vertical", verts=[[0,-1,-1],[0,1,-1],[0,1,1],[0,-1,1]], faces=[[0,1,2,3]])
    create("Inside", size=0.1)
    create("CornerA", verts=[[0,0,0],[2,0,0],[0,2,0]], faces=[[0,1,2]])
    create("CornerB", verts=[[2,2,-1],[1.5,2,1],[2,1.5,1]], faces=[[0,1,2]])
    create("Column", size=2, location=[4,0,2.5])
    bpy.context.view_layer.update()


def verify():
    count = len(bpy.data.meshes)
    dirty = bpy.data.is_dirty
    query = dict(target="object", what="bounds", name="Foot")
    data = commands.cmd_query(query)
    assert data["space"] == "WORLD" and data["evaluated"]
    assert math.isclose(data["min"][0], 4 - 2 * math.sqrt(2), abs_tol=1e-5), data
    assert math.isclose(data["max"][0], 4 + 6 * math.sqrt(2), abs_tol=1e-5), data
    assert math.isclose(data["min"][2], 0.0005, abs_tol=1e-6), data
    assert math.isclose(data["size"][2], 2, abs_tol=1e-6)
    gap = dict(kind="ground_gap", target="Foot", expected=0.0005, tolerance=1e-6)
    cross = dict(kind="surface_overlap", target="Horizontal", other="Vertical", expected=True)
    tests = [gap, cross, dict(kind="surface_overlap", target="Cube", other="Inside"),
             dict(kind="surface_overlap", target="CornerA", other="CornerB"),
             dict(kind="surface_overlap", target="Foot", other="Column", expected=True)]
    result = commands.cmd_verify({"checks": tests})
    assert result["passed"], result
    pair = result["results"][1]
    assert pair["face_pairs"] == 1 and pair["samples"] == [[0,0]], pair
    failures = [{**gap, "plane_z": 0.1}, {**cross, "expected": False},
                {**cross, "other": "Horizontal"}, {**gap, "target": "Missing"}]
    report = commands.cmd_verify({"checks": failures})
    assert not report["passed"] and all(r["status"] == "fail" for r in report["results"])
    assert report["results"][0]["actual"] < 0
    assert report["results"][2]["code"] == "E_BAD_ARGS"
    assert report["results"][3]["code"] == "E_NOT_FOUND"
    try:
        commands.cmd_query({**query, "name": "Support"})
    except CommandError as exc:
        assert exc.code == "E_BAD_ARGS"
    else:
        raise AssertionError("non-mesh bounds accepted")
    assert len(bpy.data.meshes) == count and bpy.data.is_dirty == dirty
    print("ASSEMBLY_OK", json.dumps(result, allow_nan=False, sort_keys=True))


if not bpy.data.filepath:
    assert bpy.app.background and not bpy.data.is_dirty
    build()
    if "--" in sys.argv:
        path = Path(sys.argv[sys.argv.index("--") + 1])
        assert path.is_absolute() and not path.exists() and path.suffix == ".blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
verify()

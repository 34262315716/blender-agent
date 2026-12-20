"""Run in a fresh factory-startup process, with or without -b."""

import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
import bkit
from bkit import commands, session
from bkit.protocol import CommandError


def rejects(code, func, args):
    try:
        func(args)
    except CommandError as exc:
        assert exc.code == code, (code, exc.code, str(exc))
        return
    raise AssertionError(f"expected {code}")


def run():
    assert not bpy.data.filepath and not bpy.data.is_dirty and bpy.context.mode == "OBJECT"
    directory = Path(tempfile.mkdtemp(prefix="bkit_check_"))
    os.environ["BKIT_HOME"] = str(directory)
    from bkit.server import Server
    bkit.Server = lambda executor, **kw: Server(executor, port=0)
    bkit.register()
    assert bpy.app.timers.is_registered(bkit._pump)
    save = {"domain": "file", "verb": "save_as", "props": {"path": str(directory / "main.blend")}}
    commands.cmd_edit(save)
    change = dict(domain="transform", target="Cube", verb="set", props={"location": [8, 0, 0]})
    commands.cmd_edit(change)
    if not bpy.app.background:
        assert bpy.data.is_dirty
    new = {"domain": "file", "verb": "new"}
    rejects("E_CONFLICT", commands.cmd_edit, new)
    commands.cmd_edit({**save, "props": {"path": str(directory / "copy.blend"), "copy": True}})
    assert session.is_dirty(), "saving a copy cleared the active file's dirty flag"
    rejects("E_CONFLICT", commands.cmd_edit, new)
    commands.cmd_edit({"domain": "file", "verb": "save"})
    if not bpy.app.background:
        # The window manager clears is_dirty on the next redraw.
        yield 0.25
    assert not session.is_dirty()
    bpy.ops.ed.undo_push(message="Earlier user edit")
    scale = {**change, "props": {"scale": [2, 2, 2]}}
    boolean = dict(domain="modifier", verb="add", target="Cube",
                   props={"type": "BOOLEAN", "object": "Cutter"})
    for dry in (True, False):
        rejects("E_NOT_FOUND", commands.cmd_txn, {"steps": [scale, boolean], "dry_run": dry})
        rejects("E_FORBIDDEN", commands.cmd_txn, {"steps": [scale, new], "dry_run": dry})
        reset = {"domain": "workflow", "verb": "reset"}
        original_workflow = {"active": True, "phase": "model", "edit_count": 0}
        session.workflow_set(original_workflow.copy())
        rejects("E_FORBIDDEN", commands.cmd_txn, {"steps": [scale, reset], "dry_run": dry})
        assert session.workflow_get() == original_workflow
        session.workflow_clear()
    create = dict(domain="object", verb="create", target="Cutter")
    invalid = {**boolean, "props": {"type": "BEVEL", "bogus_setting": 1}}
    rejects("E_BAD_ARGS", commands.cmd_txn, {"steps": [scale, create, boolean, invalid]})
    invalid_runtime = dict(domain="mesh", verb="bevel", target="Cube", props={"edges": [1000], "width": 0.01})
    rejects("E_TXN", commands.cmd_txn, {"steps": [scale, create, boolean, invalid_runtime], "dry_run": False})
    cube = bpy.data.objects["Cube"]
    assert cube.location.x == 8 and tuple(cube.scale) == (1, 1, 1)
    assert not cube.modifiers and "Cutter" not in bpy.data.objects
    commands.cmd_txn({"steps": [scale, create, boolean], "dry_run": False})
    assert bpy.data.objects["Cube"].modifiers[0].object.name == "Cutter"
    assert "FINISHED" in bpy.ops.ed.undo()
    cube = bpy.data.objects["Cube"]
    assert cube.location.x == 8 and tuple(cube.scale) == (1, 1, 1)
    assert not cube.modifiers and "Cutter" not in bpy.data.objects
    commands.cmd_edit(dict(domain="object", verb="set_visible", target="Cube", props={"viewport": False}))
    assert not next(r["visible"] for r in commands.cmd_scene_list({})["objects"] if r["name"] == "Cube")
    bpy.data.objects.new("Unlinked", None)
    assert not commands.cmd_verify({"checks": [{"kind": "exists", "target": "Unlinked"}]})["passed"]
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 134
    first = scene.camera
    scene.camera = None
    rejects("E_NOT_FOUND", commands.cmd_see, {"samples": 2})
    assert scene.cycles.samples == 134
    scene.camera = first
    alternate = first.copy()
    scene.collection.objects.link(alternate)
    photo = commands.cmd_see({"width": 64, "height": 64, "samples": 1, "camera": alternate.name})
    assert photo["camera"] == alternate.name and scene.camera == first and scene.cycles.samples == 134
    assert commands.cmd_edit({**new, "props": {"discard_unsaved": True}})["reload_scheduled"]
    rejects("E_CONFLICT", commands.cmd_edit, change)
    bkit.unregister()
    assert not bpy.app.timers.is_registered(bkit._pump)
    session.require_ready()
    print("RELIABILITY_OK", bpy.app.version_string, "background", bpy.app.background, flush=True)


checks = run()
if bpy.app.background:
    list(checks)
else:
    def check_gui():
        try:
            return next(checks)
        except StopIteration:
            pass
        except Exception:
            traceback.print_exc()
        bpy.ops.wm.quit_blender()
        return None

    bpy.app.timers.register(check_gui, first_interval=0.6)

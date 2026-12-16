"""Blender 5.3 integration check: selection query, workflow gates, ui.view."""

import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def edit(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb,
                              "props": props or {}})


def query(what, name, props=None):
    return commands.cmd_query({"target": "object", "what": what, "name": name,
                               "props": props or {}})


def rejects(expected, fn):
    try:
        fn()
    except CommandError as exc:
        assert exc.code == expected, (exc.code, exc.message)
        return exc
    raise AssertionError(f"expected {expected}")


verts = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
         (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
faces = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
         (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
edit("WfCube", "object", "create", {"verts": verts, "faces": faces})

# 1. selection query + transform default in EDIT mode
edit("WfCube", "meshx", "mode", {"mode": "EDIT"})
edit("WfCube", "mesh", "select", {"verts": [0, 1], "mode": "SET"})
selection = query("selection", "WfCube")
assert selection["mode"] == "EDIT", selection
assert selection["selected"]["verts"] == [0, 1], selection
assert selection["counts"]["verts"] == 2, selection
result = edit("WfCube", "mesh", "transform", {"offset": [0, 0, 1]})
assert result["moved"] == 2, result
edit("WfCube", "meshx", "mode", {"mode": "OBJECT"})
print("SELECTION_EDIT_OK", flush=True)

# 2. workflow gates
edit("WfCube", "workflow", "start", {"reference": "ref.png"})
rejects("E_GATE", lambda: edit("WfCube", "transform", "set", {"location": [1, 0, 0]}))
edit("WfCube", "workflow", "measure", {"data": {"WfCube": [2, 2, 2]}})
rejects("E_GATE", lambda: edit("WfCube", "transform", "set", {"location": [1, 0, 0]}))
edit("WfCube", "workflow", "plan", {"parts": [{"name": "WfCube"}], "review_every": 2})
edit("WfCube", "transform", "set", {"location": [1, 0, 0]})
edit("WfCube", "transform", "set", {"location": [2, 0, 0]})
rejects("E_GATE", lambda: edit("WfCube", "transform", "set", {"location": [3, 0, 0]}))
edit("WfCube", "workflow", "review", {"gaps": ["too wide"]})
edit("WfCube", "transform", "set", {"location": [3, 0, 0]})
edit("WfCube", "workflow", "check", {"passed": True, "evidence": {"dimensions": [2, 2, 2]}})
commands.cmd_focus({"finish": True})
edit("WfCube", "workflow", "finish", {})
edit("WfCube", "workflow", "done", {})
edit("WfCube", "workflow", "reset", {})
print("WORKFLOW_OK", flush=True)

# 3. ui.view: works when a window exists (also in -b on Blender 5.3), else E_FORBIDDEN
try:
    view = edit("", "ui", "view", {"direction": "front", "perspective": "ORTHO"})
    assert view["view_perspective"] == "ORTHO", view
    assert abs(view["view_rotation"][0] - 0.7071) < 0.01, view
    print("UI_VIEW_OK", flush=True)
except CommandError as exc:
    assert exc.code == "E_FORBIDDEN", exc.code
    print("UI_VIEW_HEADLESS_OK", flush=True)
# 4. edit result carries a state summary (mode, focus, mesh counts, selection)
commands.cmd_focus({"object": "WfCube"})
check = edit("WfCube", "transform", "set", {"location": [0, 0, 0]})
state = check["state"]
assert state["focus"] == "WfCube", state
assert state["object"]["name"] == "WfCube", state
assert state["object"]["verts"] == 8, state
assert state["object"]["selected"]["verts"] == 2, state
assert state["workflow"] is None, state
print("EDIT_STATE_OK", flush=True)
print("WORKFLOW_VIEW_OK", flush=True)

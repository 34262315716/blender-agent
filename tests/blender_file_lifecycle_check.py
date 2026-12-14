"""Blender 5.3 integration checks for the file lifecycle verbs (save/save_as/quit)."""
import os
import sys
import tempfile
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def edit(domain, verb, props=None):
    return commands.cmd_edit({"target": "", "domain": domain, "verb": verb, "props": props or {}})


def run():
    folder = tempfile.mkdtemp(prefix="bkit_file_check_")
    target = os.path.join(folder, "check.blend")
    result = edit("file", "save_as", {"path": target})
    assert result["saved"] == target and os.path.exists(target), result
    assert result["bytes"] > 0, result
    result = edit("file", "save", {})
    assert result["saved"] == target, result

    bpy.data.objects.new("TempMark", None)
    bpy.context.scene.collection.objects.link(bpy.data.objects["TempMark"])
    bpy.context.view_layer.objects.active = bpy.data.objects["TempMark"]
    # Leave a dirty flag by calling the plugin's mark helper (same as edit does).
    from bkit import session
    session.mark_edited()
    try:
        edit("file", "quit", {})
        raise AssertionError("expected E_CONFLICT while dirty")
    except CommandError as exc:
        assert exc.code == "E_CONFLICT", exc.code

    # Saving clears the dirty marker, so quit is allowed and defers the exit.
    result = edit("file", "save", {})
    assert result["saved"] == target, result
    result = edit("file", "quit", {})
    assert result["quit_scheduled"] is True, result
    print("FILE_LIFECYCLE_OK")


run()

"""Registered commands. Only these touch bpy."""

from __future__ import annotations

from typing import Any

import bpy

import json

from bkit import domains, txn
from bkit.executor import Executor
from bkit.protocol import CommandError

VERSION = "0.1.0"


def _object(name: str) -> Any:
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
    return obj


def cmd_ping(args: dict) -> dict:
    return {"pong": True, "version": VERSION, "blender": bpy.app.version_string}


def cmd_scene_list(args: dict) -> dict:
    limit = args.get("limit", 200)
    if not isinstance(limit, int) or limit <= 0:
        raise CommandError("E_BAD_ARGS", "limit must be a positive integer")
    objects = []
    for obj in bpy.context.scene.objects[:limit]:
        objects.append({
            "name": obj.name,
            "type": obj.type,
            "location": list(obj.location),
            "dimensions": list(obj.dimensions),
            "visible": not obj.hide_get(),
        })
    return {"scene": bpy.context.scene.name, "count": len(bpy.context.scene.objects), "objects": objects}


def cmd_object_get(args: dict) -> dict:
    name = args.get("name")
    if not isinstance(name, str) or not name:
        raise CommandError("E_BAD_ARGS", "name is required")
    obj = _object(name)
    return {
        "name": obj.name,
        "type": obj.type,
        "location": list(obj.location),
        "rotation_euler": list(obj.rotation_euler),
        "scale": list(obj.scale),
        "dimensions": list(obj.dimensions),
        "parent": obj.parent.name if obj.parent else None,
        "modifiers": [m.name for m in obj.modifiers],
    }


def cmd_object_set(args: dict) -> dict:
    name = args.get("name")
    if not isinstance(name, str) or not name:
        raise CommandError("E_BAD_ARGS", "name is required")
    obj = _object(name)
    before = {"location": list(obj.location), "scale": list(obj.scale), "rotation_euler": list(obj.rotation_euler)}
    changed = []
    for key in ("location", "scale", "rotation_euler"):
        if key not in args:
            continue
        value = args[key]
        if not isinstance(value, (list, tuple)) or len(value) != 3:
            raise CommandError("E_BAD_ARGS", f"{key} must be three numbers")
        setattr(obj, key, [float(v) for v in value])
        changed.append(key)
    if not changed:
        raise CommandError("E_BAD_ARGS", "nothing to set: pass location, scale or rotation_euler")
    bpy.context.view_layer.update()
    return {
        "name": obj.name,
        "changed": changed,
        "before": before,
        "after": {"location": list(obj.location), "scale": list(obj.scale), "rotation_euler": list(obj.rotation_euler)},
    }


def cmd_catalog(args: dict) -> dict:
    return domains.catalog(str(args.get("domain", "")), str(args.get("verb", "")))


def cmd_query(args: dict) -> dict:
    """Read-only lookups. Never mutates the scene."""
    target = args.get("target")
    what = args.get("what")
    if target == "scene" and what == "list":
        return cmd_scene_list(args)
    if target == "object" and what == "get":
        return cmd_object_get({"name": args.get("name")})
    if target == "object" and what == "modifiers":
        name = args.get("name")
        if not isinstance(name, str) or not name:
            raise CommandError("E_BAD_ARGS", "name is required")
        obj = _object(name)
        return {
            "name": obj.name,
            "modifiers": [
                {"name": m.name, "type": m.type, "show_viewport": m.show_viewport}
                for m in obj.modifiers
            ],
        }
    raise CommandError("E_BAD_ARGS", f"unsupported query target/what: {target!r}/{what!r}")


def cmd_edit(args: dict) -> dict:
    """One object, one verb, one step."""
    return domains.edit(
        args.get("target", ""),
        args.get("domain", ""),
        args.get("verb", ""),
        args.get("props") or {},
    )


def cmd_txn(args: dict) -> dict:
    """Batch of steps; dry-run by default, one undo step when applied."""
    steps = args.get("steps")
    if not isinstance(steps, list) or not steps:
        raise CommandError("E_BAD_ARGS", "steps must be a non-empty list")
    if len(steps) > txn.MAX_STEPS:
        raise CommandError("E_BAD_ARGS", f"at most {txn.MAX_STEPS} steps per transaction")
    dry_run = args.get("dry_run", True)
    if not isinstance(dry_run, bool):
        raise CommandError("E_BAD_ARGS", "dry_run must be a boolean")
    if dry_run:
        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                raise CommandError("E_BAD_ARGS", f"step {index} must be an object")
            try:
                domains.validate(step.get("target", ""), step.get("domain", ""),
                                 step.get("verb", ""), step.get("props") or {})
            except CommandError as exc:
                raise CommandError(exc.code, f"step {index}: {exc.message}") from exc
        return {"dry_run": True, "steps": len(steps)}
    result = bpy.ops.bkit.txn_apply(steps_json=json.dumps(steps))
    if "FINISHED" not in result:
        raise CommandError("E_TXN", txn.LAST_ERROR or "transaction cancelled")
    return {"dry_run": False, "applied": len(steps)}


def _vec3_close(actual: Any, expected: Any, tolerance: float) -> tuple[bool, list[float]]:
    if not isinstance(expected, (list, tuple)) or len(expected) != 3:
        raise CommandError("E_BAD_ARGS", "expected must be three numbers")
    diff = [float(a) - float(e) for a, e in zip(list(actual), expected)]
    return all(abs(d) <= tolerance for d in diff), diff


CHECKS = ("exists", "modifier", "dimension", "location", "count", "material")


def cmd_verify(args: dict) -> dict:
    """Deterministic acceptance checks. Read-only; never repairs."""
    checks = args.get("checks")
    if not isinstance(checks, list) or not checks:
        raise CommandError("E_BAD_ARGS", "checks must be a non-empty list")
    tolerance = float(args.get("tolerance", 1e-3))
    results = []
    for index, check in enumerate(checks):
        if not isinstance(check, dict):
            raise CommandError("E_BAD_ARGS", f"check {index} must be an object")
        kind = check.get("kind")
        target = check.get("target", "")
        entry = {"index": index, "kind": kind, "target": target}
        try:
            if kind == "count":
                expected = check.get("expected")
                actual = len(bpy.context.scene.objects)
                entry.update(status="pass" if actual == expected else "fail", expected=expected, actual=actual)
            elif kind == "exists":
                entry.update(status="pass" if bpy.data.objects.get(target) else "fail",
                             expected="object exists", actual=bool(bpy.data.objects.get(target)))
            elif kind == "modifier":
                obj = _object(target)
                name = check.get("name", "")
                found = any(m.name == name for m in obj.modifiers)
                entry.update(status="pass" if found else "fail", expected=name,
                             actual=[m.name for m in obj.modifiers])
            elif kind in ("dimension", "location"):
                obj = _object(target)
                ok, diff = _vec3_close(getattr(obj, "dimensions" if kind == "dimension" else "location"),
                                       check.get("expected"), tolerance)
                entry.update(status="pass" if ok else "fail", expected=check.get("expected"),
                             actual=list(getattr(obj, "dimensions" if kind == "dimension" else "location")),
                             delta=diff)
            elif kind == "material":
                obj = _object(target)
                slots = [slot.material.name if slot.material else None for slot in obj.material_slots]
                entry.update(status="pass" if any(slots) else "fail", expected="a material", actual=slots)
            else:
                entry.update(status="skipped", actual=f"unknown check kind {kind!r}",
                             allowed=list(CHECKS))
        except CommandError as exc:
            entry.update(status="fail", actual=f"{exc.code}: {exc.message}")
        results.append(entry)
    passed = all(item["status"] == "pass" for item in results)
    return {"passed": passed, "results": results}

def cmd_see(args: dict) -> dict:
    """Render the scene camera to a PNG and return it base64 encoded."""
    import base64
    import os
    import tempfile

    scene = bpy.context.scene
    if scene.camera is None:
        raise CommandError("E_NOT_FOUND", "scene has no active camera")
    width = args.get("width", 640)
    height = args.get("height", 480)
    if not isinstance(width, int) or not isinstance(height, int):
        raise CommandError("E_BAD_ARGS", "width and height must be integers")
    if not (64 <= width <= 2048 and 64 <= height <= 2048):
        raise CommandError("E_BAD_ARGS", "width and height must be within 64..2048")
    saved = {
        "x": scene.render.resolution_x,
        "y": scene.render.resolution_y,
        "pct": scene.render.resolution_percentage,
        "fmt": scene.render.image_settings.file_format,
        "path": scene.render.filepath,
    }
    try:
        scene.render.resolution_x = width
        scene.render.resolution_y = height
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        handle, path = tempfile.mkstemp(suffix=".png", prefix="bkit_see_")
        os.close(handle)
        try:
            scene.render.filepath = path
            bpy.ops.render.render(write_still=True)
            with open(path, "rb") as stream:
                data = stream.read()
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
    finally:
        scene.render.resolution_x = saved["x"]
        scene.render.resolution_y = saved["y"]
        scene.render.resolution_percentage = saved["pct"]
        scene.render.image_settings.file_format = saved["fmt"]
        scene.render.filepath = saved["path"]
    if not data.startswith(b"\x89PNG"):
        raise CommandError("E_INTERNAL", "render did not produce a PNG")
    return {
        "image": base64.b64encode(data).decode("ascii"),
        "bytes": len(data),
        "width": width,
        "height": height,
    }

def cmd_exec(args: dict) -> dict:
    """Escape hatch. Disabled unless the user turns it on in preferences."""
    import contextlib
    import io

    entry = bpy.context.preferences.addons.get("bkit")
    options = entry.preferences if entry is not None else None
    if options is None or not getattr(options, "allow_exec", False):
        raise CommandError("E_FORBIDDEN",
                           "bkit_exec is disabled; enable it in the add-on preferences")
    code = args.get("code")
    if not isinstance(code, str) or not code.strip():
        raise CommandError("E_BAD_ARGS", "code must be a non-empty string")
    namespace: dict = {"bpy": bpy, "result": None}
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            exec(compile(code, "<bkit_exec>", "exec"), namespace)
    except BaseException as exc:  # noqa: BLE001 - reported to the caller
        raise CommandError("E_EXEC", f"{type(exc).__name__}: {exc}") from exc
    result = namespace.get("result")
    if result is not None and not isinstance(result, (dict, list, str, int, float, bool)):
        result = repr(result)
    return {"stdout": out.getvalue()[-8000:], "stderr": err.getvalue()[-8000:], "result": result}

def register(executor: Executor) -> None:
    executor.register("sys.ping", cmd_ping)
    executor.register("bkit_txn", cmd_txn)
    executor.register("bkit_verify", cmd_verify)
    executor.register("bkit_see", cmd_see)
    executor.register("bkit_exec", cmd_exec)
    executor.register("bkit_catalog", cmd_catalog)
    executor.register("bkit_query", cmd_query)
    executor.register("bkit_edit", cmd_edit)
    executor.register("scene.list", cmd_scene_list)
    executor.register("object.get", cmd_object_get)
    executor.register("object.set", cmd_object_set)
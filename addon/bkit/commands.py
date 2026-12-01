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


def register(executor: Executor) -> None:
    executor.register("sys.ping", cmd_ping)
    executor.register("bkit_txn", cmd_txn)
    executor.register("bkit_catalog", cmd_catalog)
    executor.register("bkit_query", cmd_query)
    executor.register("bkit_edit", cmd_edit)
    executor.register("scene.list", cmd_scene_list)
    executor.register("object.get", cmd_object_get)
    executor.register("object.set", cmd_object_set)

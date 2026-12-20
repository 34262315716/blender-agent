"""Registered commands. Only these touch bpy."""

from __future__ import annotations

import json
import math
import os
from uuid import uuid4
from typing import Any

import bpy

from bkit import domains, domains_mesh_editing, mesh_util, plan, session, txn
from bkit.assembly import Assembly
from bkit.executor import Executor
from bkit.protocol import MAX_FRAME, CommandError

VERSION = "0.2.0"
_INSTANCE_ID = uuid4().hex


def _object(name: str) -> Any:
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
    return obj


def _document_identity() -> dict:
    try:
        blend = bpy.data.filepath
    except Exception:  # noqa: BLE001 - startup teardown
        blend = ""
    return {"instance": _INSTANCE_ID, "epoch": session.file_epoch(), "pid": os.getpid(), "file": blend}


def cmd_ping(args: dict) -> dict:
    identity = _document_identity()
    return {
        "pong": True,
        "version": VERSION,
        "blender": bpy.app.version_string,
        "pid": identity["pid"],
        "file": identity["file"],
        "identity": identity,
    }


def cmd_scene_list(args: dict) -> dict:
    limit = args.get("limit", 200)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise CommandError("E_BAD_ARGS", "limit must be a positive integer")
    offset = args.get("offset", 0)
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise CommandError("E_BAD_ARGS", "offset must be a non-negative integer")
    scene = bpy.context.scene
    total = len(scene.objects)
    objects = []
    # Slicing the collection is what honours offset; the old code read
    # objects[:limit] and returned page one for every offset.
    for obj in scene.objects[offset:offset + limit]:
        objects.append({
            "name": obj.name,
            "type": obj.type,
            "location": list(obj.location),
            "dimensions": list(obj.dimensions),
            "visible": obj.visible_get(),
        })
    next_offset = offset + len(objects)
    return {"scene": scene.name, "count": total, "offset": offset,
            "objects": objects,
            "next_offset": next_offset if next_offset < total else None}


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
        "mode": getattr(obj, "mode", "OBJECT"),
    }


def cmd_object_set(args: dict) -> dict:
    session.require_ready()
    name = args.get("name")
    if not isinstance(name, str) or not name:
        raise CommandError("E_BAD_ARGS", "name is required")
    obj = _object(name)
    before = {"location": list(obj.location), "scale": list(obj.scale), "rotation_euler": list(obj.rotation_euler)}
    values = {}
    for key in ("location", "scale", "rotation_euler"):
        if key not in args:
            continue
        value = args[key]
        if not isinstance(value, (list, tuple)) or len(value) != 3:
            raise CommandError("E_BAD_ARGS", f"{key} must be three numbers")
        values[key] = [float(v) for v in value]
    if not values:
        raise CommandError("E_BAD_ARGS", "nothing to set: pass location, scale or rotation_euler")
    for key, value in values.items():
        setattr(obj, key, value)
    bpy.context.view_layer.update()
    session.mark_edited("bkit object.set")
    return {
        "name": obj.name,
        "changed": list(values),
        "before": before,
        "after": {"location": list(obj.location), "scale": list(obj.scale), "rotation_euler": list(obj.rotation_euler)},
    }


def cmd_catalog(args: dict) -> dict:
    if "search" in args:
        from bkit.catalog_help import search
        query, limit = args["search"], args.get("limit", 5)
        if (not isinstance(query, str) or not query.strip() or len(query) > 200
                or type(limit) is not int or not 1 <= limit <= 10 or args.keys() - {"search", "limit"}):
            raise CommandError("E_BAD_ARGS", "pass only search (1..200 chars) and optional limit (1..10)")
        return {"search": query, "matches": search(query, domains.DOMAINS, limit)}
    return domains.catalog(str(args.get("domain", "")), str(args.get("verb", "")))


def cmd_query(args: dict) -> dict:
    """Read-only lookups. Never mutates the scene."""
    if "queries" not in args:
        return _query_one(args, {})
    items = args["queries"]
    if len(args) != 1 or not isinstance(items, list) or not 1 <= len(items) <= 32:
        raise CommandError("E_BAD_ARGS", "pass only queries, a list of 1..32 single queries")
    if any(not isinstance(item, dict) or "queries" in item for item in items):
        raise CommandError("E_BAD_ARGS", "queries must be objects and cannot nest")
    cache = {}
    results = []
    # Leave room for the transport envelope. Stop before accumulating many
    # individually valid but collectively oversized connected-component lists.
    remaining = MAX_FRAME - 4096
    for index, item in enumerate(items):
        try:
            result = _query_one(item, cache)
        except CommandError as exc:
            raise CommandError(exc.code, f"queries[{index}]: {exc.message}") from exc
        remaining -= len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 1
        if remaining < 0:
            raise CommandError("E_LIMIT", f"queries[{index}] exceeds batch response budget, split the batch")
        results.append(result)
    return {"results": results}


def _query_one(args: dict, cache: dict) -> dict:
    target = args.get("target")
    what = args.get("what")
    if target == "scene" and what == "list":
        return cmd_scene_list(args)
    if target == "object" and what == "get":
        return cmd_object_get({"name": args.get("name")})
    if target == "object" and what == "bounds":
        name = args.get("name")
        if "assembly" not in cache:
            cache["assembly"] = Assembly()
        return {"name": name, "what": what, "space": "WORLD", "evaluated": True,
                **cache["assembly"].bounds(name)}
    if target == "object" and what == "surface_relation":
        name = args.get("name")
        props = args.get("props", {})
        if not isinstance(props, dict):
            raise CommandError("E_BAD_ARGS", "props must be an object")
        other = props.get("other")
        if not isinstance(other, str) or not other:
            raise CommandError("E_BAD_ARGS", "surface_relation needs props.other")
        if "assembly" not in cache:
            cache["assembly"] = Assembly()
        return cache["assembly"].surface_relation(name, other, props)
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
    if target == "object" and what in ("neighbors", "loops", "connected", "path", "mesh_quality", "uv_quality"):
        name = args.get("name")
        if not isinstance(name, str) or not name:
            raise CommandError("E_BAD_ARGS", "name is required")
        props = args.get("props", {})
        if not isinstance(props, dict):
            raise CommandError("E_BAD_ARGS", "props must be an object")
        return domains_mesh_editing.query(_object(name), what, props, cache)
    if target == "object" and what == "selection":
        name = args.get("name")
        if not isinstance(name, str) or not name:
            raise CommandError("E_BAD_ARGS", "name is required")
        return domains_mesh_editing.selection_query(_object(name))
    if target == "object" and what == "vertices":
        name = args.get("name")
        if not isinstance(name, str) or not name:
            raise CommandError("E_BAD_ARGS", "name is required")
        limit = args.get("limit", 200)
        offset = args.get("offset", 0)
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise CommandError("E_BAD_ARGS", "limit must be a positive integer")
        if limit > 5000:
            raise CommandError("E_BAD_ARGS", "limit must be at most 5000")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise CommandError("E_BAD_ARGS", "offset must be a non-negative integer")
        props = args.get("props", {})
        if not isinstance(props, dict):
            raise CommandError("E_BAD_ARGS", "props must be an object")
        return domains_mesh_editing.vertex_query(_object(name), props, limit, offset)
    if target == "object" and what == "geometry":
        name = args.get("name")
        if not isinstance(name, str) or not name:
            raise CommandError("E_BAD_ARGS", "name is required")
        limit = args.get("limit", 200)
        offset = args.get("offset", 0)
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise CommandError("E_BAD_ARGS", "limit must be a positive integer")
        if limit > 5000:
            raise CommandError("E_BAD_ARGS", "limit must be at most 5000")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise CommandError("E_BAD_ARGS", "offset must be a non-negative integer")
        return domains_mesh_editing.element_geometry(_object(name), "both", limit, offset)
    if target == "object" and what in ("faces", "edges"):
        # Index listing for the selection sets that mesh.extrude/inset/bevel
        # take; without it a caller cannot name the part it wants to edit.
        name = args.get("name")
        if not isinstance(name, str) or not name:
            raise CommandError("E_BAD_ARGS", "name is required")
        obj = _object(name)
        if obj.type != "MESH" or obj.data is None:
            raise CommandError("E_BAD_ARGS", f"{name!r} is {obj.type}, not a MESH")
        limit = args.get("limit", 200)
        offset = args.get("offset", 0)
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise CommandError("E_BAD_ARGS", "limit must be a positive integer")
        if limit > 5000:
            raise CommandError("E_BAD_ARGS", "limit must be at most 5000")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise CommandError("E_BAD_ARGS", "offset must be a non-negative integer")
        props = args.get("props") or {}
        if not isinstance(props, dict):
            raise CommandError("E_BAD_ARGS", "props must be an object")
        if props.get("geometry"):
            return domains_mesh_editing.element_geometry(obj, what, limit, offset)
        from bkit import mesh_util
        with mesh_util.read_mesh(obj) as read:
            elements = read.polygons if what == "faces" else read.edges
            total = len(elements)
            items = []
            for index in range(offset, min(offset + limit, total)):
                element = elements[index]
                entry = {"index": index, "vertices": list(element.vertices)}
                if what == "faces":
                    entry["material_index"] = element.material_index
                items.append(entry)
            return {"name": obj.name, "what": what, "total": total, "offset": offset,
                    "items": items}
    raise CommandError("E_BAD_ARGS", f"unsupported query target/what: {target!r}/{what!r}")


FOCUS_DOMAINS = {
    "object", "mesh", "meshx", "modifier", "material", "transform", "constraint",
    "data", "sculpt", "uv", "lattice", "armature", "animation",
}
# Material verbs whose target is a material datablock name, not an object.
NON_OBJECT_VERBS = {
    ("material", "create"), ("material", "duplicate"), ("material", "remove"),
}


def _focus_gate(target: str, domain: str, verb: str) -> None:
    """While an object is in focus, edits must stay on that object."""
    focus = session.focus_get()
    if session.focus_mode() == "assembly" or focus is None or not target or target == focus:
        return
    if domain not in FOCUS_DOMAINS or verb in ("list", "get", "status"):
        return
    if (domain, verb) in NON_OBJECT_VERBS:
        return
    state = session.workflow_get() or {}
    needs_check = state.get("phase") == "model" and state.get("checked_object") != focus
    next_call = ({"tool": "bkit_catalog", "arguments": {"domain": "workflow", "verb": "check"}}
                 if needs_check else {"tool": "bkit_focus", "arguments": {"finish": True}})
    raise CommandError(
        "E_CONFLICT",
        f"current focus is {focus!r}; finish it with bkit_focus finish=true "
        f"before editing {target!r} ({domain}.{verb})",
        reason="focus_locked", focus=focus,
        next_call=next_call)


EDIT_EXEMPT_VERBS = ("list", "get", "status", "export", "preview", "still",
                     "animation", "info")


def _is_edit_call(domain: str, verb: str) -> bool:
    """Whether a verb changes scene geometry/state in a way the workflow counts."""
    if domain in ("workflow", "file", "ui", "preferences"):
        return False
    return verb not in EDIT_EXEMPT_VERBS


def _workflow_gate(domain: str, verb: str, pending_edits: int = 0) -> None:
    state = session.workflow_get()
    if not state or not state.get("active"):
        return
    if not _is_edit_call(domain, verb):
        return
    phase = state.get("phase")
    if phase != "model":
        next_verb = {"measure": "measure", "plan": "plan"}.get(phase, "state")
        raise CommandError(
            "E_GATE",
            f"workflow phase is {phase!r}; edits are only allowed in the model phase; "
            "complete workflow.measure and freeze workflow.plan first",
            reason="workflow_phase", phase=phase,
            next_call={"tool": "bkit_catalog", "arguments": {"domain": "workflow", "verb": next_verb}})
    review_every = int(state.get("review_every", 5))
    if int(state.get("edit_count", 0)) + pending_edits >= review_every:
        raise CommandError(
            "E_GATE",
            f"review required: {state.get('edit_count')} edits since the last review "
            f"(limit {review_every}); review first or split the transaction",
            reason="review_required", pending_edits=pending_edits, review_every=review_every,
            next_call={"tool": "bkit_catalog", "arguments": {"domain": "workflow", "verb": "review"}})


def _workflow_focus_gate(focus: str | None) -> None:
    """Refuse to release/switch focus while the current part is unchecked."""
    state = session.workflow_get()
    if not state or not state.get("active"):
        return
    if state.get("phase") != "model":
        return
    if focus and state.get("checked_object") != focus:
        raise CommandError(
            "E_GATE",
            f"current part {focus!r} is not checked; call workflow.check with actual checks first",
            reason="verification_required", focus=focus,
            next_call={"tool": "bkit_catalog", "arguments": {"domain": "workflow", "verb": "check"}})


def cmd_focus(args: dict) -> dict:
    """Single-object lock: set, finish or report the current focus object."""
    session.require_ready()
    if "mode" in args:
        mode = args["mode"]
        if mode not in ("precision", "assembly") or len(args) != 1:
            raise CommandError("E_BAD_ARGS", "pass mode alone: precision or assembly")
        if mode == "assembly" and (session.workflow_get() or {}).get("active"):
            raise CommandError(
                "E_GATE", "assembly mode is unavailable while the precision workflow is active",
                reason="workflow_active",
                next_call={"tool": "bkit_edit", "arguments": {"domain": "workflow", "verb": "state"}})
        _workflow_focus_gate(session.focus_get())
        session.focus_clear()
        return {"focus": None, "mode": session.focus_mode(mode)}
    if args.get("finish"):
        previous = session.focus_get()
        _workflow_focus_gate(previous)
        session.focus_clear()
        return {"finished": previous, "focus": None}
    name = args.get("object")
    if name is not None:
        if not isinstance(name, str) or not name.strip():
            raise CommandError("E_BAD_ARGS", "object must be a non-empty name")
        name = name.strip()
        if bpy.data.objects.get(name) is None:
            raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
        _workflow_focus_gate(session.focus_get())
        session.focus_set(name)
        return {"focus": name, "object": name}
    return {"focus": session.focus_get(), "mode": session.focus_mode()}


def _selection_counts(obj: Any) -> dict:
    return {kind: len(domains_mesh_editing.selected_indices(obj, kind))
            for kind in ("verts", "edges", "faces")}


def _edit_state_summary(target: str) -> dict:
    """Compact state tail attached to every applied edit result.

    Carries what a caller would otherwise query separately: current mode,
    focus/active object, the edited mesh's counts and selection counts, and
    workflow progress.
    """
    layer = getattr(bpy.context, "view_layer", None)
    active = getattr(getattr(layer, "objects", None), "active", None)
    state: dict[str, Any] = {
        "mode": str(getattr(bpy.context, "mode", "OBJECT")),
        "focus": session.focus_get(),
        "focus_mode": session.focus_mode(),
        "active": getattr(active, "name", None),
        "workflow": None,
        "object": None,
    }
    workflow = session.workflow_get()
    if workflow and workflow.get("active"):
        state["workflow"] = {
            "phase": workflow.get("phase"),
            "edit_count": int(workflow.get("edit_count", 0)),
            "review_every": int(workflow.get("review_every", 5)),
            "checked_object": workflow.get("checked_object"),
        }
    obj = bpy.data.objects.get(target) if target else None
    if obj is not None:
        if getattr(obj, "type", "") == "MESH" and getattr(obj, "data", None) is not None:
            counts = mesh_util.counts(obj.data)
            state["object"] = {
                "name": obj.name,
                "verts": counts["verts"],
                "edges": counts["edges"],
                "faces": counts["faces"],
                "selected": _selection_counts(obj),
            }
        else:
            state["object"] = {"name": obj.name, "type": getattr(obj, "type", "")}
    return state


def cmd_edit(args: dict) -> dict:
    """One object, one verb, one step."""
    session.require_ready()
    domain, verb = args.get("domain", ""), args.get("verb", "")
    target = args.get("target", "")
    _focus_gate(target, domain, verb)
    _workflow_gate(domain, verb)
    result = domains.edit(target, domain, verb, args.get("props") or {})
    if domain == "object" and verb == "create" and target and session.focus_mode() == "precision":
        session.focus_set(target)
    elif domain == "object" and verb == "rename":
        renamed = result.get("renamed") if isinstance(result, dict) else None
        if isinstance(renamed, list) and len(renamed) == 2 and renamed[0] == session.focus_get():
            session.focus_set(renamed[1])
    elif domain == "object" and verb == "delete" and target == session.focus_get():
        session.focus_clear()
    if domain == "file":
        if verb in ("save", "save_as") and not result.get("copy"):
            session.saved(bpy.data.filepath)
    elif domain != "workflow" and verb not in ("list", "get", "status", "export", "preview", "still", "animation"):
        session.mark_edited(f"bkit {domain}.{verb}")
    if _is_edit_call(domain, verb):
        session.workflow_count_edit()
    if isinstance(result, dict):
        result["state"] = _edit_state_summary(target)
    return result


def cmd_remote_edit(args: dict) -> dict:
    verb = args.get("verb")
    if args.get("domain") != "render" or verb not in ("still", "animation", "status", "cancel"):
        return cmd_edit(args)
    from bkit import render_jobs

    session.require_ready()
    target = args.get("target", "")
    _, props = domains.validate(target, "render", verb, args.get("props", {}))
    return {"domain": "render", "verb": verb, **render_jobs.command(target, verb, props)}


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
    session.require_ready()
    creates = txn.preflight(steps)
    if creates > 1 and session.focus_mode() == "precision":
        raise CommandError("E_CONFLICT",
                           "in precision mode one transaction may create at most one object",
                           reason="create_limit",
                           next_call={"tool": "bkit_focus", "arguments": {}})
    pending_edits = 0
    for index, step in enumerate(steps):
        try:
            target, domain, verb = (step.get(key, "") for key in ("target", "domain", "verb"))
            _focus_gate(target, domain, verb)
            _workflow_gate(domain, verb, pending_edits)
            pending_edits += int(_is_edit_call(domain, verb))
        except CommandError as exc:
            raise CommandError(exc.code, f"step {index}: {exc.message}", **(exc.details | {"step": index})) from exc
    if dry_run:
        return {"dry_run": True, "steps": len(steps), "creates": creates,
                "preflight": {"status": "static_pass",
                              "checked": ["argument shape", "declared parameters", "supported references", "current gates"],
                              "not_checked": ["operator execution", "step-dependent scene state", "rollback availability"],
                              "execution_guaranteed": False}}
    txn.apply(steps)
    if session.focus_get() is None and session.focus_mode() == "precision":
        created = next((step.get("target") for step in steps
                        if step.get("domain") == "object" and step.get("verb") == "create"), None)
        if created:
            session.focus_set(created)
    session.mark_edited()
    for step in steps:
        if _is_edit_call(step.get("domain", ""), step.get("verb", "")):
            session.workflow_count_edit()
    last_target = steps[-1].get("target", "") or (session.focus_get() or "")
    return {"dry_run": False, "applied": len(steps),
            "state": _edit_state_summary(last_target)}


def _vec3_close(actual: Any, expected: Any, tolerance: float) -> tuple[bool, list[float]]:
    if not isinstance(expected, (list, tuple)) or len(expected) != 3:
        raise CommandError("E_BAD_ARGS", "expected must be three numbers")
    diff = [float(a) - float(e) for a, e in zip(list(actual), expected)]
    return all(abs(d) <= tolerance for d in diff), diff


CHECKS = ("exists", "modifier", "dimension", "location", "count", "material",
          "ground_gap", "surface_overlap", "surface_relation", "mesh_quality")


def _distance(value, field):
    if type(value) not in (int, float):
        raise CommandError("E_BAD_ARGS", f"{field} must be a finite number")
    try:
        if math.isfinite(value):
            return float(value)
    except OverflowError:
        pass
    raise CommandError("E_BAD_ARGS", f"{field} must be a finite number")


def _assembly_check(assembly, check, tolerance):
    target = check.get("target")
    if check["kind"] == "surface_relation":
        other = check.get("other")
        expected = check.get("expected")
        if not isinstance(expected, dict) or not expected:
            raise CommandError("E_BAD_ARGS", "surface_relation expected must be a non-empty object")
        actual = assembly.surface_relation(target, other, check)
        allowed = {"surface_distance", "intersects", "target_contains_other",
                   "other_contains_target", "supported"}
        unknown = set(expected) - allowed
        if unknown:
            raise CommandError("E_BAD_ARGS", f"unsupported surface_relation expectations: {sorted(unknown)}")
        failures = {}
        for key, value in expected.items():
            actual_value = (actual["surface_distance"] if key == "surface_distance"
                            else actual["containment"].get(key)
                            if key in ("target_contains_other", "other_contains_target")
                            else actual["support"]["supported"] if key == "supported"
                            else actual["intersects"])
            if key == "surface_distance":
                wanted = _distance(value, f"expected.{key}")
                tol = _distance(check.get("tolerance", tolerance), "tolerance")
                if tol < 0:
                    raise CommandError("E_BAD_ARGS", "tolerance must be non-negative")
                if abs(actual_value - wanted) > tol:
                    failures[key] = {"expected": wanted, "actual": actual_value,
                                     "delta": actual_value - wanted}
            else:
                if not isinstance(value, bool):
                    raise CommandError("E_BAD_ARGS", f"expected.{key} must be boolean")
                if actual_value is None:
                    failures[key] = {"expected": value, "actual": None,
                                     "reason": "containment requires a closed evaluated mesh"}
                elif actual_value != value:
                    failures[key] = {"expected": value, "actual": actual_value}
        return dict(status="pass" if not failures else "fail", other=other,
                    expected=expected, failures=failures, actual=actual)
    if check["kind"] == "surface_overlap":
        expected = check.get("expected", False)
        if not isinstance(expected, bool):
            raise CommandError("E_BAD_ARGS", "surface_overlap expected must be boolean")
        other = check.get("other")
        hit = assembly.surface_overlap(target, other)
        actual = hit["overlap"]
        return dict(status="pass" if actual == expected else "fail", other=other,
                    expected=expected, actual=actual, face_pairs=hit["face_pairs"], samples=hit["samples"])
    plane = _distance(check.get("plane_z", 0), "plane_z")
    expected = _distance(check.get("expected", 0), "expected")
    tol = _distance(check.get("tolerance", tolerance), "tolerance")
    if tol < 0:
        raise CommandError("E_BAD_ARGS", "tolerance must be non-negative")
    bottom = assembly.bounds(target)["min"][2]
    gap = bottom - plane
    delta = gap - expected
    if not math.isfinite(delta):
        raise CommandError("E_BAD_ARGS", "gap difference is out of range")
    return dict(status="pass" if abs(delta) <= tol else "fail", expected=expected,
                actual=gap, delta=delta, bottom_z=bottom, plane_z=plane, tolerance=tol)


def cmd_verify(args: dict) -> dict:
    """Deterministic acceptance checks. Read-only; never repairs."""
    checks = args.get("checks")
    if not isinstance(checks, list) or not checks:
        raise CommandError("E_BAD_ARGS", "checks must be a non-empty list")
    tolerance = _distance(args.get("tolerance", 1e-3), "tolerance")
    if tolerance < 0:
        raise CommandError("E_BAD_ARGS", "tolerance must be non-negative")
    assembly = None
    scene_names = None
    mesh_cache = {}
    results = []
    for index, check in enumerate(checks):
        if not isinstance(check, dict):
            raise CommandError("E_BAD_ARGS", f"check {index} must be an object")
        kind = check.get("kind")
        target = check.get("target", "")
        entry = {"index": index, "kind": kind, "target": target}
        try:
            if kind in ("ground_gap", "surface_overlap", "surface_relation"):
                if assembly is None:
                    assembly = Assembly()
                entry.update(_assembly_check(assembly, check, tolerance))
            elif kind == "mesh_quality":
                obj = _object(target)
                props = {key: check[key] for key in (
                    "source", "area_epsilon", "sample_limit") if key in check}
                quality = domains_mesh_editing.query(obj, "mesh_quality", props, mesh_cache)
                limits = {}
                for metric in ("boundary_edges", "non_manifold_edges", "loose_edges",
                               "isolated_vertices", "zero_area_faces"):
                    limit_name = f"max_{metric}"
                    limit = check.get(limit_name, 0)
                    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
                        raise CommandError("E_BAD_ARGS", f"{limit_name} must be a non-negative integer")
                    limits[metric] = limit
                failures = {metric: detail["count"] for metric, detail in quality.items()
                            if metric in limits and detail["count"] > limits[metric]}
                entry.update(status="pass" if not failures else "fail",
                             limits=limits, failures=failures, quality=quality)
            elif kind == "count":
                expected = check.get("expected")
                actual = len(bpy.context.scene.objects)
                entry.update(status="pass" if actual == expected else "fail", expected=expected, actual=actual)
            elif kind == "exists":
                if scene_names is None:
                    scene_names = {obj.name for obj in bpy.context.scene.objects}
                exists = isinstance(target, str) and target in scene_names
                entry.update(status="pass" if exists else "fail",
                             expected="object in active scene", actual=exists)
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
            entry.update(status="fail", code=exc.code, actual=f"{exc.code}: {exc.message}")
        results.append(entry)
    passed = all(item["status"] == "pass" for item in results)
    return {"passed": passed, "results": results}

def _see_camera(name: Any) -> Any:
    if name is None:
        return None
    if not isinstance(name, str) or not name.strip():
        raise CommandError("E_BAD_ARGS", "camera must be a non-empty object name")
    found = bpy.data.objects.get(name.strip())
    if found is None:
        raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
    if found.type != "CAMERA":
        raise CommandError("E_BAD_ARGS", f"{name!r} is {found.type}, not a CAMERA")
    return found


def _see_engine(scene: Any, name: Any) -> str:
    if name is None:
        return ""
    if not isinstance(name, str) or not name.strip():
        raise CommandError("E_BAD_ARGS", "engine must be a non-empty string")
    value = name.strip()
    try:
        allowed = [item.identifier for item in scene.render.bl_rna.properties["engine"].enum_items]
    except (AttributeError, KeyError):
        allowed = []
    if allowed and value not in allowed:
        raise CommandError("E_BAD_ARGS", f"unknown engine {value!r}; use {allowed}")
    return value


def _see_samples(scene: Any, value: Any) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 65536):
        raise CommandError("E_BAD_ARGS", "samples must be an integer within 1..65536")
    engine = scene.render.engine
    if "CYCLES" in engine:
        cycles = getattr(scene, "cycles", None)
        if cycles is None:
            raise CommandError("E_BAD_ARGS", f"render engine {engine!r} has no samples setting")
        cycles.samples = value
        return
    eevee = getattr(scene, "eevee", None)
    if eevee is not None and hasattr(eevee, "taa_render_samples"):
        eevee.taa_render_samples = value
        return
    raise CommandError("E_BAD_ARGS", f"render engine {engine!r} has no samples setting")


_SEE_LENS = 50.0
_SEE_SENSOR = 36.0


_SEE_ANGLE_DIRS = {
    "front": (0.0, -1.0, 0.0),
    "back": (0.0, 1.0, 0.0),
    "right": (1.0, 0.0, 0.0),
    "left": (-1.0, 0.0, 0.0),
    "top": (0.0, 0.0, 1.0),
    "bottom": (0.0, 0.0, -1.0),
    "iso": (1.0, -1.0, 0.75),
    "iso_back": (-1.0, 1.0, 0.75),
}
_SEE_SHADINGS = ("solid", "clay", "material", "wireframe", "rendered")


def _see_angles(args: dict) -> dict:
    """Orthographic views of one object on a single sheet (learned from rust look)."""
    import base64
    import os
    import tempfile

    scene = bpy.context.scene
    width = args.get("width", 512)
    height = args.get("height", 512)
    if (isinstance(width, bool) or isinstance(height, bool)
            or not isinstance(width, int) or not isinstance(height, int)):
        raise CommandError("E_BAD_ARGS", "width and height must be integers")
    if not (64 <= width <= 1024 and 64 <= height <= 1024):
        raise CommandError("E_BAD_ARGS", "width and height must be within 64..1024")
    focus_name = args.get("object")
    angle_names = args.get("objects")
    if angle_names is not None:
        if args.get("object") is not None:
            raise CommandError("E_BAD_ARGS", "pass either object or objects, not both")
        if not isinstance(angle_names, (list, tuple)) or not angle_names or len(angle_names) > 32:
            raise CommandError("E_BAD_ARGS", "objects must be a non-empty list of up to 32 names")
        focus_objects = []
        for raw in angle_names:
            if not isinstance(raw, str) or not raw.strip():
                raise CommandError("E_BAD_ARGS", "objects entries must be non-empty object names")
            found = bpy.data.objects.get(raw.strip())
            if found is None:
                raise CommandError("E_NOT_FOUND", f"no object named {raw!r}")
            if found.type != "MESH":
                raise CommandError("E_BAD_ARGS", f"{raw!r} is {found.type}, not a MESH")
            focus_objects.append(found.name)
    elif isinstance(focus_name, str) and focus_name.strip():
        found = bpy.data.objects.get(focus_name.strip())
        if found is None:
            raise CommandError("E_NOT_FOUND", f"no object named {focus_name!r}")
        if found.type != "MESH":
            raise CommandError("E_BAD_ARGS", f"{focus_name!r} is {found.type}, not a MESH")
        focus_objects = [found.name]
    else:
        raise CommandError("E_BAD_ARGS", "view=angles needs object or objects (the mesh to frame)")
    angles = args.get("angles") or ["iso", "front", "right", "top"]
    if not isinstance(angles, (list, tuple)) or not angles or len(angles) > 8:
        raise CommandError("E_BAD_ARGS", "angles must be a non-empty list of up to 8 names")
    cleaned = []
    for raw in angles:
        name = str(raw).strip().lower()
        if name not in _SEE_ANGLE_DIRS:
            raise CommandError("E_BAD_ARGS",
                               f"unknown angle {raw!r}; use {sorted(_SEE_ANGLE_DIRS)}")
        cleaned.append(name)
    shading = str(args.get("shading", "solid")).lower()
    if shading not in _SEE_SHADINGS:
        raise CommandError("E_BAD_ARGS", f"unknown shading {shading!r}; use {list(_SEE_SHADINGS)}")
    out_path = args.get("path")
    if out_path is not None:
        out_path = plan.absolute_path(out_path, "path")
        directory = os.path.dirname(out_path)
        if directory and not os.path.isdir(directory):
            raise CommandError("E_BAD_ARGS", f"directory does not exist: {directory}")

    from mathutils import Vector

    if len(focus_objects) == 1:
        bounds = Assembly().bounds(focus_objects[0])
    else:
        assembly = Assembly()
        union = None
        for item_name in focus_objects:
            item_bounds = assembly.bounds(item_name)
            if union is None:
                union = {"min": list(item_bounds["min"]), "max": list(item_bounds["max"])}
            else:
                union["min"] = [min(a, b) for a, b in zip(union["min"], item_bounds["min"])]
                union["max"] = [max(a, b) for a, b in zip(union["max"], item_bounds["max"])]
        union["size"] = [b - a for a, b in zip(union["min"], union["max"])]
        union["center"] = [(a + b) / 2.0 for a, b in zip(union["min"], union["max"])]
        bounds = union
    center = Vector([float(value) for value in bounds["center"]])
    size = [float(value) for value in bounds["size"]]
    corners = [center + Vector((sx * size[0] * 0.5, sy * size[1] * 0.5, sz * size[2] * 0.5))
               for sx in (-1.0, 1.0) for sy in (-1.0, 1.0) for sz in (-1.0, 1.0)]
    radius = 0.5 * math.sqrt(sum(value * value for value in size)) or 0.5

    cols = 2 if len(cleaned) > 1 else 1
    rows = int(math.ceil(len(cleaned) / cols))
    sheet_w, sheet_h = cols * width, rows * height

    eevee = getattr(scene, "eevee", None)
    cycles = getattr(scene, "cycles", None)
    saved = {
        "x": scene.render.resolution_x,
        "y": scene.render.resolution_y,
        "pct": scene.render.resolution_percentage,
        "fmt": scene.render.image_settings.file_format,
        "path": scene.render.filepath,
        "camera": scene.camera,
        "engine": scene.render.engine,
        "eevee_samples": getattr(eevee, "taa_render_samples", None),
        "cycles_samples": getattr(cycles, "samples", None),
    }
    display = getattr(scene, "display", None)
    shading_state = getattr(display, "shading", None)
    saved_shading = None
    if shading_state is not None:
        saved_shading = {}
        for key in ("type", "light", "color_type", "single_color"):
            if hasattr(shading_state, key):
                saved_shading[key] = getattr(shading_state, key)
    engine = _see_engine(scene, args.get("engine"))
    samples = args.get("samples")
    files = []
    sheet_image = None
    data = b""
    shown = None
    try:
        auto_data = bpy.data.cameras.new("__bkit_see_camera")
        auto_data.type = "ORTHO"
        auto_camera = bpy.data.objects.new("__bkit_see_camera", auto_data)
        auto_camera.rotation_mode = "XYZ"
        scene.collection.objects.link(auto_camera)
        scene.camera = auto_camera
        scene.render.resolution_x = width
        scene.render.resolution_y = height
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        if shading == "rendered":
            if engine:
                scene.render.engine = engine
            if samples is not None:
                _see_samples(scene, samples)
        else:
            scene.render.engine = "BLENDER_WORKBENCH"
            shading_state = getattr(getattr(scene, "display", None), "shading", None)
            if shading_state is None:
                raise CommandError("E_UNSUPPORTED", "this Blender has no Workbench shading settings")
            if shading == "wireframe":
                shading_state.type = "WIREFRAME"
            elif shading == "material":
                shading_state.type = "SOLID"
                shading_state.color_type = "MATERIAL"
                shading_state.light = "FLAT"
            else:
                shading_state.type = "SOLID"
                shading_state.light = "STUDIO"
                if shading == "clay":
                    shading_state.color_type = "SINGLE"
                    if hasattr(shading_state, "single_color"):
                        shading_state.single_color = (0.8, 0.78, 0.74)
                else:
                    shading_state.color_type = "MATERIAL"
        aspect = width / height
        for index, name in enumerate(cleaned):
            direction = Vector(_SEE_ANGLE_DIRS[name]).normalized()
            auto_camera.location = center + direction * (radius * 4.0 + 1.0)
            auto_camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
            right = auto_camera.rotation_euler.to_matrix() @ Vector((1.0, 0.0, 0.0))
            up = auto_camera.rotation_euler.to_matrix() @ Vector((0.0, 1.0, 0.0))
            half_w = max(abs((corner - center).dot(right)) for corner in corners) or 0.01
            half_h = max(abs((corner - center).dot(up)) for corner in corners) or 0.01
            if aspect >= 1.0:
                auto_data.ortho_scale = max(2.0 * half_w, 2.0 * half_h * aspect) * 1.1
            else:
                auto_data.ortho_scale = max(2.0 * half_h, 2.0 * half_w / aspect) * 1.1
            auto_data.clip_start = max(0.001, radius * 0.01)
            auto_data.clip_end = max(100.0, radius * 12.0)
            handle, temporary = tempfile.mkstemp(suffix=".png", prefix="bkit_angle_")
            os.close(handle)
            files.append(temporary)
            scene.render.filepath = temporary
            bpy.ops.render.render(write_still=True)

        import numpy

        sheet = numpy.zeros((sheet_h, sheet_w, 4), dtype=numpy.float32)
        sheet[..., 3] = 1.0
        for index, temporary in enumerate(files):
            image = bpy.data.images.load(temporary)
            try:
                w, h = image.size[0], image.size[1]
                buffer = numpy.empty(w * h * 4, dtype=numpy.float32)
                image.pixels.foreach_get(buffer)
            finally:
                bpy.data.images.remove(image)
            col = index % cols
            row = index // cols
            bottom = sheet_h - (row + 1) * height
            sheet[bottom:bottom + h, col * width:col * width + w, :] = buffer.reshape(h, w, 4)
        sheet_image = bpy.data.images.new("__bkit_see_sheet", sheet_w, sheet_h, alpha=True)
        sheet_image.pixels.foreach_set(sheet.reshape(-1))
        if out_path:
            written = out_path
        else:
            handle, written = tempfile.mkstemp(suffix=".png", prefix="bkit_sheet_")
            os.close(handle)
            temp_out = written
        sheet_image.filepath_raw = written
        sheet_image.file_format = "PNG"
        sheet_image.save()
        with open(written, "rb") as stream:
            data = stream.read()
        shown = "angles:" + ",".join(cleaned)
    finally:
        scene.render.resolution_x = saved["x"]
        scene.render.resolution_y = saved["y"]
        scene.render.resolution_percentage = saved["pct"]
        scene.render.image_settings.file_format = saved["fmt"]
        scene.render.filepath = saved["path"]
        scene.camera = saved["camera"]
        scene.render.engine = saved["engine"]
        if saved["eevee_samples"] is not None:
            eevee.taa_render_samples = saved["eevee_samples"]
        if saved["cycles_samples"] is not None:
            cycles.samples = saved["cycles_samples"]
        if saved_shading is not None and shading_state is not None:
            for key, value in saved_shading.items():
                try:
                    setattr(shading_state, key, value)
                except (AttributeError, TypeError, ValueError):
                    pass
        for temporary in files:
            try:
                os.unlink(temporary)
            except OSError:
                pass
        if sheet_image is not None:
            bpy.data.images.remove(sheet_image)
        try:
            bpy.data.objects.remove(auto_camera, do_unlink=True)
        except UnboundLocalError:
            pass
        try:
            bpy.data.cameras.remove(auto_data)
        except UnboundLocalError:
            pass
    if not data.startswith(b"\x89PNG"):
        raise CommandError("E_INTERNAL", "angle sheet render did not produce a PNG")
    result = {
        "bytes": len(data),
        "width": sheet_w,
        "height": sheet_h,
        "camera": shown,
        "engine": saved["engine"] if (shading == "rendered" and not engine) else ("BLENDER_WORKBENCH" if shading != "rendered" else engine),
        "objects": focus_objects,
        "angles": cleaned,
        "shading": shading,
        "tile": {"width": width, "height": height},
    }
    if out_path:
        result.update(path=out_path, mtime=os.path.getmtime(out_path))
        return result
    result["image"] = base64.b64encode(data).decode("ascii")
    return result


def _frame_camera(bounds: dict, width: int, height: int):
    """Return (location, euler, distance) for a 3/4 view fitting world bounds."""
    center = [float(value) for value in bounds["center"]]
    size = [float(value) for value in bounds["size"]]
    radius = 0.5 * math.sqrt(sum(value * value for value in size))
    if radius <= 1e-9:
        radius = 0.5
    if width >= height:
        fov_width = 2.0 * math.atan(_SEE_SENSOR / (2.0 * _SEE_LENS))
        fov_height = 2.0 * math.atan(_SEE_SENSOR * (height / width) / (2.0 * _SEE_LENS))
    else:
        fov_height = 2.0 * math.atan(_SEE_SENSOR / (2.0 * _SEE_LENS))
        fov_width = 2.0 * math.atan(_SEE_SENSOR * (width / height) / (2.0 * _SEE_LENS))
    fov = min(fov_width, fov_height)
    distance = radius / math.sin(fov / 2.0) * 1.15
    direction = (1.0, -1.2, 0.8)
    length = math.sqrt(sum(value * value for value in direction))
    dx, dy, dz = (value / length for value in direction)
    location = (center[0] + dx * distance, center[1] + dy * distance,
                center[2] + dz * distance)
    horizontal = math.hypot(dx, dy)
    pitch = math.atan2(horizontal, dz)
    yaw = math.atan2(dx, -dy) if horizontal > 1e-9 else 0.0
    return location, (pitch, 0.0, yaw), distance


def _see_viewport(args: dict) -> dict:
    """Capture the current 3D viewport (fast, no camera render)."""
    import base64
    import os
    import tempfile

    out_path = args.get("path")
    if out_path is not None:
        out_path = plan.absolute_path(out_path, "path")
        directory = os.path.dirname(out_path)
        if directory and not os.path.isdir(directory):
            raise CommandError("E_BAD_ARGS", f"directory does not exist: {directory}")
    window = domains._ui_window()
    area = domains._ui_area(window, str(args.get("area", "VIEW_3D")),
                            int(args.get("index", 0)))
    override = {"window": window, "screen": window.screen, "area": area}
    regions = list(getattr(area, "regions", []) or [])
    window_region = next(
        (region for region in regions if getattr(region, "type", "") == "WINDOW"), None)
    if window_region is None and regions:
        window_region = regions[0]
    if window_region is not None:
        override["region"] = window_region
    temporary = ""
    if out_path:
        written = out_path
    else:
        handle, written = tempfile.mkstemp(suffix=".png", prefix="bkit_view_")
        os.close(handle)
        temporary = written
    try:
        with bpy.context.temp_override(**override):
            bpy.ops.screen.screenshot_area(filepath=written)
        if not os.path.exists(written):
            raise CommandError("E_INTERNAL", "viewport screenshot produced no file")
        with open(written, "rb") as stream:
            data = stream.read()
    except CommandError:
        raise
    except Exception as exc:  # noqa: BLE001 - poll/context failures are the answer
        raise CommandError("E_FORBIDDEN", f"viewport screenshot failed: {exc}") from exc
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass
    result = {"viewport": True, "bytes": len(data),
              "area": getattr(area, "type", ""),
              "width": getattr(area, "width", 0),
              "height": getattr(area, "height", 0)}
    if out_path:
        result.update(path=out_path, mtime=os.path.getmtime(out_path))
        return result
    result["image"] = base64.b64encode(data).decode("ascii")
    return result


def cmd_see(args: dict) -> dict:
    """Render a camera to a PNG (base64, or written to args.path).

    With viewport=true, capture the current 3D viewport instead of rendering.
    """
    import base64
    import os
    import tempfile

    if args.get("viewport"):
        return _see_viewport(args)
    if args.get("view") is not None:
        view = str(args.get("view")).lower()
        if view == "angles":
            return _see_angles(args)
        if view != "camera":
            raise CommandError("E_BAD_ARGS", "view must be camera or angles")
    elif args.get("shading") is not None:
        raise CommandError("E_BAD_ARGS", "shading requires view=angles")
    scene = bpy.context.scene
    width = args.get("width", 640)
    height = args.get("height", 480)
    if not isinstance(width, int) or not isinstance(height, int):
        raise CommandError("E_BAD_ARGS", "width and height must be integers")
    if not (64 <= width <= 2048 and 64 <= height <= 2048):
        raise CommandError("E_BAD_ARGS", "width and height must be within 64..2048")
    focus = None
    focus_objects = None
    objects_arg = args.get("objects")
    if objects_arg is not None:
        if args.get("object") is not None or args.get("camera") is not None:
            raise CommandError("E_BAD_ARGS",
                               "pass objects alone (not together with object or camera)")
        if not isinstance(objects_arg, (list, tuple)) or not objects_arg or len(objects_arg) > 32:
            raise CommandError("E_BAD_ARGS", "objects must be a non-empty list of up to 32 names")
        focus_objects = []
        for raw in objects_arg:
            if not isinstance(raw, str) or not raw.strip():
                raise CommandError("E_BAD_ARGS", "objects entries must be non-empty object names")
            item_name = raw.strip()
            item = bpy.data.objects.get(item_name)
            if item is None:
                raise CommandError("E_NOT_FOUND", f"no object named {item_name!r}")
            if item.type != "MESH":
                raise CommandError("E_BAD_ARGS", f"{item_name!r} is {item.type}, not a MESH")
            focus_objects.append(item_name)
    focus_name = args.get("object")
    if focus_name is not None:
        if not isinstance(focus_name, str) or not focus_name.strip():
            raise CommandError("E_BAD_ARGS", "object must be a non-empty object name")
        if args.get("camera") is not None:
            raise CommandError("E_BAD_ARGS", "pass either camera or object, not both")
        name = focus_name.strip()
        focus = bpy.data.objects.get(name)
        if focus is None:
            raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
        if focus.type != "MESH":
            raise CommandError("E_BAD_ARGS", f"{name!r} is {focus.type}, not a MESH")
    camera = _see_camera(args.get("camera"))
    engine = _see_engine(scene, args.get("engine"))
    samples = args.get("samples")
    out_path = args.get("path")
    if out_path is not None:
        out_path = plan.absolute_path(out_path, "path")
        directory = os.path.dirname(out_path)
        if directory and not os.path.isdir(directory):
            raise CommandError("E_BAD_ARGS", f"directory does not exist: {directory}")
    if camera is None and focus is None and focus_objects is None and scene.camera is None:
        raise CommandError("E_NOT_FOUND", "scene has no active camera")
    eevee = getattr(scene, "eevee", None)
    cycles = getattr(scene, "cycles", None)
    saved = {
        "x": scene.render.resolution_x,
        "y": scene.render.resolution_y,
        "pct": scene.render.resolution_percentage,
        "fmt": scene.render.image_settings.file_format,
        "path": scene.render.filepath,
        "camera": scene.camera,
        "engine": scene.render.engine,
        "eevee_samples": getattr(eevee, "taa_render_samples", None),
        "cycles_samples": getattr(cycles, "samples", None),
    }
    temporary = ""
    data = b""
    auto_camera = None
    auto_data = None
    shown_camera = None
    try:
        if focus is not None or focus_objects is not None:
            if focus is not None:
                bounds = Assembly().bounds(focus.name)
            else:
                assembly = Assembly()
                bounds = None
                for item_name in focus_objects:
                    item_bounds = assembly.bounds(item_name)
                    if bounds is None:
                        bounds = {"min": list(item_bounds["min"]),
                                  "max": list(item_bounds["max"])}
                    else:
                        bounds["min"] = [min(a, b) for a, b in zip(bounds["min"], item_bounds["min"])]
                        bounds["max"] = [max(a, b) for a, b in zip(bounds["max"], item_bounds["max"])]
                bounds["size"] = [b - a for a, b in zip(bounds["min"], bounds["max"])]
                bounds["center"] = [(a + b) / 2.0 for a, b in zip(bounds["min"], bounds["max"])]
            location, rotation, distance = _frame_camera(bounds, width, height)
            auto_data = bpy.data.cameras.new("__bkit_see_camera")
            auto_camera = bpy.data.objects.new("__bkit_see_camera", auto_data)
            auto_camera.location = location
            auto_camera.rotation_mode = "XYZ"
            auto_camera.rotation_euler = rotation
            auto_data.lens = _SEE_LENS
            auto_data.clip_start = max(0.01, distance * 0.001)
            auto_data.clip_end = max(100.0, distance * 4.0)
            scene.collection.objects.link(auto_camera)
            camera = auto_camera
        scene.render.resolution_x = width
        scene.render.resolution_y = height
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        if camera is not None:
            scene.camera = camera
        if engine:
            scene.render.engine = engine
        if samples is not None:
            _see_samples(scene, samples)
        if out_path:
            written = out_path
        else:
            handle, written = tempfile.mkstemp(suffix=".png", prefix="bkit_see_")
            os.close(handle)
            temporary = written
        scene.render.filepath = written
        bpy.ops.render.render(write_still=True)
        with open(written, "rb") as stream:
            data = stream.read()
        shown_camera = (camera or saved["camera"]).name if camera or saved["camera"] else "auto"
    finally:
        scene.render.resolution_x = saved["x"]
        scene.render.resolution_y = saved["y"]
        scene.render.resolution_percentage = saved["pct"]
        scene.render.image_settings.file_format = saved["fmt"]
        scene.render.filepath = saved["path"]
        scene.camera = saved["camera"]
        scene.render.engine = saved["engine"]
        if saved["eevee_samples"] is not None:
            eevee.taa_render_samples = saved["eevee_samples"]
        if saved["cycles_samples"] is not None:
            cycles.samples = saved["cycles_samples"]
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass
        if auto_camera is not None:
            bpy.data.objects.remove(auto_camera, do_unlink=True)
        if auto_data is not None:
            bpy.data.cameras.remove(auto_data)
    if not data.startswith(b"\x89PNG"):
        raise CommandError("E_INTERNAL", "render did not produce a PNG")
    if focus is not None:
        session.modifier_seen(focus)
    result = {
        "bytes": len(data),
        "width": width,
        "height": height,
        "camera": shown_camera,
        "engine": saved["engine"] if not engine else engine,
    }
    if focus is not None:
        result["object"] = focus.name
    if focus_objects is not None:
        result["objects"] = focus_objects
    if samples is not None:
        result["samples"] = samples
    if out_path:
        result.update(path=out_path, mtime=os.path.getmtime(out_path))
        return result
    result["image"] = base64.b64encode(data).decode("ascii")
    return result

def cmd_exec(args: dict) -> dict:
    """Escape hatch. Disabled unless the user turns it on in preferences."""
    import contextlib
    import io

    session.require_ready()
    state = session.workflow_get()
    if state and state.get("active"):
        raise CommandError(
            "E_GATE", "bkit_exec is not allowed while a workflow is active; use mesh verbs")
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
    session.mark_edited()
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
    executor.identity = _document_identity
    executor.register("sys.ping", cmd_ping)
    executor.register("bkit_txn", cmd_txn)
    executor.register("bkit_verify", cmd_verify)
    executor.register("bkit_see", cmd_see)
    executor.register("bkit_focus", cmd_focus)
    executor.register("bkit_exec", cmd_exec)
    executor.register("bkit_catalog", cmd_catalog)
    executor.register("bkit_query", cmd_query)
    executor.register("bkit_edit", cmd_remote_edit)
    executor.register("scene.list", cmd_scene_list)
    executor.register("object.get", cmd_object_get)
    executor.register("object.set", cmd_object_set)

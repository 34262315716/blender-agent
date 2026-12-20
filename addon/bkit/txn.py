"""Validate batches and preserve the caller's state across failed edits."""

from __future__ import annotations

import json

import bpy

from bkit import domains, plan, session
from bkit.protocol import CommandError

MAX_STEPS = 32
LAST_ERROR = ""


def require_transaction_step(domain, verb):
    if (domain in {"file", "io", "preferences", "ui", "render", "operator", "workflow"}
            or verb in {"bake", "bake_clear"}
            or (domain, verb) in {
                ("text", "run"), ("compositing", "preview"), ("texture", "unpack"),
            }):
        raise CommandError("E_FORBIDDEN", f"{domain}.{verb} requires a separate bkit_edit")


def preflight(steps):
    pending = set()
    removed = set()
    creates = 0

    def lookup(kind, name, where):
        if (kind, name) in pending:
            return None
        if (kind, name) in removed:
            raise CommandError("E_NOT_FOUND", f"{where}: {name!r} was removed")
        return domains._lookup_ref(kind, name, where)

    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise CommandError("E_BAD_ARGS", f"step {index} must be an object")
        domain, verb, target = (step.get(k, "") for k in ("domain", "verb", "target"))
        if not all(isinstance(value, str) for value in (domain, verb, target)):
            raise CommandError("E_BAD_ARGS", f"step {index}: domain, verb and target must be strings")
        try:
            require_transaction_step(domain, verb)
            key = (plan.REF_OBJECT, target)
            _, props = domains.validate(target, domain, verb, step.get("props", {}),
                                        allow_missing=key in pending)
            if domain == "modifier" and verb == "add":
                kind = props["type"]
                normalized, _ = plan.modifier_props(kind, props)
                plan.resolve_refs(normalized, plan.MODIFIER_REFS.get(kind, {}), lookup, kind)
            if domain == "object" and verb in {"create", "empty_image", "rename"}:
                name = props.get("name") if verb == "rename" else target
                if not name:
                    raise CommandError("E_BAD_ARGS", "an object name is required")
                new = (plan.REF_OBJECT, name)
                if new in pending or (new not in removed and bpy.data.objects.get(name) is not None):
                    raise CommandError("E_CONFLICT", f"object {name!r} already exists")
                pending.add(new)
                if verb != "rename":
                    creates += 1
            if domain == "object" and verb in {"rename", "delete"}:
                pending.discard(key)
                removed.add(key)
            if domain in {"collection", "texture"} and verb == "create":
                ref = plan.REF_COLLECTION if domain == "collection" else plan.REF_TEXTURE
                pending.add((ref, target))
        except CommandError as exc:
            raise CommandError(exc.code, f"step {index}: {exc.message}", **(exc.details | {"step": index})) from exc
    return creates


def _push(label):
    if "FINISHED" not in bpy.ops.ed.undo_push(message=label):
        raise RuntimeError(f"cannot create {label} undo entry")


def apply(steps):
    """CANCELLED does not record an undo step. Never undo an unrecorded batch."""
    global LAST_ERROR
    settings = bpy.context.preferences.edit
    if (bpy.context.mode != "OBJECT" or not settings.use_global_undo
            or settings.undo_steps < 2 or not bpy.ops.ed.undo_push.poll()):
        raise CommandError("E_CONFLICT", "transaction needs Object Mode and global undo with at least two steps")
    payload = json.dumps(steps)
    session_state = session.snapshot_edit_state()
    LAST_ERROR = ""
    _push("Before bkit transaction")
    try:
        result = bpy.ops.bkit.txn_apply(steps_json=payload)
        if "FINISHED" in result:
            if bpy.app.background:
                _push("bkit transaction")
            return
        failure = LAST_ERROR or "transaction cancelled"
    except Exception as exc:
        failure = str(exc)
    try:
        _push("Failed bkit transaction")
        if not bpy.ops.ed.undo.poll() or "FINISHED" not in bpy.ops.ed.undo():
            raise RuntimeError("Blender undo unavailable")
    except Exception as exc:
        session.mark_edited()
        raise CommandError("E_ROLLBACK", f"{failure}; check scene before retrying: {exc}") from exc
    session.restore_edit_state(session_state)
    raise CommandError("E_TXN", f"{failure}; rolled back")


class BKIT_OT_txn_apply(bpy.types.Operator):
    """Apply a batch of steps inside one undo step."""

    bl_idname = "bkit.txn_apply"
    bl_label = "bkit transaction"
    bl_options = {"INTERNAL", "UNDO"}

    steps_json: bpy.props.StringProperty()

    def execute(self, context):
        global LAST_ERROR
        LAST_ERROR = ""
        try:
            steps = json.loads(self.steps_json or "[]")
        except json.JSONDecodeError as exc:
            LAST_ERROR = f"bad steps: {exc}"
            return {"CANCELLED"}
        if not isinstance(steps, list):
            LAST_ERROR = "steps must be a list"
            return {"CANCELLED"}
        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                LAST_ERROR = f"step {index}: must be an object"
                return {"CANCELLED"}
            try:
                require_transaction_step(step.get("domain", ""), step.get("verb", ""))
                domains.edit(step.get("target", ""), step.get("domain", ""),
                             step.get("verb", ""), step.get("props") or {})
            except CommandError as exc:
                LAST_ERROR = f"step {index}: {exc.code} {exc.message}"
                return {"CANCELLED"}
            except Exception as exc:  # noqa: BLE001 - reported to the caller
                LAST_ERROR = f"step {index}: {type(exc).__name__}: {exc}"
                return {"CANCELLED"}
        return {"FINISHED"}


CLASSES = (BKIT_OT_txn_apply,)

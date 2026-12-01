"""Batch steps as one native undo step.

One operator call with the UNDO option means Blender records the whole batch
as a single undo entry: a failure half-way leaves the earlier steps applied,
and one Ctrl+Z takes them all back.
"""

from __future__ import annotations

import json

import bpy

from bkit import domains
from bkit.protocol import CommandError

MAX_STEPS = 32
LAST_ERROR = ""


class BKIT_OT_txn_apply(bpy.types.Operator):
    """Apply a batch of steps inside one undo step."""

    bl_idname = "bkit.txn_apply"
    bl_label = "bkit transaction"
    bl_options = {"REGISTER", "UNDO"}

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

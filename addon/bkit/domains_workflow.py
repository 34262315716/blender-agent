"""Workflow gates: measure -> plan -> model -> review -> verify.

The workflow is opt-in: the gates stay inactive until `workflow.start` is
called. While active, edits are only allowed in the model phase, a review is
required every `review_every` edits, and the current focus object must pass
`workflow.check` using actual verification criteria before releasing focus.
"""

from __future__ import annotations

from typing import Any

from bkit import session
from bkit.protocol import CommandError

Str = "str"
Int = "int"
Float = "float"
Bool = "bool"
Any_ = "any"

PHASES = ("measure", "plan", "model", "verify", "done")

VERBS = {
    "start": {"reference": Str, "reset": Bool},
    "measure": {"data": Any_},
    "plan": {"parts": Any_, "review_every": Int, "reference": Str},
    "review": {"gaps": Any_, "reference": Str, "render": Str},
    "check": {"object": Str, "passed": Bool, "checks": Any_, "tolerance": Float, "evidence": Any_},
    "finish": {},
    "done": {},
    "state": {},
    "reset": {},
}


def _require_phase(state: dict, expected: str) -> None:
    phase = state.get("phase")
    if phase != expected:
        raise CommandError(
            "E_GATE", f"workflow phase is {phase!r}, expected {expected!r}")


def _check_parts(parts: Any) -> list[str]:
    if not isinstance(parts, list) or not parts:
        raise CommandError("E_BAD_ARGS", "plan.parts must be a non-empty list of part objects")
    names = []
    for index, part in enumerate(parts):
        if not isinstance(part, dict):
            raise CommandError("E_BAD_ARGS", f"plan.parts[{index}] must be an object")
        name = part.get("name")
        if not isinstance(name, str) or not name.strip():
            raise CommandError("E_BAD_ARGS",
                               f"plan.parts[{index}].name must be a non-empty string")
        names.append(name.strip())
    if len(set(names)) != len(names):
        raise CommandError("E_BAD_ARGS", "plan.parts names must be unique")
    return names


def _apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    state = session.workflow_get()
    if verb == "state":
        return {"active": bool(state and state.get("active")), "workflow": state}
    if verb == "reset":
        previous = state
        session.workflow_clear()
        return {"reset": True,
                "previous_phase": previous.get("phase") if previous else None}
    if verb == "start":
        if session.focus_mode() != "precision":
            raise CommandError(
                "E_GATE", "workflow.start requires precision mode",
                reason="precision_required",
                next_call={"tool": "bkit_focus", "arguments": {"mode": "precision"}})
        if state and state.get("active") and not props.get("reset"):
            raise CommandError("E_CONFLICT",
                               "workflow already active; pass reset=true to restart")
        state = {
            "active": True,
            "phase": "measure",
            "reference": props.get("reference"),
            "measurement": None,
            "plan": None,
            "current_part": None,
            "edit_count": 0,
            "review_every": 5,
            "reviews": [],
            "checks": [],
            "checked_object": None,
        }
        session.workflow_set(state)
        return {"started": True, "phase": "measure", "reference": state["reference"]}
    if not state or not state.get("active"):
        raise CommandError("E_GATE", "workflow is not active; call workflow.start first")
    if verb == "measure":
        _require_phase(state, "measure")
        state["measurement"] = props.get("data")
        state["phase"] = "plan"
        return {"phase": "plan", "measurement": state["measurement"]}
    if verb == "plan":
        _require_phase(state, "plan")
        names = _check_parts(props.get("parts"))
        review_every = int(props.get("review_every", 5))
        if review_every < 1:
            raise CommandError("E_BAD_ARGS", "review_every must be at least 1")
        state["plan"] = {"parts": props.get("parts"), "review_every": review_every,
                         "reference": props.get("reference", state.get("reference"))}
        state["review_every"] = review_every
        state["phase"] = "model"
        state["edit_count"] = 0
        state["checked_object"] = None
        return {"phase": "model", "parts": names, "review_every": review_every}
    if verb == "review":
        _require_phase(state, "model")
        gaps = props.get("gaps")
        if (not isinstance(gaps, list)
                or not all(isinstance(item, str) and item.strip() for item in gaps)):
            raise CommandError("E_BAD_ARGS",
                               "review.gaps must be a list of strings; use [] if no gap was found")
        entry = {"gaps": gaps,
                 "reference": props.get("reference", state.get("reference")),
                 "render": props.get("render"),
                 "after_edits": state.get("edit_count", 0)}
        state.setdefault("reviews", []).append(entry)
        state["edit_count"] = 0
        return {"reviewed": True, "gaps": len(gaps),
                "reviews": len(state["reviews"])}
    if verb == "check":
        _require_phase(state, "model")
        focus = session.focus_get()
        name = props.get("object") or focus
        if not name:
            raise CommandError("E_BAD_ARGS", "check needs object or a focused object")
        if focus is not None and name != focus:
            raise CommandError(
                "E_CONFLICT",
                f"check.object {name!r} is not the focused object {focus!r}")
        verification = None
        checks = props.get("checks")
        if checks is not None:
            if (not isinstance(checks, list) or not checks or any(
                    not isinstance(item, dict) or item.get("target", name) != name or item.get("kind") == "count"
                    for item in checks)):
                raise CommandError("E_BAD_ARGS", "provide one or more bkit_verify checks for this object")
            from bkit.commands import cmd_verify
            import bpy

            view_layer = bpy.context.view_layer
            if hasattr(view_layer, "update"):
                view_layer.update()
            verification = cmd_verify({"checks": [{**item, "target": name} for item in checks],
                                       "tolerance": props.get("tolerance", 0.001)})
        elif props.get("passed") is not False:
            raise CommandError("E_BAD_ARGS", "check requires checks in bkit_verify format; passed=true is not evidence")
        passed = verification is not None and verification["passed"] and props.get("passed") is not False
        entry = {"object": name, "passed": passed,
                 "evidence": props.get("evidence")}
        state.setdefault("checks", []).append(entry)
        if passed or state.get("checked_object") == name:
            state["checked_object"] = name if passed else None
        return {"checked": name, "passed": passed, "acceptance": verification}
    if verb == "finish":
        _require_phase(state, "model")
        focus = session.focus_get()
        if focus is not None and state.get("checked_object") != focus:
            raise CommandError(
                "E_GATE",
                               f"current part {focus!r} is not checked; call workflow.check with checks first")
        state["phase"] = "verify"
        return {"phase": "verify"}
    if verb == "done":
        _require_phase(state, "verify")
        state["phase"] = "done"
        return {"phase": "done"}
    raise CommandError("E_BAD_ARGS", f"unsupported workflow verb {verb!r}")


DOMAINS = {
    "workflow": {
        "label": "Workflow gates (measure -> plan -> model -> review -> verify)",
        "verbs": VERBS,
        "target_kind": "workflow",
        "no_target_verbs": tuple(VERBS),
        "apply": _apply,
    },
}

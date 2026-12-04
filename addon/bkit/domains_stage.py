"""Stage domain: units, gravity, scene activation, inventory and frames.

The existing `scene` domain only covers render settings plus scene creation;
`stage` fills in the rest of `scene.unit_settings`, gravity and the timeline.
Every verb acts on the active scene unless the command target names one.
"""

from __future__ import annotations

from typing import Any

import bpy

from bkit.protocol import CommandError

Str = "str"
Int = "int"
Float = "float"

UNIT_SYSTEMS = ("METRIC", "IMPERIAL", "NONE")
LENGTH_UNITS = {
    "METRIC": ("ADAPTIVE", "METERS", "CENTIMETERS", "MILLIMETERS",
               "MICROMETERS", "KILOMETERS", "DECIMETERS"),
    "IMPERIAL": ("ADAPTIVE", "INCHES", "FEET", "MILES", "THOU", "YARDS"),
}


def _scene(target: str) -> Any:
    if target:
        scene = bpy.data.scenes.get(target)
        if scene is None:
            raise CommandError("E_NOT_FOUND", f"no scene named {target!r}")
        return scene
    scene = bpy.context.scene
    if scene is None:
        raise CommandError("E_NOT_FOUND", "no active scene")
    return scene


def _unit_summary(scene: Any) -> dict:
    unit = scene.unit_settings
    return {
        "system": unit.system,
        "scale_length": unit.scale_length,
        "length_unit": unit.length_unit,
    }


def _stage_units(scene: Any, props: dict) -> dict:
    unit = scene.unit_settings
    applied: list[str] = []
    system = None
    if "system" in props:
        system = props["system"].strip().upper()
        try:
            unit.system = system
        except (TypeError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS",
                               f"cannot set unit system {props['system']!r}; "
                               f"use {list(UNIT_SYSTEMS)}") from exc
        applied.append("system")
    if "scale_length" in props:
        unit.scale_length = float(props["scale_length"])
        applied.append("scale_length")
    if "length_unit" in props:
        current = system or unit.system
        wanted = props["length_unit"].strip().upper()
        allowed = LENGTH_UNITS.get(current)
        if allowed is not None and wanted not in allowed:
            raise CommandError("E_BAD_ARGS",
                               f"length_unit {props['length_unit']!r} is not valid for "
                               f"{current}; use {list(allowed)}")
        try:
            unit.length_unit = wanted
        except (TypeError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS",
                               f"cannot set length unit {props['length_unit']!r}") from exc
        applied.append("length_unit")
    return {"scene": scene.name, "set": applied, "unit_settings": _unit_summary(scene)}


def _stage_gravity(scene: Any, props: dict) -> dict:
    value = float(props["value"])
    magnitude = abs(value)
    vector = [0.0, 0.0, -magnitude]
    scene.gravity = vector
    return {
        "scene": scene.name,
        "gravity": [float(item) for item in scene.gravity],
        "magnitude": magnitude,
        "positive_down": True,
    }


def _stage_activate(scene: Any, props: dict) -> dict:
    name = props["name"]
    target = bpy.data.scenes.get(name)
    if target is None:
        raise CommandError("E_NOT_FOUND", f"no scene named {name!r}")
    previous = bpy.context.scene.name if bpy.context.scene else None
    window = getattr(bpy.context, "window", None)
    if window is None or not hasattr(window, "scene"):
        raise CommandError(
            "E_FORBIDDEN",
            "no window is available to switch the active scene; "
            "bpy.context.scene is read-only outside a window context",
        )
    window.scene = target
    if getattr(window, "scene", None) is not target:
        raise CommandError("E_INTERNAL", f"window refused the scene switch to {name!r}")
    return {"activated": target.name, "previous": previous}


def _stage_list() -> dict:
    scenes = []
    for item in bpy.data.scenes:
        scenes.append({
            "name": item.name,
            "objects": len(item.objects),
            "active": item == bpy.context.scene,
            "camera": item.camera.name if item.camera else None,
            "engine": item.render.engine,
            "frame_range": [item.frame_start, item.frame_end],
            "unit_system": item.unit_settings.system,
        })
    return {
        "scenes": scenes,
        "count": len(scenes),
        "active": bpy.context.scene.name if bpy.context.scene else None,
    }


def _stage_frame(scene: Any, props: dict) -> dict:
    start = int(props.get("start", scene.frame_start))
    end = int(props.get("end", scene.frame_end))
    if start > end:
        raise CommandError("E_BAD_ARGS", f"start {start} must not exceed end {end}")
    applied: list[str] = []
    if "start" in props:
        scene.frame_start = start
        applied.append("start")
    if "end" in props:
        scene.frame_end = end
        applied.append("end")
    if "current" in props:
        current = int(props["current"])
        if hasattr(scene, "frame_set"):
            scene.frame_set(current)
        else:
            scene.frame_current = current
        applied.append("current")
    return {
        "scene": scene.name,
        "set": applied,
        "frame_current": scene.frame_current,
        "frame_range": [scene.frame_start, scene.frame_end],
    }


def _stage_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    scene = _scene(target)
    if verb == "units":
        return _stage_units(scene, props)
    if verb == "gravity":
        return _stage_gravity(scene, props)
    if verb == "activate":
        return _stage_activate(scene, props)
    if verb == "list":
        return _stage_list()
    if verb == "frame":
        return _stage_frame(scene, props)
    raise CommandError("E_BAD_ARGS", f"unsupported stage verb {verb!r}")


def _stage_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "units":
        if "system" in props and props["system"].strip().upper() not in UNIT_SYSTEMS:
            raise CommandError("E_BAD_ARGS",
                               f"unit system must be one of {list(UNIT_SYSTEMS)}")
        if "scale_length" in props and props["scale_length"] <= 0:
            raise CommandError("E_BAD_ARGS", "scale_length must be greater than zero")
        if "system" in props and "length_unit" in props:
            system = props["system"].strip().upper()
            allowed = LENGTH_UNITS.get(system)
            wanted = props["length_unit"].strip().upper()
            if allowed is not None and wanted not in allowed:
                raise CommandError("E_BAD_ARGS",
                                   f"length_unit {props['length_unit']!r} is not valid "
                                   f"for {system}; use {list(allowed)}")
    if (verb == "frame" and "start" in props and "end" in props
            and props["start"] > props["end"]):
        raise CommandError("E_BAD_ARGS", "start must not exceed end")


DOMAINS = {
    "stage": {
        "label": "Scene stage (units, gravity, active scene, inventory, frame range)",
        "verbs": {
            "units": {"system": Str, "scale_length": Float, "length_unit": Str},
            "gravity": {"value": Float},
            "activate": {"name": Str},
            "list": {},
            "frame": {"current": Int, "start": Int, "end": Int},
        },
        "target_kind": "scene",
        "no_target_verbs": ("units", "gravity", "activate", "list", "frame"),
        "precheck": _stage_precheck,
        "apply": _stage_apply,
    },
}

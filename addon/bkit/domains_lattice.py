"""Lattice control cages.

A lattice is a deform cage: its control points move the vertices of every mesh
that carries a LATTICE modifier pointing at the lattice object.  The data API
is small -- bpy.data.lattices.new, points_u/v/w, points[i].co_deform -- but
three Blender 5.3 details matter:

* points_u/v/w are three separate resolution values, and changing any of them
  reinitialises every control point to a regular grid;
* the interpolation is three enums (interpolation_type_u/v/w), not one;
* LatticePoint has co (read-only grid position), co_deform (writable) and
  weight_softbody, but no radius.

Point order is u fastest: linear = u + v * points_u + w * points_u * points_v.
"""

from __future__ import annotations

from typing import Any

import bpy

from bkit.protocol import CommandError

Str = "str"
Int = "int"
Float = "float"
Bool = "bool"
Vec3 = "vec3"
Any_ = "any"

INTERPOLATION_TYPES = ("KEY_LINEAR", "KEY_CARDINAL", "KEY_CATMULL_ROM", "KEY_BSPLINE")
DEFAULT_RESOLUTION = (3, 3, 3)
MIN_RESOLUTION = 1
MAX_RESOLUTION = 64
MAX_LIST_POINTS = 2048
AXES = ("u", "v", "w")


# ------------------------------------------------------------------ helpers


def _lattice(obj: Any, target: str) -> Any:
    if getattr(obj, "type", "") != "LATTICE" or getattr(obj, "data", None) is None:
        actual = getattr(obj, "type", "?")
        raise CommandError("E_BAD_ARGS", f"{target!r} is {actual}, not a LATTICE object")
    return obj.data


def _as_int(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise CommandError("E_BAD_ARGS", f"{label} must be an integer")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if not isinstance(value, int):
        raise CommandError("E_BAD_ARGS", f"{label} must be an integer")
    return value


def _resolution_value(value: Any, label: str = "resolution") -> tuple[int, int, int]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise CommandError("E_BAD_ARGS", f"{label} must be [u, v, w]")
    result = []
    for position, raw in enumerate(value):
        number = _as_int(raw, f"{label}[{position}]")
        if number < MIN_RESOLUTION or number > MAX_RESOLUTION:
            raise CommandError(
                "E_BAD_ARGS",
                f"{label}[{position}] must be between {MIN_RESOLUTION} and {MAX_RESOLUTION}")
        result.append(number)
    return tuple(result)


def _resolution_axis(value: Any, label: str) -> int:
    number = _as_int(value, label)
    if number < MIN_RESOLUTION or number > MAX_RESOLUTION:
        raise CommandError("E_BAD_ARGS",
                           f"{label} must be between {MIN_RESOLUTION} and {MAX_RESOLUTION}")
    return number


def _index_value(value: Any) -> list[int]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise CommandError("E_BAD_ARGS", "index must be [u, v, w]")
    return [_as_int(raw, f"index[{position}]") for position, raw in enumerate(value)]


def _linear_index(data: Any, value: Any) -> tuple[list[int], int]:
    index = _index_value(value)
    limits = (int(data.points_u), int(data.points_v), int(data.points_w))
    for axis, number, limit in zip(AXES, index, limits):
        if number < 0:
            raise CommandError("E_BAD_ARGS", f"index {axis}={number} must not be negative")
        if number >= limit:
            raise CommandError(
                "E_BAD_ARGS",
                f"index {axis}={number} is outside 0..{limit - 1}")
    linear = index[0] + index[1] * limits[0] + index[2] * limits[0] * limits[1]
    return index, linear


def _interpolation(value: Any, label: str) -> str:
    name = str(value).upper()
    if name not in INTERPOLATION_TYPES:
        raise CommandError(
            "E_BAD_ARGS",
            f"{label} {name!r} is not one of {', '.join(INTERPOLATION_TYPES)}")
    return name


def _resolution(data: Any) -> list[int]:
    return [int(data.points_u), int(data.points_v), int(data.points_w)]


def _interpolations(data: Any) -> list[str]:
    return [data.interpolation_type_u, data.interpolation_type_v,
            data.interpolation_type_w]


# ------------------------------------------------------------------- verbs


def _create(target: str, props: dict) -> dict:
    resolution = _resolution_value(props.get("resolution", DEFAULT_RESOLUTION))
    if not target:
        raise CommandError("E_BAD_ARGS", "create needs a name")
    if bpy.data.objects.get(target) is not None:
        raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
    data = bpy.data.lattices.new(target)
    data.points_u, data.points_v, data.points_w = resolution
    obj = bpy.data.objects.new(target, data)
    bpy.context.scene.collection.objects.link(obj)
    if "location" in props:
        obj.location = props["location"]
    return {"created": obj.name, "type": "LATTICE",
            "resolution": _resolution(data), "points": len(data.points),
            "interpolation_type": _interpolations(data),
            "use_outside": bool(data.use_outside),
            "location": list(obj.location)}


def _set(target: str, data: Any, props: dict) -> dict:
    if not props:
        raise CommandError("E_BAD_ARGS", "set needs at least one property")
    resolutions: dict[str, int] = {}
    for axis in AXES:
        key = "resolution_" + axis
        if key in props:
            resolutions[key] = _resolution_axis(props[key], key)
    interpolations: dict[str, str] = {}
    for key in ("interpolation_type", "interpolation_type_u",
                "interpolation_type_v", "interpolation_type_w"):
        if key in props:
            interpolations[key] = _interpolation(props[key], key)
    use_outside = None
    if "use_outside" in props:
        use_outside = bool(props["use_outside"])
    if not resolutions and not interpolations and use_outside is None:
        raise CommandError("E_BAD_ARGS", "nothing to set")
    for axis in AXES:
        key = "resolution_" + axis
        if key in resolutions:
            setattr(data, "points_" + axis, resolutions[key])
    if "interpolation_type" in interpolations:
        for axis in AXES:
            setattr(data, "interpolation_type_" + axis, interpolations["interpolation_type"])
    for axis in AXES:
        key = "interpolation_type_" + axis
        if key in interpolations:
            setattr(data, "interpolation_type_" + axis, interpolations[key])
    if use_outside is not None:
        data.use_outside = use_outside
    return {"name": target, "resolution": _resolution(data),
            "points": len(data.points),
            "interpolation_type": _interpolations(data),
            "use_outside": bool(data.use_outside),
            "points_reset": bool(resolutions)}


def _set_point(target: str, obj: Any, data: Any, props: dict) -> dict:
    if "index" not in props:
        raise CommandError("E_BAD_ARGS", "set_point needs an index ([u, v, w])")
    if "co" not in props:
        raise CommandError("E_BAD_ARGS", "set_point needs co (x, y, z)")
    index, linear = _linear_index(data, props["index"])
    co = props["co"]
    if not isinstance(co, (list, tuple)) or len(co) != 3:
        raise CommandError("E_BAD_ARGS", "co must be [x, y, z]")
    radius = props.get("radius")
    if radius is not None and float(radius) != 1.0:
        # Blender 5.3 LatticePoint has no radius; refusing a non-default value
        # is better than silently dropping it.
        raise CommandError(
            "E_BAD_ARGS",
            "LatticePoint has no radius in Blender 5.3; only the default 1.0 is accepted")
    point = data.points[linear]
    try:
        point.co_deform = [float(component) for component in co]
    except (TypeError, ValueError, AttributeError) as exc:
        raise CommandError("E_BAD_ARGS", f"cannot write co_deform: {exc}") from exc
    obj.update_tag()
    bpy.context.view_layer.update()
    return {"name": target, "index": index, "linear_index": linear,
            "co": list(point.co), "co_deform": list(point.co_deform),
            "radius": 1.0, "radius_supported": False}


def _list(target: str) -> dict:
    if target:
        obj = bpy.data.objects.get(target)
        if obj is None:
            raise CommandError("E_NOT_FOUND", f"no object named {target!r}")
        data = _lattice(obj, target)
        total = len(data.points)
        limit = min(total, MAX_LIST_POINTS)
        coords = [list(data.points[index].co_deform) for index in range(limit)]
        return {"name": target, "resolution": _resolution(data), "points": total,
                "coords": coords, "truncated": total > limit,
                "order": "u fastest (linear = u + v*U + w*U*V)"}
    items = []
    for item in bpy.data.objects:
        if item.type != "LATTICE" or item.data is None:
            continue
        data = item.data
        items.append({"name": item.name, "resolution": _resolution(data),
                      "points": len(data.points)})
    return {"lattices": items, "count": len(items)}


def _info(target: str, obj: Any) -> dict:
    data = _lattice(obj, target)
    users = []
    for item in bpy.data.objects:
        if item == obj:
            continue
        for modifier in item.modifiers:
            if getattr(modifier, "type", "") == "LATTICE" and \
                    getattr(modifier, "object", None) == obj:
                users.append({"object": item.name, "kind": "MODIFIER",
                              "modifier": modifier.name})
        if getattr(item, "parent", None) == obj and \
                getattr(item, "parent_type", "") == "LATTICE":
            users.append({"object": item.name, "kind": "PARENT"})
    return {"name": target, "resolution": _resolution(data),
            "points": len(data.points), "used_by": users, "count": len(users)}


def _lattice_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        return _create(target, props)
    if verb == "list":
        return _list(target)
    data = _lattice(obj, target)
    if verb == "set":
        return _set(target, data, props)
    if verb == "set_point":
        return _set_point(target, obj, data, props)
    if verb == "info":
        return _info(target, obj)
    raise CommandError("E_BAD_ARGS", f"unsupported lattice verb {verb!r}")


# ----------------------------------------------------------------- precheck


def _lattice_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create":
        _resolution_value(props.get("resolution", DEFAULT_RESOLUTION))
    elif verb == "set":
        if not props:
            raise CommandError("E_BAD_ARGS", "set needs at least one property")
        for axis in AXES:
            key = "resolution_" + axis
            if key in props:
                _resolution_axis(props[key], key)
        for key in ("interpolation_type", "interpolation_type_u",
                    "interpolation_type_v", "interpolation_type_w"):
            if key in props:
                _interpolation(props[key], key)
    elif verb == "set_point":
        if "index" not in props:
            raise CommandError("E_BAD_ARGS", "set_point needs an index ([u, v, w])")
        _index_value(props["index"])
        if "co" not in props:
            raise CommandError("E_BAD_ARGS", "set_point needs co (x, y, z)")
        co = props["co"]
        if not isinstance(co, (list, tuple)) or len(co) != 3:
            raise CommandError("E_BAD_ARGS", "co must be [x, y, z]")
        radius = props.get("radius")
        if radius is not None and float(radius) != 1.0:
            raise CommandError(
                "E_BAD_ARGS",
                "LatticePoint has no radius in Blender 5.3; only the default 1.0 is accepted")


# ------------------------------------------------------------------ domains


DOMAINS: dict[str, dict] = {
    "lattice": {
        "label": "Lattice cages (create, resolution, interpolation, control points, users)",
        "verbs": {
            "create": {"resolution": Any_, "location": Vec3},
            "set": {"resolution_u": Int, "resolution_v": Int, "resolution_w": Int,
                    "interpolation_type": Str, "interpolation_type_u": Str,
                    "interpolation_type_v": Str, "interpolation_type_w": Str,
                    "use_outside": Bool},
            "set_point": {"index": Any_, "co": Vec3, "radius": Float},
            "list": {},
            "info": {},
        },
        "no_target_verbs": ("create", "list"),
        "precheck": _lattice_precheck,
        "apply": _lattice_apply,
    },
}

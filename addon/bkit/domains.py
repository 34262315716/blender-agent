"""Write domains: the data table that the tool surface reads from.

Adding capability means adding a row here, not a new tool. Every verb
declares its property types so a caller cannot silently pass a typo.
"""

from __future__ import annotations

from typing import Any, Callable

import bpy

from bkit.protocol import CommandError

Vec3 = "vec3"
Float = "float"
Int = "int"
Str = "str"
Bool = "bool"
Any_ = "any"


def _vec3(value: Any, name: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise CommandError("E_BAD_ARGS", f"{name} must be three numbers")
    try:
        return [float(v) for v in value]
    except (TypeError, ValueError) as exc:
        raise CommandError("E_BAD_ARGS", f"{name} must be three numbers") from exc


def _coerce(value: Any, kind: str, name: str) -> Any:
    if kind == Vec3:
        return _vec3(value, name)
    if kind == Float:
        try:
            return float(value)
        except (TypeError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS", f"{name} must be a number") from exc
    if kind == Int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise CommandError("E_BAD_ARGS", f"{name} must be an integer")
        return value
    if kind == Bool:
        if not isinstance(value, bool):
            raise CommandError("E_BAD_ARGS", f"{name} must be a boolean")
        return value
    if kind == Str:
        if not isinstance(value, str) or not value:
            raise CommandError("E_BAD_ARGS", f"{name} must be a non-empty string")
        return value
    if kind == Any_:
        return value
    raise CommandError("E_INTERNAL", f"unknown property type {kind!r}")


def _object(name: str) -> Any:
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
    return obj


def _set_transform(obj: Any, props: dict) -> dict:
    before = {key: list(getattr(obj, key)) for key in ("location", "rotation_euler", "scale")}
    for key in ("location", "rotation_euler", "scale"):
        if key in props:
            setattr(obj, key, props[key])
    bpy.context.view_layer.update()
    after = {key: list(getattr(obj, key)) for key in ("location", "rotation_euler", "scale")}
    return {"before": before, "after": after}


MODIFIER_TYPES = {
    "BEVEL", "BOOLEAN", "MIRROR", "ARRAY", "SUBSURF", "SOLIDIFY", "SCREW",
    "WELD", "WEIGHTED_NORMAL", "EDGE_SPLIT", "TRIANGULATE", "REMESH",
    "DISPLACE", "SMOOTH", "CAST", "CURVE", "LATTICE", "SHRINKWRAP",
    "ARMATURE", "HOOK", "MASK", "MESH_CACHE", "NODES", "OCEAN", "PARTICLE_SYSTEM",
}


def _modifier_find(obj: Any, name: str) -> Any:
    for modifier in obj.modifiers:
        if modifier.name == name:
            return modifier
    raise CommandError("E_NOT_FOUND", f"{obj.name!r} has no modifier {name!r}")


def _set_props(target: Any, props: dict, skip: set[str]) -> list[str]:
    applied = []
    for key, value in props.items():
        if key in skip:
            continue
        if not hasattr(target, key):
            raise CommandError("E_BAD_ARGS", f"{type(target).__name__} has no property {key!r}")
        setattr(target, key, value)
        applied.append(key)
    return applied


def _modifier_edit(obj: Any, verb: str, props: dict) -> dict:
    name = props.pop("name", "")
    if verb == "add":
        kind = props.pop("type", "")
        if not kind:
            raise CommandError("E_BAD_ARGS", "modifier add needs a type")
        if kind not in MODIFIER_TYPES:
            raise CommandError("E_BAD_ARGS", f"unsupported modifier type {kind!r}; see bkit_catalog")
        modifier = obj.modifiers.new(name or kind.title(), kind)
        applied = _set_props(modifier, dict(props), set())
        return {"name": modifier.name, "type": modifier.type, "set": applied}
    modifier = _modifier_find(obj, name)
    if verb == "set":
        applied = _set_props(modifier, dict(props), set())
        return {"name": modifier.name, "type": modifier.type, "set": applied}
    if verb == "remove":
        obj.modifiers.remove(modifier)
        return {"removed": name}
    if verb == "move":
        index = props.pop("index", None)
        if not isinstance(index, int):
            raise CommandError("E_BAD_ARGS", "move needs an integer index")
        obj.modifiers.move(list(obj.modifiers).index(modifier), index)
        return {"name": modifier.name, "index": index}
    raise CommandError("E_BAD_ARGS", f"unsupported modifier verb {verb!r}")


DOMAINS: dict[str, dict] = {
    "transform": {
        "label": "Object location, rotation and scale",
        "verbs": {"set": {"location": Vec3, "rotation_euler": Vec3, "scale": Vec3}},
        "apply": lambda obj, verb, props: _set_transform(obj, props),
    },
    "modifier": {
        "label": "Modifier stack (add, set properties, remove, reorder)",
        "verbs": {
            "add": {"name": Str, "type": Str, "*": Any_},
            "set": {"name": Str, "*": Any_},
            "remove": {"name": Str},
            "move": {"name": Str, "index": Int},
        },
        "apply": lambda obj, verb, props: _modifier_edit(obj, verb, props),
    },
}


def catalog(domain: str = "", verb: str = "") -> dict:
    if not domain:
        return {"domains": [{"name": name, "label": data["label"], "verbs": sorted(data["verbs"])}
                            for name, data in DOMAINS.items()]}
    data = DOMAINS.get(domain)
    if data is None:
        raise CommandError("E_BAD_ARGS", f"unknown domain {domain!r}")
    if not verb:
        return {"domain": domain, "label": data["label"],
                "verbs": {name: sorted(schema) for name, schema in data["verbs"].items()}}
    schema = data["verbs"].get(verb)
    if schema is None:
        raise CommandError("E_BAD_ARGS", f"{domain} has no verb {verb!r}")
    return {"domain": domain, "verb": verb, "props": schema}


def validate(target: str, domain: str, verb: str, props: dict) -> tuple[Any, dict]:
    if not isinstance(target, str) or not target:
        raise CommandError("E_BAD_ARGS", "target must be one object name")
    data = DOMAINS.get(domain)
    if data is None:
        raise CommandError("E_BAD_ARGS", f"unknown domain {domain!r}")
    schema = data["verbs"].get(verb)
    if schema is None:
        raise CommandError("E_BAD_ARGS", f"{domain} has no verb {verb!r}")
    if not isinstance(props, dict):
        raise CommandError("E_BAD_ARGS", "props must be an object")
    unknown = [key for key in props if key not in schema and "*" not in schema]
    if unknown:
        raise CommandError("E_BAD_ARGS", f"unknown props for {domain}.{verb}: {sorted(unknown)}")
    checked = {}
    for key, value in props.items():
        kind = schema.get(key, Any_)
        checked[key] = _coerce(value, kind, key)
    return _object(target), checked


def edit(target: str, domain: str, verb: str, props: dict) -> dict:
    obj, checked = validate(target, domain, verb, props)
    data = DOMAINS[domain]
    result = data["apply"](obj, verb, checked)
    return {"target": target, "domain": domain, "verb": verb, **result}

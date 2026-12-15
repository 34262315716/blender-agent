"""Sculpt domain: viewport-free brush strokes as geometry algorithms.

bpy.ops.sculpt.brush_stroke needs a 3D viewport and fails poll() in a
background Blender (docs/design/01-api-surface.md §4.16: sculpt ops 1/39). These
verbs therefore edit mesh vertex coordinates directly with a falloff
function: no sculpt mode, no active brush, no window.

Coordinates are object-local (the mesh datablock's own space), because the
brushes here never look at the viewport. Multiply by the object matrix if you
painted a world-space point in the viewport.

Vertex edits do not push undo (data writes never do in background); snapshot
the scene with bkit_txn before sculpting on files you care about.
"""

from __future__ import annotations

import math
from typing import Any

import bpy

from bkit import session
from bkit.protocol import CommandError

Str = "str"
Float = "float"
Int = "int"
Vec3 = "vec3"
Any_ = "any"

MAX_VERTICES = 200_000
MAX_ITERATIONS = 50

FALLOFFS = ("smooth", "linear", "sphere", "root", "sharp", "constant")

BRUSHES = {
    "inflate": "push vertices along their normal inside a sphere",
    "smooth": "pull vertices toward the average of their neighbours",
    "flatten": "project vertices onto a plane through center",
    "grab": "translate vertices by delta with the falloff weight",
    "displace": "add a DISPLACE modifier driven by a bpy texture (non destructive)",
}

# Named sculpt brushes mapped onto the geometry algorithms above.
NAMED_BRUSHES = {
    "draw": ("inflate", 1.0),
    "clay strips": ("inflate", 1.0),
    "clay": ("inflate", 1.0),
    "crease": ("inflate", -1.0),
    "grab": ("grab", 1.0),
    "inflate": ("inflate", 1.0),
    "deflate": ("inflate", -1.0),
    "scrape": ("flatten", 1.0),
    "dam standard": ("inflate", -1.0),
    "layer": ("inflate", 1.0),
    "smooth": ("smooth", 1.0),
}


def _named_brush(props: dict) -> tuple[str, dict]:
    name = str(props.get("brush", "")).strip().lower()
    if name not in NAMED_BRUSHES:
        raise CommandError("E_BAD_ARGS",
                           f"unknown brush {props.get('brush')!r}; use one of "
                           f"{sorted(NAMED_BRUSHES)}")
    verb, sign = NAMED_BRUSHES[name]
    merged = {key: value for key, value in props.items() if key != "brush"}
    if "strength" in merged:
        merged["strength"] = float(merged["strength"]) * sign
    elif verb in ("inflate", "flatten"):
        merged["strength"] = 0.1 * sign
    if verb == "flatten" and "normal" not in merged:
        merged["normal"] = [0.0, 0.0, 1.0]
    if verb == "grab" and "delta" not in merged:
        raise CommandError("E_BAD_ARGS", "grab brush needs a delta")
    if verb == "smooth" and "iterations" not in merged:
        merged["iterations"] = 1
    return verb, merged


def _mesh(name: str, capped: bool = True) -> Any:
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
    if getattr(obj, "type", "") != "MESH" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{name!r} is {getattr(obj, 'type', '?')}, not a MESH")
    count = len(obj.data.vertices)
    if capped and count > MAX_VERTICES:
        raise CommandError(
            "E_FORBIDDEN",
            f"{name!r} has {count} vertices; the sculpt domain stops at {MAX_VERTICES} "
            "(decimate first, or use a viewport sculpt session)")
    return obj


def _falloff(kind: str, t: float) -> float:
    if kind == "smooth":
        return 1.0 - (3.0 * t * t - 2.0 * t * t * t)
    if kind == "linear":
        return 1.0 - t
    if kind == "sphere":
        return math.sqrt(max(0.0, 1.0 - t * t))
    if kind == "root":
        return math.sqrt(max(0.0, 1.0 - t))
    if kind == "sharp":
        return (1.0 - t) ** 2
    if kind == "constant":
        return 1.0
    raise CommandError("E_BAD_ARGS",
                       f"unknown falloff {kind!r}; use one of {', '.join(FALLOFFS)}")


def _falloff_name(props: dict) -> str:
    kind = str(props.get("falloff", "smooth")).lower()
    if kind not in FALLOFFS:
        raise CommandError("E_BAD_ARGS",
                           f"unknown falloff {kind!r}; use one of {', '.join(FALLOFFS)}")
    return kind


def _radius(props: dict) -> float:
    value = props.get("radius")
    if value is None:
        raise CommandError("E_BAD_ARGS", "a radius is required")
    radius = float(value)
    if radius <= 0.0:
        raise CommandError("E_BAD_ARGS", f"radius must be positive, not {radius}")
    return radius


def _center(props: dict) -> list[float]:
    value = props.get("center")
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise CommandError("E_BAD_ARGS", "center must be three numbers")
    return [float(item) for item in value]


def _float(props: dict, key: str, default: float) -> float:
    value = props.get(key, default)
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise CommandError("E_BAD_ARGS", f"{key} must be a number") from exc


def _vec3(props: dict, key: str) -> list[float]:
    value = props.get(key)
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise CommandError("E_BAD_ARGS", f"{key} must be three numbers")
    return [float(item) for item in value]


def _weights(obj: Any, center: list[float], radius: float, kind: str) -> list[tuple[int, float]]:
    """(vertex index, falloff weight) for every vertex inside the brush sphere."""
    cx, cy, cz = center
    limit = radius * radius
    weights = []
    for index, vertex in enumerate(obj.data.vertices):
        co = vertex.co
        dx = float(co[0]) - cx
        dy = float(co[1]) - cy
        dz = float(co[2]) - cz
        distance = dx * dx + dy * dy + dz * dz
        if distance > limit:
            continue
        t = math.sqrt(distance) / radius
        weights.append((index, _falloff(kind, t)))
    return weights


def _face_normals(mesh: Any) -> list[list[float]]:
    normals = []
    for polygon in mesh.polygons:
        verts = list(polygon.vertices)
        if len(verts) < 3:
            normals.append([0.0, 0.0, 0.0])
            continue
        nx = ny = nz = 0.0
        for position, index in enumerate(verts):
            current = mesh.vertices[index].co
            following = mesh.vertices[verts[(position + 1) % len(verts)]].co
            nx += (float(current[1]) - float(following[1])) * (float(current[2]) + float(following[2]))
            ny += (float(current[2]) - float(following[2])) * (float(current[0]) + float(following[0]))
            nz += (float(current[0]) - float(following[0])) * (float(current[1]) + float(following[1]))
        normals.append([nx, ny, nz])
    return normals


def _vertex_normals(mesh: Any) -> list[list[float]]:
    """Accumulated polygon normals, normalized; (0,0,1) where none exists."""
    accumulated = [[0.0, 0.0, 0.0] for _ in mesh.vertices]
    for polygon, normal in zip(mesh.polygons, _face_normals(mesh)):
        for index in polygon.vertices:
            if 0 <= index < len(accumulated):
                accumulated[index][0] += normal[0]
                accumulated[index][1] += normal[1]
                accumulated[index][2] += normal[2]
    result = []
    for nx, ny, nz in accumulated:
        length = math.sqrt(nx * nx + ny * ny + nz * nz)
        if length < 1e-12:
            result.append([0.0, 0.0, 1.0])
        else:
            result.append([nx / length, ny / length, nz / length])
    return result


def _neighbors(mesh: Any) -> list[list[int]]:
    neighbors = [[] for _ in mesh.vertices]
    for edge in mesh.edges:
        a, b = edge.vertices[0], edge.vertices[1]
        if 0 <= a < len(neighbors) and 0 <= b < len(neighbors):
            neighbors[a].append(b)
            neighbors[b].append(a)
    return neighbors


def _move(obj: Any, weights: list[tuple[int, float]], offset_fn: Any) -> float:
    """Apply offset_fn(index, weight) -> (dx, dy, dz); return the largest move."""
    largest = 0.0
    for index, weight in weights:
        vertex = obj.data.vertices[index]
        dx, dy, dz = offset_fn(index, weight)
        vertex.co = [float(vertex.co[0]) + dx,
                     float(vertex.co[1]) + dy,
                     float(vertex.co[2]) + dz]
        largest = max(largest, math.sqrt(dx * dx + dy * dy + dz * dz))
    return largest


def _sculpt_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "list_brushes":
        return {"brushes": [{"name": name, "what": text} for name, text in BRUSHES.items()],
                "falloffs": list(FALLOFFS),
                "max_vertices": MAX_VERTICES,
                "space": "object-local",
                "note": "data writes are not undoable; snapshot with bkit_txn first"}

    if verb == "brush":
        name, merged = _named_brush(props)
        outcome = _sculpt_apply(target, obj, name, merged)
        outcome["brush"] = props["brush"]
        return outcome

    if verb == "stroke":
        points = props.get("points")
        if not isinstance(points, (list, tuple)) or not points:
            raise CommandError("E_BAD_ARGS", "stroke needs a non-empty points list")
        for point in points:
            if not isinstance(point, (list, tuple)) or len(point) != 3:
                raise CommandError("E_BAD_ARGS", "each point must be three numbers")
        name, merged = _named_brush(props)
        total = 0
        for point in points:
            step = dict(merged)
            step["center"] = [float(value) for value in point]
            outcome = _sculpt_apply(target, obj, name, step)
            total += int(outcome.get("moved", 0))
        return {"object": target, "brush": props["brush"], "points": len(points),
                "moved": total, "stroke": True,
                "note": "vertex edits are not undoable; snapshot with bkit_txn before sculpting"}

    # displace only adds a modifier, so the vertex cap does not apply there
    obj = _mesh(target, capped=verb != "displace")

    if verb == "displace":
        texture_name = str(props.get("texture", ""))
        texture = bpy.data.textures.get(texture_name) if texture_name else None
        if texture is None:
            names = ", ".join(sorted(item.name for item in bpy.data.textures)) or "none"
            raise CommandError("E_NOT_FOUND",
                               f"no texture named {texture_name!r}; textures: {names}")
        modifier = obj.modifiers.new(props.get("name") or texture_name, "DISPLACE")
        modifier.texture = texture
        modifier.strength = _float(props, "strength", 1.0)
        modifier.mid_level = _float(props, "mid_level", 0.5)
        session.modifier_changed(obj)
        return {"object": obj.name, "modifier": modifier.name, "texture": texture.name,
                "strength": modifier.strength, "mid_level": modifier.mid_level,
                "non_destructive": True,
                "note": "stays on the modifier stack; nothing is baked"}

    center = _center(props)
    radius = _radius(props)
    kind = _falloff_name(props)
    weights = _weights(obj, center, radius, kind)
    result = {"object": obj.name, "brush": verb, "center": center, "radius": radius,
              "falloff": kind, "verts": len(obj.data.vertices)}

    if verb == "inflate":
        strength = _float(props, "strength", 0.1)
        normals = _vertex_normals(obj.data)
        largest = _move(obj, weights, lambda index, weight: (
            normals[index][0] * strength * weight,
            normals[index][1] * strength * weight,
            normals[index][2] * strength * weight))
        result.update(strength=strength, moved=len(weights), max_move=round(largest, 6))

    elif verb == "smooth":
        iterations = props.get("iterations", 1)
        if isinstance(iterations, bool) or not isinstance(iterations, int):
            raise CommandError("E_BAD_ARGS", "iterations must be an integer")
        if iterations < 1 or iterations > MAX_ITERATIONS:
            raise CommandError("E_BAD_ARGS",
                               f"iterations must be between 1 and {MAX_ITERATIONS}")
        strength = _float(props, "strength", 0.5)
        neighbors = _neighbors(obj.data)
        affected = [index for index, _ in weights]
        for _ in range(iterations):
            coords = [tuple(float(value) for value in vertex.co) for vertex in obj.data.vertices]
            for index, weight in weights:
                adjacent = neighbors[index]
                if not adjacent:
                    continue
                average = [sum(coords[other][axis] for other in adjacent) / len(adjacent)
                           for axis in range(3)]
                blend = strength * weight
                vertex = obj.data.vertices[index]
                vertex.co = [coords[index][axis] + (average[axis] - coords[index][axis]) * blend
                             for axis in range(3)]
        result.update(strength=strength, iterations=iterations, moved=len(affected))

    elif verb == "flatten":
        normal = _vec3(props, "normal")
        length = math.sqrt(sum(value * value for value in normal))
        if length < 1e-12:
            raise CommandError("E_BAD_ARGS", "normal must not be zero")
        normal = [value / length for value in normal]
        strength = _float(props, "strength", 0.5)
        cx, cy, cz = center

        def offset(index: int, weight: float) -> tuple[float, float, float]:
            co = obj.data.vertices[index].co
            height = ((float(co[0]) - cx) * normal[0] +
                      (float(co[1]) - cy) * normal[1] +
                      (float(co[2]) - cz) * normal[2])
            scale = -height * strength * weight
            return (normal[0] * scale, normal[1] * scale, normal[2] * scale)

        largest = _move(obj, weights, offset)
        result.update(normal=normal, strength=strength, moved=len(weights),
                      max_move=round(largest, 6))

    elif verb == "grab":
        delta = _vec3(props, "delta")
        largest = _move(obj, weights, lambda index, weight: (
            delta[0] * weight, delta[1] * weight, delta[2] * weight))
        result.update(delta=delta, moved=len(weights), max_move=round(largest, 6))

    else:
        raise CommandError("E_BAD_ARGS", f"unsupported sculpt verb {verb!r}")

    obj.data.update()
    result["note"] = "vertex edits are not undoable; snapshot with bkit_txn before sculpting"
    return result


DOMAINS: dict[str, dict] = {
    "sculpt": {
        "label": "Viewport-free sculpt brushes on mesh vertices (inflate, smooth, "
                 "flatten, grab, texture displace); coordinates are object-local",
        "verbs": {
            "inflate": {"center": Vec3, "radius": Float, "strength": Float, "falloff": Str},
            "smooth": {"center": Vec3, "radius": Float, "iterations": Int,
                       "strength": Float, "falloff": Str},
            "flatten": {"center": Vec3, "normal": Vec3, "radius": Float,
                        "strength": Float, "falloff": Str},
            "grab": {"center": Vec3, "delta": Vec3, "radius": Float, "falloff": Str},
            "displace": {"texture": Str, "strength": Float, "mid_level": Float, "name": Str},
            "brush": {"brush": Str, "center": Vec3, "radius": Float, "strength": Float,
                      "falloff": Str, "delta": Vec3, "normal": Vec3, "iterations": Int},
            "stroke": {"brush": Str, "points": Any_, "radius": Float, "strength": Float,
                       "falloff": Str, "delta": Vec3, "normal": Vec3, "iterations": Int},
            "list_brushes": {},
        },
        "no_target_verbs": ("list_brushes",),
        "apply": _sculpt_apply,
    },
}

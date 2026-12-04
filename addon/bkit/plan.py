"""Pure request planning: the rules that decide what a bpy call should do.

domains.py owns the bpy calls; this module owns the decisions in front of
them: mesh payload validation, object-reference tables for modifiers and
constraints, modifier parameter ranges, collection membership lists and
import axes. Nothing here imports bpy, bmesh or mathutils, so every rule can
be unit-tested outside Blender (tests/test_geometry_plan.py).
"""

from __future__ import annotations

import math
import os
from typing import Any, Callable

from bkit.protocol import CommandError

# Caps keep one JSON frame (8 MiB) from turning into a multi-second
# main-thread stall inside Blender.
MAX_MESH_VERTS = 200_000
MAX_MESH_FACES = 200_000
MAX_FACE_SIDES = 4_096
MAX_OBJECTS_PER_CALL = 256


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _float(value: Any, name: str, low: float | None = None, high: float | None = None) -> float:
    if not _is_number(value):
        raise CommandError("E_BAD_ARGS", f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise CommandError("E_BAD_ARGS", f"{name} must be finite")
    if low is not None and number < low:
        raise CommandError("E_BAD_ARGS", f"{name} must be >= {low:g}, got {number:g}")
    if high is not None and number > high:
        raise CommandError("E_BAD_ARGS", f"{name} must be <= {high:g}, got {number:g}")
    return number


def _int(value: Any, name: str, low: int | None = None, high: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CommandError("E_BAD_ARGS", f"{name} must be an integer")
    if isinstance(value, float):
        if not value.is_integer():
            raise CommandError("E_BAD_ARGS", f"{name} must be an integer")
        value = int(value)
    if low is not None and value < low:
        raise CommandError("E_BAD_ARGS", f"{name} must be >= {low}, got {value}")
    if high is not None and value > high:
        raise CommandError("E_BAD_ARGS", f"{name} must be <= {high}, got {value}")
    return value


def _vec3(value: Any, name: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise CommandError("E_BAD_ARGS", f"{name} must be three numbers")
    return [_float(item, f"{name}[{axis}]") for axis, item in enumerate(value)]


# ------------------------------------------------------------------- geometry


def parse_mesh(props: dict) -> tuple[list[list[float]], list[list[int]], list[list[int]]] | None:
    """Validate props.verts / faces / edges.

    Returns (verts, edges, faces) or None when no verts were given. Vertices
    may be nested ([x, y, z] triples) or flat (a multiple of three numbers).
    Faces are index lists of three or more distinct vertices; edges default
    to the pairs implied by the faces.
    """
    if "verts" not in props:
        if "faces" in props or "edges" in props:
            raise CommandError("E_BAD_ARGS", "faces/edges need verts")
        return None
    raw = props["verts"]
    if not isinstance(raw, (list, tuple)) or len(raw) == 0:
        raise CommandError("E_BAD_ARGS", "verts must be a non-empty list of [x, y, z] triples")

    if all(_is_number(item) for item in raw):
        if len(raw) % 3:
            raise CommandError("E_BAD_ARGS", "flat verts must hold a multiple of three numbers")
        triples = [raw[index:index + 3] for index in range(0, len(raw), 3)]
    else:
        triples = list(raw)
    if len(triples) > MAX_MESH_VERTS:
        raise CommandError("E_BAD_ARGS",
                           f"verts has {len(triples)} entries; at most {MAX_MESH_VERTS} per call")

    verts: list[list[float]] = []
    for index, triple in enumerate(triples):
        if not isinstance(triple, (list, tuple)) or len(triple) != 3:
            raise CommandError("E_BAD_ARGS", f"verts[{index}] must be three numbers")
        verts.append([_float(item, f"verts[{index}][{axis}]") for axis, item in enumerate(triple)])

    faces: list[list[int]] = []
    raw_faces = props.get("faces")
    if raw_faces is not None:
        if not isinstance(raw_faces, (list, tuple)):
            raise CommandError("E_BAD_ARGS", "faces must be a list of index lists")
        if len(raw_faces) > MAX_MESH_FACES:
            raise CommandError("E_BAD_ARGS",
                               f"faces has {len(raw_faces)} entries; at most {MAX_MESH_FACES} per call")
        for face_index, face in enumerate(raw_faces):
            if not isinstance(face, (list, tuple)):
                raise CommandError("E_BAD_ARGS", f"faces[{face_index}] must be a list of vertex indices")
            if len(face) < 3:
                raise CommandError("E_BAD_ARGS", f"faces[{face_index}] needs at least three vertices")
            if len(face) > MAX_FACE_SIDES:
                raise CommandError("E_BAD_ARGS",
                                   f"faces[{face_index}] has {len(face)} sides; at most {MAX_FACE_SIDES}")
            seen: set[int] = set()
            row: list[int] = []
            for corner, raw_index in enumerate(face):
                if isinstance(raw_index, bool) or not isinstance(raw_index, int):
                    raise CommandError("E_BAD_ARGS",
                                       f"faces[{face_index}][{corner}] must be an integer index")
                if raw_index < 0 or raw_index >= len(verts):
                    raise CommandError("E_BAD_ARGS",
                                       f"faces[{face_index}][{corner}] = {raw_index} is outside "
                                       f"0..{len(verts) - 1}")
                if raw_index in seen:
                    raise CommandError("E_BAD_ARGS",
                                       f"faces[{face_index}] repeats vertex {raw_index}")
                seen.add(raw_index)
                row.append(raw_index)
            faces.append(row)

    edges: list[list[int]] = []
    raw_edges = props.get("edges")
    if raw_edges is not None:
        if not isinstance(raw_edges, (list, tuple)):
            raise CommandError("E_BAD_ARGS", "edges must be a list of [a, b] index pairs")
        for edge_index, edge in enumerate(raw_edges):
            if not isinstance(edge, (list, tuple)) or len(edge) != 2:
                raise CommandError("E_BAD_ARGS", f"edges[{edge_index}] must be two vertex indices")
            pair = []
            for corner, raw_index in enumerate(edge):
                if isinstance(raw_index, bool) or not isinstance(raw_index, int):
                    raise CommandError("E_BAD_ARGS",
                                       f"edges[{edge_index}][{corner}] must be an integer index")
                if raw_index < 0 or raw_index >= len(verts):
                    raise CommandError("E_BAD_ARGS",
                                       f"edges[{edge_index}][{corner}] = {raw_index} is outside "
                                       f"0..{len(verts) - 1}")
                pair.append(raw_index)
            if pair[0] == pair[1]:
                raise CommandError("E_BAD_ARGS", f"edges[{edge_index}] joins a vertex to itself")
            edges.append(pair)

    return verts, edges, faces


def index_selection(value: Any, total: int, name: str) -> list[int] | None:
    """Validate an optional list of element indices (mesh selection sets)."""
    if value is None:
        return None
    if not isinstance(value, (list, tuple)):
        raise CommandError("E_BAD_ARGS", f"{name} must be a list of indices")
    picked: list[int] = []
    seen: set[int] = set()
    for position, raw in enumerate(value):
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise CommandError("E_BAD_ARGS", f"{name}[{position}] must be an integer index")
        if raw < 0 or raw >= total:
            raise CommandError("E_BAD_ARGS",
                               f"{name}[{position}] = {raw} is outside 0..{total - 1}")
        if raw not in seen:
            seen.add(raw)
            picked.append(raw)
    if not picked:
        raise CommandError("E_BAD_ARGS", f"{name} must not be empty; omit it to select everything")
    return picked


# --------------------------------------------------------- object references

REF_OBJECT = "object"
REF_COLLECTION = "collection"
REF_TEXTURE = "texture"

# Modifier type -> properties that hold a datablock instead of a scalar. A
# caller sends the datablock *name*; domains.py turns it into the real Object,
# Collection or Texture (BOOLEAN.object used to raise TypeError on a string).
MODIFIER_REFS: dict[str, dict[str, str]] = {
    "ARRAY": {"offset_object": REF_OBJECT, "curve": REF_OBJECT},
    "ARMATURE": {"object": REF_OBJECT},
    "BOOLEAN": {"object": REF_OBJECT, "collection": REF_COLLECTION},
    "CAST": {"object": REF_OBJECT},
    "CURVE": {"object": REF_OBJECT},
    "DISPLACE": {"texture": REF_TEXTURE, "texture_coords_object": REF_OBJECT},
    "HOOK": {"object": REF_OBJECT},
    "LATTICE": {"object": REF_OBJECT},
    "MESH_DEFORM": {"object": REF_OBJECT},
    "MIRROR": {"mirror_object": REF_OBJECT},
    "SHRINKWRAP": {"target": REF_OBJECT},
    "SIMPLE_DEFORM": {"origin": REF_OBJECT},
    "SURFACE_DEFORM": {"target": REF_OBJECT},
    "VOLUME_DISPLACE": {"object": REF_OBJECT},
    "WARP": {"object_from": REF_OBJECT, "object_to": REF_OBJECT},
}

# Constraints share a small, stable set of datablock properties; the set is
# checked with hasattr before use, so a type without one is still safe.
CONSTRAINT_REFS: dict[str, str] = {
    "target": REF_OBJECT,
    "pole_target": REF_OBJECT,
}


def resolve_refs(
    props: dict,
    spec: dict[str, str],
    lookup: Callable[[str, str, str], Any],
    owner: str,
) -> tuple[dict, list[dict]]:
    """Replace datablock names with real datablocks, or fail with E_NOT_FOUND.

    lookup(kind, name, where) returns the datablock. Values that are already
    datablocks (direct Python use) are passed through untouched.
    """
    resolved = dict(props)
    report: list[dict] = []
    for key, kind in spec.items():
        if key not in props:
            continue
        value = props[key]
        if not isinstance(value, str):
            continue
        name = value.strip()
        if not name:
            raise CommandError("E_BAD_ARGS", f"{owner}.{key} must name a {kind}")
        resolved[key] = lookup(kind, name, f"{owner}.{key}")
        report.append({"prop": key, "kind": kind, "name": name})
    return resolved, report


# ------------------------------------------------------ modifier parameters

# (kind, low, high) per modifier type; only the common parameters that
# silently clamp or explode in Blender are listed.
MODIFIER_PARAMS: dict[str, dict[str, tuple[str, float | None, float | None]]] = {
    "BEVEL": {"width": ("float", 0.0, None), "segments": ("int", 1, 64)},
    "ARRAY": {
        "count": ("int", 1, 10_000),
        "relative_offset_factor": ("vec3", None, None),
        "constant_offset_displace": ("vec3", None, None),
        "merge_threshold": ("float", 0.0, None),
    },
    "SUBSURF": {"levels": ("int", 0, 6), "render_levels": ("int", 0, 6)},
    "SOLIDIFY": {"thickness": ("float", None, None), "offset": ("float", -1.0, 1.0)},
    "MIRROR": {"merge_threshold": ("float", 0.0, None)},
    "WELD": {"merge_threshold": ("float", 0.0, None)},
    "SCREW": {"steps": ("int", 1, 1_000), "iterations": ("int", 1, 1_000),
              "screw_offset": ("float", None, None)},
    "SMOOTH": {"iterations": ("int", 0, 1_000), "factor": ("float", 0.0, 1.0)},
    "DISPLACE": {"strength": ("float", None, None), "mid_level": ("float", None, None)},
}

# Convenience spellings mapped onto the property Blender actually has. The
# flags make the value take effect instead of being ignored.
MODIFIER_ALIASES: dict[str, dict[str, tuple[str, dict[str, Any]]]] = {
    "ARRAY": {
        "relative_offset": ("relative_offset_factor", {"use_relative_offset": True}),
        "constant_offset": ("constant_offset_displace", {"use_constant_offset": True}),
    },
}


def modifier_props(kind: str, props: dict) -> tuple[dict, list[str]]:
    """Normalize aliases and type-check/range-check common modifier params."""
    normalized = dict(props)
    notes: list[str] = []
    for alias, (target, flags) in MODIFIER_ALIASES.get(kind, {}).items():
        if alias not in normalized:
            continue
        if target in normalized:
            raise CommandError("E_BAD_ARGS",
                               f"{kind} takes {target!r} and {alias!r}; pass only one")
        normalized[target] = normalized.pop(alias)
        for flag, value in flags.items():
            normalized.setdefault(flag, value)
        notes.append(f"{alias} -> {target}")
    for key, (value_kind, low, high) in MODIFIER_PARAMS.get(kind, {}).items():
        if key not in normalized:
            continue
        if value_kind == "int":
            normalized[key] = _int(normalized[key], key, low, high)
        elif value_kind == "vec3":
            normalized[key] = _vec3(normalized[key], key)
        else:
            normalized[key] = _float(normalized[key], key, low, high)
    return normalized, notes


# -------------------------------------------------------------- materials


MATERIAL_RANGES = {"metallic": (0.0, 1.0), "roughness": (0.0, 1.0), "alpha": (0.0, 1.0)}


def material_params(props: dict) -> dict[str, float]:
    values = {}
    for key, (low, high) in MATERIAL_RANGES.items():
        if key in props:
            values[key] = _float(props[key], key, low, high)
    return values


# ------------------------------------------------------------- collections


def object_names(props: dict, single: str = "object", plural: str = "objects") -> list[str]:
    """Read object names from props, either one name or a list of names."""
    names: list[str] = []
    if single in props:
        value = props[single]
        if not isinstance(value, str) or not value.strip():
            raise CommandError("E_BAD_ARGS", f"{single} must be a non-empty object name")
        names.append(value.strip())
    if plural in props:
        value = props[plural]
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, (list, tuple)):
            raise CommandError("E_BAD_ARGS", f"{plural} must be a list of object names")
        for index, item in enumerate(value):
            if not isinstance(item, str) or not item.strip():
                raise CommandError("E_BAD_ARGS", f"{plural}[{index}] must be a non-empty object name")
            names.append(item.strip())
    unique: list[str] = []
    seen: set[str] = set()
    for name in names:
        if name not in seen:
            seen.add(name)
            unique.append(name)
    if not unique:
        raise CommandError("E_BAD_ARGS", f"pass {single}=<name> or {plural}=[names]")
    if len(unique) > MAX_OBJECTS_PER_CALL:
        raise CommandError("E_BAD_ARGS",
                           f"{len(unique)} objects per call; at most {MAX_OBJECTS_PER_CALL}")
    return unique


# -------------------------------------------------------------- import axes

def _axis_letter(value: str) -> str:
    """'NEGATIVE_Z' / '-z' / 'Z' -> 'Z'."""
    return value.upper().replace("NEGATIVE_", "").replace("-", "")


# The OBJ/STL importers spell negative axes NEGATIVE_X; the FBX importer
# takes -X. Both accept the same user-facing spellings.
_AXIS_OBJ = {
    "x": "X", "y": "Y", "z": "Z",
    "-x": "NEGATIVE_X", "-y": "NEGATIVE_Y", "-z": "NEGATIVE_Z",
    "nx": "NEGATIVE_X", "ny": "NEGATIVE_Y", "nz": "NEGATIVE_Z",
}
_AXIS_FBX = {"x": "X", "y": "Y", "z": "Z", "-x": "-X", "-y": "-Y", "-z": "-Z",
             "nx": "-X", "ny": "-Y", "nz": "-Z"}


def _axis(value: Any, name: str, table: dict[str, str]) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CommandError("E_BAD_ARGS", f"{name} must be one of X, Y, Z, -X, -Y, -Z")
    text = value.strip().lower().replace("_", "").replace(" ", "")
    if text.startswith("negative"):
        text = "-" + text[len("negative"):]
    if text not in table:
        raise CommandError("E_BAD_ARGS", f"{name} must be one of X, Y, Z, -X, -Y, -Z")
    return table[text]


def import_axis_kwargs(fmt: str, props: dict) -> dict[str, str]:
    """Translate axis_forward/axis_up into the importer's own keyword names."""
    if "axis_forward" not in props and "axis_up" not in props:
        return {}
    if fmt == "gltf":
        raise CommandError("E_BAD_ARGS",
                           "gltf import always converts Y-up to Z-up; axis_forward/axis_up are not supported")
    table = _AXIS_FBX if fmt == "fbx" else _AXIS_OBJ
    forward = _axis(props["axis_forward"], "axis_forward", table) if "axis_forward" in props else ""
    up = _axis(props["axis_up"], "axis_up", table) if "axis_up" in props else ""
    if forward and up and _axis_letter(forward) == _axis_letter(up):
        raise CommandError("E_BAD_ARGS",
                           "axis_forward and axis_up must name different axes")
    if fmt == "fbx":
        kwargs = {}
        if forward:
            kwargs["axis_forward"] = forward
        if up:
            kwargs["axis_up"] = up
        return kwargs
    kwargs = {}
    if forward:
        kwargs["forward_axis"] = forward
    if up:
        kwargs["up_axis"] = up
    return kwargs


# ------------------------------------------------------------------- files


def absolute_path(value: Any, name: str = "path") -> str:
    if not isinstance(value, str) or not value.strip():
        raise CommandError("E_BAD_ARGS", f"{name} must be a non-empty string")
    raw = os.path.expanduser(value.strip())
    if not os.path.isabs(raw):
        raise CommandError("E_BAD_ARGS", f"{name} must be an absolute path")
    return os.path.abspath(raw)


def require_discard_unsaved(dirty: bool, discard: Any) -> None:
    if dirty and discard is not True:
        raise CommandError(
            "E_CONFLICT",
            "the .blend has unsaved changes; pass discard_unsaved=true to start a new file",
        )

# ------------------------------------------------------------------- vse

VSE_CHANNELS = 128
MAX_GP_POINTS = 100_000


def vse_channel(value: Any, name: str = "channel") -> int:
    return _int(value, name, 1, VSE_CHANNELS)


def vse_frame(value: Any, name: str = "frame") -> int:
    # VSE timelines may start before 0 (negative frames are legal).
    return _int(value, name, -1_000_000, 1_000_000)


def vse_length(value: Any, name: str = "length") -> int:
    return _int(value, name, 1, 1_000_000)


def vse_resolution(value: Any, name: str = "resolution") -> int:
    return _int(value, name, 16, 65_536)


def vse_fps(value: Any, name: str = "fps") -> int:
    return _int(value, name, 1, 240)


def gp_radius(value: Any, name: str = "radius") -> float:
    return _float(value, name, 0.0, 100.0)


def gp_opacity(value: Any, name: str = "opacity") -> float:
    return _float(value, name, 0.0, 1.0)


def vse_trim(props: dict) -> tuple[int | None, int | None]:
    """Validate a trim request; at least one bound, end after start."""
    start = vse_frame(props["frame_start"], "frame_start") if "frame_start" in props else None
    end = vse_frame(props["frame_end"], "frame_end") if "frame_end" in props else None
    if start is None and end is None:
        raise CommandError("E_BAD_ARGS", "trim needs frame_start and/or frame_end")
    if start is not None and end is not None and end <= start:
        raise CommandError("E_BAD_ARGS",
                           f"frame_end ({end}) must be after frame_start ({start})")
    return start, end


# ------------------------------------------------------- grease pencil v3


def gp_points(value: Any, name: str = "points") -> list[list[float]]:
    """Validate stroke points (nested triples or a flat multiple of three)."""
    if not isinstance(value, (list, tuple)) or len(value) == 0:
        raise CommandError("E_BAD_ARGS", f"{name} must be a non-empty list of [x, y, z] points")
    if all(_is_number(item) for item in value):
        if len(value) % 3:
            raise CommandError("E_BAD_ARGS", f"flat {name} must hold a multiple of three numbers")
        triples = [value[index:index + 3] for index in range(0, len(value), 3)]
    else:
        triples = list(value)
    if len(triples) > MAX_GP_POINTS:
        raise CommandError("E_BAD_ARGS",
                           f"{name} has {len(triples)} entries; at most {MAX_GP_POINTS} per call")
    points: list[list[float]] = []
    for index, point in enumerate(triples):
        if not isinstance(point, (list, tuple)) or len(point) != 3:
            raise CommandError("E_BAD_ARGS", f"{name}[{index}] must be three numbers")
        points.append([_float(item, f"{name}[{index}][{axis}]") for axis, item in enumerate(point)])
    return points


def gp_color(value: Any, name: str = "color") -> list[float]:
    """Validate an RGBA vertex color (four numbers in 0..1)."""
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise CommandError("E_BAD_ARGS", f"{name} must be four numbers (r, g, b, a)")
    return [_float(item, f"{name}[{index}]", 0.0, 1.0) for index, item in enumerate(value)]


# -------------------------------------------------------------- preferences


def dotted_path(value: Any, name: str = "path") -> list[str]:
    """Split 'view.ui_scale' into segments; reject empty/odd paths."""
    if not isinstance(value, str) or not value.strip():
        raise CommandError("E_BAD_ARGS", f"{name} must be a dotted path like 'view.ui_scale'")
    parts = [part.strip() for part in value.strip().split(".")]
    if any(not part for part in parts):
        raise CommandError("E_BAD_ARGS", f"{name} has an empty segment: {value!r}")
    if len(parts) > 8:
        raise CommandError("E_BAD_ARGS", f"{name} is deeper than 8 segments")
    return parts


def _sequence_like(value: Any) -> bool:
    return (not isinstance(value, (str, bytes, dict))
            and hasattr(value, "__len__") and hasattr(value, "__getitem__"))


def coerce_like(current: Any, value: Any, name: str = "value") -> Any:
    """Coerce value to the type of the preference it is about to overwrite."""
    if isinstance(current, bool):
        if not isinstance(value, bool):
            raise CommandError("E_BAD_ARGS", f"{name} must be a boolean")
        return value
    if isinstance(current, int):
        if isinstance(value, bool) or not isinstance(value, int):
            raise CommandError("E_BAD_ARGS", f"{name} must be an integer")
        return value
    if isinstance(current, float):
        if not _is_number(value):
            raise CommandError("E_BAD_ARGS", f"{name} must be a number")
        return float(value)
    if isinstance(current, str):
        if not isinstance(value, str):
            raise CommandError("E_BAD_ARGS", f"{name} must be a string")
        return value
    if _sequence_like(current):
        if not isinstance(value, (list, tuple)) or len(value) != len(current):
            raise CommandError("E_BAD_ARGS", f"{name} needs {len(current)} values")
        if len(current) == 0:
            return list(value)
        if isinstance(current[0], int) and not isinstance(current[0], bool):
            return [_int(item, f"{name}[{index}]") for index, item in enumerate(value)]
        return [_float(item, f"{name}[{index}]") for index, item in enumerate(value)]
    if current is None:
        return value
    raise CommandError("E_BAD_ARGS", f"{name} is not a scalar or vector preference")


# ------------------------------------------------------------------ parenting

PARENT_TYPES = ("OBJECT", "ARMATURE", "BONE", "CURVE", "LATTICE", "VERTEX")


def parent_type(value: Any) -> str:
    """Normalize object parent_type; only the six supported kinds are allowed."""
    kind = str(value if value is not None else "OBJECT").strip().upper()
    if kind not in PARENT_TYPES:
        raise CommandError("E_UNSUPPORTED",
                           f"unsupported parent_type {kind!r}; use {list(PARENT_TYPES)}")
    return kind


def parent_vertices(value: Any, name: str = "parent_vertices") -> list[int]:
    """Validate a vertex-parent reference: one vertex or three, non-negative."""
    if not isinstance(value, (list, tuple)) or len(value) not in (1, 3):
        raise CommandError("E_BAD_ARGS", f"{name} must be 1 or 3 vertex indices")
    indices: list[int] = []
    for index, item in enumerate(value):
        if isinstance(item, bool) or not isinstance(item, int) or item < 0:
            raise CommandError("E_BAD_ARGS",
                               f"{name}[{index}] must be a non-negative integer")
        indices.append(item)
    if len(indices) == 1:
        return [indices[0], 0, 0]
    return indices

"""Curves and the other non-mesh object types.

Six domains live here: curve, text_object, metaball, volume, pointcloud and
hair_curves.  domains.py registers them with two lines at the bottom of the
file, so adding a verb means editing this module only.

The data API is preferred over operators.  The single operator this module
needs is object.volume_import: a .vdb is loaded by Blender itself and the
resulting volume datablock is moved onto the object the caller created.
"""

from __future__ import annotations

import os
from typing import Any

import bpy

from bkit.protocol import CommandError

Vec3 = "vec3"
Float = "float"
Int = "int"
Str = "str"
Bool = "bool"
Any_ = "any"

#: A hard ceiling for anything that takes a point array.  A command that
#: pushes more than this into one datablock is almost certainly a mistake.
MAX_POINTS = 200_000

CURVE_KINDS = ("BEZIER", "NURBS", "POLY")
CURVE_DIMENSIONS = ("2D", "3D")
BEVEL_MODES = ("ROUND", "OBJECT", "PROFILE")
# Curve.fill_mode is a *dynamic* enum: a 2D curve accepts the area-fill set
# while a 3D curve accepts the bevel-cap set.  Both report FULL/BACK/FRONT/
# HALF through bl_rna, but assigning FULL on a 2D curve raises TypeError.
FILL_MODES_2D = ("NONE", "BACK", "FRONT", "BOTH")
FILL_MODES_3D = ("FULL", "BACK", "FRONT", "HALF")

TEXT_ALIGN_X = ("LEFT", "CENTER", "RIGHT", "JUSTIFY", "FLUSH")
TEXT_ALIGN_Y = ("TOP", "TOP_BASELINE", "CENTER", "BOTTOM_BASELINE", "BOTTOM")
FONT_SUFFIXES = (".ttf", ".otf", ".ttc")

METABALL_TYPES = ("BALL", "CAPSULE", "PLANE", "ELLIPSOID", "CUBE")


# ----------------------------------------------------------------- helpers


def _new_object(target: str, data: Any, props: dict) -> Any:
    if not target:
        raise CommandError("E_BAD_ARGS", "create needs a name")
    if bpy.data.objects.get(target) is not None:
        raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
    obj = bpy.data.objects.new(target, data)
    bpy.context.scene.collection.objects.link(obj)
    if "location" in props:
        obj.location = props["location"]
    if "rotation" in props:
        obj.rotation_euler = props["rotation"]
    return obj


def _point_list(value: Any, label: str = "points") -> list[list[float]]:
    """Accept [[x,y,z], ...] or a flat [x,y,z,x,y,z,...] run of numbers."""
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise CommandError("E_BAD_ARGS", f"{label} must be a list of coordinates")
    if not value:
        return []
    scalar = all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in value)
    points: list[list[float]] = []
    if scalar:
        flat = [float(item) for item in value]
        if len(flat) % 3:
            raise CommandError("E_BAD_ARGS", f"{label} must hold x,y,z triples")
        points = [flat[index:index + 3] for index in range(0, len(flat), 3)]
    else:
        for index, item in enumerate(value):
            if not isinstance(item, (list, tuple)) or len(item) != 3:
                raise CommandError("E_BAD_ARGS", f"{label}[{index}] must be three numbers")
            try:
                points.append([float(component) for component in item])
            except (TypeError, ValueError) as exc:
                raise CommandError("E_BAD_ARGS", f"{label}[{index}] must be three numbers") from exc
    _guard_count(len(points), label)
    return points


def _flat_points(points: list[list[float]]) -> list[float]:
    return [component for point in points for component in point]


def _guard_count(count: int, label: str) -> None:
    if count > MAX_POINTS:
        raise CommandError("E_BAD_ARGS",
                           f"{label} holds {count} points; the limit is {MAX_POINTS}")


def _write_coords(points: Any, prop: str, flat: list[float]) -> None:
    """Bulk-write coordinates when the collection supports it, else per point."""
    if hasattr(points, "foreach_set"):
        points.foreach_set(prop, flat)
        return
    for index in range(len(flat) // 3):
        getattr(points[index], prop)[:] = flat[index * 3:index * 3 + 3]


def _read_coords(points: Any, prop: str, count: int) -> list[float]:
    if hasattr(points, "foreach_get"):
        flat = [0.0] * (count * 3)
        points.foreach_get(prop, flat)
        return flat
    flat = []
    for index in range(count):
        flat.extend(float(component) for component in getattr(points[index], prop))
    return flat


def _bounds(flat: list[float]) -> dict | None:
    if not flat:
        return None
    xs = flat[0::3]
    ys = flat[1::3]
    zs = flat[2::3]
    low = [min(xs), min(ys), min(zs)]
    high = [max(xs), max(ys), max(zs)]
    return {"min": low, "max": high, "size": [high[i] - low[i] for i in range(3)]}


def _assign_props(data: Any, props: dict, label: str) -> list[str]:
    """Set writable RNA properties, naming the property when it is wrong."""
    applied = []
    for key, value in props.items():
        if not hasattr(data, key):
            raise CommandError("E_BAD_ARGS",
                               f"{label} has no property {key!r}; see bkit_catalog")
        try:
            setattr(data, key, value)
        except (TypeError, ValueError, AttributeError) as exc:
            raise CommandError("E_BAD_ARGS", f"cannot set {label}.{key}: {exc}") from exc
        applied.append(key)
    return applied


def _absolute_file(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise CommandError("E_BAD_ARGS", f"{label} must be a non-empty string")
    path = os.path.abspath(os.path.expanduser(value))
    if not os.path.isfile(path):
        raise CommandError("E_NOT_FOUND", f"{label} does not exist: {path}")
    return path


def _evaluated_mesh(obj: Any) -> tuple[Any, dict]:
    """Mesh from an evaluated object; curve/text/meta need the depsgraph."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()
    evaluated = obj.evaluated_get(depsgraph)
    try:
        mesh = bpy.data.meshes.new_from_object(evaluated)
    except RuntimeError as exc:
        raise CommandError("E_BAD_ARGS", f"cannot convert {obj.name!r}: {exc}") from exc
    return mesh, {"verts": len(mesh.vertices), "polys": len(mesh.polygons)}


def _swap_to_mesh(obj: Any, mesh: Any) -> str:
    """Replace obj with a MESH object in place, keeping name and transform."""
    name = obj.name
    collections = list(obj.users_collection)
    parent = obj.parent
    matrix = None
    if hasattr(obj, "matrix_world") and hasattr(obj.matrix_world, "copy"):
        matrix = obj.matrix_world.copy()
    location = list(obj.location)
    rotation = list(obj.rotation_euler)
    scale = list(obj.scale)
    mesh.name = name
    bpy.data.objects.remove(obj, do_unlink=True)
    created = bpy.data.objects.new(name, mesh)
    if parent is not None:
        created.parent = parent
        if hasattr(obj, "matrix_parent_inverse"):
            created.matrix_parent_inverse = obj.matrix_parent_inverse.copy()
    if matrix is not None:
        created.matrix_world = matrix
    else:
        created.location = location
        created.rotation_euler = rotation
        created.scale = scale
    if collections:
        for collection in collections:
            collection.objects.link(created)
    else:
        bpy.context.scene.collection.objects.link(created)
    return created.name


def _convert_object(obj: Any, target: str, source_type: str) -> dict:
    mesh, stats = _evaluated_mesh(obj)
    if stats["polys"] == 0:
        bpy.data.meshes.remove(mesh)
        raise CommandError("E_CONFLICT",
                           f"{target!r} evaluated to no surface; add geometry before converting")
    name = _swap_to_mesh(obj, mesh)
    return {"converted": name, "from": source_type, "to": "MESH",
            "verts": stats["verts"], "polys": stats["polys"]}


# ---------------------------------------------------------------- curve


def _curve_data(obj: Any, target: str) -> Any:
    # Curve data-blocks have no .type property; the object type is the check.
    if obj.type != "CURVE" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a CURVE object")
    return obj.data


def _curve_splines(curve: Any) -> list[Any]:
    return list(curve.splines)


def _spline_points(spline: Any) -> Any:
    return spline.bezier_points if spline.type == "BEZIER" else spline.points


def _curve_point_total(curve: Any) -> int:
    total = 0
    for spline in curve.splines:
        total += len(_spline_points(spline))
    return total


def _single_spline(curve: Any, target: str) -> Any:
    splines = _curve_splines(curve)
    if len(splines) != 1:
        raise CommandError("E_BAD_ARGS",
                           f"{target!r} has {len(splines)} splines; "
                           "point verbs need a single-spline curve")
    return splines[0]


def _blank_point(kind: str) -> dict:
    if kind == "BEZIER":
        return {"co": [0.0, 0.0, 0.0], "handle_left": [0.0, 0.0, 0.0],
                "handle_right": [0.0, 0.0, 0.0],
                "handle_left_type": "FREE", "handle_right_type": "FREE",
                "radius": 1.0, "tilt": 0.0}
    return {"co": [0.0, 0.0, 0.0, 1.0], "radius": 1.0, "tilt": 0.0, "weight": 1.0}


def _read_point(point: Any, kind: str) -> dict:
    if kind == "BEZIER":
        return {"co": list(point.co), "handle_left": list(point.handle_left),
                "handle_right": list(point.handle_right),
                "handle_left_type": point.handle_left_type,
                "handle_right_type": point.handle_right_type,
                "radius": float(point.radius), "tilt": float(point.tilt)}
    return {"co": list(point.co), "radius": float(point.radius),
            "tilt": float(point.tilt), "weight": float(point.weight)}


def _write_point(point: Any, values: dict, kind: str) -> None:
    try:
        point.co = values["co"]
        point.radius = values["radius"]
        point.tilt = values["tilt"]
        if kind == "BEZIER":
            point.handle_left = values["handle_left"]
            point.handle_right = values["handle_right"]
            point.handle_left_type = values["handle_left_type"]
            point.handle_right_type = values["handle_right_type"]
        else:
            point.weight = values.get("weight", 1.0)
    except (TypeError, ValueError, AttributeError) as exc:
        raise CommandError("E_BAD_ARGS", f"cannot write curve point: {exc}") from exc


SPLINE_RESTORE = ("resolution_u", "resolution_v", "use_cyclic_u", "use_cyclic_v",
                  "use_endpoint_u", "use_endpoint_v", "material_index", "use_smooth",
                  "hide", "tilt_interpolation", "radius_interpolation")


def _create_spline(curve: Any, kind: str, points: list[list[float]]) -> Any:
    spline = curve.splines.new(kind)
    if kind == "BEZIER":
        if len(points) > 1:
            spline.bezier_points.add(len(points) - 1)
        for point, co in zip(spline.bezier_points, points):
            values = _blank_point(kind)
            values["co"] = co
            values["handle_left"] = co
            values["handle_right"] = co
            _write_point(point, values, kind)
    else:
        if len(points) > 1:
            spline.points.add(len(points) - 1)
        for point, co in zip(spline.points, points):
            values = _blank_point(kind)
            values["co"] = [co[0], co[1], co[2], 1.0]
            _write_point(point, values, kind)
    if kind == "NURBS":
        spline.use_endpoint_u = True
        if len(points) > 1:
            spline.order_u = max(2, min(4, len(points)))
    return spline


def _rebuild_spline(curve: Any, spline: Any, drop_index: int | None) -> Any:
    """Rebuild one spline without a point.

    Blender 5.3 removed SplinePoints.remove / SplineBezierPoints.remove, so the
    only way to delete a control point is to rebuild the spline: read every
    point, drop one, create a fresh spline and restore its settings.
    """
    kind = spline.type
    points = _spline_points(spline)
    entries = [_read_point(points[index], kind) for index in range(len(points))
               if index != drop_index]
    saved = {key: getattr(spline, key) for key in SPLINE_RESTORE if hasattr(spline, key)}
    order = getattr(spline, "order_u", 4)
    curve.splines.remove(spline)
    if not entries:
        return None
    fresh = curve.splines.new(kind)
    target_points = fresh.bezier_points if kind == "BEZIER" else fresh.points
    if len(entries) > 1:
        target_points.add(len(entries) - 1)
    for point, values in zip(target_points, entries):
        _write_point(point, values, kind)
    for key, value in saved.items():
        try:
            setattr(fresh, key, value)
        except (TypeError, ValueError, AttributeError):
            pass
    if kind == "NURBS":
        try:
            fresh.order_u = max(2, min(int(order), len(entries)))
        except (TypeError, ValueError):
            pass
    return fresh


def _insert_index(value: Any, count: int) -> int:
    if value is None:
        return count
    index = int(value)
    if index < 0:
        index = count + index + 1
    if index < 0 or index > count:
        raise CommandError("E_BAD_ARGS", f"index {value} is outside 0..{count}")
    return index


def _point_index(value: Any, count: int, required: bool = False) -> int:
    if value is None:
        if required:
            raise CommandError("E_BAD_ARGS", "index is required")
        if count == 0:
            raise CommandError("E_BAD_ARGS", "the spline has no points")
        return count - 1
    index = int(value)
    if index < 0:
        index += count
    if index < 0 or index >= count:
        raise CommandError("E_BAD_ARGS", f"index {value} is outside 0..{max(count - 1, 0)}")
    return index


def _curve_create(target: str, props: dict) -> dict:
    kind = str(props.get("kind", "BEZIER")).upper()
    if kind not in CURVE_KINDS:
        raise CommandError("E_BAD_ARGS", f"unknown curve kind {kind!r}; use BEZIER/NURBS/POLY")
    dimensions = str(props.get("dimensions", "3D")).upper()
    if dimensions not in CURVE_DIMENSIONS:
        raise CommandError("E_BAD_ARGS", f"unknown curve dimensions {dimensions!r}; use 2D/3D")
    resolution = int(props.get("resolution", 12))
    if resolution < 1:
        raise CommandError("E_BAD_ARGS", "resolution must be at least 1")
    points = _point_list(props.get("points"))
    if not target:
        raise CommandError("E_BAD_ARGS", "create needs a name")
    if bpy.data.objects.get(target) is not None:
        raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
    curve = bpy.data.curves.new(target, "CURVE")
    curve.dimensions = dimensions
    curve.resolution_u = resolution
    if dimensions == "2D":
        curve.fill_mode = "BOTH"
    _create_spline(curve, kind, points)
    obj = _new_object(target, curve, {})
    return {"created": obj.name, "type": "CURVE", "kind": kind,
            "dimensions": dimensions, "splines": len(curve.splines),
            "points": _curve_point_total(curve), "resolution": resolution}


def _curve_add_point(target: str, curve: Any, props: dict) -> dict:
    spline = _single_spline(curve, target)
    points = _spline_points(spline)
    index = _insert_index(props.get("index"), len(points))
    if spline.type == "BEZIER":
        spline.bezier_points.add(1)
    else:
        spline.points.add(1)
    points = _spline_points(spline)
    kind = spline.type
    for position in range(len(points) - 1, index, -1):
        _write_point(points[position], _read_point(points[position - 1], kind), kind)
    _write_point(points[index], _blank_point(kind), kind)
    return {"name": target, "index": index, "points": len(points)}


def _curve_remove_point(target: str, curve: Any, props: dict) -> dict:
    spline = _single_spline(curve, target)
    points = _spline_points(spline)
    if not len(points):
        raise CommandError("E_BAD_ARGS", f"{target!r} has no points to remove")
    index = _point_index(props.get("index"), len(points))
    entry = _read_point(points[index], spline.type)
    fresh = _rebuild_spline(curve, spline, index)
    remaining = len(_spline_points(fresh)) if fresh is not None else 0
    return {"name": target, "removed": index, "point": entry["co"][:3],
            "points": remaining, "splines": len(curve.splines)}


def _curve_set_point(target: str, curve: Any, props: dict) -> dict:
    spline = _single_spline(curve, target)
    points = _spline_points(spline)
    if "index" not in props:
        raise CommandError("E_BAD_ARGS", "set_point needs an index")
    index = _point_index(props.get("index"), len(points), required=True)
    updated = [key for key in ("co", "handle_left", "handle_right", "radius", "tilt",
                               "weight") if key in props]
    if not updated:
        raise CommandError(
            "E_BAD_ARGS",
            "nothing to set: pass co/handle_left/handle_right/radius/tilt/weight")
    if spline.type != "BEZIER" and ("handle_left" in props or "handle_right" in props):
        raise CommandError("E_BAD_ARGS", f"{spline.type} points have no bezier handles")
    if spline.type == "BEZIER" and "weight" in props:
        raise CommandError("E_BAD_ARGS",
                           "BEZIER points have no weight; weight belongs to POLY/NURBS points")
    weight = None
    if "weight" in props:
        weight = float(props["weight"])
        if weight < 0:
            raise CommandError("E_BAD_ARGS", "weight must not be negative")
    point = points[index]
    kind = spline.type
    if "co" in props:
        co = props["co"]
        point.co = co if kind == "BEZIER" else [co[0], co[1], co[2], list(point.co)[3]]
    for key in ("handle_left", "handle_right"):
        if key in props:
            setattr(point, key, props[key])
    for key in ("radius", "tilt"):
        if key in props:
            try:
                setattr(point, key, float(props[key]))
            except (TypeError, ValueError) as exc:
                raise CommandError("E_BAD_ARGS", f"cannot set {key}: {exc}") from exc
    if weight is not None:
        try:
            point.weight = weight
        except (TypeError, ValueError, AttributeError) as exc:
            raise CommandError("E_BAD_ARGS", f"cannot set weight: {exc}") from exc
    return {"name": target, "index": index, "updated": updated,
            "co": list(point.co)[:3], "points": len(points),
            "weight": float(point.weight) if kind != "BEZIER" else None}


def _curve_section_ref(value: Any, label: str, target: str) -> Any:
    """Resolve a bevel/taper profile object by name and check its type."""
    if not isinstance(value, str) or not value:
        raise CommandError("E_BAD_ARGS", f"{label} must be an object name")
    ref = bpy.data.objects.get(value)
    if ref is None:
        raise CommandError("E_NOT_FOUND", f"{label} {value!r} does not exist")
    if ref.type != "CURVE":
        raise CommandError("E_BAD_ARGS", f"{label} {value!r} is {ref.type}, not a CURVE")
    if ref.name == target:
        raise CommandError("E_BAD_ARGS", f"{label} must not be the curve itself")
    return ref


def _write_curve_profile(curve: Any, value: float) -> None:
    """Blender 5.3 has no float Curve.bevel_profile; shape the CurveProfile.

    The embedded profile is a read-only pointer to a CurveProfile struct.  A
    three point profile from (0, 0) to (1, 1) with its middle point at
    (0.5, value) gives a continuous square-to-round-ish shape control, and
    profile.update() plus a depsgraph tag is what makes the sweep re-evaluate.
    """
    curve.bevel_mode = "PROFILE"
    profile = curve.bevel_profile
    profile.preset = "LINE"
    points = profile.points
    points[0].location = (0.0, 0.0)
    points[1].location = (1.0, 1.0)
    points.add(0.5, float(value))
    profile.update()
    curve.update_tag()
    bpy.context.view_layer.update()


def _curve_bevel(target: str, curve: Any, props: dict) -> dict:
    depth = float(props.get("depth", 0.02))
    if depth < 0:
        raise CommandError("E_BAD_ARGS", "depth must not be negative")
    resolution = props.get("resolution")
    if resolution is not None and (int(resolution) < 0 or int(resolution) > 32):
        raise CommandError("E_BAD_ARGS", "resolution must be between 0 and 32")
    fill_mode = props.get("fill_mode")
    if fill_mode is not None:
        fill_mode = str(fill_mode).upper()
        allowed = FILL_MODES_2D if curve.dimensions == "2D" else FILL_MODES_3D
        if fill_mode not in allowed:
            raise CommandError("E_BAD_ARGS",
                               f"fill_mode {fill_mode!r} is not valid for a "
                               f"{curve.dimensions} curve; use {', '.join(allowed)}")
    mode = props.get("bevel_mode")
    if mode is not None:
        mode = str(mode).upper()
        if mode not in BEVEL_MODES:
            raise CommandError("E_BAD_ARGS",
                               f"bevel_mode {mode!r} is not one of {', '.join(BEVEL_MODES)}")
    bevel_object = None
    if "bevel_object" in props:
        bevel_object = _curve_section_ref(props["bevel_object"], "bevel_object", target)
    taper_object = None
    if "taper_object" in props:
        taper_object = _curve_section_ref(props["taper_object"], "taper_object", target)
    profile = None
    if "bevel_profile" in props:
        try:
            profile = float(props["bevel_profile"])
        except (TypeError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS", "bevel_profile must be a number") from exc
        if not 0.0 <= profile <= 1.0:
            raise CommandError("E_BAD_ARGS", "bevel_profile must be between 0 and 1")
        if mode is not None and mode != "PROFILE":
            raise CommandError("E_BAD_ARGS",
                               "bevel_profile needs bevel_mode PROFILE (or omit bevel_mode)")
        mode = "PROFILE"
    if bevel_object is not None:
        if mode is not None and mode != "OBJECT":
            raise CommandError("E_BAD_ARGS",
                               "bevel_object needs bevel_mode OBJECT (or omit bevel_mode)")
        mode = "OBJECT"
    # Everything is validated; only now touch the datablock.
    curve.bevel_depth = depth
    if resolution is not None:
        curve.bevel_resolution = int(resolution)
    if fill_mode is not None:
        curve.fill_mode = fill_mode
    if bevel_object is not None:
        curve.bevel_object = bevel_object
    if taper_object is not None:
        curve.taper_object = taper_object
    if mode is not None and profile is None:
        curve.bevel_mode = mode
    if profile is not None:
        _write_curve_profile(curve, profile)
    return {"name": target, "bevel_depth": float(curve.bevel_depth),
            "bevel_resolution": int(curve.bevel_resolution),
            "fill_mode": curve.fill_mode,
            "bevel_mode": curve.bevel_mode,
            "bevel_object": curve.bevel_object.name if curve.bevel_object else None,
            "taper_object": curve.taper_object.name if curve.taper_object else None,
            "bevel_profile": profile}


def _curve_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        return _curve_create(target, props)
    if verb == "list":
        curves = []
        for item in bpy.data.objects:
            if item.type != "CURVE" or item.data is None:
                continue
            data = item.data
            curves.append({"name": item.name, "splines": len(data.splines),
                           "points": _curve_point_total(data),
                           "dimensions": data.dimensions,
                           "bevel_depth": float(data.bevel_depth),
                           "extrude": float(data.extrude),
                           "cyclic": all(spline.use_cyclic_u for spline in data.splines)
                           if len(data.splines) else False})
        return {"curves": curves, "count": len(curves)}
    curve = _curve_data(obj, target)
    if verb == "add_point":
        return _curve_add_point(target, curve, props)
    if verb == "remove_point":
        return _curve_remove_point(target, curve, props)
    if verb == "set_point":
        return _curve_set_point(target, curve, props)
    if verb == "bevel":
        return _curve_bevel(target, curve, props)
    if verb == "extrude":
        if "value" not in props:
            raise CommandError("E_BAD_ARGS", "extrude needs a value")
        curve.extrude = float(props["value"])
        return {"name": target, "extrude": float(curve.extrude)}
    if verb == "cyclic":
        closed = bool(props.get("closed", True))
        for spline in curve.splines:
            spline.use_cyclic_u = closed
        return {"name": target, "closed": closed, "splines": len(curve.splines)}
    if verb == "convert_to_mesh":
        return _convert_object(obj, target, "CURVE")
    raise CommandError("E_BAD_ARGS", f"unsupported curve verb {verb!r}")


def _curve_precheck(target: str, verb: str, props: dict) -> None:
    if verb != "create":
        return
    kind = str(props.get("kind", "BEZIER")).upper()
    if kind not in CURVE_KINDS:
        raise CommandError("E_BAD_ARGS", f"unknown curve kind {kind!r}; use BEZIER/NURBS/POLY")
    dimensions = str(props.get("dimensions", "3D")).upper()
    if dimensions not in CURVE_DIMENSIONS:
        raise CommandError("E_BAD_ARGS", f"unknown curve dimensions {dimensions!r}; use 2D/3D")
    _point_list(props.get("points"))


# ------------------------------------------------------------ text_object


def _font_data(obj: Any, target: str) -> Any:
    if obj.type != "FONT" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a FONT object")
    return obj.data


def _validate_alignment(props: dict) -> None:
    align_x = props.get("align_x")
    if align_x is not None and str(align_x).upper() not in TEXT_ALIGN_X:
        raise CommandError("E_BAD_ARGS",
                           f"align_x {align_x!r} is not one of {', '.join(TEXT_ALIGN_X)}")
    align_y = props.get("align_y")
    if align_y is not None and str(align_y).upper() not in TEXT_ALIGN_Y:
        raise CommandError("E_BAD_ARGS",
                           f"align_y {align_y!r} is not one of {', '.join(TEXT_ALIGN_Y)}")


def _text_create(target: str, props: dict) -> dict:
    _validate_alignment(props)
    size = float(props.get("size", 1.0))
    extrude = float(props.get("extrude", 0.0))
    if size <= 0:
        raise CommandError("E_BAD_ARGS", "size must be greater than zero")
    if extrude < 0:
        raise CommandError("E_BAD_ARGS", "extrude must not be negative")
    if not target:
        raise CommandError("E_BAD_ARGS", "create needs a name")
    if bpy.data.objects.get(target) is not None:
        raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
    data = bpy.data.curves.new(target, "FONT")
    data.size = size
    data.extrude = extrude
    if "body" in props:
        data.body = props["body"]
    if "align_x" in props:
        data.align_x = str(props["align_x"]).upper()
    if "align_y" in props:
        data.align_y = str(props["align_y"]).upper()
    obj = _new_object(target, data, props)
    return {"created": obj.name, "type": "FONT", "body": data.body,
            "size": float(data.size), "extrude": float(data.extrude),
            "align_x": data.align_x, "align_y": data.align_y,
            "font": data.font.name if data.font else None}


def _text_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        return _text_create(target, props)
    if verb == "list":
        items = []
        for item in bpy.data.objects:
            if item.type != "FONT" or item.data is None:
                continue
            data = item.data
            body = data.body or ""
            items.append({"name": item.name, "body": body[:120],
                          "body_chars": len(body), "size": float(data.size),
                          "extrude": float(data.extrude),
                          "bevel_depth": float(data.bevel_depth),
                          "align_x": data.align_x, "align_y": data.align_y,
                          "font": data.font.name if data.font else None})
        return {"texts": items, "count": len(items)}
    data = _font_data(obj, target)
    if verb == "set_body":
        if "body" not in props:
            raise CommandError("E_BAD_ARGS", "set_body needs a body")
        data.body = props["body"]
        return {"name": target, "body": data.body, "body_chars": len(data.body)}
    if verb == "set_font":
        if "path" not in props:
            raise CommandError("E_BAD_ARGS", "set_font needs a path")
        path = os.path.abspath(os.path.expanduser(str(props["path"])))
        suffix = os.path.splitext(path)[1].lower()
        if suffix not in FONT_SUFFIXES:
            raise CommandError("E_BAD_ARGS",
                               f"unsupported font type {suffix!r}; use {', '.join(FONT_SUFFIXES)}")
        if not os.path.isfile(path):
            raise CommandError("E_NOT_FOUND", f"font file does not exist: {path}")
        try:
            font = bpy.data.fonts.load(path, check_existing=True)
        except (RuntimeError, OSError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS", f"cannot load font {path!r}: {exc}") from exc
        data.font = font
        return {"name": target, "font": font.name, "filepath": font.filepath}
    if verb == "set":
        if not props:
            raise CommandError("E_BAD_ARGS", "set needs at least one property")
        applied = _assign_props(data, props, "FONT")
        return {"name": target, "applied": applied,
                "size": float(data.size), "extrude": float(data.extrude),
                "align_x": data.align_x, "align_y": data.align_y}
    if verb == "convert_to_mesh":
        return _convert_object(obj, target, "FONT")
    raise CommandError("E_BAD_ARGS", f"unsupported text_object verb {verb!r}")


def _text_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create":
        _validate_alignment(props)


# --------------------------------------------------------------- metaball


def _metaball_data(obj: Any, target: str) -> Any:
    if obj.type != "META" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a META object")
    return obj.data


def _metaball_kind(value: Any) -> str:
    kind = str(value).upper()
    if kind not in METABALL_TYPES:
        raise CommandError("E_BAD_ARGS",
                           f"unknown metaball element type {kind!r}; "
                           f"use {', '.join(METABALL_TYPES)}")
    return kind


def _element_values(props: dict) -> dict:
    values: dict[str, Any] = {}
    if "co" in props:
        values["co"] = props["co"]
    for key in ("radius", "stiffness"):
        if key in props:
            value = float(props[key])
            if value < 0:
                raise CommandError("E_BAD_ARGS", f"{key} must not be negative")
            values[key] = value
    if "type" in props:
        values["type"] = _metaball_kind(props["type"])
    if "size" in props:
        size = props["size"]
        if any(component <= 0 for component in size):
            raise CommandError("E_BAD_ARGS", "size components must be greater than zero")
        values["size"] = size
    if "rotation" in props:
        values["rotation"] = props["rotation"]
    if "use_negative" in props:
        values["use_negative"] = bool(props["use_negative"])
    return values


def _apply_element_values(element: Any, values: dict) -> None:
    if "co" in values:
        element.co = values["co"]
    for key in ("radius", "stiffness", "use_negative"):
        if key in values:
            setattr(element, key, values[key])
    if "type" in values:
        element.type = values["type"]
    if "size" in values:
        size = values["size"]
        element.size_x = float(size[0])
        element.size_y = float(size[1])
        element.size_z = float(size[2])
    if "rotation" in values:
        element.rotation = values["rotation"]


def _metaball_create(target: str, props: dict) -> dict:
    resolution = props.get("resolution")
    if resolution is not None and float(resolution) <= 0:
        raise CommandError("E_BAD_ARGS", "resolution must be greater than zero")
    if not target:
        raise CommandError("E_BAD_ARGS", "create needs a name")
    if bpy.data.objects.get(target) is not None:
        raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
    data = bpy.data.metaballs.new(target)
    if resolution is not None:
        data.resolution = float(resolution)
    obj = _new_object(target, data, props)
    return {"created": obj.name, "type": "META", "resolution": float(data.resolution),
            "elements": len(data.elements)}


def _metaball_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        return _metaball_create(target, props)
    if verb == "list":
        items = []
        for item in bpy.data.objects:
            if item.type != "META" or item.data is None:
                continue
            data = item.data
            elements = [{"index": index, "type": element.type,
                         "co": list(element.co), "radius": float(element.radius),
                         "stiffness": float(element.stiffness),
                         "use_negative": bool(element.use_negative)}
                        for index, element in enumerate(data.elements)]
            items.append({"name": item.name, "resolution": float(data.resolution),
                          "elements": elements[:200],
                          "element_count": len(elements)})
        return {"metaballs": items, "count": len(items)}
    data = _metaball_data(obj, target)
    if verb == "add_element":
        kind = _metaball_kind(props.get("type", "BALL"))
        values = _element_values(props)
        values["type"] = kind
        element = data.elements.new(type=kind)
        _apply_element_values(element, values)
        return {"name": target, "element": len(data.elements) - 1, "type": element.type,
                "co": list(element.co), "radius": float(element.radius),
                "stiffness": float(element.stiffness), "elements": len(data.elements)}
    if verb == "set_element":
        if "index" not in props:
            raise CommandError("E_BAD_ARGS", "set_element needs an index")
        index = _point_index(props.get("index"), len(data.elements), required=True)
        values = _element_values(props)
        if not values:
            raise CommandError("E_BAD_ARGS",
                               "nothing to set: pass co/radius/stiffness/type/size/rotation")
        element = data.elements[index]
        _apply_element_values(element, values)
        return {"name": target, "index": index, "type": element.type,
                "co": list(element.co), "radius": float(element.radius),
                "stiffness": float(element.stiffness)}
    if verb == "convert_to_mesh":
        if not len(data.elements):
            raise CommandError("E_CONFLICT",
                               f"{target!r} has no metaball elements to convert")
        return _convert_object(obj, target, "META")
    raise CommandError("E_BAD_ARGS", f"unsupported metaball verb {verb!r}")


def _metaball_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create":
        resolution = props.get("resolution")
        if resolution is not None and float(resolution) <= 0:
            raise CommandError("E_BAD_ARGS", "resolution must be greater than zero")
    elif verb in ("add_element", "set_element"):
        if "type" in props:
            _metaball_kind(props["type"])
        _element_values(props)


# ------------------------------------------------------------------- volume


def _volume_data(obj: Any, target: str) -> Any:
    if obj.type != "VOLUME" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a VOLUME object")
    return obj.data


def _volume_material(obj: Any) -> Any:
    materials = obj.data.materials
    if len(materials):
        return materials[0]
    material = bpy.data.materials.new(f"{obj.name} Volume")
    materials.append(material)
    return material


def _set_volume_density(obj: Any, value: float) -> str:
    """Volume data has no density property in 5.3; the shader owns it.

    A Principled Volume node in the object material is the render-facing
    density, so volume.set {density} creates that material when needed.
    """
    if value < 0:
        raise CommandError("E_BAD_ARGS", "density must not be negative")
    material = _volume_material(obj)
    material.use_nodes = True
    tree = material.node_tree
    volume_node = None
    output_node = None
    for node in tree.nodes:
        node_type = getattr(node, "type", "")
        node_id = getattr(node, "bl_idname", "")
        if node_type in ("PRINCIPLED_VOLUME", "ShaderNodePrincipledVolume",
                         "ShaderNodeVolumePrincipled") or \
                node_id in ("ShaderNodePrincipledVolume", "ShaderNodeVolumePrincipled"):
            volume_node = node
        elif node_type == "OUTPUT_MATERIAL" or node_id == "ShaderNodeOutputMaterial":
            output_node = node
    if volume_node is None:
        # 5.3: Principled Volume is ShaderNodeVolumePrincipled.
        volume_node = tree.nodes.new("ShaderNodeVolumePrincipled")
        volume_node.location = (0.0, -200.0)
        if output_node is not None:
            try:
                tree.links.new(volume_node.outputs["Volume"], output_node.inputs["Volume"])
            except (KeyError, TypeError):
                pass
    try:
        socket = volume_node.inputs["Density"]
    except (KeyError, TypeError) as exc:
        raise CommandError("E_INTERNAL", "Principled Volume has no Density input") from exc
    socket.default_value = float(value)
    return material.name


def _volume_grid_names(obj: Any) -> list[str]:
    """VDB grids live on the evaluated datablock, not on the original.

    volume_import fills a runtime copy during depsgraph evaluation; reading
    obj.data.grids right after the import reports zero.  Evaluate first, then
    fall back to the original datablock for file-backed volumes that are
    already loaded.
    """
    grids = None
    try:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        depsgraph.update()
        evaluated = obj.evaluated_get(depsgraph)
        if evaluated is not None and evaluated.data is not None:
            grids = evaluated.data.grids
    except (RuntimeError, ReferenceError, AttributeError):
        grids = None
    if grids is None or not len(grids):
        grids = obj.data.grids if obj.data is not None else ()
    return [getattr(grid, "name", "grid") for grid in list(grids)]


def _volume_create(target: str, props: dict) -> dict:
    if not target:
        raise CommandError("E_BAD_ARGS", "create needs a name")
    if bpy.data.objects.get(target) is not None:
        raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
    data = bpy.data.volumes.new(target)
    obj = _new_object(target, data, props)
    return {"created": obj.name, "type": "VOLUME", "filepath": data.filepath,
            "grids": len(data.grids)}


def _volume_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        return _volume_create(target, props)
    if verb == "list":
        items = []
        for item in bpy.data.objects:
            if item.type != "VOLUME" or item.data is None:
                continue
            data = item.data
            grid_names = _volume_grid_names(item)
            items.append({"name": item.name, "filepath": data.filepath,
                          "grids": len(grid_names),
                          "grid_names": grid_names[:20],
                          "is_sequence": bool(data.is_sequence),
                          "location": list(item.location)})
        return {"volumes": items, "count": len(items)}
    data = _volume_data(obj, target)
    if verb == "load_vdb":
        if "path" not in props:
            raise CommandError("E_BAD_ARGS", "load_vdb needs a path")
        path = _absolute_file(props["path"], "path")
        before = {item.name for item in bpy.data.objects}
        try:
            result = bpy.ops.object.volume_import(filepath=path)
        except (RuntimeError, OSError) as exc:
            raise CommandError("E_BAD_ARGS",
                               f"Blender could not import VDB {path!r}: {exc}") from exc
        if "FINISHED" not in set(result or ()):
            raise CommandError("E_BAD_ARGS", f"Blender could not import VDB {path!r}")
        imported = [item for item in bpy.data.objects
                    if item.name not in before and item.type == "VOLUME"
                    and item.data is not None]
        if not imported:
            raise CommandError("E_BAD_ARGS", f"VDB import created no volume for {path!r}")
        source = imported[0]
        volume = source.data
        previous = obj.data
        carried = [material for material in list(previous.materials)] if previous is not None else []
        obj.data = volume
        if carried and not len(volume.materials):
            # Keep the shader that volume.set {density} attached before the swap.
            for material in carried:
                if material is not None:
                    volume.materials.append(material)
        for extra in imported:
            bpy.data.objects.remove(extra, do_unlink=True)
        if previous is not None and getattr(previous, "users", 0) == 0:
            try:
                bpy.data.volumes.remove(previous)
            except (RuntimeError, ReferenceError):
                pass
        volume.name = obj.name
        volume.filepath = path
        obj.update_tag()
        bpy.context.view_layer.update()
        grid_names = _volume_grid_names(obj)
        return {"loaded": obj.name, "filepath": volume.filepath,
                "grids": len(grid_names), "grid_names": grid_names[:20]}
    if verb == "set":
        if not props:
            raise CommandError("E_BAD_ARGS", "set needs at least one property")
        applied = []
        material = None
        if "density" in props:
            material = _set_volume_density(obj, float(props["density"]))
            applied.append("density")
        for key, value in props.items():
            if key == "density":
                continue
            if not hasattr(data, key):
                raise CommandError("E_BAD_ARGS",
                                   f"VOLUME has no property {key!r}; "
                                   "use density for the shader density")
            try:
                setattr(data, key, value)
            except (TypeError, ValueError, AttributeError) as exc:
                raise CommandError("E_BAD_ARGS", f"cannot set VOLUME.{key}: {exc}") from exc
            applied.append(key)
        return {"name": target, "applied": applied, "density_material": material,
                "filepath": data.filepath, "is_sequence": bool(data.is_sequence)}
    raise CommandError("E_BAD_ARGS", f"unsupported volume verb {verb!r}")


def _volume_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "load_vdb" and "path" not in props:
        raise CommandError("E_BAD_ARGS", "load_vdb needs a path")


# --------------------------------------------------------------- pointcloud


def _pointcloud_data(obj: Any, target: str) -> Any:
    if obj.type != "POINTCLOUD" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a POINTCLOUD object")
    return obj.data


def _set_uniform_radius(points: Any, attributes: Any, radius: float, count: int) -> None:
    if not count:
        return
    if radius < 0:
        raise CommandError("E_BAD_ARGS", "radius must not be negative")
    points[0].radius = float(radius)      # creates the radius attribute
    attribute = attributes.get("radius")
    if attribute is None:
        return
    try:
        attribute.data.foreach_set("value", [float(radius)] * count)
    except (AttributeError, RuntimeError, TypeError):
        for index in range(count):
            points[index].radius = float(radius)


def _pointcloud_create(target: str, props: dict) -> dict:
    points = _point_list(props.get("points"))
    radius = props.get("radius")
    if radius is not None and float(radius) < 0:
        raise CommandError("E_BAD_ARGS", "radius must not be negative")
    if not target:
        raise CommandError("E_BAD_ARGS", "create needs a name")
    if bpy.data.objects.get(target) is not None:
        raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
    data = bpy.data.pointclouds.new(target)
    if points:
        data.resize(len(points))
        _write_coords(data.points, "co", _flat_points(points))
        if radius is not None:
            _set_uniform_radius(data.points, data.attributes, float(radius), len(points))
    obj = _new_object(target, data, {})
    flat = _read_coords(data.points, "co", len(data.points))
    return {"created": obj.name, "type": "POINTCLOUD", "points": len(data.points),
            "radius": float(radius) if radius is not None else None,
            "bounds": _bounds(flat)}


def _pointcloud_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        return _pointcloud_create(target, props)
    if verb == "list":
        items = []
        for item in bpy.data.objects:
            if item.type != "POINTCLOUD" or item.data is None:
                continue
            data = item.data
            count = len(data.points)
            flat = _read_coords(data.points, "co", count)
            items.append({"name": item.name, "points": count, "bounds": _bounds(flat),
                          "location": list(item.location)})
        return {"pointclouds": items, "count": len(items)}
    data = _pointcloud_data(obj, target)
    if verb == "add_points":
        points = _point_list(props.get("points"))
        if not points:
            raise CommandError("E_BAD_ARGS", "add_points needs at least one point")
        old = len(data.points)
        _guard_count(old + len(points), "pointcloud")
        flat = _read_coords(data.points, "co", old) if old else []
        data.resize(old + len(points))
        flat.extend(_flat_points(points))
        _write_coords(data.points, "co", flat)
        return {"name": target, "added": len(points), "points": len(data.points),
                "bounds": _bounds(flat)}
    raise CommandError("E_BAD_ARGS", f"unsupported pointcloud verb {verb!r}")


def _pointcloud_precheck(target: str, verb: str, props: dict) -> None:
    if verb in ("create", "add_points"):
        _point_list(props.get("points"))


# -------------------------------------------------------------- hair_curves


def _hair_data(obj: Any, target: str) -> Any:
    if obj.type != "CURVES" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a CURVES object")
    return obj.data


def _hair_counts(props: dict) -> tuple[int, int]:
    strands = int(props.get("strands", 1))
    per_strand = int(props.get("points_per_strand", 2))
    if strands < 1:
        raise CommandError("E_BAD_ARGS", "strands must be at least 1")
    if per_strand < 1:
        raise CommandError("E_BAD_ARGS", "points_per_strand must be at least 1")
    _guard_count(strands * per_strand, "hair_curves")
    return strands, per_strand


def _hair_positions(data: Any) -> list[float]:
    count = len(data.points)
    if hasattr(data.points, "foreach_get"):
        flat = [0.0] * (count * 3)
        data.points.foreach_get("position", flat)
        return flat
    flat = []
    for index in range(count):
        flat.extend(float(component) for component in data.points[index].position)
    return flat


def _hair_list() -> dict:
    items = []
    for item in bpy.data.objects:
        if item.type != "CURVES" or item.data is None:
            continue
        data = item.data
        strands = len(data.curves)
        lengths = [int(data.curves[index].points_length) for index in range(strands)]
        unique = sorted(set(lengths))
        items.append({"name": item.name, "strands": strands, "points": len(data.points),
                      "points_per_strand": unique[0] if len(unique) == 1 else None,
                      "uniform": len(unique) == 1,
                      "bounds": _bounds(_hair_positions(data)),
                      "location": list(item.location)})
    return {"hair_curves": items, "count": len(items)}


def _hair_create(target: str, props: dict) -> dict:
    strands, per_strand = _hair_counts(props)
    flat = _flat_points(_point_list(props.get("points")))
    if flat and len(flat) != strands * per_strand * 3:
        raise CommandError("E_BAD_ARGS",
                           f"points holds {len(flat) // 3} points; "
                           f"strands*points_per_strand is {strands * per_strand}")
    radius = props.get("radius")
    if radius is not None and float(radius) < 0:
        raise CommandError("E_BAD_ARGS", "radius must not be negative")
    if not target:
        raise CommandError("E_BAD_ARGS", "create needs a name")
    if bpy.data.objects.get(target) is not None:
        raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
    data = bpy.data.hair_curves.new(target)
    data.add_curves([per_strand] * strands)
    if flat:
        data.points.foreach_set("position", flat)
    if radius is not None:
        _set_uniform_radius(data.points, data.attributes, float(radius), len(data.points))
    obj = _new_object(target, data, {})
    return {"created": obj.name, "type": "CURVES", "strands": len(data.curves),
            "points": len(data.points), "points_per_strand": per_strand,
            "radius": float(radius) if radius is not None else None}


def _hair_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        return _hair_create(target, props)
    if verb == "list":
        return _hair_list()
    data = _hair_data(obj, target)
    if verb == "set_points":
        flat = _flat_points(_point_list(props.get("data"), "data"))
        expected = len(data.points) * 3
        if len(flat) != expected:
            raise CommandError("E_BAD_ARGS",
                               f"data holds {len(flat) // 3} points; the object has "
                               f"{len(data.points)} points")
        if flat:
            data.points.foreach_set("position", flat)
        return {"name": target, "points": len(data.points),
                "strands": len(data.curves), "bounds": _bounds(flat)}
    raise CommandError("E_BAD_ARGS", f"unsupported hair_curves verb {verb!r}")


def _hair_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create":
        strands, per_strand = _hair_counts(props)
        points = _point_list(props.get("points"))
        if points and len(points) != strands * per_strand:
            raise CommandError("E_BAD_ARGS",
                               f"points holds {len(points)} points; "
                               f"strands*points_per_strand is {strands * per_strand}")
    elif verb == "set_points":
        _point_list(props.get("data"), "data")


# ------------------------------------------------------------------ domains


DOMAINS: dict[str, dict] = {
    "curve": {
        "label": "Curves (create splines, edit points, bevel, extrude, convert to mesh)",
        "verbs": {
            "create": {"kind": Str, "points": Any_, "dimensions": Str, "resolution": Int},
            "add_point": {"index": Int},
            "remove_point": {"index": Int},
            "set_point": {"index": Int, "co": Vec3, "handle_left": Vec3,
                          "handle_right": Vec3, "radius": Float, "tilt": Float,
                          "weight": Float},
            "bevel": {"depth": Float, "resolution": Int, "fill_mode": Str,
                      "bevel_mode": Str, "bevel_object": Str,
                      "bevel_profile": Float, "taper_object": Str},
            "extrude": {"value": Float},
            "cyclic": {"closed": Bool},
            "convert_to_mesh": {},
            "list": {},
        },
        "no_target_verbs": ("create", "list"),
        "precheck": _curve_precheck,
        "apply": _curve_apply,
    },
    "text_object": {
        "label": "Text objects (create, body, font, typography, convert to mesh)",
        "verbs": {
            "create": {"body": Str, "size": Float, "extrude": Float, "location": Vec3,
                       "rotation": Vec3, "align_x": Str, "align_y": Str},
            "set_body": {"body": Str},
            "set_font": {"path": Str},
            "set": {"*": Any_},
            "convert_to_mesh": {},
            "list": {},
        },
        "no_target_verbs": ("create", "list"),
        "precheck": _text_precheck,
        "apply": _text_apply,
    },
    "metaball": {
        "label": "Metaballs (create, add and edit elements, convert to mesh)",
        "verbs": {
            "create": {"resolution": Float, "location": Vec3},
            "add_element": {"co": Vec3, "radius": Float, "stiffness": Float, "type": Str,
                            "size": Vec3, "rotation": Vec3, "use_negative": Bool},
            "set_element": {"index": Int, "co": Vec3, "radius": Float, "stiffness": Float,
                            "type": Str, "size": Vec3, "rotation": Vec3,
                            "use_negative": Bool},
            "convert_to_mesh": {},
            "list": {},
        },
        "no_target_verbs": ("create", "list"),
        "precheck": _metaball_precheck,
        "apply": _metaball_apply,
    },
    "volume": {
        "label": "Volume objects (create, load a VDB, shader density, list)",
        "verbs": {
            "create": {"location": Vec3},
            "load_vdb": {"path": Str},
            "set": {"*": Any_},
            "list": {},
        },
        "no_target_verbs": ("create", "list"),
        "precheck": _volume_precheck,
        "apply": _volume_apply,
    },
    "pointcloud": {
        "label": "Point clouds (create, append points, bounds)",
        "verbs": {
            "create": {"points": Any_, "radius": Float},
            "add_points": {"points": Any_},
            "list": {},
        },
        "no_target_verbs": ("create", "list"),
        "precheck": _pointcloud_precheck,
        "apply": _pointcloud_apply,
    },
    "hair_curves": {
        "label": "Hair curve data-blocks (create strands, write points, list)",
        "verbs": {
            "create": {"strands": Int, "points_per_strand": Int, "points": Any_,
                       "radius": Float},
            "set_points": {"data": Any_},
            "list": {},
        },
        "no_target_verbs": ("create", "list"),
        "precheck": _hair_precheck,
        "apply": _hair_apply,
    },
}

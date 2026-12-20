"""Write domains: the data table that the tool surface reads from.

Adding capability means adding a row here, not a new tool. Every verb
declares its property types so a caller cannot silently pass a typo.
"""

from __future__ import annotations

import math
import os
import random
from typing import Any

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

from bkit import mesh_util, plan, session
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


def _restore_props(target: Any, before: dict, applied: list[str]) -> list[str]:
    """Undo the writes that already landed; return the keys still modified."""
    residue = []
    for key in reversed(applied):
        try:
            setattr(target, key, before[key])
        except Exception:  # noqa: BLE001 - report, never mask the original error
            residue.append(key)
    return residue


def _set_props(target: Any, props: dict, skip: set[str]) -> list[str]:
    """Apply every property or none of them.

    Writing as we went used to leave a valid value applied when a later key
    was rejected: the call reported failure while the datablock had already
    changed. Check every key before the first write, snapshot the originals,
    and restore them if a write still fails at runtime (an enum the RNA layer
    refuses, a read-only property, a value out of the property's range).
    """
    settings = {key: value for key, value in props.items() if key not in skip}
    # 1. Structural precheck: a missing key must not cost a partial write.
    for key in settings:
        if not hasattr(target, key):
            raise CommandError("E_BAD_ARGS",
                               f"{type(target).__name__} has no property {key!r}")
    # 2. Snapshot the originals so a runtime rejection can be rolled back.
    before = {}
    for key in settings:
        try:
            before[key] = getattr(target, key)
        except Exception:  # noqa: BLE001 - a proxy may refuse the read
            before[key] = None
    applied: list[str] = []
    for key, value in settings.items():
        try:
            setattr(target, key, value)
        except (TypeError, ValueError, AttributeError) as exc:
            # A wrong enum/value used to surface as an opaque E_INTERNAL from
            # the socket layer; it is an argument error, so name it.
            residue = _restore_props(target, before, applied)
            message = f"cannot set {type(target).__name__}.{key}: {exc}"
            if residue:
                # The rollback itself failed: say so instead of claiming the
                # datablock is untouched, and mark the file unsaved.
                session.mark_edited()
                raise CommandError(
                    "E_PARTIAL",
                    message + f"; could not restore {residue} — the datablock is "
                    "partially modified and the file is marked unsaved",
                ) from exc
            raise CommandError("E_BAD_ARGS", message) from exc
        applied.append(key)
    return applied


def _lookup_ref(kind: str, name: str, where: str) -> Any:
    """Resolve a datablock name for a modifier/constraint property."""
    if kind == plan.REF_TEXTURE:
        found = bpy.data.textures.get(name)
        label = "texture"
    elif kind == plan.REF_COLLECTION:
        found = bpy.data.collections.get(name)
        label = "collection"
    else:
        found = bpy.data.objects.get(name)
        label = "object"
    if found is None:
        raise CommandError("E_NOT_FOUND", f"{where}: no {label} named {name!r}")
    return found


def _link_object(obj: Any, collection_name: str = "") -> str:
    """Link a new object into the named collection (scene collection by default)."""
    if collection_name:
        collection = bpy.data.collections.get(collection_name)
        if collection is None:
            raise CommandError("E_NOT_FOUND", f"no collection named {collection_name!r}")
    else:
        collection = bpy.context.scene.collection
    collection.objects.link(obj)
    return collection.name


# ------------------------------------------------------------------ transform


def _rotation_matrix(obj: Any) -> Matrix:
    mode = getattr(obj, "rotation_mode", "XYZ")
    if mode == "QUATERNION":
        return obj.rotation_quaternion.to_matrix().to_4x4()
    if mode == "AXIS_ANGLE":
        angle = obj.rotation_axis_angle[0]
        axis = Vector(obj.rotation_axis_angle[1:4])
        return Quaternion(axis, angle).to_matrix().to_4x4()
    return obj.rotation_euler.to_matrix().to_4x4()


def _reset_rotation(obj: Any) -> None:
    mode = getattr(obj, "rotation_mode", "XYZ")
    if mode == "QUATERNION":
        obj.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
    elif mode == "AXIS_ANGLE":
        obj.rotation_axis_angle = (0.0, 0.0, 1.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)


def _selection_snapshot(view_layer: Any) -> tuple[list, Any]:
    return ([item for item in view_layer.objects if item.select_get()],
            view_layer.objects.active)


def _selection_restore(view_layer: Any, snapshot: tuple[list, Any]) -> None:
    selected, active = snapshot
    for item in view_layer.objects:
        item.select_set(False)
    for item in selected:
        item.select_set(True)
    view_layer.objects.active = active


def _bake_transform_data(obj: Any, flags: dict) -> None:
    """Data-layer fallback: fold T/R/S into the mesh vertices."""
    if obj.type != "MESH" or obj.data is None:
        if obj.type == "EMPTY":
            if flags["location"]:
                obj.location = (0.0, 0.0, 0.0)
            if flags["rotation"]:
                _reset_rotation(obj)
            if flags["scale"]:
                obj.scale = (1.0, 1.0, 1.0)
            return
        raise CommandError("E_UNSUPPORTED",
                           f"data fallback cannot bake a {obj.type} object")
    matrix = Matrix.Identity(4)
    if flags["scale"]:
        matrix = Matrix.Diagonal(Vector(obj.scale).to_4d()) @ matrix
    if flags["rotation"]:
        matrix = _rotation_matrix(obj) @ matrix
    if flags["location"]:
        matrix = Matrix.Translation(Vector(obj.location)) @ matrix
    if obj.data.users > 1:
        obj.data = obj.data.copy()
    obj.data.transform(matrix)
    obj.data.update()
    if flags["location"]:
        obj.location = (0.0, 0.0, 0.0)
    if flags["rotation"]:
        _reset_rotation(obj)
    if flags["scale"]:
        obj.scale = (1.0, 1.0, 1.0)


def _transform_bake(obj: Any, props: dict) -> dict:
    flags = {
        "location": props.get("location", False) is True,
        "rotation": props.get("rotation", False) is True,
        "scale": props.get("scale", True) is not False,
    }
    if not any(flags.values()):
        raise CommandError("E_BAD_ARGS",
                           "transform.apply needs scale, rotation or location")
    before = {
        "location": list(obj.location),
        "rotation_euler": list(obj.rotation_euler),
        "scale": list(obj.scale),
        "dimensions": list(obj.dimensions),
    }
    warning = None
    if obj.parent is not None:
        warning = (f"object is parented to {obj.parent.name!r}; only its local transform "
                   "is baked, the parent link and parent inverse stay as they are")
    if obj.type not in ("MESH", "CURVE", "SURFACE", "META", "FONT", "EMPTY", "LATTICE"):
        raise CommandError("E_BAD_ARGS",
                           f"transform.apply cannot bake a {obj.type} object")
    if obj.data is not None and getattr(obj.data, "users", 1) > 1:
        raise CommandError(
            "E_CONFLICT",
            f"{obj.name!r} uses a shared mesh ({obj.data.users} users); "
            "duplicate the data first",
        )
    view_layer = bpy.context.view_layer
    snapshot = _selection_snapshot(view_layer)
    method = "operator"
    try:
        for item in view_layer.objects:
            item.select_set(False)
        obj.select_set(True)
        view_layer.objects.active = obj
        result = bpy.ops.object.transform_apply(
            location=flags["location"], rotation=flags["rotation"], scale=flags["scale"])
        if "FINISHED" not in result:
            raise RuntimeError(f"operator returned {sorted(result)}")
    except Exception as exc:  # noqa: BLE001 - context/poll problems fall back
        method = "data"
        try:
            _bake_transform_data(obj, flags)
        except CommandError:
            raise
        except Exception as data_exc:  # noqa: BLE001
            raise CommandError(
                "E_FORBIDDEN",
                f"transform_apply failed ({exc}); data fallback failed ({data_exc})",
            ) from data_exc
    finally:
        _selection_restore(view_layer, snapshot)
    after = {
        "location": list(obj.location),
        "rotation_euler": list(obj.rotation_euler),
        "scale": list(obj.scale),
        "dimensions": list(obj.dimensions),
    }
    result = {"applied": flags, "method": method, "before": before, "after": after}
    if warning:
        result["warning"] = warning
    return result


SNAP_MODES = ("GRID", "CURSOR", "VERTEX", "SURFACE")
SNAP_AXES = ("ALL", "X", "Y", "Z")
SNAP_SPACES = ("LOCAL", "WORLD")
ALIGN_AXES = ("X", "Y", "Z", "-X", "-Y", "-Z")


def _snap_evaluated(obj: Any) -> Any:
    """The evaluated object when the context can provide one, else the original."""
    getter = getattr(obj, "evaluated_get", None)
    if not callable(getter):
        return obj
    try:
        evaluated = getter(bpy.context.evaluated_depsgraph_get())
    except Exception:  # noqa: BLE001 - headless contexts may not expose a depsgraph
        return obj
    return evaluated if evaluated is not None else obj


def _snap_origin_local(obj: Any, point_world: Vector) -> list[float]:
    """A world-space point expressed in the object's location space."""
    parent = getattr(obj, "parent", None)
    if parent is None:
        return [float(point_world[index]) for index in range(3)]
    try:
        local = (parent.matrix_world @ obj.matrix_parent_inverse).inverted() @ point_world
    except ValueError as exc:
        raise CommandError(
            "E_BAD_ARGS",
            f"cannot snap {obj.name!r}: its parent matrix is not invertible ({exc})") from exc
    return [float(local[index]) for index in range(3)]


def _snap_nearest_vertex(reference: Any, origin_world: Vector) -> Vector:
    source = _snap_evaluated(reference)
    vertices = getattr(getattr(source, "data", None), "vertices", None)
    if not vertices:
        raise CommandError("E_BAD_ARGS",
                           f"snap mode VERTEX needs geometry; {reference.name!r} has none")
    matrix = source.matrix_world
    best = None
    best_distance = None
    for vertex in vertices:
        point = matrix @ Vector(vertex.co)
        distance = (point - origin_world).length
        if best_distance is None or distance < best_distance:
            best, best_distance = point, distance
    return best


def _dot(a: Any, b: Any) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def _closest_on_triangle(point: Any, a: Any, b: Any, c: Any) -> list[float]:
    """Barycentric nearest point on a triangle (Ericson, Real-Time Collision Detection)."""
    ab = [float(b[i]) - float(a[i]) for i in range(3)]
    ac = [float(c[i]) - float(a[i]) for i in range(3)]
    ap = [float(point[i]) - float(a[i]) for i in range(3)]
    d1, d2 = _dot(ab, ap), _dot(ac, ap)
    if d1 <= 0.0 and d2 <= 0.0:
        return [float(a[i]) for i in range(3)]
    bp = [float(point[i]) - float(b[i]) for i in range(3)]
    d3, d4 = _dot(ab, bp), _dot(ac, bp)
    if d3 >= 0.0 and d4 <= d3:
        return [float(b[i]) for i in range(3)]
    vc = d1 * d4 - d3 * d2
    if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
        span = d1 - d3
        v = d1 / span if span else 0.0
        return [float(a[i]) + ab[i] * v for i in range(3)]
    cp = [float(point[i]) - float(c[i]) for i in range(3)]
    d5, d6 = _dot(ab, cp), _dot(ac, cp)
    if d6 >= 0.0 and d5 <= d6:
        return [float(c[i]) for i in range(3)]
    vb = d5 * d2 - d1 * d6
    if vb <= 0.0 and d2 >= 0.0 and d6 <= 0.0:
        span = d2 - d6
        w = d2 / span if span else 0.0
        return [float(a[i]) + ac[i] * w for i in range(3)]
    va = d3 * d6 - d5 * d4
    if va <= 0.0 and (d4 - d3) >= 0.0 and (d5 - d6) >= 0.0:
        span = (d4 - d3) + (d5 - d6)
        w = (d4 - d3) / span if span else 0.0
        return [float(b[i]) + (float(c[i]) - float(b[i])) * w for i in range(3)]
    total = va + vb + vc
    if not total:
        return [float(a[i]) for i in range(3)]
    v, w = vb / total, vc / total
    return [float(a[i]) + ab[i] * v + ac[i] * w for i in range(3)]


def _nearest_on_faces(vertices: list, faces: list, point: Any) -> list[float] | None:
    """Exact nearest point by walking every triangle; the portable fallback."""
    best = None
    best_distance = None
    for face in faces:
        if len(face) < 3:
            continue
        first = vertices[face[0]]
        for corner in range(1, len(face) - 1):
            candidate = _closest_on_triangle(point, first, vertices[face[corner]],
                                             vertices[face[corner + 1]])
            distance = sum((candidate[axis] - float(point[axis])) ** 2 for axis in range(3))
            if best_distance is None or distance < best_distance:
                best, best_distance = candidate, distance
    return best


def _nearest_on_surface(vertices: list, faces: list, point: Any) -> list[float] | None:
    """Nearest point on a world-space surface; BVH when mathutils is present."""
    try:
        from mathutils.bvhtree import BVHTree  # absent under the test fakes
    except ImportError:
        BVHTree = None
    if BVHTree is not None:
        try:
            tree = BVHTree.FromPolygons([tuple(float(v) for v in vertex) for vertex in vertices],
                                        [tuple(face) for face in faces], all_triangles=False)
            location, _normal, _index, _distance = tree.find_nearest(
                Vector([float(point[axis]) for axis in range(3)]))
        except Exception:  # noqa: BLE001 - a degenerate mesh falls back to the walk
            location = None
        if location is not None:
            return [float(location[axis]) for axis in range(3)]
    return _nearest_on_faces(vertices, faces, point)


def _snap_surface_point(reference: Any, origin_world: Vector, *, with_normal=False):
    """Nearest surface point in world space, on the evaluated mesh.

    closest_point_on_mesh answers in the object's local space, so a
    non-uniform scale skews the result: the local nearest point is not the
    world nearest point. Rebuild the surface in world space and search there.
    """
    source = _snap_evaluated(reference)
    mesh = getattr(source, "data", None)
    vertices = getattr(mesh, "vertices", None)
    polygons = getattr(mesh, "polygons", None)
    if not vertices or not polygons:
        raise CommandError(
            "E_BAD_ARGS",
            f"snap mode SURFACE needs a mesh; {reference.name!r} has no surface")
    matrix = source.matrix_world
    world_vertices = [matrix @ Vector(vertex.co) for vertex in vertices]
    if with_normal:
        from mathutils.bvhtree import BVHTree
        triangles = [tuple(tri.vertices) for tri in mesh.loop_triangles]
        tree = BVHTree.FromPolygons(world_vertices, triangles, all_triangles=True)
        point, normal, _, _ = tree.find_nearest(origin_world)
        if point is None or normal is None or normal.length < 1e-8:
            raise CommandError("E_BAD_ARGS", "no usable surface normal")
        # Reverse reflected winding to preserve the source normal orientation.
        return point, -normal if matrix.to_3x3().determinant() < 0 else normal
    faces = [tuple(int(index) for index in polygon.vertices) for polygon in polygons]
    found = _nearest_on_surface(world_vertices, faces, origin_world)
    if found is None:
        raise CommandError("E_BAD_ARGS",
                           f"snap mode SURFACE found no surface on {reference.name!r}")
    return Vector(found)


def _aligned_rotation(obj, axis, normal):
    """Rotate in parent space, keeping scale, rotation mode and roll."""
    if obj.constraints or (obj.parent and obj.parent_type != "OBJECT"):
        raise CommandError("E_CONFLICT", "alignment needs an unconstrained object with ordinary parenting")
    if (obj.delta_location.length or any(obj.delta_rotation_euler)
            or tuple(obj.delta_rotation_quaternion) != (1, 0, 0, 0)):
        raise CommandError("E_CONFLICT", "alignment requires zero delta translation and rotation")
    index = "XYZ".index(axis[-1])
    local = Vector((0, 0, 0))
    local[index] = (-1 if axis.startswith("-") else 1) * obj.scale[index] * obj.delta_scale[index]
    if not local.length:
        raise CommandError("E_BAD_ARGS", "cannot align a zero scale axis")
    if obj.parent:
        try:
            parent = obj.parent.matrix_world @ obj.matrix_parent_inverse
            normal = parent.to_3x3().inverted() @ normal
        except ValueError as exc:
            raise CommandError("E_BAD_ARGS", "parent matrix is singular") from exc
    if obj.rotation_mode == "QUATERNION":
        current = obj.rotation_quaternion.normalized()
    elif obj.rotation_mode == "AXIS_ANGLE":
        angle, *vector = obj.rotation_axis_angle
        current = Quaternion(vector, angle)
    else:
        current = obj.rotation_euler.to_quaternion()
    return (current @ local).rotation_difference(normal) @ current


def _transform_snap(obj: Any, props: dict) -> dict:
    """Move an object origin onto a grid point, the cursor, a vertex or a surface.

    space picks the frame the axis limit is applied in. LOCAL (the default and
    the historical behaviour) limits the parent-space location component;
    WORLD limits the world-space component, which is what a rotated parent
    needs. The reply always names the frame so a caller never has to guess.
    """
    mode = str(props.get("mode", "GRID")).upper()
    axis = str(props.get("axis", "ALL")).upper()
    space = str(props.get("space", "LOCAL")).upper()
    align = props.get("align_axis", "").upper()
    if "align_axis" in props and (mode != "SURFACE" or axis != "ALL" or align not in ALIGN_AXES):
        raise CommandError("E_BAD_ARGS", "align_axis requires SURFACE, axis ALL and a signed X/Y/Z axis")
    if mode not in SNAP_MODES:
        raise CommandError("E_BAD_ARGS",
                           f"unknown snap mode {mode!r}; expected one of {list(SNAP_MODES)}")
    if axis not in SNAP_AXES:
        raise CommandError("E_BAD_ARGS",
                           f"unknown snap axis {axis!r}; expected one of {list(SNAP_AXES)}")
    if space not in SNAP_SPACES:
        raise CommandError("E_BAD_ARGS",
                           f"unknown snap space {space!r}; expected one of {list(SNAP_SPACES)}")
    grid_size = float(props.get("grid_size", 1.0))
    # isfinite matters: 1e309 parses to inf, and floor(value / inf) yields NaN.
    if not math.isfinite(grid_size) or not grid_size > 0.0:
        raise CommandError(
            "E_BAD_ARGS",
            f"grid_size must be a positive finite number, got {grid_size!r}")
    bpy.context.view_layer.update()
    before = [float(value) for value in obj.location]
    before_world = [float(value) for value in obj.matrix_world.translation]
    target_world: list[float] | None = None
    target_local: list[float] | None = None
    if mode == "GRID":
        reference = mode
        if space == "WORLD":
            target_world = [math.floor(value / grid_size + 0.5) * grid_size
                            for value in before_world]
        else:
            target_local = [math.floor(value / grid_size + 0.5) * grid_size
                            for value in before]
    elif mode == "CURSOR":
        cursor = bpy.context.scene.cursor.location
        target_world = [float(cursor[i]) for i in range(3)]
        reference = mode
    else:
        name = props.get("to")
        if not name:
            raise CommandError("E_BAD_ARGS", f"snap mode {mode} needs a 'to' object")
        target = bpy.data.objects.get(name)
        if target is None:
            raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
        origin_world = Vector(before_world)
        reference = target.name
        if mode == "VERTEX":
            target_world = [float(value)
                            for value in _snap_nearest_vertex(target, origin_world)]
        elif align:
            if obj == target:
                raise CommandError("E_BAD_ARGS", "cannot align an object to itself")
            point, normal = _snap_surface_point(target, origin_world, with_normal=True)
            target_world = list(point)
            rotation = _aligned_rotation(obj, align, normal)
        else:
            target_world = [float(value)
                            for value in _snap_surface_point(target, origin_world)]
    index = SNAP_AXES.index(axis) - 1 if axis != "ALL" else None
    if space == "WORLD":
        if target_world is None:
            target_world = [float(value) for value in obj.matrix_world @ Vector(target_local)]
        after_world = list(before_world)
        if index is None:
            after_world = list(target_world)
        else:
            after_world[index] = target_world[index]
        after = _snap_origin_local(obj, Vector(after_world))
    else:
        if target_local is None:
            target_local = _snap_origin_local(obj, Vector(target_world))
        after = list(before)
        if index is None:
            after = list(target_local)
        else:
            after[index] = target_local[index]
    if align:
        if obj.rotation_mode == "QUATERNION":
            obj.rotation_quaternion = rotation
        elif obj.rotation_mode == "AXIS_ANGLE":
            vector, angle = rotation.to_axis_angle()
            obj.rotation_axis_angle = (angle, *vector)
        else:
            obj.rotation_euler = rotation.to_euler(obj.rotation_mode, obj.rotation_euler)
    obj.location = after
    bpy.context.view_layer.update()
    after = [float(value) for value in obj.location]
    delta = [after[index] - before[index] for index in range(3)]
    return {"snapped": [obj.name, reference], "mode": mode, "axis": axis,
            **({"align_axis": align, "normal_world": list(normal)} if align else {}),
            "space": space, "before": {"location": before},
            "after": {"location": after}, "delta": delta}


def _transform_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "apply":
        return _transform_bake(obj, props)
    if verb == "snap":
        return _transform_snap(obj, props)
    if verb != "set":
        raise CommandError("E_BAD_ARGS", f"unsupported transform verb {verb!r}")
    before = {key: list(getattr(obj, key)) for key in ("location", "rotation_euler", "scale")}
    for key in ("location", "rotation_euler", "scale"):
        if key in props:
            setattr(obj, key, props[key])
    bpy.context.view_layer.update()
    after = {key: list(getattr(obj, key)) for key in ("location", "rotation_euler", "scale")}
    result = {"before": before, "after": after}
    if "scale" in props:
        result["warning"] = (
            "object-mode scale changes obj.scale; the project rule is to scale geometry "
            "in edit mode with mesh.scale (vertices change, obj.scale stays 1)")
    return result


# ------------------------------------------------------------------- modifier

MODIFIER_TYPES = {
    "BEVEL", "BOOLEAN", "MIRROR", "ARRAY", "SUBSURF", "SOLIDIFY", "SCREW",
    "WELD", "WEIGHTED_NORMAL", "EDGE_SPLIT", "TRIANGULATE", "REMESH",
    "DISPLACE", "SMOOTH", "CAST", "CURVE", "LATTICE", "SHRINKWRAP",
    "ARMATURE", "HOOK", "MASK", "MESH_CACHE", "NODES", "OCEAN", "PARTICLE_SYSTEM",
    "SIMPLE_DEFORM", "SKIN", "CLOTH", "SOFT_BODY", "DECIMATE", "COLLISION",
    "FLUID", "DATA_TRANSFER", "VOLUME_TO_MESH", "SURFACE_DEFORM", "WIREFRAME",
    "BUILD", "CORRECTIVE_SMOOTH", "LAPLACIANSMOOTH", "LAPLACIANDEFORM", "MULTIRES",
}


def _modifier_find(obj: Any, name: str) -> Any:
    for modifier in obj.modifiers:
        if modifier.name == name:
            return modifier
    raise CommandError("E_NOT_FOUND", f"{obj.name!r} has no modifier {name!r}")


def _modifier_settings(kind: str, name: str, props: dict) -> tuple[dict, list[str], list[dict]]:
    """Normalize modifier props and turn object/collection names into datablocks."""
    normalized, notes = plan.modifier_props(kind, props)
    normalized, refs = plan.resolve_refs(
        normalized, plan.MODIFIER_REFS.get(kind, {}), _lookup_ref,
        owner=f"modifier {name!r}",
    )
    return normalized, notes, refs


def _apply_modifier_data(obj: Any, modifier: Any, reason: Any) -> Any:
    """Fallback: evaluate only this modifier and replace the mesh data."""
    others = [(item, item.show_viewport, item.show_render)
              for item in obj.modifiers if item is not modifier]
    for item, _, _ in others:
        item.show_viewport = False
        item.show_render = False
    mesh = None
    try:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        mesh = bpy.data.meshes.new_from_object(
            obj, preserve_all_data_layers=True, depsgraph=depsgraph)
    except Exception as exc:  # noqa: BLE001 - reported below
        raise CommandError(
            "E_FORBIDDEN",
            f"modifier_apply failed ({reason}); data fallback failed ({exc})",
        ) from exc
    finally:
        for item, viewport, render in others:
            item.show_viewport = viewport
            item.show_render = render
    if mesh is None:
        raise CommandError("E_FORBIDDEN",
                           f"modifier_apply failed ({reason}); fallback produced no mesh")
    mesh.name = obj.data.name + "_applied"
    obj.data = mesh
    obj.modifiers.remove(modifier)
    return mesh


def _apply_modifier(obj: Any, modifier: Any) -> dict:
    if obj.type != "MESH" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{obj.name!r} is {obj.type}, not a MESH")
    if getattr(obj.data, "users", 1) > 1:
        raise CommandError(
            "E_CONFLICT",
            f"{obj.name!r} uses a shared mesh ({obj.data.users} users); "
            "duplicate the data first",
        )
    viewport = bool(getattr(modifier, "show_viewport", True))
    render = bool(getattr(modifier, "show_render", True))
    if not viewport and not render:
        raise CommandError(
            "E_FORBIDDEN",
            f"modifier {modifier.name!r} is disabled (show_viewport and show_render "
            "are both false); enable it before applying",
        )
    warning = None
    if not viewport:
        warning = (f"modifier {modifier.name!r} is hidden in the viewport; "
                   "its render settings were used")
    before = {"verts": len(obj.data.vertices), "faces": len(obj.data.polygons)}
    # The modifier datablock is freed by the apply, so every read of it has to
    # happen before the call: touching .name afterwards raises UnicodeDecodeError
    # on real Blender (the RNA pointer is dangling).
    modifier_name = modifier.name
    modifier_type = modifier.type
    view_layer = bpy.context.view_layer
    snapshot = _selection_snapshot(view_layer)
    method = "operator"
    try:
        for item in view_layer.objects:
            item.select_set(False)
        obj.select_set(True)
        view_layer.objects.active = obj
        result = bpy.ops.object.modifier_apply(modifier=modifier_name)
        if "FINISHED" not in result:
            raise RuntimeError(f"operator returned {sorted(result)}")
        if any(item.name == modifier_name for item in obj.modifiers):
            raise RuntimeError("modifier stayed on the stack")
    except Exception as exc:  # noqa: BLE001 - context/poll problems fall back
        method = "data"
        _apply_modifier_data(obj, modifier, exc)
    finally:
        _selection_restore(view_layer, snapshot)
    after = {"verts": len(obj.data.vertices), "faces": len(obj.data.polygons)}
    result = {
        "applied": True,
        "name": modifier_name,
        "type": modifier_type,
        "verts_before": before["verts"],
        "verts_after": after["verts"],
        "faces_before": before["faces"],
        "faces_after": after["faces"],
        "method": method,
    }
    if warning:
        result["warning"] = warning
    return result


def _modifier_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    name = props.pop("name", "")
    if verb == "add":
        kind = props.pop("type", "")
        if not kind:
            raise CommandError("E_BAD_ARGS", "modifier add needs a type")
        if kind not in MODIFIER_TYPES:
            raise CommandError("E_BAD_ARGS", f"unsupported modifier type {kind!r}; see bkit_catalog")
        name = name or kind.title()
        settings, notes, refs = _modifier_settings(kind, name, props)
        modifier = obj.modifiers.new(name, kind)
        try:
            applied = _set_props(modifier, settings, set())
        except Exception:
            obj.modifiers.remove(modifier)
            raise
        session.modifier_changed(obj)
        return {"name": modifier.name, "type": modifier.type, "set": applied,
                "refs": refs, "normalized": notes}
    modifier = _modifier_find(obj, name)
    if verb == "set":
        settings, notes, refs = _modifier_settings(modifier.type, modifier.name, props)
        applied = _set_props(modifier, settings, set())
        session.modifier_changed(obj)
        return {"name": modifier.name, "type": modifier.type, "set": applied,
                "refs": refs, "normalized": notes}
    if verb == "apply":
        session.require_modifier_seen(obj)
        return _apply_modifier(obj, modifier)
    if verb == "remove":
        removed = modifier.name
        obj.modifiers.remove(modifier)
        session.modifier_changed(obj)
        return {"removed": removed}
    if verb == "move":
        index = props.pop("index", None)
        if not isinstance(index, int):
            raise CommandError("E_BAD_ARGS", "move needs an integer index")
        obj.modifiers.move(list(obj.modifiers).index(modifier), index)
        session.modifier_changed(obj)
        return {"name": modifier.name, "index": index}
    raise CommandError("E_BAD_ARGS", f"unsupported modifier verb {verb!r}")


# --------------------------------------------------------------------- object


SHAPE_NAMES = ("cube", "plane", "sphere", "cylinder", "empty")


def _check_shape(shape: str) -> str:
    """Reject an unknown shape before any datablock exists."""
    if shape not in SHAPE_NAMES:
        raise CommandError(
            "E_BAD_ARGS",
            f"unknown shape {shape!r}; use {'/'.join(SHAPE_NAMES)}")
    return shape


def _fill_shape(data: Any, shape: str, size: float) -> None:
    """Give a new mesh real geometry; bmesh only, no window context needed."""
    _check_shape(shape)
    mesh = bmesh.new()
    try:
        if shape == "cube":
            bmesh.ops.create_cube(mesh, size=size)
        elif shape == "plane":
            bmesh.ops.create_grid(mesh, x_segments=1, y_segments=1, size=size / 2.0)
        elif shape == "sphere":
            bmesh.ops.create_uvsphere(mesh, u_segments=16, v_segments=8, radius=size / 2.0)
        elif shape == "cylinder":
            bmesh.ops.create_cone(mesh, cap_ends=True, cap_tris=False, segments=16,
                                  radius1=size / 2.0, radius2=size / 2.0, depth=size)
        elif shape == "empty":
            return
        mesh.to_mesh(data)
    finally:
        mesh.free()
    data.update()


def _parent_cycle(obj: Any, parent: Any) -> bool:
    node = parent
    seen: set[int] = set()
    while node is not None and id(node) not in seen:
        seen.add(id(node))
        if node == obj:
            return True
        node = getattr(node, "parent", None)
    return False


def _world_location(obj: Any) -> list[float]:
    return list(obj.matrix_world.translation)


def _parent_space_matrix(parent: Any, kind: str, bone_name: str) -> Matrix:
    matrix = parent.matrix_world.copy()
    if kind == "BONE" and bone_name:
        bones = getattr(getattr(parent, "data", None), "bones", None)
        bone = bones.get(bone_name) if bones is not None else None
        if bone is not None:
            matrix = matrix @ bone.matrix_local
    return matrix


def _object_parent(obj: Any, props: dict) -> dict:
    parent_name = str(props.get("parent", "")).strip()
    if not parent_name:
        raise CommandError("E_BAD_ARGS", "object.parent needs a parent name")
    parent = bpy.data.objects.get(parent_name)
    if parent is None:
        raise CommandError("E_NOT_FOUND", f"no object named {parent_name!r}")
    if parent == obj:
        raise CommandError("E_BAD_ARGS", "cannot parent an object to itself")
    if _parent_cycle(obj, parent):
        raise CommandError("E_BAD_ARGS",
                           f"parenting {obj.name!r} to {parent.name!r} would create a cycle")
    kind = plan.parent_type(props.get("parent_type", "OBJECT"))
    expected = {"ARMATURE": "ARMATURE", "BONE": "ARMATURE", "CURVE": "CURVE",
                "LATTICE": "LATTICE"}.get(kind)
    if expected and parent.type != expected:
        raise CommandError("E_BAD_ARGS",
                           f"parent_type {kind} needs a {expected} parent, "
                           f"{parent.name!r} is {parent.type}")
    keep = props.get("keep_transform", True) is not False
    bone_name = ""
    vertices = None
    if kind == "BONE":
        bone_name = str(props.get("parent_bone", "")).strip()
        if not bone_name:
            raise CommandError("E_BAD_ARGS", "parent_type BONE needs parent_bone")
        bones = getattr(getattr(parent, "data", None), "bones", None)
        if bones is None or bones.get(bone_name) is None:
            available = [bone.name for bone in bones] if bones is not None else []
            raise CommandError("E_NOT_FOUND",
                               f"{parent.name!r} has no bone {bone_name!r}; "
                               f"available: {available}")
    if kind == "VERTEX":
        vertices = plan.parent_vertices(props.get("parent_vertices"))
    before = _world_location(obj)
    obj.parent = parent
    obj.parent_type = kind
    obj.parent_bone = bone_name
    if vertices is not None:
        obj.parent_vertices = vertices
    if keep:
        obj.matrix_parent_inverse = _parent_space_matrix(parent, kind, bone_name).inverted()
    else:
        obj.matrix_parent_inverse = Matrix.Identity(4)
    bpy.context.view_layer.update()
    result = {
        "parented": [obj.name, parent.name],
        "parent_type": kind,
        "keep_transform": keep,
        "before": before,
        "after": _world_location(obj),
        "matrix_parent_inverse": [list(row) for row in obj.matrix_parent_inverse],
    }
    if bone_name:
        result["parent_bone"] = bone_name
    if vertices is not None:
        result["parent_vertices"] = vertices
    if not keep:
        result["note"] = ("keep_transform=false: the object keeps its local transform, "
                          "so its world position may move")
    return result


def _object_parent_clear(obj: Any, props: dict) -> dict:
    keep = props.get("keep_transform", True) is not False
    if obj.parent is None:
        return {"cleared": False, "name": obj.name, "note": "object has no parent"}
    parent_name = obj.parent.name
    world_before = obj.matrix_world.copy()
    before = list(world_before.translation)
    obj.parent = None
    obj.parent_type = "OBJECT"
    obj.parent_bone = ""
    obj.matrix_parent_inverse = Matrix.Identity(4)
    if keep:
        obj.matrix_world = world_before
    bpy.context.view_layer.update()
    result = {
        "cleared": True,
        "name": obj.name,
        "parent": parent_name,
        "keep_transform": keep,
        "before": before,
        "after": _world_location(obj),
    }
    return result


EMPTY_IMAGE_DEPTHS = ("FRONT", "BACK")
DEFAULT_EMPTY_IMAGE_SIZE = 5.0
DEFAULT_EMPTY_IMAGE_OPACITY = 0.25


def _empty_image_props(props: dict) -> dict:
    """Validate the numeric/enum props of empty_image (precheck and apply share this)."""
    size = float(props.get("size", DEFAULT_EMPTY_IMAGE_SIZE))
    if not math.isfinite(size) or size <= 0.0:
        raise CommandError("E_BAD_ARGS", "empty_image size must be greater than 0")
    opacity = float(props.get("opacity", DEFAULT_EMPTY_IMAGE_OPACITY))
    if not 0.0 <= opacity <= 1.0:
        raise CommandError("E_BAD_ARGS", "empty_image opacity must be between 0 and 1")
    depth = str(props.get("depth", "FRONT")).upper()
    if depth not in EMPTY_IMAGE_DEPTHS:
        raise CommandError("E_BAD_ARGS",
                           f"empty_image depth must be FRONT or BACK, not {depth!r}")
    return {"size": size, "opacity": opacity, "depth": depth}


EMPTY_DISPLAY_TYPES = ("PLAIN_AXES", "ARROWS", "SINGLE_ARROW", "CIRCLE",
                       "CUBE", "SPHERE", "CONE", "IMAGE")


def _empty_display_props(props: dict) -> dict:
    """Validate the props of set_display (precheck and apply share this)."""
    settings: dict = {}
    if "empty_display_type" in props:
        kind = str(props["empty_display_type"]).upper()
        if kind not in EMPTY_DISPLAY_TYPES:
            raise CommandError(
                "E_BAD_ARGS",
                "empty_display_type must be one of "
                f"{', '.join(EMPTY_DISPLAY_TYPES)}, not {kind!r}")
        settings["empty_display_type"] = kind
    if "empty_display_size" in props:
        size = float(props["empty_display_size"])
        if not math.isfinite(size) or size <= 0.0:
            raise CommandError("E_BAD_ARGS",
                               "empty_display_size must be greater than 0")
        settings["empty_display_size"] = size
    if not settings:
        raise CommandError("E_BAD_ARGS",
                           "set_display needs empty_display_type and/or empty_display_size")
    return settings


def _object_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        if bpy.data.objects.get(target) is not None:
            raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
        kind = props.get("type", "MESH")
        payload = plan.parse_mesh(props)
        collection_name = str(props.get("collection", ""))
        if collection_name and bpy.data.collections.get(collection_name) is None:
            # Fail before any datablock exists, so a typo leaves no orphan.
            raise CommandError("E_NOT_FOUND", f"no collection named {collection_name!r}")
        data = None
        counts = None
        shape = str(props.get("shape", "cube"))
        size = float(props.get("size", 1.0))
        if kind == "MESH" and payload is None:
            # Validate the shape before allocating the mesh: an unknown shape
            # used to leave an orphan mesh datablock behind the error.
            _check_shape(shape)
        if kind == "MESH":
            data = bpy.data.meshes.new(target)
            if payload is None:
                _fill_shape(data, shape, size)
            else:
                verts, edges, faces = payload
                data.from_pydata(verts, edges, faces)
                data.validate(verbose=False)
                data.update()
                counts = {"verts": len(data.vertices), "edges": len(data.edges),
                          "faces": len(data.polygons)}
        created = bpy.data.objects.new(target, data)
        if "location" in props:
            created.location = props["location"]
        if "rotation" in props:
            created.rotation_euler = props["rotation"]
        if "scale" in props:
            created.scale = props["scale"]
        linked = _link_object(created, collection_name)
        result = {"created": created.name, "type": created.type, "collection": linked}
        if counts is not None:
            result.update(counts, source="verts")
        return result
    if verb == "rename":
        new_name = props["name"]
        if bpy.data.objects.get(new_name) is not None:
            raise CommandError("E_CONFLICT", f"an object named {new_name!r} already exists")
        old_name = obj.name
        obj.name = new_name
        return {"renamed": [old_name, new_name]}
    if verb == "delete":
        bpy.data.objects.remove(obj, do_unlink=True)
        return {"deleted": target}
    if verb == "instance":
        if obj.type != "EMPTY":
            raise CommandError("E_BAD_ARGS",
                               f"{obj.name!r} is {obj.type}; collection instances need an "
                               "EMPTY (create one with object.create type=EMPTY)")
        collection_name = str(props["collection"])
        collection = bpy.data.collections.get(collection_name)
        if collection is None:
            raise CommandError("E_NOT_FOUND", f"no collection named {collection_name!r}")
        obj.instance_type = "COLLECTION"
        obj.instance_collection = collection
        return {"object": obj.name, "instance_collection": collection.name}
    if verb == "instance_clear":
        obj.instance_type = "NONE"
        obj.instance_collection = None
        return {"object": obj.name, "instance_collection": None}
    if verb == "duplicate":
        collection_name = str(props.get("collection", ""))
        collection = _collection_get(collection_name) if collection_name else bpy.context.scene.collection
        # linked=True is Alt+D: the copy stays in sync through the same
        # datablock; the default keeps Blender's Shift+D hard copy.
        share_data = props.get("linked", False) is True
        copy = obj.copy()
        copied_data = None
        try:
            if obj.data is not None and not share_data:
                copied_data = obj.data.copy()
                copy.data = copied_data
            collection.objects.link(copy)
        except Exception:
            bpy.data.objects.remove(copy, do_unlink=True)
            if copied_data is not None and copied_data != obj.data:
                bpy.data.batch_remove(ids=(copied_data,))
            raise
        return {"duplicated": copy.name, "collection": collection.name,
                "linked": share_data,
                "data_name": copy.data.name if copy.data is not None else None}
    if verb == "empty_image":
        # A reference-image empty: an EMPTY object that draws an image in the
        # viewport, with FRONT/BACK depth and an alpha for tracing over a model.
        if bpy.data.objects.get(target) is not None:
            raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
        settings = _empty_image_props(props)
        raw_path = str(props.get("path", ""))
        path = os.path.abspath(os.path.expanduser(raw_path)) if raw_path else ""
        if not path or not os.path.isfile(path):
            raise CommandError("E_NOT_FOUND", f"no image file at {path!r}")
        try:
            image = bpy.data.images.load(path, check_existing=True)
        except RuntimeError as exc:
            raise CommandError("E_NOT_FOUND", f"cannot load image {path!r}: {exc}") from exc
        created = bpy.data.objects.new(target, None)
        # The image is the empty's object data; without it the display type
        # has nothing to draw (real Blender keeps Object.type == EMPTY here).
        created.data = image
        created.empty_display_type = "IMAGE"
        created.empty_display_size = settings["size"]
        created.empty_image_offset = [0.0, 0.0]
        created.color = (1.0, 1.0, 1.0, settings["opacity"])
        # Blender only applies that alpha when this flag is on (default False).
        created.use_empty_image_alpha = True
        created.show_in_front = settings["depth"] == "FRONT"
        if "location" in props:
            created.location = props["location"]
        if "rotation" in props:
            created.rotation_euler = props["rotation"]
        _link_object(created)
        return {"created": created.name, "image": image.name,
                "size": settings["size"], "depth": settings["depth"],
                "opacity": settings["opacity"],
                "location": [float(value) for value in created.location]}
    if verb == "parent":
        return _object_parent(obj, props)
    if verb == "parent_clear":
        return _object_parent_clear(obj, props)
    if verb == "set_visible":
        # Visibility flags are stored inverted (hide_*); the caller speaks in
        # viewport/render/selectable and the reply echoes the stored flags.
        flags = {"viewport": "hide_viewport", "render": "hide_render",
                 "selectable": "hide_select"}
        if not any(key in props for key in flags):
            raise CommandError("E_BAD_ARGS",
                               "set_visible needs viewport, render and/or selectable")
        for key, attr in flags.items():
            if key in props:
                setattr(obj, attr, not props[key])
        return {"object": obj.name,
                "hide_viewport": bool(obj.hide_viewport),
                "hide_render": bool(obj.hide_render),
                "hide_select": bool(obj.hide_select)}
    if verb == "set_display":
        # empty_display_type exists on every object, but only an EMPTY draws
        # with it; the reply echoes type so the caller can tell what it hit.
        settings = _empty_display_props(props)
        for key, value in settings.items():
            setattr(obj, key, value)
        return {"object": obj.name,
                "type": obj.type,
                "empty_display_type": obj.empty_display_type,
                "empty_display_size": float(obj.empty_display_size)}
    raise CommandError("E_BAD_ARGS", f"unsupported object verb {verb!r}")


# ----------------------------------------------------------------------- mesh

# Region extrusion grows one cap for the whole selection; ALONG_NORMAL pushes
# every face along its own Newell normal, INDIVIDUAL gives each face a private
# cap moved by the same offset. Normals are derived from vertex coordinates
# because the fake bmesh layer has no face.normal.
EXTRUDE_MODES = ("REGION", "ALONG_NORMAL", "INDIVIDUAL", "MANIFOLD")
DEFAULT_NORMAL_EXTRUDE = 0.1


def _polygon_points(mesh: Any, face: Any) -> list[tuple[float, float, float]]:
    """Vertex coordinates of a polygon, for bmesh and the fake layer alike."""
    verts = getattr(face, "verts", None)
    if verts is None:  # fake bmesh faces are plain index tuples
        mesh.verts.ensure_lookup_table()
        return [(float(mesh.verts[int(index)][0]),
                 float(mesh.verts[int(index)][1]),
                 float(mesh.verts[int(index)][2])) for index in face]
    return [(float(vert.co[0]), float(vert.co[1]), float(vert.co[2])) for vert in verts]


def _polygon_verts(mesh: Any, face: Any) -> list[Any]:
    """The BMVert objects of a polygon, for bmesh and the fake layer alike."""
    verts = getattr(face, "verts", None)
    if verts is None:
        mesh.verts.ensure_lookup_table()
        return [mesh.verts[int(index)] for index in face]
    return list(verts)


def _newell_normal(points: list[tuple[float, float, float]]) -> Vector:
    """Newell's method: the normal of any polygon, planar or not."""
    normal = [0.0, 0.0, 0.0]
    count = len(points)
    for index, current in enumerate(points):
        following = points[(index + 1) % count]
        normal[0] += (current[1] - following[1]) * (current[2] + following[2])
        normal[1] += (current[2] - following[2]) * (current[0] + following[0])
        normal[2] += (current[0] - following[0]) * (current[1] + following[1])
    vector = Vector(normal)
    length = vector.length
    if length > 0.0:
        vector = Vector([value / length for value in vector])
    return vector


def _mesh_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if obj.type != "MESH" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a MESH")
    before_counts = mesh_util.counts(obj.data)
    before = [before_counts["verts"], before_counts["faces"]]
    with mesh_util.edit_bmesh(obj) as mesh:
        # An optional index list restricts the edit to part of the mesh; the
        # indices are the ones bkit_query / object.create handed out.
        face_ids = plan.index_selection(props.get("faces"), len(mesh.faces), "faces")
        edge_ids = plan.index_selection(props.get("edges"), len(mesh.edges), "edges")
        if face_ids is None:
            picked_faces = [index for index, face in enumerate(mesh.faces)
                            if getattr(face, "select", False)]
            if picked_faces:
                face_ids = picked_faces
        if edge_ids is None:
            picked_edges = [index for index, edge in enumerate(mesh.edges)
                            if getattr(edge, "select", False)]
            if picked_edges:
                edge_ids = picked_edges
        faces = [mesh.faces[index] for index in face_ids] if face_ids is not None else list(mesh.faces)
        edges = [mesh.edges[index] for index in edge_ids] if edge_ids is not None else list(mesh.edges)
        mode = None
        if verb == "extrude":
            mode = str(props.get("mode", "REGION")).upper()
            if mode not in EXTRUDE_MODES:
                raise CommandError(
                    "E_BAD_ARGS",
                    f"extrude mode must be one of {list(EXTRUDE_MODES)}, not {mode!r}")
            raw_offset = props.get("offset")
            offset = Vector(raw_offset if raw_offset is not None else (0.0, 0.0, 0.0))
            if not all(math.isfinite(value) for value in offset):
                raise CommandError("E_BAD_ARGS", "offset must contain only finite numbers")
            if mode == "MANIFOLD":
                if not faces or len(faces) == len(mesh.faces):
                    raise CommandError("E_BAD_ARGS", "MANIFOLD requires an explicit partial face selection")
                if any(not edge.is_manifold for edge in mesh.edges):
                    raise CommandError("E_BAD_ARGS", "MANIFOLD requires a closed mesh")
                if offset.length <= 1e-12:
                    raise CommandError("E_BAD_ARGS", "extrude MANIFOLD needs a nonzero offset")
                selected = set(faces)
                if not any(neighbor not in selected for face in faces for edge in face.edges
                           for neighbor in edge.link_faces):
                    raise CommandError("E_BAD_ARGS", "MANIFOLD selection needs a boundary")
                reached = {faces[0]}
                pending = [faces[0]]
                while pending:
                    current = pending.pop()
                    for edge in current.edges:
                        for neighbor in edge.link_faces:
                            if neighbor in selected and neighbor not in reached:
                                reached.add(neighbor)
                                pending.append(neighbor)
                if reached != selected:
                    raise CommandError(
                        "E_BAD_ARGS", "extrude MANIFOLD requires one connected face region")
                grown = bmesh.ops.extrude_face_region(mesh, geom=faces)
                moved = [item for item in grown["geom"]
                         if isinstance(item, bmesh.types.BMVert)]
                if offset.length > 0:
                    bmesh.ops.translate(mesh, verts=moved, vec=offset)
                bmesh.ops.delete(mesh, geom=faces, context="FACES")
                if (any(not edge.is_manifold for edge in mesh.edges)
                        or any(not face.calc_area() for face in mesh.faces)):
                    raise CommandError("E_BAD_ARGS", "offset creates an open or degenerate extrusion")
            elif mode == "ALONG_NORMAL":
                if not faces:
                    raise CommandError(
                        "E_BAD_ARGS", "extrude ALONG_NORMAL needs at least one face")
                length = offset.length if raw_offset is not None else DEFAULT_NORMAL_EXTRUDE
                for face in faces:
                    normal = _newell_normal(_polygon_points(mesh, face))
                    grown = bmesh.ops.extrude_face_region(mesh, geom=[face])
                    created = [item for item in grown["geom"]
                               if isinstance(item, bmesh.types.BMVert)]
                    if created and length != 0.0:
                        bmesh.ops.translate(mesh, verts=created, vec=normal * length)
            elif mode == "INDIVIDUAL":
                grown = bmesh.ops.extrude_discrete_faces(mesh, faces=faces)
                created_verts: list[Any] = []
                seen: set[int] = set()
                for grown_face in grown.get("faces", ()):
                    for vert in _polygon_verts(mesh, grown_face):
                        if id(vert) not in seen:
                            seen.add(id(vert))
                            created_verts.append(vert)
                if created_verts and offset.length > 0:
                    bmesh.ops.translate(mesh, verts=created_verts, vec=offset)
            else:  # REGION: one cap for the whole selection, translated as a unit
                grown = bmesh.ops.extrude_face_region(mesh, geom=faces)
                moved = [item for item in grown["geom"]
                         if isinstance(item, bmesh.types.BMVert)]
                if offset.length > 0:
                    bmesh.ops.translate(mesh, verts=moved, vec=offset)
        elif verb == "bevel":
            bmesh.ops.bevel(
                mesh,
                geom=edges,
                offset=float(props.get("width", 0.01)),
                segments=int(props.get("segments", 1)),
                affect="EDGES",
                clamp_overlap=True,
            )
        elif verb == "inset":
            bmesh.ops.inset_region(
                mesh,
                faces=faces,
                thickness=float(props.get("thickness", 0.01)),
                use_even_offset=True,
            )
        elif verb == "triangulate":
            bmesh.ops.triangulate(mesh, faces=faces)
        else:
            raise CommandError("E_BAD_ARGS", f"unsupported mesh verb {verb!r}")
    after_counts = mesh_util.counts(obj.data)
    after = [after_counts["verts"], after_counts["faces"]]
    result = {"before": {"verts": before[0], "faces": before[1]},
              "after": {"verts": after[0], "faces": after[1]},
              "selection": {"faces": len(faces), "edges": len(edges)}
              if face_ids or edge_ids else None}
    if mode is not None:
        result["mode"] = mode
    return result


# ------------------------------------------------------------------- material


def _principled_node(material: Any) -> Any:
    """Return the Principled BSDF, creating and wiring one if the tree has none."""
    tree = material.node_tree
    if tree is None:
        material.use_nodes = True
        tree = material.node_tree
    for node in tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            return node
    node = tree.nodes.new("ShaderNodeBsdfPrincipled")
    output = None
    for candidate in tree.nodes:
        if candidate.type == "OUTPUT_MATERIAL":
            output = candidate
            break
    if output is None:
        output = tree.nodes.new("ShaderNodeOutputMaterial")
    surface = output.inputs.get("Surface")
    if surface is not None and not surface.links:
        tree.links.new(node.outputs["BSDF"], surface)
    return node


MATERIAL_SOCKETS = {"metallic": "Metallic", "roughness": "Roughness", "alpha": "Alpha"}


def _material_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        if bpy.data.materials.get(target) is not None:
            raise CommandError("E_CONFLICT", f"a material named {target!r} already exists")
        material = bpy.data.materials.new(target)
        material.use_nodes = True
        node = _principled_node(material)
        rgba = None
        color = props.get("color")
        if color is not None:
            rgba = [float(value) for value in color] + [1.0]
            node.inputs["Base Color"].default_value = rgba
        params = plan.material_params(props)
        applied = []
        for key, socket_name in MATERIAL_SOCKETS.items():
            if key not in params:
                continue
            socket = node.inputs.get(socket_name)
            if socket is None:
                raise CommandError("E_BAD_ARGS", f"Principled BSDF has no input {socket_name!r}")
            socket.default_value = params[key]
            applied.append(key)
        if "alpha" in params and hasattr(material, "surface_render_method"):
            material.surface_render_method = "BLENDED" if params["alpha"] < 1.0 else "DITHERED"
        # color keeps its old three-component shape; color_rgba is the value
        # actually written into the Base Color socket.
        return {"created": material.name,
                "color": list(color) if color is not None else None,
                "color_rgba": rgba, "principled": node.name, "set": applied}
    if verb == "duplicate":
        new_name = props["new_name"]
        if bpy.data.materials.get(new_name) is not None:
            raise CommandError("E_CONFLICT", f"a material named {new_name!r} already exists")
        material = bpy.data.materials.get(target)
        if material is None:
            raise CommandError("E_NOT_FOUND", f"no material named {target!r}")
        copy = material.copy()
        copy.name = new_name
        return {"duplicated": target, "new": copy.name}
    if verb == "assign":
        name = props["name"]
        material = bpy.data.materials.get(name)
        if material is None:
            raise CommandError("E_NOT_FOUND", f"no material named {name!r}")
        if obj.data is None:
            raise CommandError("E_BAD_ARGS", f"{target!r} has no data to carry materials")
        obj.data.materials.append(material)
        slots = [slot.material.name if slot.material else None for slot in obj.material_slots]
        return {"assigned": material.name, "slots": slots}
    if verb == "remove":
        material = bpy.data.materials.get(target)
        if material is None:
            raise CommandError("E_NOT_FOUND", f"no material named {target!r}")
        bpy.data.materials.remove(material)
        return {"removed": target}
    if verb == "clear":
        if obj.data is None:
            raise CommandError("E_BAD_ARGS", f"{target!r} has no data to carry materials")
        obj.data.materials.clear()
        return {"slots": []}
    raise CommandError("E_BAD_ARGS", f"unsupported material verb {verb!r}")


# ----------------------------------------------------------------- constraint


def _constraint_find(obj: Any, name: str) -> Any:
    for constraint in obj.constraints:
        if constraint.name == name:
            return constraint
    raise CommandError("E_NOT_FOUND", f"{obj.name!r} has no constraint {name!r}")


def _constraint_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "add":
        kind = props.pop("type", "")
        if not kind:
            raise CommandError("E_BAD_ARGS", "constraint add needs a type")
        constraint = obj.constraints.new(kind)
        if "name" in props:
            constraint.name = props.pop("name")
        settings, refs = plan.resolve_refs(
            dict(props), plan.CONSTRAINT_REFS, _lookup_ref,
            owner=f"constraint {constraint.name!r}",
        )
        applied = _set_props(constraint, settings, set())
        return {"name": constraint.name, "type": constraint.type, "set": applied, "refs": refs}
    name = props.pop("name", "")
    constraint = _constraint_find(obj, name)
    if verb == "set":
        settings, refs = plan.resolve_refs(
            dict(props), plan.CONSTRAINT_REFS, _lookup_ref,
            owner=f"constraint {constraint.name!r}",
        )
        applied = _set_props(constraint, settings, set())
        return {"name": constraint.name, "type": constraint.type, "set": applied, "refs": refs}
    if verb == "remove":
        obj.constraints.remove(constraint)
        return {"removed": name}
    raise CommandError("E_BAD_ARGS", f"unsupported constraint verb {verb!r}")


# ----------------------------------------------------------------------- text


def _exec_allowed() -> bool:
    entry = bpy.context.preferences.addons.get("bkit")
    return bool(entry and getattr(entry.preferences, "allow_exec", False))


def _text_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "list":
        return {"texts": [block.name for block in bpy.data.texts]}
    if verb == "create":
        if bpy.data.texts.get(target) is not None:
            raise CommandError("E_CONFLICT", f"a text block named {target!r} already exists")
        block = bpy.data.texts.new(target)
        return {"created": block.name}
    block = bpy.data.texts.get(target)
    if block is None:
        raise CommandError("E_NOT_FOUND", f"no text block named {target!r}")
    if verb == "write":
        code = props["code"]
        block.clear()
        block.write(code)
        return {"written": len(code), "lines": len(block.lines)}
    if verb == "run":
        if not _exec_allowed():
            raise CommandError("E_FORBIDDEN",
                               "running text blocks is disabled; enable it in the add-on preferences")
        namespace: dict = {"bpy": bpy, "result": None}
        exec(compile(block.as_string(), block.name, "exec"), namespace)
        result = namespace.get("result")
        if result is not None and not isinstance(result, (dict, list, str, int, float, bool)):
            result = repr(result)
        return {"ran": block.name, "result": result}
    if verb == "remove":
        bpy.data.texts.remove(block)
        return {"removed": target}
    raise CommandError("E_BAD_ARGS", f"unsupported text verb {verb!r}")


# ------------------------------------------------------------------------- io


IO_FORMATS = ("obj", "fbx", "gltf", "stl", "usd", "alembic")


def _import_operator(fmt: str) -> Any:
    if fmt == "obj":
        return bpy.ops.wm.obj_import
    if fmt == "fbx":
        return bpy.ops.import_scene.fbx
    if fmt == "gltf":
        return bpy.ops.import_scene.gltf
    if fmt == "usd":
        return bpy.ops.wm.usd_import
    if fmt == "alembic":
        return bpy.ops.wm.alembic_import
    return bpy.ops.wm.stl_import


def _export_operator(fmt: str) -> Any:
    if fmt == "obj":
        return bpy.ops.wm.obj_export
    if fmt == "fbx":
        return bpy.ops.export_scene.fbx
    if fmt == "gltf":
        return bpy.ops.export_scene.gltf
    if fmt == "usd":
        return bpy.ops.wm.usd_export
    if fmt == "alembic":
        return bpy.ops.wm.alembic_export
    return bpy.ops.wm.stl_export


def _supported_kwargs(operator: Any, kwargs: dict) -> dict:
    """Drop keywords the installed Blender does not declare (version drift)."""
    try:
        allowed = set(operator.get_rna_type().properties.keys())
    except (AttributeError, RuntimeError):
        return kwargs
    return {key: value for key, value in kwargs.items() if key in allowed}


def _rotation_matrix(obj: Any) -> Any:
    mode = getattr(obj, "rotation_mode", "XYZ")
    if mode == "QUATERNION":
        return obj.rotation_quaternion.to_matrix().to_4x4()
    if mode == "AXIS_ANGLE":
        angle = obj.rotation_axis_angle[0]
        axis = Vector(obj.rotation_axis_angle[1:4])
        return Quaternion(axis, angle).to_matrix().to_4x4()
    return obj.rotation_euler.to_matrix().to_4x4()


def _bake_import_transform(names: list[str]) -> tuple[list[str], list[dict]]:
    """Fold imported rotation/scale into the vertices, keeping location.

    OBJ/FBX importers answer a Y-up file with a +90 degree object rotation.
    Leaving it on the object makes every later mesh computation run in a
    tilted frame, so bake rotation+scale into the mesh data and leave the
    object's origin where the file put it.
    """
    applied: list[str] = []
    skipped: list[dict] = []
    identity = Matrix.Identity(4)
    for name in names:
        obj = bpy.data.objects.get(name)
        if obj is None:
            continue
        if obj.type != "MESH" or obj.data is None:
            skipped.append({"name": name, "reason": f"{obj.type} carries no mesh data"})
            continue
        if getattr(obj.data, "shape_keys", None) is not None:
            skipped.append({"name": name, "reason": "shape keys"})
            continue
        basis = _rotation_matrix(obj) @ Matrix.Diagonal(Vector(obj.scale).to_4d())
        if max(abs(basis[row][col] - identity[row][col])
               for row in range(4) for col in range(4)) < 1e-9:
            continue
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        obj.data.transform(basis)
        obj.data.update()
        mode = getattr(obj, "rotation_mode", "XYZ")
        if mode == "QUATERNION":
            obj.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        elif mode == "AXIS_ANGLE":
            obj.rotation_axis_angle = (0.0, 0.0, 1.0, 0.0)
        obj.rotation_euler = (0.0, 0.0, 0.0)
        obj.scale = (1.0, 1.0, 1.0)
        applied.append(name)
    return applied, skipped


def _file_size(path: str) -> int | None:
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def _io_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    path = props["path"]
    fmt = str(props.get("format", "obj"))
    if fmt not in IO_FORMATS:
        raise CommandError("E_BAD_ARGS", f"unsupported format {fmt!r}; use {list(IO_FORMATS)}")
    if verb == "export":
        operator = _export_operator(fmt)
        kwargs = {"filepath": path}
        options = props.get("options")
        if isinstance(options, dict):
            kwargs.update(options)
        selected = props.get("objects")
        if selected:
            for candidate in bpy.context.view_layer.objects:
                candidate.select_set(False)
            for name in selected:
                target_obj = bpy.data.objects.get(name)
                if target_obj is None:
                    raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
                target_obj.select_set(True)
            kwargs["use_selection"] = True
        operator(**_supported_kwargs(operator, kwargs))
        size = _file_size(path)
        result = {"exported": path, "format": fmt, "bytes": size}
        if isinstance(options, dict):
            result["options"] = sorted(options.keys())
        if selected:
            result["objects"] = list(selected)
        return result
    if verb == "import":
        axis = plan.import_axis_kwargs(fmt, props)
        before = set(bpy.data.objects.keys())
        operator = _import_operator(fmt)
        kwargs = {"filepath": path, **axis}
        options = props.get("options")
        if isinstance(options, dict):
            kwargs.update(options)
        operator(**_supported_kwargs(operator, kwargs))
        names = [name for name in bpy.data.objects.keys() if name not in before]
        applied: list[str] = []
        skipped: list[dict] = []
        if props.get("apply_rotation", True):
            applied, skipped = _bake_import_transform(names)
        return {"imported": path, "format": fmt, "objects": names, "axis": axis or None,
                "rotation_applied": applied, "skipped": skipped}
    raise CommandError("E_BAD_ARGS", f"unsupported io verb {verb!r}")

# ----------------------------------------------------------------- collection


def _collection_get(name: str) -> Any:
    collection = bpy.data.collections.get(name)
    if collection is None:
        raise CommandError("E_NOT_FOUND", f"no collection named {name!r}")
    return collection


def _collection_parent(collection: Any) -> str | None:
    for candidate in bpy.data.collections:
        for child in candidate.children:
            if child == collection:
                return candidate.name
    return None


def _collection_descendants(collection: Any):
    for child in collection.children:
        yield child
        yield from _collection_descendants(child)


def _collection_summary(collection: Any) -> dict:
    return {
        "name": collection.name,
        "parent": _collection_parent(collection),
        "objects": len(collection.objects),
        "children": [child.name for child in collection.children],
        "hide_viewport": bool(collection.hide_viewport),
        "hide_render": bool(collection.hide_render),
    }


def _collection_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "list":
        return {"collections": [_collection_summary(collection) for collection in bpy.data.collections],
                "scene": bpy.context.scene.collection.name}
    if verb == "create":
        if not target:
            raise CommandError("E_BAD_ARGS", "collection create needs a name")
        if bpy.data.collections.get(target) is not None:
            raise CommandError("E_CONFLICT", f"a collection named {target!r} already exists")
        parent_name = str(props.get("parent", ""))
        parent = _collection_get(parent_name) if parent_name else bpy.context.scene.collection
        collection = bpy.data.collections.new(target)
        parent.children.link(collection)
        return {"created": collection.name, "parent": parent.name, "objects": 0}
    collection = _collection_get(target)
    if verb in ("assign", "unlink", "move"):
        names = plan.object_names(props)
        linked: list[str] = []
        unlinked: list[str] = []
        moved: list[str] = []
        skipped: list[str] = []
        for name in names:
            item = _object(name)
            if verb == "move":
                if item.name not in collection.objects:
                    collection.objects.link(item)
                for other in list(item.users_collection):
                    if other != collection:
                        other.objects.unlink(item)
                moved.append(name)
                continue
            if item.name in collection.objects:
                if verb == "unlink":
                    collection.objects.unlink(item)
                    unlinked.append(name)
                else:
                    skipped.append(name)
                continue
            if verb == "assign":
                collection.objects.link(item)
                linked.append(name)
            else:
                skipped.append(name)
        return {"collection": collection.name, "linked": linked, "unlinked": unlinked,
                "moved": moved, "skipped": skipped, "objects": len(collection.objects)}
    if verb == "set_visible":
        applied: dict[str, bool] = {}
        if "viewport" in props:
            collection.hide_viewport = not props["viewport"]
            applied["viewport"] = bool(props["viewport"])
        if "render" in props:
            collection.hide_render = not props["render"]
            applied["render"] = bool(props["render"])
        if not applied:
            raise CommandError("E_BAD_ARGS", "set_visible needs viewport and/or render")
        touched = [collection.name]
        if props.get("children"):
            for child in _collection_descendants(collection):
                if "viewport" in applied:
                    child.hide_viewport = collection.hide_viewport
                if "render" in applied:
                    child.hide_render = collection.hide_render
                touched.append(child.name)
        return {"collection": collection.name, "applied": applied, "touched": touched}
    if verb == "delete":
        kept = [item.name for item in collection.objects]
        if kept and not props.get("force"):
            raise CommandError("E_CONFLICT",
                               f"collection {collection.name!r} still holds {len(kept)} objects; "
                               "pass force=true")
        removed = collection.name
        bpy.data.collections.remove(collection)
        return {"removed": removed, "objects_kept": kept}
    raise CommandError("E_BAD_ARGS", f"unsupported collection verb {verb!r}")


# ----------------------------------------------------------------------- file


def _check_directory(path: str) -> None:
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        raise CommandError("E_BAD_ARGS", f"directory does not exist: {directory}")


def _new_file(empty: bool) -> None:
    try:
        bpy.ops.wm.read_homefile(use_empty=empty, load_ui=False)
    except BaseException:  # noqa: BLE001 - the socket may be gone by design
        pass


def _schedule_new_file(empty: bool, discard_unsaved: bool) -> bool:
    """Reload as a new file *after* the response leaves the socket.

    read_homefile reloads prefs and scripts, which stops and restarts this
    add-on (and its server); deferring keeps the reply from being lost.
    """
    from bkit import session

    dirty = session.is_dirty()
    plan.require_discard_unsaved(dirty, discard_unsaved)
    filepath, scene = bpy.data.filepath, bpy.context.scene

    def reload_if_unchanged():
        if (bpy.data.filepath == filepath and bpy.context.scene == scene
                and session.is_dirty() == dirty):
            _new_file(empty)

    return session.begin_reload(reload_if_unchanged)


def _schedule_quit() -> bool:
    """Quit *after* the response leaves the socket."""
    def quit_after_reply():
        bpy.ops.wm.quit_blender()
        return None

    timers = bpy.app.timers
    timers.register(quit_after_reply, first_interval=0.15)
    return timers.is_registered(quit_after_reply)


def _file_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "quit":
        from bkit import session

        dirty = session.is_dirty()
        plan.require_discard_unsaved(dirty, bool(props.get("discard_unsaved", False)))
        scheduled = _schedule_quit()
        if not scheduled:
            raise CommandError("E_CONFLICT", "could not schedule quit")
        return {"quit_scheduled": scheduled, "dirty": dirty,
                "note": "Blender quits right after this response"}
    if verb == "save":
        path = bpy.data.filepath
        if not path:
            raise CommandError("E_BAD_ARGS", "this .blend has no path yet; use file.save_as")
        path = plan.absolute_path(path, "path")
        if "path" in props:
            requested = plan.absolute_path(props["path"], "path")
            if os.path.normcase(os.path.realpath(requested)) != os.path.normcase(os.path.realpath(path)):
                raise CommandError("E_CONFLICT", "file.save only writes the active file; use file.save_as for another path")
        _check_directory(path)
        before = bpy.data.filepath
        existed = os.path.exists(path)
        result = bpy.ops.wm.save_mainfile(filepath=path)
        if "FINISHED" not in result:
            raise CommandError("E_OPERATOR", f"save failed for {path!r}: {result}")
        return {"saved": path, "bytes": _file_size(path), "existed": existed,
                "previous": before or None}
    if verb == "save_as":
        path = plan.absolute_path(props.get("path"), "path")
        _check_directory(path)
        existed = os.path.exists(path)
        copy = bool(props.get("copy", False))
        if existed and not props.get("overwrite"):
            raise CommandError("E_CONFLICT", f"{path} exists; pass overwrite=true")
        before = bpy.data.filepath
        result = bpy.ops.wm.save_as_mainfile(filepath=path, copy=copy,
                                             relative_remap=bool(props.get("relative", True)))
        if "FINISHED" not in result:
            raise CommandError("E_OPERATOR", f"save_as failed for {path!r}: {result}")
        return {"saved": path, "bytes": _file_size(path), "existed": existed,
                "copy": copy, "previous": before or None}
    if verb == "new":
        empty = bool(props.get("empty", True))
        scheduled = _schedule_new_file(empty, props.get("discard_unsaved", False))
        if not scheduled:
            raise CommandError("E_CONFLICT", "could not schedule a file reload")
        return {"reload_scheduled": scheduled, "empty": empty,
                "note": "the file reloads right after this response; the bridge reconnects in about a second"}
    raise CommandError("E_BAD_ARGS", f"unsupported file verb {verb!r}")


# ------------------------------------------------------------------ animation


def _channelbag(obj: Any) -> Any:
    """Blender 5.x stores curves on layer strips; 4.x used action.fcurves."""
    animated = obj.animation_data
    if animated is None or animated.action is None:
        return None
    action = animated.action
    layers = getattr(action, "layers", None)
    if layers:
        for layer in layers:
            for strip in getattr(layer, "strips", []):
                for bag in getattr(strip, "channelbags", []):
                    return bag
        return None
    return action  # 4.x fallback: action itself exposes fcurves


INTERPOLATIONS = ("CONSTANT", "LINEAR", "BEZIER", "SINE", "QUAD", "CUBIC",
                  "QUART", "QUINT", "EXPO", "CIRC", "BACK", "BOUNCE", "ELASTIC")


def _animation_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "keyframe" and "interpolation" in props:
        mode = str(props["interpolation"]).upper()
        if mode not in INTERPOLATIONS:
            raise CommandError("E_BAD_ARGS",
                               f"interpolation must be one of {list(INTERPOLATIONS)}, not {mode!r}")
    if verb in ("action_create", "action_assign"):
        if not isinstance(props.get("name"), str) or not props["name"]:
            raise CommandError("E_BAD_ARGS", f"{verb} needs a name")
    if verb in ("driver_add", "driver_remove"):
        if not isinstance(props.get("data_path"), str) or not props["data_path"]:
            raise CommandError("E_BAD_ARGS", f"{verb} needs a data_path")


def _animation_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "keyframe":
        path = props["data_path"]
        frame = props["frame"]
        if "value" in props:
            setattr(obj, path, props["value"])
        obj.keyframe_insert(data_path=path, frame=frame)
        mode = None
        if "interpolation" in props:
            mode = str(props["interpolation"]).upper()
            bag = _channelbag(obj)
            for curve in getattr(bag, "fcurves", []) if bag is not None else []:
                if curve.data_path != path:
                    continue
                for point in curve.keyframe_points:
                    if abs(point.co[0] - float(frame)) < 0.5:
                        point.interpolation = mode
        result = {"keyframed": path, "frame": frame}
        if mode is not None:
            result["interpolation"] = mode
        return result
    if verb == "clear":
        obj.animation_data_clear()
        return {"cleared": True}
    if verb == "action_list":
        return {"actions": [action.name for action in bpy.data.actions]}
    if verb == "action_create":
        name = str(props["name"])
        if bpy.data.actions.get(name) is not None:
            raise CommandError("E_CONFLICT", f"an action named {name!r} already exists")
        action = bpy.data.actions.new(name)
        animated = obj.animation_data or obj.animation_data_create()
        animated.action = action
        return {"object": obj.name, "action": action.name, "created": True}
    if verb == "action_assign":
        name = str(props["name"])
        action = bpy.data.actions.get(name)
        if action is None:
            raise CommandError("E_NOT_FOUND", f"no action named {name!r}")
        animated = obj.animation_data or obj.animation_data_create()
        animated.action = action
        return {"object": obj.name, "action": action.name}
    if verb == "driver_add":
        path = props["data_path"]
        index = int(props.get("index", 0))
        expression = str(props.get("expression", ""))
        try:
            curve = obj.driver_add(path, index)
        except (TypeError, RuntimeError) as exc:
            raise CommandError("E_BAD_ARGS", f"cannot add driver to {path!r}: {exc}") from exc
        curve.driver.expression = expression
        return {"object": obj.name, "data_path": path, "index": index,
                "expression": expression}
    if verb == "driver_remove":
        path = props["data_path"]
        index = int(props.get("index", 0))
        try:
            obj.driver_remove(path, index)
        except (TypeError, RuntimeError) as exc:
            raise CommandError("E_NOT_FOUND", f"no driver at {path!r}: {exc}") from exc
        return {"object": obj.name, "data_path": path, "index": index, "removed": True}
    if verb == "driver_list":
        animated = obj.animation_data
        drivers = []
        if animated is not None:
            for curve in getattr(animated, "drivers", []):
                drivers.append({"data_path": curve.data_path, "index": curve.array_index,
                                "expression": curve.driver.expression})
        return {"object": obj.name, "drivers": drivers}
    bag = _channelbag(obj)
    if bag is None:
        if verb == "list":
            return {"channels": []}
        if verb == "loop_check":
            return {"object": obj.name, "loop": False, "channels": []}
        raise CommandError("E_NOT_FOUND", f"{target!r} has no animation data")
    fcurves = getattr(bag, "fcurves", [])
    if verb == "list":
        wanted = props.get("data_path")
        channels = []
        for curve in fcurves:
            if wanted and curve.data_path != wanted:
                continue
            channels.append({
                "path": curve.data_path,
                "index": curve.array_index,
                "frames": [round(point.co[0], 3) for point in curve.keyframe_points],
                "interpolations": [getattr(point, "interpolation", "BEZIER")
                                   for point in curve.keyframe_points],
            })
        return {"channels": channels}
    if verb == "loop_check":
        wanted = props.get("data_path")
        channels = []
        loop = True
        for curve in fcurves:
            if wanted and curve.data_path != wanted:
                continue
            points = sorted(curve.keyframe_points, key=lambda point: point.co[0])
            if len(points) < 2:
                continue
            first = points[0].co[1]
            last = points[-1].co[1]
            same = abs(first - last) <= 1e-4
            loop = loop and same
            channels.append({"path": curve.data_path, "index": curve.array_index,
                             "first": round(first, 4), "last": round(last, 4),
                             "loop": same})
        return {"object": obj.name, "loop": loop, "channels": channels}
    if verb == "delete":
        path = props["data_path"]
        frame = float(props["frame"])
        removed = 0
        for curve in fcurves:
            if curve.data_path != path:
                continue
            for point in list(curve.keyframe_points):
                if abs(point.co[0] - frame) < 0.5:
                    curve.keyframe_points.remove(point)
                    removed += 1
        if removed == 0:
            raise CommandError("E_NOT_FOUND", f"no keyframe at frame {frame} for {path!r}")
        return {"removed": removed, "path": path, "frame": frame}
    raise CommandError("E_BAD_ARGS", f"unsupported animation verb {verb!r}")

# ----------------------------------------------------------------------- node


def _node_tree_of(target: str) -> Any:
    material = bpy.data.materials.get(target)
    if material is None:
        raise CommandError("E_NOT_FOUND", f"no material named {target!r}")
    if not material.use_nodes or material.node_tree is None:
        raise CommandError("E_BAD_ARGS", f"material {target!r} has no node tree")
    return material.node_tree


NODE_NAME_ALIASES = {
    "principled bsdf": "BSDF_PRINCIPLED",
    "principled": "BSDF_PRINCIPLED",
    "material output": "OUTPUT_MATERIAL",
    "output": "OUTPUT_MATERIAL",
}


def _node_locate(tree: Any, props: dict) -> Any:
    """Find a node by exact name, a common alias, or an explicit node_type."""
    name = props.get("name", "")
    if name:
        node = tree.nodes.get(name)
        if node is not None:
            return node
        alias = NODE_NAME_ALIASES.get(str(name).strip().lower())
        if alias:
            matches = [candidate for candidate in tree.nodes if candidate.type == alias]
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                raise CommandError("E_BAD_ARGS",
                                   f"{len(matches)} {alias} nodes; pass the exact name")
    kind = props.get("node_type", "")
    if kind:
        matches = [candidate for candidate in tree.nodes if candidate.type == kind]
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise CommandError("E_NOT_FOUND", f"no node of type {kind!r}")
        raise CommandError("E_BAD_ARGS", f"{len(matches)} nodes of type {kind!r}; pass the exact name")
    available = ", ".join(sorted(node.name for node in tree.nodes)) or "none"
    raise CommandError("E_NOT_FOUND", f"no node named {name!r}; nodes: {available}")


def _node_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    tree = _node_tree_of(target)
    if verb == "list":
        return {"nodes": [{"name": node.name, "type": node.type} for node in tree.nodes]}
    if verb == "add":
        kind = props["type"]
        node = tree.nodes.new(kind)
        if "name" in props:
            node.name = props["name"]
        if "location" in props:
            node.location = props["location"][:2]
        return {"name": node.name, "type": node.type}
    if verb == "link":
        def _locate(name_key: str, type_key: str) -> Any:
            node = tree.nodes.get(props.get(name_key, ""))
            if node is not None:
                return node
            kind = props.get(type_key, "")
            if kind:
                for candidate in tree.nodes:
                    if candidate.type == kind:
                        return candidate
            raise CommandError("E_NOT_FOUND",
                               f"no node named {props.get(name_key)!r} and none of type {kind!r}")
        from_node = _locate("from_node", "from_node_type")
        to_node = _locate("to_node", "to_node_type")
        from_socket = from_node.outputs.get(props["from_socket"])
        to_socket = to_node.inputs.get(props["to_socket"])
        if from_socket is None:
            raise CommandError("E_BAD_ARGS", f"node {from_node.name!r} has no output {props['from_socket']!r}")
        if to_socket is None:
            raise CommandError("E_BAD_ARGS", f"node {to_node.name!r} has no input {props['to_socket']!r}")
        tree.links.new(from_socket, to_socket)
        return {"linked": [from_node.name, props["from_socket"], to_node.name, props["to_socket"]]}
    node = _node_locate(tree, props)
    if verb == "remove":
        removed = node.name
        tree.nodes.remove(node)
        return {"removed": removed}
    if verb == "set":
        applied = []
        for key, value in props.items():
            if key in ("name", "node_type"):
                continue
            socket = node.inputs.get(key)
            if socket is not None:
                socket.default_value = value
                applied.append(key)
            elif hasattr(node, key):
                setattr(node, key, value)
                applied.append(key)
            else:
                raise CommandError("E_BAD_ARGS", f"node {node.name!r} has no input or property {key!r}")
        return {"name": node.name, "set": applied}
    raise CommandError("E_BAD_ARGS", f"unsupported node verb {verb!r}")

# ---------------------------------------------------------------------- light


def _light_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        kind = str(props.get("type", "POINT"))
        data = bpy.data.lights.new(target, kind)
        if "energy" in props:
            data.energy = float(props["energy"])
        if "color" in props:
            data.color = tuple(props["color"])
        created = bpy.data.objects.new(target, data)
        if "location" in props:
            created.location = props["location"]
        bpy.context.scene.collection.objects.link(created)
        return {"created": created.name, "type": kind}
    if obj.type != "LIGHT":
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a LIGHT")
    if verb == "set":
        applied = _set_props(obj.data, dict(props), set())
        return {"name": obj.name, "set": applied}
    if verb == "remove":
        bpy.data.objects.remove(obj, do_unlink=True)
        return {"removed": target}
    raise CommandError("E_BAD_ARGS", f"unsupported light verb {verb!r}")


# --------------------------------------------------------------------- camera


def _camera_settings(data: Any, props: dict, applied: list[str]) -> None:
    if "lens" in props:
        data.lens = float(props["lens"])
        applied.append("lens")
    if "sensor_width" in props:
        data.sensor_width = float(props["sensor_width"])
        applied.append("sensor_width")
    if "sensor_fit" in props:
        fit = str(props["sensor_fit"]).upper()
        if fit not in ("AUTO", "HORIZONTAL", "VERTICAL"):
            raise CommandError("E_BAD_ARGS",
                               f"sensor_fit must be AUTO, HORIZONTAL or VERTICAL, not {fit!r}")
        data.sensor_fit = fit
        applied.append("sensor_fit")
    for key in ("shift_x", "shift_y"):
        if key in props:
            setattr(data, key, float(props[key]))
            applied.append(key)
    dof = getattr(data, "dof", None)
    for key in ("dof", "focus_distance", "aperture_fstop"):
        if key in props and dof is None:
            raise CommandError("E_UNSUPPORTED", "this camera has no depth of field settings")
    if "dof" in props:
        dof.use_dof = bool(props["dof"])
        applied.append("dof")
    for key in ("focus_distance", "aperture_fstop"):
        if key in props:
            setattr(dof, key, float(props[key]))
            applied.append(key)


def _camera_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        data = bpy.data.cameras.new(target)
        applied = []
        _camera_settings(data, props, applied)
        created = bpy.data.objects.new(target, data)
        if "location" in props:
            created.location = props["location"]
        if "rotation" in props:
            created.rotation_euler = props["rotation"]
        bpy.context.scene.collection.objects.link(created)
        return {"created": created.name, "lens": data.lens, "set": applied}
    if obj.type != "CAMERA":
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a CAMERA")
    if verb == "set":
        applied = []
        _camera_settings(obj.data, props, applied)
        for key in ("location", "rotation_euler"):
            if key in props:
                setattr(obj, key, props[key])
                applied.append(key)
        if "active" in props and props["active"]:
            bpy.context.scene.camera = obj
            applied.append("active")
        return {"name": obj.name, "set": applied}
    if verb == "remove":
        bpy.data.objects.remove(obj, do_unlink=True)
        return {"removed": target}
    raise CommandError("E_BAD_ARGS", f"unsupported camera verb {verb!r}")


# ---------------------------------------------------------------------- world


def _world_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        if bpy.data.worlds.get(target) is not None:
            raise CommandError("E_CONFLICT", f"a world named {target!r} already exists")
        world = bpy.data.worlds.new(target)
        world.use_nodes = True
        bpy.context.scene.world = world
        return {"created": world.name, "active": True}
    world = bpy.data.worlds.get(target)
    if world is None:
        raise CommandError("E_NOT_FOUND", f"no world named {target!r}")
    if verb == "set":
        applied = []
        if "color" in props:
            world.color = tuple(props["color"])
            applied.append("color")
            if world.use_nodes and world.node_tree:
                for node in world.node_tree.nodes:
                    if node.type == "BACKGROUND":
                        node.inputs["Color"].default_value = tuple(props["color"]) + (1.0,)
                        break
        if "strength" in props and world.use_nodes and world.node_tree:
            for node in world.node_tree.nodes:
                if node.type == "BACKGROUND":
                    node.inputs["Strength"].default_value = float(props["strength"])
                    break
            applied.append("strength")
        if "hdri" in props:
            raw = str(props["hdri"])
            path = os.path.abspath(os.path.expanduser(raw))
            if not os.path.isfile(path):
                raise CommandError("E_NOT_FOUND", f"no image file at {path!r}")
            tree = getattr(world, "node_tree", None)
            if tree is None:
                raise CommandError("E_BAD_ARGS", f"world {world.name!r} has no node tree")
            background = next((node for node in tree.nodes if node.type == "BACKGROUND"), None)
            if background is None:
                raise CommandError("E_NOT_FOUND", "world has no Background node")
            try:
                image = bpy.data.images.load(path, check_existing=True)
            except RuntimeError as exc:
                raise CommandError("E_NOT_FOUND", f"cannot load {path!r}: {exc}") from exc
            env = next((node for node in tree.nodes if node.type == "TEX_ENVIRONMENT"), None)
            if env is None:
                env = tree.nodes.new("ShaderNodeTexEnvironment")
                env.name = "bkit_hdri"
            env.image = image
            tree.links.new(env.outputs["Color"], background.inputs["Color"])
            applied.append("hdri")
        return {"name": world.name, "set": applied}
    if verb == "activate":
        bpy.context.scene.world = world
        return {"active": world.name}
    if verb == "remove":
        if bpy.context.scene.world is world:
            bpy.context.scene.world = None
        bpy.data.worlds.remove(world)
        return {"removed": target}
    raise CommandError("E_BAD_ARGS", f"unsupported world verb {verb!r}")


# ---------------------------------------------------------------------- scene


SCENE_RENDER_PROPS = {
    "engine": Str,
    "resolution_x": Int,
    "resolution_y": Int,
    "resolution_percentage": Int,
    "samples": Int,
    "filepath": Str,
    "random_colors": Bool,
    "view_transform": Str,
    "look": Str,
    "exposure": Float,
    "gamma": Float,
    "file_format": Str,
}


def _scene_random_colors(scene: Any, enabled: bool) -> dict:
    """Viewport colours: Display > Shading > Color = Object.

    The colours live on each object (obj.color), so enabling writes one per
    object; disabling only switches shading back to MATERIAL and keeps the
    stored colours for the next switch back.
    """
    shading = getattr(getattr(scene, "display", None), "shading", None)
    if shading is None or not hasattr(shading, "color_type"):
        raise CommandError("E_UNSUPPORTED",
                           "this scene has no display.shading.color_type")
    objects = list(scene.objects)
    if enabled:
        rng = random.Random()
        for obj in objects:
            obj.color = (rng.uniform(0.2, 1.0), rng.uniform(0.2, 1.0),
                         rng.uniform(0.2, 1.0), 1.0)
    shading.color_type = "OBJECT" if enabled else "MATERIAL"
    return {"random_colors": enabled, "objects": len(objects),
            "color_type": shading.color_type}


def _scene_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "list":
        return {
            "scenes": [
                {"name": scene.name,
                 "objects": len(scene.objects),
                 "engine": scene.render.engine,
                 "camera": scene.camera.name if scene.camera else None,
                 "active": scene == bpy.context.scene}
                for scene in bpy.data.scenes
            ],
            "active": bpy.context.scene.name,
        }
    if verb == "create":
        if not target:
            raise CommandError("E_BAD_ARGS", "scene create needs a name")
        if bpy.data.scenes.get(target) is not None:
            raise CommandError("E_CONFLICT", f"a scene named {target!r} already exists")
        created = bpy.data.scenes.new(target)
        window = getattr(bpy.context, "window", None)
        active = False
        if props.get("activate", True) and window is not None:
            window.scene = created
            active = True
        return {"created": created.name, "active": active, "objects": 0}
    if verb == "delete":
        doomed = bpy.data.scenes.get(target) if target else None
        if doomed is None:
            raise CommandError("E_NOT_FOUND", f"no scene named {target!r}")
        if len(bpy.data.scenes) <= 1:
            raise CommandError("E_CONFLICT", "cannot remove the last scene")
        if doomed == bpy.context.scene:
            if not props.get("force"):
                raise CommandError("E_CONFLICT",
                                   "refusing to remove the active scene; pass force=true")
            window = getattr(bpy.context, "window", None)
            if window is not None:
                for other in bpy.data.scenes:
                    if other != doomed:
                        window.scene = other
                        break
        removed = doomed.name
        bpy.data.scenes.remove(doomed)
        return {"removed": removed}
    scene = bpy.data.scenes.get(target) if target else bpy.context.scene
    if scene is None:
        raise CommandError("E_NOT_FOUND", f"no scene named {target!r}")
    if verb == "cursor":
        given = [key for key in ("location", "rotation") if key in props]
        if not given:
            raise CommandError("E_BAD_ARGS", "cursor needs location and/or rotation")
        for key in given:
            # _vec3 already guarantees three floats; NaN/inf are still not a
            # cursor position a later verb could use, so reject them here.
            if not all(math.isfinite(value) for value in props[key]):
                raise CommandError("E_BAD_ARGS",
                                   f"cursor {key} must be three finite numbers")
        if "location" in props:
            scene.cursor.location = props["location"]
        if "rotation" in props:
            scene.cursor.rotation_euler = props["rotation"]
        return {"scene": scene.name,
                "location": [float(value) for value in scene.cursor.location],
                "rotation": [float(value) for value in scene.cursor.rotation_euler]}
    if verb == "set":
        before = {
            "engine": scene.render.engine,
            "resolution": [scene.render.resolution_x, scene.render.resolution_y],
            "samples": getattr(scene.eevee, "taa_render_samples", None),
        }
        for key in ("engine", "resolution_x", "resolution_y", "resolution_percentage", "filepath"):
            if key in props:
                setattr(scene.render, key, props[key])
        if "samples" in props:
            scene.eevee.taa_render_samples = int(props["samples"])
        view = getattr(scene, "view_settings", None)
        if view is not None:
            for key in ("view_transform", "look"):
                if key in props:
                    setattr(view, key, props[key])
            for key in ("exposure", "gamma"):
                if key in props:
                    setattr(view, key, float(props[key]))
        if "file_format" in props:
            scene.render.image_settings.file_format = str(props["file_format"])
        after = {
            "engine": scene.render.engine,
            "resolution": [scene.render.resolution_x, scene.render.resolution_y],
            "samples": getattr(scene.eevee, "taa_render_samples", None),
        }
        result = {"scene": scene.name, "before": before, "after": after}
        if "random_colors" in props:
            result.update(_scene_random_colors(scene, props["random_colors"]))
        return result
    raise CommandError("E_BAD_ARGS", f"unsupported scene verb {verb!r}")

# ------------------------------------------------------------------------ vse

VSE_ADD_VERBS = {"add_movie": "new_movie", "add_image": "new_image", "add_sound": "new_sound"}

# Blender's strip uses blend_alpha; frame_final_* are read-only projections.
VSE_STRIP_ALIASES = {
    "opacity": "blend_alpha",
    "frame_final_start": "frame_start",
    "frame_final_end": "frame_end",
}


def _vse_editor(create: bool = False) -> Any:
    scene = bpy.context.scene
    editor = getattr(scene, "sequence_editor", None)
    if editor is None and create:
        editor = scene.sequence_editor_create()
    if editor is None:
        raise CommandError("E_NOT_FOUND",
                           "scene has no sequence editor; run vse.create_editor first")
    return editor


def _vse_strips(editor: Any) -> Any:
    """5.x renamed SequenceEditor.sequences to strips; 4.x only has sequences."""
    strips = getattr(editor, "strips", None)
    if strips is None:
        strips = getattr(editor, "sequences", None)
    if strips is None:
        raise CommandError("E_UNSUPPORTED",
                           "SequenceEditor exposes neither strips (5.x) nor sequences (4.x)")
    return strips


def _vse_find(editor: Any, name: str) -> Any:
    for strip in _vse_strips(editor):
        if strip.name == name:
            return strip
    raise CommandError("E_NOT_FOUND", f"no VSE strip named {name!r}")


def _vse_summary(strip: Any) -> dict:
    return {
        "name": strip.name,
        "type": strip.type,
        "channel": strip.channel,
        "frame_start": strip.frame_start,
        "frame_final_start": strip.frame_final_start,
        "frame_final_end": strip.frame_final_end,
        "mute": bool(getattr(strip, "mute", False)),
        "path": getattr(strip, "filepath", "") or None,
    }


def _vse_path(props: dict) -> str:
    path = props.get("path")
    if not isinstance(path, str) or not path.strip():
        raise CommandError("E_BAD_ARGS", "path is required for this strip")
    resolved = plan.absolute_path(path, "path")
    if not os.path.exists(resolved):
        raise CommandError("E_NOT_FOUND", f"media file does not exist: {resolved}")
    return resolved


def _vse_new_strip(editor: Any, verb: str, props: dict) -> Any:
    strips = _vse_strips(editor)
    path = _vse_path(props)
    name = str(props.get("name") or os.path.splitext(os.path.basename(path))[0])
    channel = plan.vse_channel(props.get("channel", 1))
    frame_start = plan.vse_frame(props.get("frame_start", 1))
    creator = VSE_ADD_VERBS[verb]
    new = getattr(strips, creator, None)
    if new is None:
        raise CommandError("E_UNSUPPORTED", f"this Blender has no strips.{creator}")
    try:
        return new(name=name, filepath=path, channel=channel, frame_start=frame_start)
    except TypeError:
        return new(name, path, channel, frame_start)


def _vse_new_effect(editor: Any, props: dict) -> Any:
    kind = str(props.get("type", "")).strip().upper()
    if not kind:
        raise CommandError("E_BAD_ARGS", "add_effect needs a type (COLOR, TEXT, CROSS, ADD, ...)")
    strips = _vse_strips(editor)
    new = getattr(strips, "new_effect", None)
    if new is None:
        raise CommandError("E_UNSUPPORTED", "this Blender has no strips.new_effect")
    name = str(props.get("name") or kind.title())
    channel = plan.vse_channel(props.get("channel", 1))
    frame_start = plan.vse_frame(props.get("frame_start", 1))
    length = plan.vse_length(props.get("length", 10))
    # 5.x takes length, 4.x took frame_end.
    try:
        return new(name=name, type=kind, channel=channel, frame_start=frame_start, length=length)
    except TypeError:
        return new(name=name, type=kind, channel=channel, frame_start=frame_start,
                   frame_end=frame_start + length - 1)


def _vse_set_prop(strip: Any, key: str, value: Any) -> None:
    if not hasattr(strip, key):
        raise CommandError("E_BAD_ARGS", f"{strip.type} strip has no property {key!r}")
    try:
        setattr(strip, key, value)
    except (AttributeError, TypeError, RuntimeError, ValueError) as exc:
        raise CommandError("E_BAD_ARGS", f"cannot set strip.{key}: {exc}") from exc


def _vse_split(strip: Any, frame: int) -> dict:
    # The split operator only exists for the sequencer editor; there is no
    # data-level equivalent, so this is the one GUI-bound VSE verb.
    window = _ui_window()
    area = _ui_area(window, "SEQUENCE_EDITOR")
    scene = bpy.context.scene
    previous_frame = scene.frame_current
    try:
        strip.select = True
        scene.frame_current = frame
        override = {"window": window, "screen": window.screen, "area": area,
                    "scene": scene}
        regions = list(getattr(area, "regions", []) or [])
        if regions:
            override["region"] = regions[0]
        with bpy.context.temp_override(**override):
            bpy.ops.sequencer.split(frame=frame, type="SOFT")
    except Exception as exc:  # noqa: BLE001 - poll/context failures are reported
        raise CommandError("E_FORBIDDEN", f"sequencer.split failed: {exc}") from exc
    finally:
        scene.frame_current = previous_frame
    return {"name": strip.name, "frame": frame,
            "strips": [_vse_summary(item) for item in _vse_strips(_vse_editor())]}


def _vse_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create_editor":
        scene = bpy.context.scene
        editor = getattr(scene, "sequence_editor", None)
        created = editor is None
        editor = _vse_editor(create=True)
        strips = _vse_strips(editor)
        return {"created": created, "api": "strips" if hasattr(editor, "strips") else "sequences",
                "strips": len(strips), "scene": scene.name}
    if verb == "list":
        editor = _vse_editor()
        strips = _vse_strips(editor)
        return {"strips": [_vse_summary(strip) for strip in strips],
                "api": "strips" if hasattr(editor, "strips") else "sequences"}
    if verb == "set_render":
        return _vse_set_render(props)
    editor = _vse_editor()
    if verb in VSE_ADD_VERBS:
        strip = _vse_new_strip(editor, verb, props)
        return {"created": strip.name, "strip": _vse_summary(strip)}
    if verb == "add_effect":
        strip = _vse_new_effect(editor, props)
        return {"created": strip.name, "strip": _vse_summary(strip),
                "note": "effect inputs come from the strips on the channels above it"}
    name = str(props.get("name") or target or "")
    if not name:
        raise CommandError("E_BAD_ARGS", "name (or target) must name a strip")
    strip = _vse_find(editor, name)
    if verb == "set":
        normalized: dict = {}
        notes: list[str] = []
        for key, value in props.items():
            if key == "name":
                continue
            mapped = VSE_STRIP_ALIASES.get(key, key)
            if mapped != key:
                notes.append(f"{key} -> {mapped}")
            normalized[mapped] = value
        applied = _set_props(strip, normalized, set())
        return {"name": strip.name, "set": applied, "normalized": notes,
                "after": _vse_summary(strip)}
    if verb == "trim":
        start, end = plan.vse_trim(props)
        before = _vse_summary(strip)
        if start is not None:
            _vse_set_prop(strip, "frame_start", start)
        if end is not None:
            _vse_set_prop(strip, "frame_end", end)
        after = _vse_summary(strip)
        # frame_end is inclusive: a strip ending on frame N reports N + 1.
        clamped = ((start is not None and after["frame_final_start"] != start)
                   or (end is not None and after["frame_final_end"] != end + 1))
        return {"name": strip.name, "before": before, "after": after, "clamped": clamped}
    if verb == "split":
        if "frame" not in props:
            raise CommandError("E_BAD_ARGS", "split needs frame")
        return _vse_split(strip, plan.vse_frame(props["frame"]))
    if verb == "remove":
        _vse_strips(editor).remove(strip)
        return {"removed": name}
    raise CommandError("E_BAD_ARGS", f"unsupported vse verb {verb!r}")


def _vse_set_render(props: dict) -> dict:
    scene = bpy.context.scene
    render = scene.render
    before = {"filepath": render.filepath, "resolution_x": render.resolution_x,
              "resolution_y": render.resolution_y, "fps": render.fps,
              "frame_start": scene.frame_start, "frame_end": scene.frame_end}
    applied: list[str] = []
    try:
        if "filepath" in props:
            render.filepath = plan.absolute_path(props["filepath"], "filepath")
            applied.append("filepath")
        if "resolution_x" in props:
            render.resolution_x = plan.vse_resolution(props["resolution_x"], "resolution_x")
            applied.append("resolution_x")
        if "resolution_y" in props:
            render.resolution_y = plan.vse_resolution(props["resolution_y"], "resolution_y")
            applied.append("resolution_y")
        if "fps" in props:
            render.fps = plan.vse_fps(props["fps"])
            applied.append("fps")
        if "frame_start" in props:
            scene.frame_start = plan.vse_frame(props["frame_start"], "frame_start")
            applied.append("frame_start")
        if "frame_end" in props:
            scene.frame_end = plan.vse_frame(props["frame_end"], "frame_end")
            applied.append("frame_end")
    except (AttributeError, TypeError, ValueError) as exc:
        raise CommandError("E_BAD_ARGS", f"cannot set render setting: {exc}") from exc
    after = {"filepath": render.filepath, "resolution_x": render.resolution_x,
             "resolution_y": render.resolution_y, "fps": render.fps,
             "frame_start": scene.frame_start, "frame_end": scene.frame_end}
    return {"scene": scene.name, "set": applied, "before": before, "after": after}


# ------------------------------------------------------------- grease pencil


def _gp_collection() -> tuple[Any, str]:
    """GP v3 lives at grease_pencils_v3 on 4.3-4.5 and at grease_pencils on 5.x."""
    if hasattr(bpy.data, "grease_pencils_v3"):
        return bpy.data.grease_pencils_v3, "grease_pencils_v3"
    collection = getattr(bpy.data, "grease_pencils", None)
    if collection is None:
        raise CommandError("E_UNSUPPORTED",
                           "this Blender has no Grease Pencil v3 data collection")
    return collection, "grease_pencils"


def _gp_object(target: str, props: dict) -> Any:
    name = str(props.get("object") or target or "").strip()
    if not name:
        raise CommandError("E_BAD_ARGS", "pass the grease pencil object as target or props.object")
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
    if obj.type != "GREASEPENCIL":
        raise CommandError("E_BAD_ARGS", f"{name!r} is {obj.type}, not a GREASEPENCIL")
    if obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{name!r} has no grease pencil data")
    return obj


def _gp_layer(gp_obj: Any, name: Any) -> Any:
    layers = getattr(gp_obj.data, "layers", None)
    if layers is None:
        raise CommandError("E_UNSUPPORTED", "grease pencil data has no layers")
    layer_name = str(name or "").strip()
    if not layer_name:
        raise CommandError("E_BAD_ARGS", "layer is required")
    layer = layers.get(layer_name) if hasattr(layers, "get") else None
    if layer is None:
        available = [layer.name for layer in layers]
        raise CommandError("E_NOT_FOUND", f"no layer named {layer_name!r}; available: {available}")
    return layer


def _gp_drawing(layer: Any, number: int) -> tuple[Any, bool]:
    frames = getattr(layer, "frames", None)
    if frames is None:
        raise CommandError("E_UNSUPPORTED", "grease pencil layer has no frames")
    for frame in frames:
        if getattr(frame, "frame_number", None) == number:
            drawing = getattr(frame, "drawing", None)
            if drawing is None:
                raise CommandError("E_UNSUPPORTED", "frame has no drawing")
            return drawing, False
    frame = frames.new(number)
    drawing = getattr(frame, "drawing", None)
    if drawing is None:
        raise CommandError("E_UNSUPPORTED", "new frame has no drawing")
    return drawing, True


def _gp_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        if not target:
            raise CommandError("E_BAD_ARGS", "grease_pencil create needs a name")
        if bpy.data.objects.get(target) is not None:
            raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
        collection, attr = _gp_collection()
        if collection.get(target) is not None:
            raise CommandError("E_CONFLICT", f"grease pencil data {target!r} already exists")
        gpencil = collection.new(target)
        created = bpy.data.objects.new(target, gpencil)
        if "location" in props:
            created.location = props["location"]
        linked = _link_object(created)
        return {"created": created.name, "data": gpencil.name, "collection": attr,
                "type": created.type, "linked": linked}
    gp_obj = _gp_object(target, props)
    if verb == "add_layer":
        layer_name = str(props.get("name") or "Layer")
        layers = getattr(gp_obj.data, "layers", None)
        if layers is None:
            raise CommandError("E_UNSUPPORTED", "grease pencil data has no layers")
        if layers.get(layer_name) is not None:
            raise CommandError("E_CONFLICT", f"layer {layer_name!r} already exists")
        layer = layers.new(layer_name)
        if "opacity" in props:
            try:
                layer.opacity = plan.gp_opacity(props["opacity"])
            except AttributeError:
                pass
        return {"object": gp_obj.name, "layer": layer.name,
                "opacity": getattr(layer, "opacity", None),
                "layers": len(layers)}
    if verb == "add_frame":
        layer = _gp_layer(gp_obj, props.get("layer"))
        if "frame" not in props:
            raise CommandError("E_BAD_ARGS", "add_frame needs frame")
        number = plan.vse_frame(props["frame"], "frame")
        frames = getattr(layer, "frames", None)
        if frames is None:
            raise CommandError("E_UNSUPPORTED", "grease pencil layer has no frames")
        frame = frames.new(number)
        return {"object": gp_obj.name, "layer": layer.name,
                "frame": getattr(frame, "frame_number", number),
                "has_drawing": getattr(frame, "drawing", None) is not None,
                "frames": len(frames)}
    if verb == "set_stroke":
        layer = _gp_layer(gp_obj, props.get("layer"))
        if "frame" not in props:
            raise CommandError("E_BAD_ARGS", "set_stroke needs frame")
        number = plan.vse_frame(props["frame"], "frame")
        points = plan.gp_points(props.get("points"))
        radius = plan.gp_radius(props["radius"]) if "radius" in props else 0.01
        color = plan.gp_color(props["color"]) if "color" in props else None
        drawing, created = _gp_drawing(layer, number)
        add_strokes = getattr(drawing, "add_strokes", None)
        if add_strokes is None:
            shape = sorted(drawing.bl_rna.properties.keys()) if hasattr(drawing, "bl_rna") else []
            raise CommandError("E_UNSUPPORTED",
                               f"drawing has no add_strokes; RNA: {shape}")
        add_strokes([len(points)])
        strokes = drawing.strokes
        stroke = strokes[len(strokes) - 1]
        for index, position in enumerate(points):
            point = stroke.points[index]
            point.position = position
            point.radius = radius
            if color is not None:
                point.vertex_color = color
        if "cyclic" in props:
            try:
                stroke.cyclic = bool(props["cyclic"])
            except AttributeError:
                pass
        if hasattr(drawing, "tag_update"):
            drawing.tag_update()
        return {"object": gp_obj.name, "layer": layer.name, "frame": number,
                "stroke": len(strokes) - 1, "points": len(points), "radius": radius,
                "color": color, "frame_created": created,
                "api": {"collection": _gp_collection()[1], "add_strokes": True}}
    if verb == "list":
        layers = []
        for layer in getattr(gp_obj.data, "layers", []):
            frames = []
            for frame in getattr(layer, "frames", []):
                drawing = getattr(frame, "drawing", None)
                frames.append({"frame": getattr(frame, "frame_number", None),
                               "strokes": len(getattr(drawing, "strokes", [])) if drawing else 0})
            layers.append({"name": layer.name, "opacity": getattr(layer, "opacity", None),
                           "frames": frames})
        return {"object": gp_obj.name, "data": gp_obj.data.name,
                "collection": _gp_collection()[1], "layers": layers}
    if verb == "to_mesh":
        return _gp_to_mesh(gp_obj)
    raise CommandError("E_BAD_ARGS", f"unsupported grease_pencil verb {verb!r}")


def _gp_to_mesh(gp_obj: Any) -> dict:
    """Convert a GP object to a mesh: data API first, object.convert second."""
    new_from_object = getattr(bpy.data.meshes, "new_from_object", None)
    problems: list[str] = []
    if new_from_object is not None:
        try:
            depsgraph = bpy.context.evaluated_depsgraph_get()
            mesh = new_from_object(gp_obj, preserve_all_data_layers=True, depsgraph=depsgraph)
        except TypeError:
            mesh = new_from_object(gp_obj)
        except Exception as exc:  # noqa: BLE001 - fall through to the operator
            problems.append(f"new_from_object: {exc}")
            mesh = None
        if mesh is not None and len(mesh.vertices):
            created = bpy.data.objects.new(gp_obj.name + ".Mesh", mesh)
            _link_object(created)
            return {"object": gp_obj.name, "method": "data.new_from_object",
                    "mesh": mesh.name, "created": created.name,
                    "verts": len(mesh.vertices), "faces": len(mesh.polygons)}
        problems.append("new_from_object produced no vertices")
    view_layer = bpy.context.view_layer
    try:
        for other in view_layer.objects:
            other.select_set(False)
        gp_obj.select_set(True)
        view_layer.objects.active = gp_obj
        bpy.ops.object.convert(target="MESH")
        if gp_obj.type == "MESH" and gp_obj.data is not None:
            return {"object": gp_obj.name, "method": "object.convert",
                    "mesh": gp_obj.data.name, "created": gp_obj.name,
                    "verts": len(gp_obj.data.vertices),
                    "faces": len(gp_obj.data.polygons)}
        problems.append(f"object.convert left the object as {gp_obj.type}")
    except Exception as exc:  # noqa: BLE001 - report the real reason
        problems.append(f"object.convert: {exc}")
    raise CommandError("E_FORBIDDEN",
                       "could not convert grease pencil to a mesh; " + "; ".join(problems))


# ------------------------------------------------------------------------ ui


def _ui_window() -> Any:
    window = getattr(bpy.context, "window", None)
    if window is None:
        raise CommandError("E_FORBIDDEN",
                           "no window: this Blender session has no GUI window")
    if getattr(window, "screen", None) is None:
        raise CommandError("E_FORBIDDEN", "the window has no screen")
    return window


def _ui_areas(window: Any) -> list:
    areas = list(getattr(getattr(window, "screen", None), "areas", []) or [])
    if not areas:
        raise CommandError("E_FORBIDDEN",
                           "the window has no areas: background/headless sessions have no "
                           "editors, and UI verbs need a GUI window")
    return areas


def _ui_area(window: Any, type_name: Any, index: Any = 0) -> Any:
    areas = _ui_areas(window)
    wanted = str(type_name or "").strip().upper()
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        raise CommandError("E_BAD_ARGS", "index must be a non-negative integer")
    if not wanted:
        return areas[0]
    matches = [area for area in areas if str(getattr(area, "type", "")) == wanted]
    if not matches:
        available = sorted({str(getattr(area, "type", "")) for area in areas})
        raise CommandError("E_NOT_FOUND", f"no {wanted} area; available: {available}")
    if index >= len(matches):
        raise CommandError("E_BAD_ARGS",
                           f"index {index} is outside 0..{len(matches) - 1} for {wanted}")
    return matches[index]


def _ui_space(area: Any) -> Any:
    spaces = getattr(area, "spaces", None)
    space = getattr(spaces, "active", None) if spaces is not None else None
    if space is None:
        raise CommandError("E_NOT_FOUND", f"area {getattr(area, 'type', '?')} has no space")
    return space


def _ui_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "list_areas":
        window = _ui_window()
        areas = _ui_areas(window)
        screen = getattr(window, "screen", None)
        return {"screen": getattr(screen, "name", None),
                "workspace": getattr(getattr(window, "workspace", None), "name", None),
                "areas": [{"index": index, "type": getattr(area, "type", ""),
                           "ui_type": getattr(area, "ui_type", ""),
                           "x": getattr(area, "x", 0), "y": getattr(area, "y", 0),
                           "width": getattr(area, "width", 0),
                           "height": getattr(area, "height", 0)}
                          for index, area in enumerate(areas)]}
    if verb == "screenshot":
        window = _ui_window()
        area = _ui_area(window, props.get("area", "VIEW_3D"), props.get("index", 0))
        if "path" not in props:
            raise CommandError("E_BAD_ARGS", "screenshot needs path")
        path = plan.absolute_path(props["path"], "path")
        directory = os.path.dirname(path)
        if directory and not os.path.isdir(directory):
            raise CommandError("E_BAD_ARGS", f"directory does not exist: {directory}")
        override = {"window": window, "screen": window.screen, "area": area}
        regions = list(getattr(area, "regions", []) or [])
        window_region = next(
            (region for region in regions if getattr(region, "type", "") == "WINDOW"), None)
        if window_region is None and regions:
            window_region = regions[0]
        if window_region is not None:
            override["region"] = window_region
        try:
            with bpy.context.temp_override(**override):
                bpy.ops.screen.screenshot_area(filepath=path)
        except Exception as exc:  # noqa: BLE001 - poll/context failures are the answer
            raise CommandError("E_FORBIDDEN", f"screenshot_area failed: {exc}") from exc
        if not os.path.exists(path):
            raise CommandError("E_INTERNAL", "screenshot operator produced no file")
        return {"path": path, "bytes": os.path.getsize(path),
                "area": getattr(area, "type", ""),
                "width": getattr(area, "width", 0), "height": getattr(area, "height", 0)}
    if verb == "area_type":
        window = _ui_window()
        area = _ui_area(window, props.get("area", ""), props.get("index", 0))
        wanted = str(props.get("type", "")).strip().upper()
        if not wanted:
            raise CommandError("E_BAD_ARGS", "area_type needs type")
        allowed = []
        try:
            allowed = [item.identifier for item in
                       bpy.types.Area.bl_rna.properties["type"].enum_items]
        except (AttributeError, KeyError):
            allowed = []
        if allowed and wanted not in allowed:
            raise CommandError("E_BAD_ARGS", f"unknown area type {wanted!r}; use {allowed}")
        previous = getattr(area, "type", None)
        try:
            area.type = wanted
            return {"area": wanted, "previous": previous, "applied_via": "type"}
        except (AttributeError, TypeError, RuntimeError):
            try:
                area.ui_type = wanted
                return {"area": getattr(area, "type", wanted), "previous": previous,
                        "applied_via": "ui_type"}
            except (AttributeError, TypeError, RuntimeError) as exc:
                raise CommandError(
                    "E_UNSUPPORTED",
                    f"this build does not allow switching area types from Python: {exc}")
    if verb == "workspace":
        window = _ui_window()
        name = str(props.get("name", "")).strip()
        if not name:
            raise CommandError("E_BAD_ARGS", "workspace needs a name")
        workspace = bpy.data.workspaces.get(name)
        if workspace is None:
            available = sorted(item.name for item in bpy.data.workspaces)
            raise CommandError("E_NOT_FOUND", f"no workspace named {name!r}; available: {available}")
        previous = getattr(getattr(window, "workspace", None), "name", None)
        try:
            window.workspace = workspace
        except (AttributeError, TypeError, RuntimeError) as exc:
            raise CommandError("E_FORBIDDEN", f"cannot switch workspace: {exc}") from exc
        return {"workspace": workspace.name, "previous": previous}
    if verb == "jump_to_object":
        window = _ui_window()
        area = _ui_area(window, "VIEW_3D")
        space = _ui_space(area)
        if str(getattr(space, "type", "")) != "VIEW_3D":
            raise CommandError("E_BAD_ARGS", f"area {area.type} is not a 3D viewport")
        name = str(props.get("object", "")).strip()
        if not name:
            raise CommandError("E_BAD_ARGS", "jump_to_object needs object")
        item = _object(name)
        rv3d = _ui_region_3d(space)
        target_location = item.matrix_world.translation
        rv3d.view_location = target_location
        size = max(max(item.dimensions), 0.1)
        rv3d.view_distance = size * 2.5 + 1.0
        selected = True
        try:
            item.select_set(True)
            bpy.context.view_layer.objects.active = item
        except (AttributeError, RuntimeError):
            selected = False
        return {"object": item.name, "view_location": list(rv3d.view_location),
                "view_distance": rv3d.view_distance, "selected": selected}
    if verb == "shading":
        window = _ui_window()
        area = _ui_area(window, props.get("area", "VIEW_3D"))
        space = _ui_space(area)
        shading = getattr(space, "shading", None)
        if shading is None:
            raise CommandError("E_NOT_FOUND", f"area {area.type} has no shading settings")
        wanted = str(props.get("type", "")).strip().upper()
        if not wanted:
            raise CommandError("E_BAD_ARGS", "shading needs type")
        allowed = list(SHADING_TYPES)
        if hasattr(shading, "bl_rna"):
            try:
                allowed = [item.identifier for item in
                           shading.bl_rna.properties["type"].enum_items]
            except (AttributeError, KeyError):
                pass
        if wanted not in allowed:
            raise CommandError("E_BAD_ARGS", f"unknown shading {wanted!r}; use {allowed}")
        previous = shading.type
        try:
            shading.type = wanted
        except (AttributeError, TypeError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS", f"cannot set shading.type: {exc}") from exc
        return {"type": wanted, "previous": previous, "area": area.type}
    if verb == "view":
        window = _ui_window()
        area = _ui_area(window, "VIEW_3D", props.get("index", 0))
        space = _ui_space(area)
        if str(getattr(space, "type", "")) != "VIEW_3D":
            raise CommandError("E_BAD_ARGS", f"area {area.type} is not a 3D viewport")
        rv3d = _ui_region_3d(space)
        before = {"view_location": list(rv3d.view_location),
                  "view_distance": float(rv3d.view_distance),
                  "view_perspective": str(rv3d.view_perspective),
                  "view_rotation": list(rv3d.view_rotation)}
        direction_name = None
        direction = None
        if "direction" in props:
            key = str(props["direction"]).strip().lower()
            if key not in VIEW_DIRECTIONS:
                raise CommandError("E_BAD_ARGS",
                                   f"unknown direction {key!r}; use {sorted(VIEW_DIRECTIONS)}")
            direction_name = key
            direction = Vector(VIEW_DIRECTIONS[key])
        elif "yaw" in props or "pitch" in props:
            yaw = math.radians(float(props.get("yaw", 0.0)))
            pitch = math.radians(float(props.get("pitch", 0.0)))
            if not -90.0 <= math.degrees(pitch) <= 90.0:
                raise CommandError("E_BAD_ARGS", "pitch must be between -90 and 90 degrees")
            direction = Vector((math.sin(yaw) * math.cos(pitch),
                                -math.cos(yaw) * math.cos(pitch),
                                math.sin(pitch)))
        if direction is not None:
            view_direction = -direction.normalized()
            rv3d.view_rotation = view_direction.to_track_quat("-Z", "Y")
        if "object" in props:
            item = _object(str(props["object"]).strip())
            rv3d.view_location = item.matrix_world.translation
            size = max(max(item.dimensions), 0.1)
            rv3d.view_distance = size * 2.5 + 1.0
        if "location" in props:
            rv3d.view_location = Vector(props["location"])
        if "distance" in props:
            distance = float(props["distance"])
            if not math.isfinite(distance) or distance <= 0.0:
                raise CommandError("E_BAD_ARGS", "distance must be a positive finite number")
            rv3d.view_distance = distance
        if "perspective" in props:
            wanted = str(props["perspective"]).strip().upper()
            if wanted not in VIEW_PERSPECTIVES:
                raise CommandError("E_BAD_ARGS",
                                   f"perspective must be one of {list(VIEW_PERSPECTIVES)}")
            rv3d.view_perspective = wanted
        return {"direction": direction_name,
                "view_location": list(rv3d.view_location),
                "view_distance": float(rv3d.view_distance),
                "view_perspective": str(rv3d.view_perspective),
                "view_rotation": list(rv3d.view_rotation),
                "before": before}
    raise CommandError("E_BAD_ARGS", f"unsupported ui verb {verb!r}")


SHADING_TYPES = ("WIREFRAME", "SOLID", "MATERIAL", "RENDERED")
VIEW_DIRECTIONS = {
    "front": (0.0, -1.0, 0.0),
    "back": (0.0, 1.0, 0.0),
    "right": (1.0, 0.0, 0.0),
    "left": (-1.0, 0.0, 0.0),
    "top": (0.0, 0.0, 1.0),
    "bottom": (0.0, 0.0, -1.0),
    "iso": (1.0, -1.0, 0.75),
    "iso_back": (-1.0, 1.0, 0.75),
}
VIEW_PERSPECTIVES = ("PERSP", "ORTHO")


def _ui_region_3d(space: Any) -> Any:
    rv3d = getattr(space, "region_3d", None)
    if rv3d is None:
        raise CommandError("E_NOT_FOUND", "the 3D viewport has no region_3d")
    return rv3d


# --------------------------------------------------------------- preferences


def _prefs() -> Any:
    prefs = getattr(bpy.context, "preferences", None)
    if prefs is None:
        raise CommandError("E_UNSUPPORTED", "bpy.context.preferences is unavailable")
    return prefs


def _prefs_addon(module: str) -> Any:
    addons = getattr(_prefs(), "addons", None)
    if addons is None:
        raise CommandError("E_UNSUPPORTED", "preferences.addons is unavailable")
    entry = addons.get(module) if hasattr(addons, "get") else None
    if entry is None:
        raise CommandError("E_NOT_FOUND", f"add-on {module!r} is not enabled")
    return entry


def _prefs_start(parts: list[str]) -> tuple[Any, list[str], str]:
    """Resolve the container a dotted preference path starts from."""
    prefs = _prefs()
    if parts[0] == "addons":
        if len(parts) < 3:
            raise CommandError("E_BAD_ARGS",
                               "add-on preferences need addons.<module>.<property>")
        module = parts[1]
        entry = _prefs_addon(module)
        container = getattr(entry, "preferences", None)
        if container is None:
            raise CommandError("E_NOT_FOUND", f"add-on {module!r} has no preferences")
        return container, parts[2:], f"addons.{module}"
    return prefs, parts, "preferences"


def _jsonable(value: Any) -> Any:
    if isinstance(value, (bool, int, float, str)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if hasattr(value, "__len__") and hasattr(value, "__getitem__"):
        try:
            return [_jsonable(item) for item in value]
        except TypeError:
            pass
    return str(value)


def _prefs_walk(container: Any, parts: list[str], label: str) -> Any:
    node = container
    for part in parts:
        if not hasattr(node, part):
            raise CommandError("E_NOT_FOUND", f"{label}: no property {part!r}")
        node = getattr(node, part)
    return node


def _prefs_set(props: dict) -> dict:
    parts = plan.dotted_path(props.get("path"))
    if "value" not in props:
        raise CommandError("E_BAD_ARGS", "preferences.set needs value")
    container, rest, label = _prefs_start(parts)
    parent = _prefs_walk(container, rest[:-1], label)
    key = rest[-1]
    if not hasattr(parent, key):
        raise CommandError("E_NOT_FOUND", f"{label}: no property {key!r}")
    current = getattr(parent, key)
    value = plan.coerce_like(current, props["value"], f"{label}.{'.'.join(rest)}")
    try:
        setattr(parent, key, value)
    except (AttributeError, TypeError, ValueError) as exc:
        raise CommandError("E_BAD_ARGS", f"cannot set {label}.{'.'.join(rest)}: {exc}") from exc
    return {"path": props["path"], "before": _jsonable(current),
            "after": _jsonable(getattr(parent, key)), "needs_save": True}


def _prefs_addon_toggle(verb: str, props: dict) -> dict:
    module = str(props.get("module", "")).strip()
    if not module:
        raise CommandError("E_BAD_ARGS", "module is required")
    package = str(globals().get("__package__") or "bkit")
    if verb == "addon_disable" and module in (package, "bkit"):
        raise CommandError("E_FORBIDDEN",
                           f"refusing to disable {module!r}: it is the running bridge add-on")
    operator = (bpy.ops.preferences.addon_enable if verb == "addon_enable"
                else bpy.ops.preferences.addon_disable)
    try:
        operator(module=module)
    except (RuntimeError, TypeError) as exc:
        raise CommandError("E_BAD_ARGS", f"cannot {verb} {module!r}: {exc}") from exc
    addons = getattr(_prefs(), "addons", None)
    enabled = bool(addons is not None and hasattr(addons, "get") and addons.get(module))
    saved = False
    if props.get("save"):
        try:
            bpy.ops.wm.save_userpref()
            saved = True
        except (RuntimeError, TypeError) as exc:
            raise CommandError("E_INTERNAL", f"could not save user preferences: {exc}") from exc
    return {"module": module, "enabled": enabled, "saved": saved,
            "persisted": saved, "needs_save": not saved, "needs_restart": False,
            "note": "add-on toggles apply immediately; only save=true writes userpref.blend"}


def _prefs_theme(props: dict) -> dict:
    prefs = _prefs()
    themes = getattr(prefs, "themes", None)
    if themes is None or not len(themes):
        raise CommandError("E_UNSUPPORTED", "preferences.themes is unavailable")
    names = [theme.name for theme in themes]
    preset = str(props.get("preset", "")).strip()
    if not preset:
        return {"themes": names, "active": names[0] if names else None,
                "note": "pass preset=<name> to copy that theme into the active slot"}
    source = next((theme for theme in themes if theme.name == preset), None)
    if source is None:
        raise CommandError("E_NOT_FOUND", f"no theme named {preset!r}; available: {names}")
    target = themes[0]
    if target == source:
        return {"applied": source.name, "properties": 0, "already": True, "needs_save": False}
    applied = 0
    for prop in source.bl_rna.properties:
        name = prop.identifier
        if name in ("rna_type", "name") or getattr(prop, "is_readonly", False):
            continue
        try:
            setattr(target, name, getattr(source, name))
            applied += 1
        except (AttributeError, TypeError, ValueError):
            continue
    return {"applied": source.name, "properties": applied, "needs_save": True,
            "note": "the active theme slot is overwritten; save_userpref writes it"}


def _prefs_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb in ("addon_enable", "addon_disable"):
        return _prefs_addon_toggle(verb, props)
    if verb == "get":
        parts = plan.dotted_path(props.get("path"))
        container, rest, label = _prefs_start(parts)
        return {"path": props["path"],
                "value": _jsonable(_prefs_walk(container, rest, label))}
    if verb == "set":
        return _prefs_set(props)
    if verb == "list_addons":
        prefs = _prefs()
        addons = getattr(prefs, "addons", {})
        modules = sorted(addons.keys()) if hasattr(addons, "keys") else []
        items = []
        for module in modules:
            entry = addons[module]
            info = getattr(entry, "bl_info", None) or {}
            version = info.get("version")
            items.append({
                "module": module,
                "name": info.get("name") or module,
                "version": ".".join(str(part) for part in version) if version else None,
                "enabled": True,
            })
        return {"addons": items, "count": len(items),
                "note": "Blender lists only enabled add-ons here"}
    if verb == "theme":
        return _prefs_theme(props)
    raise CommandError("E_BAD_ARGS", f"unsupported preferences verb {verb!r}")

# ------------------------------------------------------------------ precheck
#
# validate() runs before apply() for single steps and for txn dry runs, so a
# step that would fail on its arguments is rejected without touching the
# scene. These checks only look at props; datablock existence is still
# resolved in apply().


def _object_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create":
        kind = props.get("type", "MESH")
        if kind not in ("MESH", "EMPTY"):
            raise CommandError("E_BAD_ARGS", f"object.create supports MESH and EMPTY, got {kind!r}. "
                               "Use camera.create for cameras or light.create for lights.")
        if plan.parse_mesh(props) is not None and kind != "MESH":
            raise CommandError("E_BAD_ARGS", f"verts/faces build a MESH, not a {kind}")
    elif verb == "empty_image":
        _empty_image_props(props)
        if not str(props.get("path", "")).strip():
            raise CommandError("E_NOT_FOUND", "object.empty_image needs an image path")
    elif verb == "set_display":
        _empty_display_props(props)
    elif verb == "parent":
        if not str(props.get("parent", "")).strip():
            raise CommandError("E_BAD_ARGS", "object.parent needs a parent name")
        kind = plan.parent_type(props.get("parent_type", "OBJECT"))
        if kind == "BONE" and not str(props.get("parent_bone", "")).strip():
            raise CommandError("E_BAD_ARGS", "parent_type BONE needs parent_bone")
        if kind == "VERTEX":
            plan.parent_vertices(props.get("parent_vertices"))


def _modifier_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "apply":
        if not str(props.get("name", "")).strip():
            raise CommandError("E_BAD_ARGS", "modifier.apply needs a modifier name")
        return
    if verb != "add":
        return
    kind = str(props.get("type", ""))
    if not kind:
        raise CommandError("E_BAD_ARGS", "modifier add needs a type")
    if kind not in MODIFIER_TYPES:
        raise CommandError("E_BAD_ARGS", f"unsupported modifier type {kind!r}; see bkit_catalog")
    settings, _ = plan.modifier_props(kind, {key: value for key, value in props.items()
                                             if key not in ("type", "name")})
    enum = bpy.types.Modifier.bl_rna.properties["type"].enum_items if hasattr(bpy.types, "Modifier") else None
    item = enum.get(kind) if enum is not None else None
    if item is None:
        return
    label = item.name.replace(" ", "").replace("-", "") + "Modifier"
    modifier_class = getattr(bpy.types, label, None)
    if modifier_class is None:
        return
    fields = modifier_class.bl_rna.properties
    for key in settings:
        if key not in fields or fields[key].is_readonly:
            raise CommandError("E_BAD_ARGS", f"{kind} has no writable property {key!r}", property=key)


def _material_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create":
        plan.material_params(props)
    if verb == "duplicate":
        if not isinstance(props.get("new_name"), str) or not props["new_name"]:
            raise CommandError("E_BAD_ARGS", "duplicate needs a non-empty new_name")


def _collection_precheck(target: str, verb: str, props: dict) -> None:
    if verb in ("assign", "unlink", "move"):
        plan.object_names(props)


def _io_precheck(target: str, verb: str, props: dict) -> None:
    if "path" not in props:
        raise CommandError("E_BAD_ARGS", "io needs a path")
    if "options" in props and not isinstance(props["options"], dict):
        raise CommandError("E_BAD_ARGS", "options must be an object of operator arguments")
    if "objects" in props:
        names = props["objects"]
        if not isinstance(names, (list, tuple)) or not names:
            raise CommandError("E_BAD_ARGS", "objects must be a non-empty list of object names")
        for name in names:
            if not isinstance(name, str) or not name:
                raise CommandError("E_BAD_ARGS", "objects must contain non-empty names")
    if verb == "import":
        plan.import_axis_kwargs(str(props.get("format", "obj")), props)


def _file_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "save_as" or (verb == "save" and "path" in props):
        plan.absolute_path(props.get("path"), "path")


def _vse_precheck(target: str, verb: str, props: dict) -> None:
    if verb in VSE_ADD_VERBS:
        if "path" not in props:
            raise CommandError("E_BAD_ARGS", "path is required for this strip")
        plan.absolute_path(props["path"], "path")
        plan.vse_channel(props.get("channel", 1))
        plan.vse_frame(props.get("frame_start", 1))
    elif verb == "add_effect":
        if not str(props.get("type", "")).strip():
            raise CommandError("E_BAD_ARGS",
                               "add_effect needs a type (COLOR, TEXT, CROSS, ADD, ...)")
        plan.vse_channel(props.get("channel", 1))
        plan.vse_frame(props.get("frame_start", 1))
        plan.vse_length(props.get("length", 10))
    elif verb == "trim":
        plan.vse_trim(props)
    elif verb == "split":
        if "frame" not in props:
            raise CommandError("E_BAD_ARGS", "split needs frame")
        plan.vse_frame(props["frame"])
    elif verb == "set_render":
        if "filepath" in props:
            plan.absolute_path(props["filepath"], "filepath")
        for key in ("resolution_x", "resolution_y"):
            if key in props:
                plan.vse_resolution(props[key], key)
        if "fps" in props:
            plan.vse_fps(props["fps"])
        if "frame_start" in props:
            plan.vse_frame(props["frame_start"], "frame_start")
        if "frame_end" in props:
            plan.vse_frame(props["frame_end"], "frame_end")


def _gp_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "add_layer":
        if "opacity" in props:
            plan.gp_opacity(props["opacity"])
    elif verb == "add_frame":
        if "frame" not in props:
            raise CommandError("E_BAD_ARGS", "add_frame needs frame")
        plan.vse_frame(props["frame"], "frame")
    elif verb == "set_stroke":
        plan.gp_points(props.get("points"))
        if "frame" not in props:
            raise CommandError("E_BAD_ARGS", "set_stroke needs frame")
        plan.vse_frame(props["frame"], "frame")
        if "radius" in props:
            plan.gp_radius(props["radius"])
        if "color" in props:
            plan.gp_color(props["color"])


def _ui_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "screenshot":
        if "path" not in props:
            raise CommandError("E_BAD_ARGS", "screenshot needs path")
        plan.absolute_path(props["path"], "path")
    elif verb == "area_type":
        if not str(props.get("type", "")).strip():
            raise CommandError("E_BAD_ARGS", "area_type needs type")
    elif verb == "shading":
        wanted = str(props.get("type", "")).strip().upper()
        if wanted not in SHADING_TYPES:
            raise CommandError("E_BAD_ARGS", f"unknown shading {wanted!r}; use {list(SHADING_TYPES)}")
    elif verb == "workspace":
        if not str(props.get("name", "")).strip():
            raise CommandError("E_BAD_ARGS", "workspace needs a name")
    elif verb == "jump_to_object":
        if not str(props.get("object", "")).strip():
            raise CommandError("E_BAD_ARGS", "jump_to_object needs object")
    elif verb == "view":
        if "direction" in props:
            key = str(props["direction"]).strip().lower()
            if key not in VIEW_DIRECTIONS:
                raise CommandError("E_BAD_ARGS",
                                   f"unknown direction {key!r}; use {sorted(VIEW_DIRECTIONS)}")
        if "perspective" in props:
            wanted = str(props["perspective"]).strip().upper()
            if wanted not in VIEW_PERSPECTIVES:
                raise CommandError("E_BAD_ARGS",
                                   f"perspective must be one of {list(VIEW_PERSPECTIVES)}")
        if "distance" in props and float(props["distance"]) <= 0.0:
            raise CommandError("E_BAD_ARGS", "distance must be positive")


def _prefs_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "get":
        plan.dotted_path(props.get("path"))
    elif verb == "set":
        plan.dotted_path(props.get("path"))
        if "value" not in props:
            raise CommandError("E_BAD_ARGS", "preferences.set needs value")
    elif verb in ("addon_enable", "addon_disable"):
        if not str(props.get("module", "")).strip():
            raise CommandError("E_BAD_ARGS", "module is required")
    elif verb == "theme" and "preset" in props:
        if not isinstance(props["preset"], str):
            raise CommandError("E_BAD_ARGS", "preset must be a string")


# -------------------------------------------------------------------- domains

# ------------------------------------------------------------------- operator


OPS_MODULES = {
    "object", "mesh", "edit", "view3d", "transform", "scene", "render", "file",
    "armature", "curves", "pose", "curve", "lattice", "gpencil", "grease_pencil",
    "paint", "sculpt", "node", "material", "texture", "uv", "image", "sequencer",
    "clip", "import_scene", "export_scene", "wm",
}

# Operators that would tear the session down or rewrite the open file set.
OPS_BLOCKED = {
    "wm.quit_blender", "wm.window_close", "wm.recover_last_session",
    "wm.read_factory_settings", "wm.read_homefile",
}


def _operator_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    """Call any bpy.ops operator with the target selected and active.

    Typed verbs stay the normal path; this is the escape hatch for operators
    that do not deserve one (shade smooth, subdivide, loop cut, primitives,
    selection helpers). Context-dependent operators (anything that polls a
    region or an interactive invoke) still fail with E_OPERATOR and say why.
    """
    if verb != "call":
        raise CommandError("E_BAD_ARGS", "unsupported operator verb")
    name = str(props.pop("name", "")).strip()
    if not name or "." not in name:
        raise CommandError("E_BAD_ARGS", "operator.call needs name like 'mesh.subdivide'")
    if name in OPS_BLOCKED:
        raise CommandError("E_FORBIDDEN", f"{name} is blocked: it tears the session down")
    module_name, func_name = name.split(".", 1)
    if module_name not in OPS_MODULES:
        raise CommandError("E_BAD_ARGS", f"unsupported operator module {module_name!r}")
    module = getattr(bpy.ops, module_name, None)
    if module is None or not hasattr(module, func_name):
        raise CommandError("E_NOT_FOUND", f"no operator {name!r}")
    kwargs = props.pop("args", None)
    if kwargs is not None:
        if not isinstance(kwargs, dict):
            raise CommandError("E_BAD_ARGS", "args must be an object")
        props = {**kwargs, **props}
    prepared = None
    if obj is not None:
        prepared = obj.name
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
    try:
        result = getattr(module, func_name)(**props)
    except RuntimeError as exc:
        raise CommandError("E_OPERATOR", f"{name} failed: {exc}") from exc
    return {"operator": name, "result": list(result), "target": prepared}


# ----------------------------------------------------------------------- data


def _data_props(obj: Any) -> dict:
    return {key: obj[key] for key in obj.keys() if key != "_RNA_UI"}


WEIGHT_FALLOFFS = ("smooth", "linear", "sphere", "root", "sharp", "constant")


def _weight_falloff(kind: str, t: float) -> float:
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
    return 1.0


def _weight_apply(obj: Any, verb: str, props: dict) -> dict:
    mesh = getattr(obj, "data", None)
    if mesh is None or getattr(obj, "type", "") != "MESH":
        raise CommandError("E_BAD_ARGS", f"{obj.name!r} is not a MESH")
    groups = getattr(obj, "vertex_groups", None)
    if groups is None:
        raise CommandError("E_BAD_ARGS", f"{obj.name!r} has no vertex groups")
    if verb == "weight_brush":
        name = str(props["name"])
        group = groups.get(name)
        if group is None:
            raise CommandError("E_NOT_FOUND", f"no vertex group {name!r}")
        center = props["center"]
        if not isinstance(center, (list, tuple)) or len(center) != 3:
            raise CommandError("E_BAD_ARGS", "center must be three numbers")
        radius = float(props["radius"])
        if radius <= 0.0:
            raise CommandError("E_BAD_ARGS", "radius must be positive")
        target = float(props.get("weight", 1.0))
        strength = float(props.get("strength", 1.0))
        for label, value in (("weight", target), ("strength", strength)):
            if not 0.0 <= value <= 1.0:
                raise CommandError("E_BAD_ARGS", f"{label} must be between 0 and 1")
        kind = str(props.get("falloff", "smooth")).lower()
        if kind not in WEIGHT_FALLOFFS:
            raise CommandError("E_BAD_ARGS",
                               f"falloff must be one of {list(WEIGHT_FALLOFFS)}")
        changed = 0
        for vertex_index, vertex in enumerate(mesh.vertices):
            co = vertex.co
            dx = float(co[0]) - float(center[0])
            dy = float(co[1]) - float(center[1])
            dz = float(co[2]) - float(center[2])
            distance = math.sqrt(dx * dx + dy * dy + dz * dz)
            if distance > radius:
                continue
            weight = _weight_falloff(kind, distance / radius)
            try:
                current = float(group.weight(vertex_index))
            except (RuntimeError, AttributeError):
                current = 0.0
            new_weight = current + (target - current) * strength * weight
            group.add([vertex_index], new_weight, "REPLACE")
            changed += 1
        return {"object": obj.name, "group": group.name, "changed": changed,
                "weight": target, "strength": strength, "falloff": kind}
    view_layer = bpy.context.view_layer
    objects = getattr(view_layer, "objects", None)
    if objects is not None:
        try:
            objects.active = obj
        except (AttributeError, TypeError):
            pass
    try:
        obj.select_set(True)
    except (AttributeError, RuntimeError):
        pass
    if verb == "weight_smooth":
        name = props.get("name")
        group = groups.get(name) if name else getattr(groups, "active", None)
        if group is None:
            raise CommandError("E_NOT_FOUND", f"no vertex group named {name!r}")
        bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
        try:
            try:
                groups.active = group
            except (AttributeError, TypeError):
                pass
            result = bpy.ops.object.vertex_group_smooth(
                group_select_mode="ACTIVE", factor=float(props.get("factor", 0.5)),
                repeat=int(props.get("repeat", 1)), expand=float(props.get("expand", 0.0)))
        finally:
            bpy.ops.object.mode_set(mode="OBJECT")
        if "FINISHED" not in result:
            raise CommandError("E_OPERATOR", f"weight smooth failed: {result}")
        return {"object": obj.name, "group": group.name, "smoothed": True}
    if verb == "weight_normalize":
        result = bpy.ops.object.vertex_group_normalize_all(
            group_select_mode="ALL", lock_active=bool(props.get("lock_active", False)))
    elif verb == "weight_clean":
        result = bpy.ops.object.vertex_group_clean(
            group_select_mode="ALL", limit=float(props.get("limit", 0.01)),
            keep_single=bool(props.get("keep_single", False)))
    else:
        result = bpy.ops.object.vertex_group_limit_total(
            group_select_mode="ALL", limit=int(props.get("limit", 4)))
    if "FINISHED" not in result:
        raise CommandError("E_OPERATOR", f"{verb} failed: {result}")
    return {"object": obj.name, "done": verb}


def _data_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    """Datablock-level edits that are not geometry: custom properties on the
    object, vertex groups and shape keys."""
    if verb == "props_list":
        return {"object": obj.name, "props": _data_props(obj)}
    if verb == "props_set":
        key = props["key"]
        obj[key] = props["value"]
        return {"object": obj.name, "key": key, "value": props["value"]}
    if verb == "props_remove":
        key = props["key"]
        existed = key in obj.keys()
        try:
            del obj[key]
        except KeyError:
            pass
        return {"object": obj.name, "removed": key, "existed": existed}
    if verb == "vgroup_list":
        return {"object": obj.name,
                "groups": [{"name": g.name, "index": g.index} for g in obj.vertex_groups]}
    if verb == "vgroup_add":
        name = str(props["name"])
        if obj.vertex_groups.get(name) is not None:
            raise CommandError("E_CONFLICT", f"vertex group {name!r} already exists")
        group = obj.vertex_groups.new(name=name)
        return {"object": obj.name, "group": group.name, "index": group.index}
    if verb == "vgroup_assign":
        name = str(props["name"])
        group = obj.vertex_groups.get(name)
        if group is None:
            raise CommandError("E_NOT_FOUND", f"no vertex group {name!r}")
        mesh = getattr(obj, "data", None)
        total = len(getattr(mesh, "vertices", []) or [])
        verts = props.get("verts")
        if verts is None:
            indices = list(range(total))
        else:
            if not isinstance(verts, (list, tuple)):
                raise CommandError("E_BAD_ARGS", "verts must be an index list")
            indices = [int(index) for index in verts]
        weight = float(props.get("weight", 1.0))
        group.add(indices, weight, "REPLACE")
        return {"object": obj.name, "group": group.name,
                "verts": len(indices), "weight": weight}
    if verb == "vgroup_remove":
        name = str(props["name"])
        group = obj.vertex_groups.get(name)
        if group is None:
            raise CommandError("E_NOT_FOUND", f"no vertex group {name!r}")
        obj.vertex_groups.remove(group)
        return {"object": obj.name, "removed": name}
    keys = getattr(getattr(obj, "data", None), "shape_keys", None)
    if verb == "shapekey_list":
        rows = [] if keys is None else [{"name": k.name, "value": k.value} for k in keys.key_blocks]
        return {"object": obj.name, "keys": rows}
    if verb == "shapekey_add":
        if keys is None:
            obj.shape_key_add(name="Basis", from_mix=False)
            keys = obj.data.shape_keys
        if keys.key_blocks.get(str(props["name"])) is not None:
            raise CommandError("E_CONFLICT", f"shape key {props['name']!r} already exists")
        block = obj.shape_key_add(name=str(props["name"]), from_mix=False)
        return {"object": obj.name, "key": block.name, "index": block.index}
    if verb == "shapekey_set":
        block = None if keys is None else keys.key_blocks.get(str(props["name"]))
        if block is None:
            raise CommandError("E_NOT_FOUND", f"no shape key {props['name']!r}")
        block.value = float(props["value"])
        return {"object": obj.name, "key": block.name, "value": block.value}
    if verb in ("color_list", "color_create", "color_set", "color_remove"):
        mesh = getattr(obj, "data", None)
        attrs = getattr(mesh, "color_attributes", None)
        if attrs is None:
            raise CommandError("E_BAD_ARGS", f"{obj.name!r} has no color attributes")
        if verb == "color_list":
            active = getattr(attrs, "active_color", None)
            return {"object": obj.name,
                    "colors": [{"name": attr.name, "domain": attr.domain,
                                "data_type": attr.data_type} for attr in attrs],
                    "active": getattr(active, "name", None)}
        if verb == "color_create":
            name = str(props["name"])
            if attrs.get(name) is not None:
                raise CommandError("E_CONFLICT", f"a color attribute named {name!r} already exists")
            domain = str(props.get("domain", "CORNER")).upper()
            if domain not in ("CORNER", "POINT"):
                raise CommandError("E_BAD_ARGS", "domain must be CORNER or POINT")
            data_type = str(props.get("data_type", "BYTE_COLOR")).upper()
            if data_type not in ("BYTE_COLOR", "FLOAT_COLOR"):
                raise CommandError("E_BAD_ARGS", "data_type must be BYTE_COLOR or FLOAT_COLOR")
            attr = attrs.new(name, data_type, domain)
            return {"object": obj.name, "name": attr.name, "domain": attr.domain,
                    "data_type": attr.data_type}
        attr = attrs.get(str(props["name"]))
        if attr is None:
            raise CommandError("E_NOT_FOUND", f"no color attribute named {props['name']!r}")
        if verb == "color_remove":
            attrs.remove(attr)
            return {"object": obj.name, "removed": str(props["name"])}
        color = props["color"]
        if not isinstance(color, (list, tuple)) or len(color) not in (3, 4):
            raise CommandError("E_BAD_ARGS", "color must be three or four numbers")
        rgba = [float(value) for value in color] + ([1.0] if len(color) == 3 else [])
        indices = props.get("indices")
        total = len(attr.data)
        if indices is None:
            targets = list(range(total))
        else:
            if not isinstance(indices, (list, tuple)):
                raise CommandError("E_BAD_ARGS", "indices must be a list")
            targets = []
            for raw in indices:
                if isinstance(raw, bool) or not isinstance(raw, int):
                    raise CommandError("E_BAD_ARGS", "indices must be integers")
                if raw < 0 or raw >= total:
                    raise CommandError("E_BAD_ARGS",
                                       f"index {raw} is outside 0..{total - 1}")
                targets.append(raw)
        for index in targets:
            attr.data[index].color = rgba
        return {"object": obj.name, "name": attr.name, "set": len(targets), "color": rgba}
    if verb in ("weight_normalize", "weight_clean", "weight_limit_total", "weight_smooth",
                "weight_brush"):
        return _weight_apply(obj, verb, props)
    raise CommandError("E_BAD_ARGS", f"unsupported data verb {verb!r}")


DOMAINS: dict[str, dict] = {
    "transform": {
        "label": "Object location, rotation and scale (set, apply, snap)",
        "verbs": {
            "set": {"location": Vec3, "rotation_euler": Vec3, "scale": Vec3},
            "apply": {"scale": Bool, "rotation": Bool, "location": Bool},
            "snap": {"mode": Str, "to": Str, "axis": Str, "grid_size": Float, "space": Str,
                     "align_axis": Str},
        },
        "apply": _transform_apply,
    },
    "modifier": {
        "label": "Modifier stack (add, set properties, remove, reorder)",
        "verbs": {
            "add": {"name": Str, "type": Str, "*": Any_},
            "set": {"name": Str, "*": Any_},
            "remove": {"name": Str},
            "move": {"name": Str, "index": Int},
            "apply": {"name": Str},
        },
        "precheck": _modifier_precheck,
        "apply": _modifier_apply,
    },
    "object": {
        "label": "Object lifecycle (create from a primitive or verts+faces, rename, "
                 "delete, duplicate, reference-image empty)",
        "verbs": {
            "create": {"type": Str, "location": Vec3, "rotation": Vec3, "scale": Vec3,
                       "shape": Str, "size": Float, "collection": Str,
                       "verts": Any_, "faces": Any_, "edges": Any_},
            "rename": {"name": Str},
            "delete": {},
            "duplicate": {"collection": Str, "linked": Bool},
            "instance": {"collection": Str},
            "instance_clear": {},
            "empty_image": {"path": Str, "size": Float, "depth": Str,
                            "opacity": Float, "location": Vec3, "rotation": Vec3},
            "parent": {"parent": Str, "parent_type": Str, "keep_transform": Bool,
                       "parent_bone": Str, "parent_vertices": Any_},
            "parent_clear": {"keep_transform": Bool},
            "set_visible": {"viewport": Bool, "render": Bool, "selectable": Bool},
            "set_display": {"empty_display_type": Str, "empty_display_size": Float},
        },
        "no_target_verbs": ("create",),
        # empty_image names the object it is about to create: the target is
        # required, but it must not exist yet, so it is not resolved here.
        "unresolved_target_verbs": ("empty_image",),
        "precheck": _object_precheck,
        "apply": _object_apply,
    },
    "mesh": {
        "label": "Mesh topology edits (extrude, bevel, inset, triangulate) on all or selected elements",
        "verbs": {
            "extrude": {"offset": Vec3, "faces": Any_, "mode": Str},
            "bevel": {"width": Float, "segments": Int, "edges": Any_},
            "inset": {"thickness": Float, "faces": Any_},
            "triangulate": {"faces": Any_},
        },
        "apply": _mesh_apply,
    },
    "material": {
        "label": "Materials (create a Principled material, assign, clear slots)",
        "verbs": {
            "create": {"color": Vec3, "metallic": Float, "roughness": Float, "alpha": Float},
            "duplicate": {"new_name": Str},
            "assign": {"name": Str},
            "clear": {},
            "remove": {},
        },
        "no_target_verbs": ("create", "remove", "duplicate"),
        "precheck": _material_precheck,
        "apply": _material_apply,
    },
    "constraint": {
        "label": "Object constraints (add, set properties, remove)",
        "verbs": {
            "add": {"type": Str, "name": Str, "*": Any_},
            "set": {"name": Str, "*": Any_},
            "remove": {"name": Str},
        },
        "apply": _constraint_apply,
    },
    "io": {
        "label": "Import and export (obj, fbx, gltf, stl)",
        "verbs": {
            "export": {"format": Str, "path": Str, "options": Any_, "objects": Any_},
            "import": {"format": Str, "path": Str, "axis_forward": Str, "axis_up": Str,
                       "apply_rotation": Bool, "options": Any_},
        },
        "target_kind": "file",
        "no_target_verbs": ("export", "import"),
        "precheck": _io_precheck,
        "apply": _io_apply,
    },
    "animation": {
        "label": "Keyframes (insert, list, delete, clear), actions and drivers",
        "verbs": {
            "keyframe": {"data_path": Str, "frame": Float, "value": Any_, "interpolation": Str},
            "list": {"data_path": Str},
            "delete": {"data_path": Str, "frame": Float},
            "clear": {},
            "action_list": {},
            "action_create": {"name": Str},
            "action_assign": {"name": Str},
            "driver_add": {"data_path": Str, "index": Int, "expression": Str},
            "driver_remove": {"data_path": Str, "index": Int},
            "driver_list": {},
            "loop_check": {"data_path": Str},
        },
        "precheck": _animation_precheck,
        "apply": _animation_apply,
    },
    "node": {
        "label": "Material node trees (add, link, set, remove, list)",
        "verbs": {
            "add": {"type": Str, "name": Str, "location": Vec3},
            "link": {"from_node": Str, "from_socket": Str, "to_node": Str, "to_socket": Str,
                     "from_node_type": Str, "to_node_type": Str},
            "set": {"name": Str, "node_type": Str, "*": Any_},
            "remove": {"name": Str, "node_type": Str},
            "list": {},
        },
        "target_kind": "material",
        "no_target_verbs": ("list",),
        "apply": _node_apply,
    },
    "light": {
        "label": "Lights (create SUN/POINT/SPOT/AREA, set energy and color, remove)",
        "verbs": {
            "create": {"type": Str, "energy": Float, "color": Vec3, "location": Vec3},
            "set": {"energy": Float, "color": Vec3, "*": Any_},
            "remove": {},
        },
        "no_target_verbs": ("create",),
        "apply": _light_apply,
    },
    "camera": {
        "label": "Cameras (create, set lens and transform, make active, remove)",
        "verbs": {
            "create": {"lens": Float, "location": Vec3, "rotation": Vec3,
                       "sensor_width": Float, "sensor_fit": Str, "shift_x": Float,
                       "shift_y": Float, "dof": Bool, "focus_distance": Float,
                       "aperture_fstop": Float},
            "set": {"lens": Float, "location": Vec3, "rotation_euler": Vec3, "active": Bool,
                    "sensor_width": Float, "sensor_fit": Str, "shift_x": Float,
                    "shift_y": Float, "dof": Bool, "focus_distance": Float,
                    "aperture_fstop": Float},
            "remove": {},
        },
        "no_target_verbs": ("create",),
        "apply": _camera_apply,
    },
    "world": {
        "label": "World environment (create, set color and strength, activate)",
        "verbs": {
            "create": {},
            "set": {"color": Vec3, "strength": Float, "hdri": Str},
            "activate": {},
            "remove": {},
        },
        "target_kind": "world",
        "no_target_verbs": ("create", "remove"),
        "apply": _world_apply,
    },
    "scene": {
        "label": "Scenes (render settings, create, list, delete)",
        "verbs": {
            "set": SCENE_RENDER_PROPS,
            "cursor": {"location": Vec3, "rotation": Vec3},
            "create": {"activate": Bool},
            "list": {},
            "delete": {"force": Bool},
        },
        "target_kind": "scene",
        "no_target_verbs": ("set", "create", "list", "cursor"),
        "apply": _scene_apply,
    },
    "collection": {
        "label": "Collections (create, assign objects, move between collections, hide, list, delete)",
        "verbs": {
            "create": {"parent": Str},
            "assign": {"object": Str, "objects": Any_},
            "unlink": {"object": Str, "objects": Any_},
            "move": {"object": Str, "objects": Any_},
            "set_visible": {"viewport": Bool, "render": Bool, "children": Bool},
            "list": {},
            "delete": {"force": Bool},
        },
        "target_kind": "collection",
        "no_target_verbs": ("create", "list"),
        "precheck": _collection_precheck,
        "apply": _collection_apply,
    },
    "file": {
        "label": "The .blend on disk (save, save_as, new, quit)",
        "verbs": {
            "save": {"path": Str},
            "save_as": {"path": Str, "copy": Bool, "relative": Bool, "overwrite": Bool},
            "new": {"empty": Bool, "discard_unsaved": Bool},
            "quit": {"discard_unsaved": Bool},
        },
        "target_kind": "file",
        "no_target_verbs": ("save", "save_as", "new", "quit"),
        "precheck": _file_precheck,
        "apply": _file_apply,
    },
    "vse": {
        "label": "Video Sequence Editor (editor, strips, trim, split, render settings)",
        "verbs": {
            "create_editor": {},
            "add_movie": {"path": Str, "channel": Int, "frame_start": Int, "name": Str},
            "add_image": {"path": Str, "channel": Int, "frame_start": Int, "name": Str},
            "add_sound": {"path": Str, "channel": Int, "frame_start": Int, "name": Str},
            "add_effect": {"type": Str, "channel": Int, "frame_start": Int,
                           "length": Int, "name": Str},
            "set": {"name": Str, "*": Any_},
            "trim": {"name": Str, "frame_start": Int, "frame_end": Int},
            "split": {"name": Str, "frame": Int},
            "remove": {"name": Str},
            "list": {},
            "set_render": {"filepath": Str, "resolution_x": Int, "resolution_y": Int,
                           "fps": Int, "frame_start": Int, "frame_end": Int},
        },
        "target_kind": "vse",
        "no_target_verbs": ("create_editor", "add_movie", "add_image", "add_sound",
                            "add_effect", "set", "trim", "split", "remove", "list",
                            "set_render"),
        "precheck": _vse_precheck,
        "apply": _vse_apply,
    },
    "grease_pencil": {
        "label": "Grease Pencil v3 (datablock, layers, frames, stroke points, to mesh)",
        "verbs": {
            "create": {"location": Vec3},
            "add_layer": {"object": Str, "name": Str, "opacity": Float},
            "add_frame": {"object": Str, "layer": Str, "frame": Int},
            "set_stroke": {"object": Str, "layer": Str, "frame": Int, "points": Any_,
                           "radius": Float, "color": Any_, "cyclic": Bool},
            "list": {"object": Str},
            "to_mesh": {"object": Str},
        },
        "target_kind": "grease_pencil",
        "no_target_verbs": ("create", "add_layer", "add_frame", "set_stroke", "list", "to_mesh"),
        "precheck": _gp_precheck,
        "apply": _gp_apply,
    },
    "ui": {
        "label": "GUI-only window surface (screenshot, area type, workspace, jump, shading)",
        "verbs": {
            "screenshot": {"area": Str, "index": Int, "path": Str},
            "area_type": {"area": Str, "index": Int, "type": Str},
            "workspace": {"name": Str},
            "jump_to_object": {"object": Str},
            "shading": {"area": Str, "type": Str},
            "list_areas": {},
            "view": {"direction": Str, "yaw": Float, "pitch": Float, "location": Vec3,
                     "distance": Float, "perspective": Str, "object": Str, "index": Int},
        },
        "target_kind": "ui",
        "no_target_verbs": ("screenshot", "area_type", "workspace", "jump_to_object",
                            "shading", "list_areas", "view"),
        "precheck": _ui_precheck,
        "apply": _ui_apply,
    },
    "preferences": {
        "label": "User preferences and add-on toggles (get/set, addons, theme)",
        "verbs": {
            "addon_enable": {"module": Str, "save": Bool},
            "addon_disable": {"module": Str, "save": Bool},
            "get": {"path": Str},
            "set": {"path": Str, "value": Any_},
            "list_addons": {},
            "theme": {"preset": Str},
        },
        "target_kind": "preferences",
        "no_target_verbs": ("addon_enable", "addon_disable", "get", "set",
                            "list_addons", "theme"),
        "precheck": _prefs_precheck,
        "apply": _prefs_apply,
    },
    "text": {
        "label": "Text blocks stored in the .blend (create, write, run, list, remove)",
        "verbs": {
            "create": {},
            "write": {"code": Str},
            "run": {},
            "list": {},
            "remove": {},
        },
        "target_kind": "text",
        "no_target_verbs": ("list",),
        "apply": _text_apply,
    },
    "operator": {
        "label": "Any bpy.ops operator, with the target selected and active "
                 "(shade smooth, subdivide, loop cut, primitives, selection)",
        "verbs": {
            "call": {"name": Str, "*": Any_},
        },
        "apply": _operator_apply,
    },
    "data": {
        "label": "Datablock-level edits: custom properties, vertex groups, shape keys",
        "verbs": {
            "props_list": {},
            "props_set": {"key": Str, "value": Any_},
            "props_remove": {"key": Str},
            "vgroup_list": {},
            "vgroup_add": {"name": Str},
            "vgroup_assign": {"name": Str, "verts": Any_, "weight": Float},
            "vgroup_remove": {"name": Str},
            "shapekey_list": {},
            "shapekey_add": {"name": Str},
            "shapekey_set": {"name": Str, "value": Float},
            "color_list": {},
            "color_create": {"name": Str, "domain": Str, "data_type": Str},
            "color_set": {"name": Str, "color": Any_, "indices": Any_},
            "color_remove": {"name": Str},
            "weight_normalize": {"lock_active": Bool},
            "weight_clean": {"limit": Float, "keep_single": Bool},
            "weight_limit_total": {"limit": Int},
            "weight_smooth": {"name": Str, "factor": Float, "repeat": Int, "expand": Float},
            "weight_brush": {"name": Str, "center": Vec3, "radius": Float, "weight": Float,
                             "strength": Float, "falloff": Str},
        },
        "apply": _data_apply,
    },
}


def _catalog_extras(domain: str) -> dict:
    """Modifier discovery data: the type whitelist and the reference map."""
    if domain != "modifier":
        return {}
    return {"types": sorted(MODIFIER_TYPES),
            "references": {key: sorted(spec) for key, spec in plan.MODIFIER_REFS.items()}}


def catalog(domain: str = "", verb: str = "") -> dict:
    if not domain:
        return {"domains": [{"name": name, "label": data["label"], "verbs": sorted(data["verbs"])}
                            for name, data in DOMAINS.items()]}
    data = DOMAINS.get(domain)
    if data is None:
        raise CommandError("E_BAD_ARGS", f"unknown domain {domain!r}")
    extras = _catalog_extras(domain)
    if not verb:
        return {"domain": domain, "label": data["label"],
                "verbs": {name: sorted(schema) for name, schema in data["verbs"].items()},
                **extras}
    schema = data["verbs"].get(verb)
    if schema is None:
        raise CommandError("E_BAD_ARGS", f"{domain} has no verb {verb!r}")
    from bkit.catalog_help import describe
    return {"domain": domain, "verb": verb, "props": schema, **extras,
            **describe(domain, verb, data)}


def validate(target: str, domain: str, verb: str, props: dict,
             allow_missing: bool = False) -> tuple[Any, dict]:
    data = DOMAINS.get(domain)
    if data is None:
        raise CommandError("E_BAD_ARGS", f"unknown domain {domain!r}")
    schema = data["verbs"].get(verb)
    if schema is None:
        raise CommandError("E_BAD_ARGS", f"{domain} has no verb {verb!r}")
    target_kind = data.get("target_kind", "object")
    optional = verb in data.get("no_target_verbs", ())
    # A verb can take the name of an object that does not exist yet (it creates
    # it). The target stays mandatory, it just is not looked up before apply.
    unresolved = verb in data.get("unresolved_target_verbs", ())
    if not isinstance(target, str) or (not target and not optional):
        raise CommandError("E_BAD_ARGS", "target must be one name")
    if not isinstance(props, dict):
        raise CommandError("E_BAD_ARGS", "props must be an object")
    from bkit.catalog_help import required_fields
    missing = [key for key in required_fields(domain, verb) if key not in props]
    if missing:
        code = "E_NOT_FOUND" if (domain, verb) == ("object", "empty_image") else "E_BAD_ARGS"
        raise CommandError(code, f"missing props for {domain}.{verb}: {', '.join(missing)}", fields=missing)
    unknown = [key for key in props if key not in schema and "*" not in schema]
    if unknown:
        raise CommandError("E_BAD_ARGS", f"unknown props for {domain}.{verb}: {sorted(unknown)}")
    checked = {}
    for key, value in props.items():
        kind = schema.get(key, Any_)
        checked[key] = _coerce(value, kind, key)
    if target_kind == "object":
        # allow_missing lets a dry run validate a step whose target an earlier
        # step in the same batch is about to create.
        obj = None if optional or unresolved else (
            bpy.data.objects.get(target) if allow_missing else _object(target))
    else:
        obj = None
    precheck = data.get("precheck")
    if precheck is not None:
        precheck(target, verb, checked)
    return obj, checked


def edit(target: str, domain: str, verb: str, props: dict) -> dict:
    obj, checked = validate(target, domain, verb, props)
    result = DOMAINS[domain]["apply"](target, obj, verb, checked)
    return {"target": target, "domain": domain, "verb": verb, **result}

from bkit import domains_rig as _ext_rig  # noqa: E402
DOMAINS.update(_ext_rig.DOMAINS)
# Extension domains live in their own modules; registration stays at the end so
# the table above is untouched.
from bkit import domains_render as _ext_render
DOMAINS.update(_ext_render.DOMAINS)
from bkit import domains_compositing as _ext_compositing
DOMAINS.update(_ext_compositing.DOMAINS)
from bkit import domains_stage as _ext_stage
DOMAINS.update(_ext_stage.DOMAINS)

from bkit import domains_shading as _ext_shading
DOMAINS.update(_ext_shading.DOMAINS)

# geometry branch: geometry nodes, headless sculpt and mesh completion
from bkit import domains_geometry_nodes as _ext_geometry_nodes
DOMAINS.update(_ext_geometry_nodes.DOMAINS)
from bkit import domains_sculpt as _ext_sculpt
DOMAINS.update(_ext_sculpt.DOMAINS)
from bkit import domains_meshx as _ext_meshx
DOMAINS.update(_ext_meshx.DOMAINS)

# curve branch: curve / text / metaball / volume / point cloud / hair curves
from bkit import domains_curves as _ext_curves
DOMAINS.update(_ext_curves.DOMAINS)

# mesh editing layer: selection sets, delete, fill/grid_fill/bridge, local
# vertex transform and merge semantics on the existing mesh domain
from bkit import domains_mesh_editing as _ext_mesh_editing
_ext_mesh_editing.install(DOMAINS["mesh"])

# lattice domain: control-point deform cages
from bkit import domains_lattice as _ext_lattice
DOMAINS.update(_ext_lattice.DOMAINS)

# workflow gates: opt-in measure -> plan -> model -> review -> verify
from bkit import domains_workflow as _ext_workflow
DOMAINS.update(_ext_workflow.DOMAINS)

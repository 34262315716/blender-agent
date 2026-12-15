"""UV, texture and material-shading domains.

Three domains live in this one module so addon/bkit/domains.py keeps a single
registry:

* uv      - per-object UV layers, unwrapping, seams, packing, transforms
* texture - legacy texture datablocks and image datablocks (load/pack/color)
* shading - Principled BSDF inputs, image texture links, auto UV, slot fills

Why some verbs are pure data edits and some are operators:

* bpy.ops.uv.* refuse to run outside EDIT mode (poll() is False in OBJECT
  mode), so every operator runs behind _run_in_edit, which restores the
  previous mode, active object and object selection in a finally block.
* bpy.ops.uv.project_from_view additionally needs a 3D viewport; it is False
  in a background Blender, so uv.project_from_view computes the planar
  projection from mesh data itself.
* mark_seam / clear_seam / uv.transform only touch mesh data; they work in
  any mode and never change the user's editing state.

All errors are CommandError with the usual E_BAD_ARGS / E_NOT_FOUND /
E_CONFLICT / E_INTERNAL codes.
"""

from __future__ import annotations

import math
import os
from typing import Any

import bpy

from bkit.protocol import CommandError

Str = "str"
Float = "float"
Int = "int"
Bool = "bool"
Any_ = "any"


# --------------------------------------------------------------------- utils


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _number(value: Any, name: str) -> float:
    if not _is_number(value):
        raise CommandError("E_BAD_ARGS", f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise CommandError("E_BAD_ARGS", f"{name} must be finite")
    return number


def _unit(value: Any, name: str) -> float:
    number = _number(value, name)
    if number < 0.0 or number > 1.0:
        raise CommandError("E_BAD_ARGS", f"{name} must be within 0..1, got {number:g}")
    return number


def _vec2(value: Any, name: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise CommandError("E_BAD_ARGS", f"{name} must be two numbers")
    return [_number(item, f"{name}[{axis}]") for axis, item in enumerate(value)]


def _vec2_or_default(value: Any, name: str, default: tuple[float, float]) -> list[float]:
    if value is None:
        return list(default)
    return _vec2(value, name)


def _string(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CommandError("E_BAD_ARGS", f"{name} must be a non-empty string")
    return value.strip()


def _object(name: str) -> Any:
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
    return obj


def _material(name: str) -> Any:
    material = bpy.data.materials.get(name)
    if material is None:
        raise CommandError("E_NOT_FOUND", f"no material named {name!r}")
    return material


def _image(name: str) -> Any:
    image = bpy.data.images.get(name)
    if image is None:
        raise CommandError("E_NOT_FOUND", f"no image named {name!r}")
    return image


def _mesh_data(obj: Any) -> Any:
    if obj.type != "MESH" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{obj.name!r} is {obj.type}, not a MESH")
    return obj.data


def _index_list(value: Any, total: int, name: str) -> list[int] | None:
    """Validate an optional index selection; None means every element."""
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


def _raw_index_list(value: Any, name: str) -> list[int] | None:
    """Type-check an index list without knowing the mesh size (precheck)."""
    if value is None:
        return None
    if not isinstance(value, (list, tuple)):
        raise CommandError("E_BAD_ARGS", f"{name} must be a list of indices")
    if not value:
        raise CommandError("E_BAD_ARGS", f"{name} must not be empty; omit it to select everything")
    for position, raw in enumerate(value):
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise CommandError("E_BAD_ARGS", f"{name}[{position}] must be an integer index")
        if raw < 0:
            raise CommandError("E_BAD_ARGS", f"{name}[{position}] must be >= 0")
    return list(value)


# ------------------------------------------------------------------ edit mode
#
# Operator verbs must run with the object in EDIT mode. The guard below also
# makes the object the only selected object (operator selection is object
# level, mesh selection is element level), and it restores everything it
# changed even when the operator raises.


def _scene_objects(context: Any) -> list[Any]:
    view_layer = getattr(context, "view_layer", None)
    objects = getattr(view_layer, "objects", None) if view_layer is not None else None
    if objects is not None:
        try:
            return list(objects)
        except TypeError:
            pass
    scene = getattr(context, "scene", None)
    return list(getattr(scene, "objects", [])) if scene is not None else []


def _capture_object_selection(context: Any) -> list[tuple[Any, bool]]:
    saved: list[tuple[Any, bool]] = []
    for item in _scene_objects(context):
        try:
            saved.append((item, bool(item.select_get())))
        except (AttributeError, RuntimeError):
            continue
    return saved


def _capture_select(collection: Any) -> list[bool] | None:
    if collection is None:
        return None
    try:
        count = len(collection)
    except TypeError:
        return None
    values = [False] * count
    try:
        collection.foreach_get("select", values)
        return values
    except (AttributeError, RuntimeError, TypeError):
        pass
    try:
        return [bool(item.select) for item in collection]
    except AttributeError:
        return None


def _restore_select(collection: Any, values: list[bool] | None) -> None:
    if collection is None or values is None:
        return
    try:
        if len(collection) != len(values):
            return
    except TypeError:
        return
    try:
        collection.foreach_set("select", values)
        return
    except (AttributeError, RuntimeError, TypeError):
        pass
    for item, value in zip(collection, values):
        item.select = value


def _mesh_selection(mesh: Any) -> dict[str, list[bool] | None]:
    return {"vertices": _capture_select(getattr(mesh, "vertices", None)),
            "edges": _capture_select(getattr(mesh, "edges", None)),
            "polygons": _capture_select(getattr(mesh, "polygons", None))}


def _restore_mesh_selection(mesh: Any, saved: dict[str, list[bool] | None]) -> None:
    _restore_select(getattr(mesh, "vertices", None), saved.get("vertices"))
    _restore_select(getattr(mesh, "edges", None), saved.get("edges"))
    _restore_select(getattr(mesh, "polygons", None), saved.get("polygons"))


def _restore_edit_state(context: Any, original_mode: str, original_active: Any,
                        selection: list[tuple[Any, bool]], mesh: Any,
                        saved_selection: dict[str, list[bool] | None]) -> list[str]:
    errors: list[str] = []
    view_layer = getattr(context, "view_layer", None)

    def attempt(label: str, action: Any) -> None:
        try:
            action()
        except Exception as exc:  # noqa: BLE001 - collected for the caller
            errors.append(f"{label}: {type(exc).__name__}: {exc}")

    if getattr(context, "mode", "OBJECT") != "OBJECT":
        attempt("leave edit mode", lambda: bpy.ops.object.mode_set(mode="OBJECT"))
    attempt("restore mesh selection", lambda: _restore_mesh_selection(mesh, saved_selection))
    for item, selected in selection:
        attempt(f"select {getattr(item, 'name', '?')}",
                lambda item=item, selected=selected: item.select_set(selected))
    if original_active is not None and view_layer is not None:
        attempt("restore active object",
                lambda: setattr(view_layer.objects, "active", original_active))
        if str(original_mode).startswith("EDIT"):
            attempt("re-enter edit mode", lambda: bpy.ops.object.mode_set(mode="EDIT"))
    return errors


def _run_in_edit(obj: Any, action: Any) -> tuple[Any, dict]:
    """Run *action* with obj in EDIT mode, then restore the previous state.

    Returns (action_result, info). Any exception from the action is re-raised
    after the state is restored; a failure to restore is reported as
    E_INTERNAL only when the action itself succeeded.
    """
    context = bpy.context
    view_layer = context.view_layer
    original_mode = str(getattr(context, "mode", "OBJECT"))
    original_active = getattr(view_layer.objects, "active", None)
    selection = _capture_object_selection(context)
    mesh = obj.data
    saved_selection = _mesh_selection(mesh)
    failure: BaseException | None = None
    result: Any = None
    try:
        if original_mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        view_layer.objects.active = obj
        for item in _scene_objects(context):
            item.select_set(item is obj)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        result = action()
    except BaseException as exc:  # noqa: BLE001 - restored then re-raised
        failure = exc
    finally:
        errors = _restore_edit_state(context, original_mode, original_active,
                                     selection, mesh, saved_selection)
    if failure is not None:
        raise failure
    if errors:
        raise CommandError("E_INTERNAL", "could not restore the edit state: " + "; ".join(errors))
    return result, {"mode_before": original_mode,
                    "mode_after": str(getattr(context, "mode", "OBJECT")),
                    "restored": True}


def _operator_result(path: str, result: Any) -> dict:
    finished = result is None or "FINISHED" in result
    if not finished:
        raise CommandError("E_INTERNAL", f"{path} returned {result!r}")
    return {"operator": path, "result": list(result) if result else ["FINISHED"]}


# ------------------------------------------------------------------------ uv


UV_METHODS = ("smart_project", "angle_based", "cube_project",
              "cylinder_project", "sphere_project", "lightmap_pack")

UV_METHOD_OPERATORS = {
    "smart_project": "uv.smart_project",
    "angle_based": "uv.unwrap",
    "cube_project": "uv.cube_project",
    "cylinder_project": "uv.cylinder_project",
    "sphere_project": "uv.sphere_project",
    "lightmap_pack": "uv.lightmap_pack",
}


def _uv_layers(mesh: Any) -> Any:
    layers = getattr(mesh, "uv_layers", None)
    if layers is None:
        raise CommandError("E_BAD_ARGS", f"mesh {mesh.name!r} has no uv_layers")
    return layers


def _public_uv_layers(mesh: Any) -> list[Any]:
    """Real UV layers; Blender hides an internal ".uv_select_*" layer in EDIT."""
    return [layer for layer in _uv_layers(mesh) if not str(layer.name).startswith(".")]


def _active_uv_layer(mesh: Any) -> Any:
    layers = _uv_layers(mesh)
    active = getattr(layers, "active", None)
    if active is not None and not str(active.name).startswith("."):
        return active
    public = _public_uv_layers(mesh)
    return public[0] if public else None


def _find_uv_layer(mesh: Any, name: str) -> Any:
    wanted = _string(name, "name")
    layers = _public_uv_layers(mesh)
    for layer in layers:
        if layer.name == wanted:
            return layer
    available = ", ".join(layer.name for layer in layers) or "none"
    raise CommandError("E_NOT_FOUND", f"mesh {mesh.name!r} has no UV layer {wanted!r}; have: {available}")


def _ensure_uv_layer(mesh: Any) -> tuple[Any, bool]:
    layer = _active_uv_layer(mesh)
    if layer is not None:
        return layer, False
    layers = _uv_layers(mesh)
    created = layers.new(name="UVMap")
    try:
        layers.active_index = len(layers) - 1
    except (AttributeError, TypeError):
        pass
    return created, True


def _loop_count(mesh: Any) -> int:
    return int(getattr(mesh, "loop_total", 0)) or len(getattr(mesh, "loops", []))


def _uv_layers_summary(mesh: Any) -> dict:
    extra = getattr(mesh, "uv_layers", None)
    active = _active_uv_layer(mesh)
    active_name = active.name if active is not None else None
    entries = []
    for layer in _public_uv_layers(mesh):
        entries.append({
            "name": layer.name,
            "active": layer.name == active_name,
            "active_render": bool(getattr(layer, "active_render", False)),
            "loops": len(getattr(layer, "data", [])),
        })
    return {"uv_layers": entries, "active": active_name,
            "count": len(entries), "loops": _loop_count(mesh),
            "internal_layers": [layer.name for layer in extra
                                if str(layer.name).startswith(".")] if extra is not None else []}


def _uv_operator_kwargs(method: str, margin: float) -> dict:
    if method == "smart_project":
        return {"island_margin": margin, "correct_aspect": True}
    if method == "angle_based":
        return {"method": "ANGLE_BASED", "margin": margin}
    if method == "lightmap_pack":
        return {"PREF_CONTEXT": "ALL_FACES", "PREF_MARGIN_DIV": margin}
    if method == "cube_project":
        return {"cube_size": 1.0, "correct_aspect": True}
    return {"correct_aspect": True}  # cylinder / sphere


def _call_uv_operator(method: str, margin: float) -> dict:
    path = UV_METHOD_OPERATORS[method]
    target = bpy.ops
    for part in path.split("."):
        target = getattr(target, part)
    try:
        result = target(**_uv_operator_kwargs(method, margin))
    except Exception as exc:  # noqa: BLE001 - the operator is the failure
        raise CommandError("E_INTERNAL", f"{path} failed: {exc}") from exc
    return _operator_result(path, result)


def _uv_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    mesh = _mesh_data(obj)
    if verb == "list":
        return {"object": obj.name, **_uv_layers_summary(mesh)}
    if verb == "create":
        name = _string(props.get("name"), "name")
        layers = _uv_layers(mesh)
        if any(layer.name == name for layer in layers):
            raise CommandError("E_CONFLICT", f"{obj.name!r} already has a UV layer named {name!r}")
        layer = layers.new(name=name)
        try:
            layers.active_index = len(layers) - 1
        except (AttributeError, TypeError):
            pass
        return {"object": obj.name, "created": layer.name, **_uv_layers_summary(mesh)}
    if verb == "set_active":
        layer = _find_uv_layer(mesh, props.get("name"))
        layers = _uv_layers(mesh)
        index = [candidate for candidate in layers].index(layer)
        try:
            layers.active_index = index
        except (AttributeError, TypeError):
            if hasattr(layer, "active"):
                layer.active = True
        return {"object": obj.name, "active": layer.name, **_uv_layers_summary(mesh)}
    if verb == "unwrap":
        method = _string(props.get("method", "smart_project"), "method")
        if method not in UV_METHODS:
            raise CommandError("E_BAD_ARGS",
                               f"unknown unwrap method {method!r}; use {list(UV_METHODS)}")
        margin = _unit(props.get("margin", 0.001), "margin")
        layer, created = _ensure_uv_layer(mesh)
        before = len(getattr(layer, "data", []))

        def action() -> dict:
            # Reading UV data while still in EDIT mode returns the internal
            # selection layer, so the caller re-reads the layer afterwards.
            return _call_uv_operator(method, margin)

        result, info = _run_in_edit(obj, action)
        active = _active_uv_layer(mesh)
        return {"object": obj.name, "method": method, "margin": margin,
                "margin_applied": method in ("smart_project", "angle_based", "lightmap_pack"),
                "created_layer": created, "uv_loops_before": before,
                "uv_layer": active.name if active is not None else None,
                "uv_loops": len(getattr(active, "data", [])) if active is not None else 0,
                **result, **info}
    if verb in ("mark_seam", "clear_seam"):
        edges = _index_list(props.get("edges"), len(mesh.edges), "edges")
        picked = edges if edges is not None else list(range(len(mesh.edges)))
        wanted = verb == "mark_seam"
        for index in picked:
            mesh.edges[index].use_seam = wanted
        return {"object": obj.name, "seams": wanted, "edges": len(picked),
                "indices": picked[:64], "truncated": len(picked) > 64}
    if verb == "pack":
        margin = _unit(props.get("margin", 0.001), "margin")
        rotate = props.get("rotate", True)
        if not isinstance(rotate, bool):
            raise CommandError("E_BAD_ARGS", "rotate must be a boolean")
        if _active_uv_layer(mesh) is None:
            raise CommandError("E_NOT_FOUND", f"{obj.name!r} has no UV layer to pack")

        def action() -> dict:
            try:
                result = bpy.ops.uv.pack_islands(rotate=rotate, margin=margin)
            except Exception as exc:  # noqa: BLE001
                raise CommandError("E_INTERNAL", f"uv.pack_islands failed: {exc}") from exc
            return _operator_result("uv.pack_islands", result)

        result, info = _run_in_edit(obj, action)
        active = _active_uv_layer(mesh)
        return {"object": obj.name, "uv_layer": active.name if active is not None else None,
                "rotate": rotate, "margin": margin, **result, **info}
    if verb == "transform":
        layer = _active_uv_layer(mesh)
        if layer is None:
            raise CommandError("E_NOT_FOUND", f"{obj.name!r} has no UV layer to transform")
        scale = _vec2_or_default(props.get("uv_scale"), "uv_scale", (1.0, 1.0))
        offset = _vec2_or_default(props.get("uv_offset"), "uv_offset", (0.0, 0.0))
        angle = _number(props.get("uv_rotate", 0.0), "uv_rotate")
        cos = math.cos(angle)
        sin = math.sin(angle)
        data = getattr(layer, "data", [])
        umin = vmin = float("inf")
        umax = vmax = float("-inf")
        for item in data:
            u, v = float(item.uv[0]), float(item.uv[1])
            u = (u - 0.5) * scale[0] + 0.5
            v = (v - 0.5) * scale[1] + 0.5
            if angle:
                du, dv = u - 0.5, v - 0.5
                u, v = 0.5 + du * cos - dv * sin, 0.5 + du * sin + dv * cos
            u += offset[0]
            v += offset[1]
            item.uv = (u, v)
            umin, umax = min(umin, u), max(umax, u)
            vmin, vmax = min(vmin, v), max(vmax, v)
        return {"object": obj.name, "uv_layer": layer.name, "loops": len(data),
                "uv_scale": scale, "uv_offset": offset, "uv_rotate": angle,
                "bounds": [round(umin, 6), round(vmin, 6), round(umax, 6), round(vmax, 6)]
                if data else None}
    if verb == "project_from_view":
        axis = _string(props.get("axis", "Z"), "axis").upper()
        if axis not in ("X", "Y", "Z"):
            raise CommandError("E_BAD_ARGS", "axis must be X, Y or Z")
        layer, created = _ensure_uv_layer(mesh)
        u_axis, v_axis = {"X": (1, 2), "Y": (0, 2), "Z": (0, 1)}[axis]
        loops = getattr(mesh, "loops", [])
        vertices = getattr(mesh, "vertices", [])
        coords = []
        for loop in loops:
            vertex = vertices[loop.vertex_index]
            co = vertex.co
            coords.append((float(co[u_axis]), float(co[v_axis])))
        if coords:
            us = [pair[0] for pair in coords]
            vs = [pair[1] for pair in coords]
            umin, umax = min(us), max(us)
            vmin, vmax = min(vs), max(vs)
            uspan = umax - umin
            vspan = vmax - vmin
        data = getattr(layer, "data", [])
        for index, item in enumerate(data):
            if index < len(coords):
                u, v = coords[index]
                u = (u - umin) / uspan if coords and uspan else 0.5
                v = (v - vmin) / vspan if coords and vspan else 0.5
            else:
                u = v = 0.5
            item.uv = (u, v)
        return {"object": obj.name, "uv_layer": layer.name, "created_layer": created,
                "axis": axis, "loops": len(data)}
    raise CommandError("E_BAD_ARGS", f"unsupported uv verb {verb!r}")


def _uv_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create" or verb == "set_active":
        _string(props.get("name"), "name")
    elif verb == "unwrap":
        method = props.get("method", "smart_project")
        if not isinstance(method, str) or method not in UV_METHODS:
            raise CommandError("E_BAD_ARGS", f"method must be one of {list(UV_METHODS)}")
        _unit(props.get("margin", 0.001), "margin")
    elif verb in ("mark_seam", "clear_seam"):
        _raw_index_list(props.get("edges"), "edges")
    elif verb == "pack":
        _unit(props.get("margin", 0.001), "margin")
        if "rotate" in props and not isinstance(props["rotate"], bool):
            raise CommandError("E_BAD_ARGS", "rotate must be a boolean")
    elif verb == "transform":
        if "uv_scale" in props:
            _vec2(props["uv_scale"], "uv_scale")
        if "uv_offset" in props:
            _vec2(props["uv_offset"], "uv_offset")
        if "uv_rotate" in props:
            _number(props["uv_rotate"], "uv_rotate")
    elif verb == "project_from_view":
        axis = props.get("axis", "Z")
        if not isinstance(axis, str) or axis.upper() not in ("X", "Y", "Z"):
            raise CommandError("E_BAD_ARGS", "axis must be X, Y or Z")


# ------------------------------------------------------------------- texture


# Blender 5.1 dropped WAVE / BRICK / CHECKER; the list below is what this
# build can actually create, and the module checks bpy.types.Texture at
# runtime so a newer build can add more.
TEXTURE_TYPES = ("IMAGE", "NOISE", "VORONOI", "CLOUDS", "MUSGRAVE", "MAGIC",
                 "STUCCI", "WOOD", "BLEND", "DISTORTED_NOISE", "MARBLE", "NONE")


def _texture_type_ids() -> list[str]:
    try:
        prop = bpy.types.Texture.bl_rna.properties["type"]
        return [str(item.identifier) for item in prop.enum_items]
    except (AttributeError, KeyError, TypeError):
        return []


def _check_texture_type(kind: Any) -> str:
    value = _string(kind, "type").upper()
    available = _texture_type_ids()
    if available and value not in available:
        raise CommandError("E_BAD_ARGS",
                           f"Blender does not support texture type {value!r}; available: {available}")
    if not available and value in ("WAVE", "BRICK", "CHECKER"):
        raise CommandError("E_BAD_ARGS",
                           f"texture type {value!r} was removed in Blender 5.x; "
                           f"available: {list(TEXTURE_TYPES)}")
    return value


def _image_or_name(value: Any) -> Any:
    if isinstance(value, str):
        return _image(value)
    return value


def _apply_props(owner: Any, props: dict, skip: tuple[str, ...]) -> list[str]:
    applied: list[str] = []
    for key, value in props.items():
        if key in skip:
            continue
        if key == "image":
            value = _image_or_name(value)
        elif key in ("color_space", "colorspace"):
            settings = getattr(owner, "colorspace_settings", None)
            if settings is None:
                raise CommandError("E_BAD_ARGS", f"{type(owner).__name__} has no colorspace_settings")
            try:
                settings.name = value
            except (TypeError, ValueError) as exc:
                raise CommandError("E_BAD_ARGS", f"cannot set color space {value!r}: {exc}") from exc
            applied.append("color_space")
            continue
        if not hasattr(owner, key):
            raise CommandError("E_BAD_ARGS", f"{type(owner).__name__} has no property {key!r}")
        try:
            setattr(owner, key, value)
        except (TypeError, ValueError, AttributeError) as exc:
            raise CommandError("E_BAD_ARGS", f"cannot set {type(owner).__name__}.{key}: {exc}") from exc
        applied.append(key)
    return applied


def _packed(image: Any) -> bool:
    return bool(getattr(image, "packed_file", None))


def _image_summary(image: Any) -> dict:
    size = list(getattr(image, "size", []))
    return {"name": image.name, "size": size[:2], "channels": int(getattr(image, "channels", 0)),
            "packed": _packed(image),
            "colorspace": getattr(getattr(image, "colorspace_settings", None), "name", None),
            "source": getattr(image, "source", None),
            "filepath": getattr(image, "filepath", "")}


def _texture_summary(texture: Any) -> dict:
    image = getattr(texture, "image", None)
    return {"name": texture.name, "type": getattr(texture, "type", None),
            "image": image.name if image is not None else None,
            "size": list(getattr(image, "size", []))[:2] if image is not None else None}


def _texture_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        kind = _check_texture_type(props.get("type"))
        name = props.get("name") or target
        name = _string(name, "name")
        if bpy.data.textures.get(name) is not None:
            raise CommandError("E_CONFLICT", f"a texture named {name!r} already exists")
        try:
            texture = bpy.data.textures.new(name, type=kind)
        except (TypeError, ValueError, RuntimeError) as exc:
            raise CommandError("E_BAD_ARGS", f"cannot create texture type {kind!r}: {exc}") from exc
        applied = _apply_props(texture, props, ("type", "name"))
        return {"created": texture.name, "type": texture.type, "set": applied}
    if verb == "load_image":
        raw = _string(props.get("path"), "path")
        path = os.path.abspath(os.path.expanduser(raw))
        if not os.path.isfile(path):
            raise CommandError("E_NOT_FOUND", f"no image file at {path!r}")
        name = props.get("name")
        if name is not None:
            name = _string(name, "name")
            existing = bpy.data.images.get(name)
            if existing is not None and os.path.abspath(getattr(existing, "filepath", "") or "") != path:
                raise CommandError("E_CONFLICT", f"an image named {name!r} already exists")
        try:
            image = bpy.data.images.load(path, check_existing=True)
        except RuntimeError as exc:
            raise CommandError("E_NOT_FOUND", f"cannot load {path!r}: {exc}") from exc
        if name is not None and image.name != name:
            image.name = name
        return {"loaded": image.name, **_image_summary(image)}
    if verb == "set":
        name = _string(props.get("name") or target, "name")
        texture = bpy.data.textures.get(name)
        if texture is not None:
            applied = _apply_props(texture, props, ("name",))
            return {"kind": "texture", "name": texture.name, "set": applied}
        image = bpy.data.images.get(name)
        if image is not None:
            applied = _apply_props(image, props, ("name",))
            return {"kind": "image", "name": image.name, "set": applied}
        raise CommandError("E_NOT_FOUND", f"no texture or image named {name!r}")
    if verb in ("pack", "unpack"):
        name = _string(props.get("name") or target, "name")
        texture = bpy.data.textures.get(name)
        image = bpy.data.images.get(name)
        kind = "image"
        if texture is not None:
            kind = "texture"
            image = getattr(texture, "image", None)
            if image is None:
                raise CommandError("E_BAD_ARGS", f"texture {name!r} has no image to {verb}")
        if image is None:
            raise CommandError("E_NOT_FOUND", f"no texture or image named {name!r}")
        if verb == "pack":
            if _packed(image):
                note = "already packed"
            else:
                try:
                    image.pack()
                except RuntimeError as exc:
                    raise CommandError("E_INTERNAL", f"cannot pack {image.name!r}: {exc}") from exc
                note = "packed"
        else:
            if not _packed(image):
                note = "not packed"
            else:
                try:
                    image.unpack(method="WRITE_LOCAL")
                except RuntimeError as exc:
                    raise CommandError("E_INTERNAL", f"cannot unpack {image.name!r}: {exc}") from exc
                note = "unpacked"
        return {"kind": kind, "name": name, "image": image.name, "packed": _packed(image),
                "filepath": getattr(image, "filepath", ""), "note": note}
    if verb == "bake":
        name = _string(props.get("object"), "object")
        obj = bpy.data.objects.get(name)
        if obj is None:
            raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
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
        kwargs = {"type": str(props.get("type", "DIFFUSE")).upper()}
        for key in ("margin", "use_selected_to_active", "cage_extrusion",
                    "max_ray_distance", "pass_filter"):
            if key in props:
                kwargs[key] = props[key]
        try:
            result = bpy.ops.object.bake(**kwargs)
        except (AttributeError, RuntimeError, TypeError) as exc:
            raise CommandError("E_OPERATOR", f"bake failed: {exc}") from exc
        if "FINISHED" not in result:
            raise CommandError("E_OPERATOR", f"bake failed: {result}")
        return {"object": obj.name, "baked": True, "type": kwargs["type"]}
    if verb == "list":
        return {"textures": [_texture_summary(texture) for texture in bpy.data.textures],
                "images": [_image_summary(image) for image in bpy.data.images]}
    if verb == "remove":
        name = _string(props.get("name") or target, "name")
        texture = bpy.data.textures.get(name)
        if texture is not None:
            bpy.data.textures.remove(texture)
            return {"removed": name, "kind": "texture"}
        image = bpy.data.images.get(name)
        if image is not None:
            bpy.data.images.remove(image)
            return {"removed": name, "kind": "image"}
        raise CommandError("E_NOT_FOUND", f"no texture or image named {name!r}")
    raise CommandError("E_BAD_ARGS", f"unsupported texture verb {verb!r}")


def _texture_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create":
        _check_texture_type(props.get("type"))
        _string(props.get("name") or target, "name")
    elif verb == "load_image":
        raw = _string(props.get("path"), "path")
        if not os.path.isabs(os.path.expanduser(raw)):
            raise CommandError("E_BAD_ARGS", "path must be an absolute path")
        if "name" in props:
            _string(props["name"], "name")
    elif verb in ("set", "pack", "unpack", "remove"):
        _string(props.get("name") or target, "name")
    elif verb == "bake":
        _string(props.get("object"), "object")


# ------------------------------------------------------------------- shading


PRINCIPLED_TYPE = "BSDF_PRINCIPLED"

# Normalized spellings that all mean the Principled BSDF node. Blender names
# the node "Principled BSDF" in English and "原理化 BSDF" in Chinese; the
# node.type stays BSDF_PRINCIPLED in both. The type check is the reliable
# route, the aliases keep an explicit node name working.
PRINCIPLED_ALIASES = {"principledbsdf", "principled", "原理化bsdf", "原理化"}

# Normalized input spellings -> the English socket name Blender exposes to
# Python even when the UI is localized (verified on 5.1 zh_HANS).
INPUT_ALIASES = {
    "basecolor": "Base Color", "基础色": "Base Color",
    "metallic": "Metallic", "金属度": "Metallic", "金属": "Metallic",
    "roughness": "Roughness", "粗糙度": "Roughness",
    "ior": "IOR", "折射率": "IOR",
    "alpha": "Alpha", "透明度": "Alpha",
    "normal": "Normal", "法线": "Normal",
    "emissioncolor": "Emission Color", "emission": "Emission Color",
    "自发光颜色": "Emission Color", "自发光": "Emission Color",
    "emissionstrength": "Emission Strength", "自发光强度": "Emission Strength",
    "transmissionweight": "Transmission Weight", "transmission": "Transmission Weight",
    "subsurfaceradius": "Subsurface Radius",
    "subsurfaceweight": "Subsurface Weight", "subsurface": "Subsurface Weight",
    "speculariorlevel": "Specular IOR Level", "specular": "Specular IOR Level",
    "coatweight": "Coat Weight", "coat": "Coat Weight",
    "sheenweight": "Sheen Weight", "sheen": "Sheen Weight",
    "anisotropic": "Anisotropic",
}


def _normalize(text: Any) -> str:
    return "".join(str(text).split()).lower().replace("_", "")


def _material_tree(material: Any, create: bool = True) -> Any:
    tree = getattr(material, "node_tree", None)
    if tree is None and create:
        try:
            material.use_nodes = True
        except (AttributeError, TypeError) as exc:
            raise CommandError("E_BAD_ARGS",
                               f"material {material.name!r} cannot use nodes: {exc}") from exc
        tree = getattr(material, "node_tree", None)
    if tree is None:
        raise CommandError("E_BAD_ARGS", f"material {material.name!r} has no node tree")
    return tree


def _find_principled(material: Any) -> tuple[Any, str]:
    tree = _material_tree(material)
    for candidate_name in ("Principled BSDF", "原理化 BSDF"):
        node = tree.nodes.get(candidate_name)
        if node is not None and getattr(node, "type", None) == PRINCIPLED_TYPE:
            return node, "name"
    matches = [node for node in tree.nodes
               if getattr(node, "type", None) == PRINCIPLED_TYPE]
    for node in matches:
        if _normalize(getattr(node, "name", "")) in PRINCIPLED_ALIASES:
            return node, "alias"
    if len(matches) == 1:
        return matches[0], "type"
    if len(matches) > 1:
        named = ", ".join(node.name for node in matches)
        raise CommandError("E_BAD_ARGS",
                           f"material {material.name!r} has {len(matches)} Principled nodes "
                           f"({named}); rename one or pass it explicitly")
    raise CommandError("E_NOT_FOUND", f"material {material.name!r} has no Principled BSDF node")


def _ensure_output_link(tree: Any, principled: Any) -> None:
    outputs = [node for node in tree.nodes if getattr(node, "type", None) == "OUTPUT_MATERIAL"]
    if not outputs:
        output = tree.nodes.new("ShaderNodeOutputMaterial")
    else:
        output = outputs[0]
    surface = output.inputs.get("Surface")
    if surface is None:
        return
    for link in tree.links:
        if getattr(link, "to_socket", None) == surface:
            return
    tree.links.new(principled.outputs["BSDF"], surface)


def _ensure_principled(material: Any) -> tuple[Any, str]:
    try:
        return _find_principled(material)
    except CommandError as exc:
        if exc.code != "E_NOT_FOUND":
            raise
    tree = _material_tree(material)
    node = tree.nodes.new("ShaderNodeBsdfPrincipled")
    _ensure_output_link(tree, node)
    return node, "created"


def _resolve_input(node: Any, key: str) -> Any:
    socket = node.inputs.get(key)
    if socket is not None:
        return socket
    alias = INPUT_ALIASES.get(_normalize(key))
    if alias is not None:
        socket = node.inputs.get(alias)
        if socket is not None:
            return socket
    # Last chance: compare normalized socket names (handles spacing/case).
    wanted = _normalize(key)
    sockets = node.inputs.values() if hasattr(node.inputs, "values") else node.inputs
    for candidate in sockets:
        if _normalize(candidate.name) == wanted:
            return candidate
    available = ", ".join(socket.name for socket in sockets)
    raise CommandError("E_BAD_ARGS", f"Principled BSDF has no input {key!r}; have: {available}")


def _set_socket(socket: Any, value: Any, name: str) -> Any:
    current = socket.default_value
    try:
        length = len(current)
    except TypeError:
        length = None
    if length is not None:
        if not isinstance(value, (list, tuple)):
            raise CommandError("E_BAD_ARGS", f"{name} must be a list of {length} numbers")
        values = [_number(item, f"{name}[{index}]") for index, item in enumerate(value)]
        if len(values) == 3 and length == 4:
            values.append(1.0)
        if len(values) != length:
            raise CommandError("E_BAD_ARGS", f"{name} must be {length} numbers")
        socket.default_value = values
        return values
    if isinstance(value, (list, tuple)):
        raise CommandError("E_BAD_ARGS", f"{name} must be a single number")
    socket.default_value = _number(value, name)
    return socket.default_value


def _material_name(target: str, props: dict) -> str:
    return _string(props.get("material") or target, "material")


def _object_name(target: str, props: dict) -> str:
    return _string(props.get("object") or target, "object")


def _slot_entries(value: Any) -> list[tuple[int, str | None]]:
    if not isinstance(value, (list, tuple)) or not value:
        raise CommandError("E_BAD_ARGS", "slots must be a non-empty list")
    entries: list[tuple[int, str | None]] = []
    for position, item in enumerate(value):
        if isinstance(item, str):
            entries.append((position, _string(item, f"slots[{position}]")))
            continue
        if not isinstance(item, dict):
            raise CommandError("E_BAD_ARGS",
                               f"slots[{position}] must be a material name or "
                               "{slot, material}")
        slot = item.get("slot")
        if isinstance(slot, bool) or not isinstance(slot, int) or slot < 0:
            raise CommandError("E_BAD_ARGS", f"slots[{position}].slot must be an integer >= 0")
        material = item.get("material")
        if material is not None:
            material = _string(material, f"slots[{position}].material")
        entries.append((slot, material))
    return entries


def _materials_with_image(obj: Any) -> list[str]:
    found: list[str] = []
    for slot in getattr(obj, "material_slots", []):
        material = getattr(slot, "material", None)
        if material is None:
            continue
        tree = getattr(material, "node_tree", None)
        if tree is None:
            continue
        if any(getattr(node, "type", None) == "TEX_IMAGE" and getattr(node, "image", None)
               for node in tree.nodes):
            found.append(material.name)
    return found


def _shading_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "principled_set":
        name = _material_name(target, props)
        material = _material(name)
        node, how = _ensure_principled(material)
        applied: list[str] = []
        for key, value in props.items():
            if key == "material":
                continue
            socket = _resolve_input(node, key)
            _set_socket(socket, value, key)
            applied.append(socket.name)
        return {"material": material.name, "node": node.name, "found_by": how,
                "set": applied}
    if verb == "texture_link":
        name = _material_name(target, props)
        material = _material(name)
        image = _image(props.get("image"))
        socket_name = props.get("socket", "Base Color")
        tree = _material_tree(material)
        node, how = _ensure_principled(material)
        socket = _resolve_input(node, socket_name)
        for link in list(tree.links):
            if getattr(link, "to_socket", None) == socket:
                tree.links.remove(link)
        texture_node = tree.nodes.new("ShaderNodeTexImage")
        texture_node.image = image
        try:
            texture_node.location = (float(node.location[0]) - 320.0, float(node.location[1]))
        except (AttributeError, TypeError, ValueError):
            pass
        normal_map = None
        if socket.name == "Normal":
            normal_map = tree.nodes.new("ShaderNodeNormalMap")
            normal_map.location = (float(node.location[0]) - 160.0, float(node.location[1]) - 160.0)
            tree.links.new(texture_node.outputs["Color"], normal_map.inputs["Color"])
            tree.links.new(normal_map.outputs["Normal"], socket)
        else:
            tree.links.new(texture_node.outputs["Color"], socket)
        return {"material": material.name, "image": image.name, "socket": socket.name,
                "texture_node": texture_node.name,
                "normal_map": normal_map.name if normal_map else None,
                "found_by": how,
                "colorspace": getattr(getattr(image, "colorspace_settings", None),
                                      "name", None)}
    if verb == "auto_uv":
        name = _object_name(target, props)
        obj = _object(name)
        mesh = _mesh_data(obj)
        layer, created = _ensure_uv_layer(mesh)
        margin = _unit(props.get("margin", 0.001), "margin")

        def action() -> dict:
            return _call_uv_operator("smart_project", margin)

        result, info = _run_in_edit(obj, action)
        active = _active_uv_layer(mesh)
        return {"object": obj.name, "uv_layer": active.name if active is not None else None,
                "created_layer": created, "uv_loops": len(getattr(active, "data", []))
                if active is not None else 0,
                "materials_with_image": _materials_with_image(obj),
                "margin": margin, **result, **info}
    if verb == "material_slots":
        name = _object_name(target, props)
        obj = _object(name)
        entries = _slot_entries(props.get("slots"))
        if obj.data is None:
            raise CommandError("E_BAD_ARGS", f"{obj.name!r} has no data to carry materials")
        resolved: list[tuple[int, Any]] = []
        for slot, material_name in entries:
            material = None
            if material_name is not None:
                material = _material(material_name)
            resolved.append((slot, material))
        highest = max(slot for slot, _ in resolved)
        data_materials = getattr(obj.data, "materials", None)
        while len(obj.material_slots) <= highest:
            if data_materials is None:
                raise CommandError("E_BAD_ARGS",
                                   f"{obj.name!r} cannot grow material slots")
            data_materials.append(None)
        for slot, material in resolved:
            obj.material_slots[slot].material = material
        return {"object": obj.name,
                "slots": [slot.material.name if slot.material else None
                          for slot in obj.material_slots]}
    raise CommandError("E_BAD_ARGS", f"unsupported shading verb {verb!r}")


def _shading_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "principled_set":
        _material_name(target, props)
        inputs = [key for key in props if key != "material"]
        if not inputs:
            raise CommandError("E_BAD_ARGS", "principled_set needs at least one input")
    elif verb == "texture_link":
        _material_name(target, props)
        _string(props.get("image"), "image")
        if "socket" in props:
            _string(props["socket"], "socket")
    elif verb == "auto_uv":
        _object_name(target, props)
        _unit(props.get("margin", 0.001), "margin")
    elif verb == "material_slots":
        _object_name(target, props)
        _slot_entries(props.get("slots"))


# -------------------------------------------------------------------- domains

DOMAINS: dict[str, dict] = {
    "uv": {
        "label": "UV layers and unwrapping (list, create, active, unwrap, seams, pack, transform, planar projection)",
        "verbs": {
            "list": {},
            "create": {"name": Str},
            "set_active": {"name": Str},
            "unwrap": {"method": Str, "margin": Float},
            "mark_seam": {"edges": Any_},
            "clear_seam": {"edges": Any_},
            "pack": {"rotate": Bool, "margin": Float},
            "transform": {"uv_scale": Any_, "uv_offset": Any_, "uv_rotate": Float},
            "project_from_view": {"axis": Str},
        },
        "target_kind": "object",
        "precheck": _uv_precheck,
        "apply": _uv_apply,
    },
    "texture": {
        "label": "Texture and image datablocks (create, load, set, pack, list, remove)",
        "verbs": {
            "create": {"type": Str, "name": Str, "*": Any_},
            "load_image": {"path": Str, "name": Str},
            "set": {"name": Str, "*": Any_},
            "pack": {"name": Str},
            "unpack": {"name": Str},
            "list": {},
            "remove": {"name": Str},
            "bake": {"object": Str, "type": Str, "margin": Int, "use_selected_to_active": Bool,
                     "cage_extrusion": Float, "max_ray_distance": Float,
                     "pass_filter": Any_},
        },
        "target_kind": "texture",
        "no_target_verbs": ("create", "load_image", "set", "pack", "unpack", "list", "remove",
                            "bake"),
        "precheck": _texture_precheck,
        "apply": _texture_apply,
    },
    "shading": {
        "label": "Material shading (Principled inputs, image texture links, auto UV, slot fill)",
        "verbs": {
            "principled_set": {"material": Str, "*": Any_},
            "texture_link": {"material": Str, "image": Str, "socket": Str},
            "auto_uv": {"object": Str, "margin": Float},
            "material_slots": {"object": Str, "slots": Any_},
        },
        "target_kind": "material",
        "no_target_verbs": ("principled_set", "texture_link", "auto_uv", "material_slots"),
        "precheck": _shading_precheck,
        "apply": _shading_apply,
    },
}

"""Write domains: the data table that the tool surface reads from.

Adding capability means adding a row here, not a new tool. Every verb
declares its property types so a caller cannot silently pass a typo.
"""

from __future__ import annotations

import os
from typing import Any

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

from bkit import plan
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


def _set_props(target: Any, props: dict, skip: set[str]) -> list[str]:
    applied = []
    for key, value in props.items():
        if key in skip:
            continue
        if not hasattr(target, key):
            raise CommandError("E_BAD_ARGS", f"{type(target).__name__} has no property {key!r}")
        try:
            setattr(target, key, value)
        except (TypeError, ValueError, AttributeError) as exc:
            # A wrong enum/value used to surface as an opaque E_INTERNAL from
            # the socket layer; it is an argument error, so name it.
            raise CommandError("E_BAD_ARGS",
                               f"cannot set {type(target).__name__}.{key}: {exc}") from exc
        applied.append(key)
    return applied


def _lookup_ref(kind: str, name: str, where: str) -> Any:
    """Resolve a datablock name for a modifier/constraint property."""
    if kind == plan.REF_COLLECTION:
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


def _transform_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    before = {key: list(getattr(obj, key)) for key in ("location", "rotation_euler", "scale")}
    for key in ("location", "rotation_euler", "scale"):
        if key in props:
            setattr(obj, key, props[key])
    bpy.context.view_layer.update()
    after = {key: list(getattr(obj, key)) for key in ("location", "rotation_euler", "scale")}
    return {"before": before, "after": after}


# ------------------------------------------------------------------- modifier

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


def _modifier_settings(modifier: Any, props: dict) -> tuple[dict, list[str], list[dict]]:
    """Normalize modifier props and turn object/collection names into datablocks."""
    normalized, notes = plan.modifier_props(modifier.type, props)
    normalized, refs = plan.resolve_refs(
        normalized, plan.MODIFIER_REFS.get(modifier.type, {}), _lookup_ref,
        owner=f"modifier {modifier.name!r}",
    )
    return normalized, notes, refs


def _modifier_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    name = props.pop("name", "")
    if verb == "add":
        kind = props.pop("type", "")
        if not kind:
            raise CommandError("E_BAD_ARGS", "modifier add needs a type")
        if kind not in MODIFIER_TYPES:
            raise CommandError("E_BAD_ARGS", f"unsupported modifier type {kind!r}; see bkit_catalog")
        modifier = obj.modifiers.new(name or kind.title(), kind)
        settings, notes, refs = _modifier_settings(modifier, dict(props))
        applied = _set_props(modifier, settings, set())
        return {"name": modifier.name, "type": modifier.type, "set": applied,
                "refs": refs, "normalized": notes}
    modifier = _modifier_find(obj, name)
    if verb == "set":
        settings, notes, refs = _modifier_settings(modifier, dict(props))
        applied = _set_props(modifier, settings, set())
        return {"name": modifier.name, "type": modifier.type, "set": applied,
                "refs": refs, "normalized": notes}
    if verb == "remove":
        removed = modifier.name
        obj.modifiers.remove(modifier)
        return {"removed": removed}
    if verb == "move":
        index = props.pop("index", None)
        if not isinstance(index, int):
            raise CommandError("E_BAD_ARGS", "move needs an integer index")
        obj.modifiers.move(list(obj.modifiers).index(modifier), index)
        return {"name": modifier.name, "index": index}
    raise CommandError("E_BAD_ARGS", f"unsupported modifier verb {verb!r}")


# --------------------------------------------------------------------- object


def _fill_shape(data: Any, shape: str, size: float) -> None:
    """Give a new mesh real geometry; bmesh only, no window context needed."""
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
        else:
            raise CommandError("E_BAD_ARGS", f"unknown shape {shape!r}; use cube/plane/sphere/cylinder/empty")
        mesh.to_mesh(data)
    finally:
        mesh.free()
    data.update()


def _object_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        if bpy.data.objects.get(target) is not None:
            raise CommandError("E_CONFLICT", f"an object named {target!r} already exists")
        kind = props.get("type", "MESH")
        payload = plan.parse_mesh(props)
        if payload is not None and kind != "MESH":
            raise CommandError("E_BAD_ARGS", f"verts/faces build a MESH, not a {kind}")
        collection_name = str(props.get("collection", ""))
        if collection_name and bpy.data.collections.get(collection_name) is None:
            # Fail before any datablock exists, so a typo leaves no orphan.
            raise CommandError("E_NOT_FOUND", f"no collection named {collection_name!r}")
        data = None
        counts = None
        if kind == "MESH":
            data = bpy.data.meshes.new(target)
            if payload is None:
                _fill_shape(data, str(props.get("shape", "cube")), float(props.get("size", 1.0)))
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
        result = {"created": created.name, "type": kind, "collection": linked}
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
    if verb == "duplicate":
        collection_name = str(props.get("collection", ""))
        copy = obj.copy()
        if obj.data is not None:
            copy.data = obj.data.copy()
        linked = _link_object(copy, collection_name)
        return {"duplicated": copy.name, "collection": linked}
    raise CommandError("E_BAD_ARGS", f"unsupported object verb {verb!r}")


# ----------------------------------------------------------------------- mesh


def _mesh_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if obj.type != "MESH" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a MESH")
    before = [len(obj.data.vertices), len(obj.data.polygons)]
    mesh = bmesh.new()
    try:
        mesh.from_mesh(obj.data)
        mesh.faces.ensure_lookup_table()
        mesh.edges.ensure_lookup_table()
        # An optional index list restricts the edit to part of the mesh; the
        # indices are the ones bkit_query / object.create handed out.
        face_ids = plan.index_selection(props.get("faces"), len(mesh.faces), "faces")
        edge_ids = plan.index_selection(props.get("edges"), len(mesh.edges), "edges")
        faces = [mesh.faces[index] for index in face_ids] if face_ids is not None else list(mesh.faces)
        edges = [mesh.edges[index] for index in edge_ids] if edge_ids is not None else list(mesh.edges)
        if verb == "extrude":
            offset = Vector(props.get("offset", (0.0, 0.0, 0.0)))
            grown = bmesh.ops.extrude_face_region(mesh, geom=faces)
            moved = [item for item in grown["geom"] if isinstance(item, bmesh.types.BMVert)]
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
        mesh.to_mesh(obj.data)
    finally:
        mesh.free()
    obj.data.update()
    after = [len(obj.data.vertices), len(obj.data.polygons)]
    return {"before": {"verts": before[0], "faces": before[1]},
            "after": {"verts": after[0], "faces": after[1]},
            "selection": {"faces": len(faces), "edges": len(edges)} if face_ids or edge_ids else None}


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


IO_FORMATS = ("obj", "fbx", "gltf", "stl")


def _import_operator(fmt: str) -> Any:
    if fmt == "obj":
        return bpy.ops.wm.obj_import
    if fmt == "fbx":
        return bpy.ops.import_scene.fbx
    if fmt == "gltf":
        return bpy.ops.import_scene.gltf
    return bpy.ops.wm.stl_import


def _export_operator(fmt: str) -> Any:
    if fmt == "obj":
        return bpy.ops.wm.obj_export
    if fmt == "fbx":
        return bpy.ops.export_scene.fbx
    if fmt == "gltf":
        return bpy.ops.export_scene.gltf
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
        kwargs = _supported_kwargs(operator, {"filepath": path})
        operator(**kwargs)
        size = _file_size(path)
        return {"exported": path, "format": fmt, "bytes": size}
    if verb == "import":
        axis = plan.import_axis_kwargs(fmt, props)
        before = set(bpy.data.objects.keys())
        operator = _import_operator(fmt)
        operator(**_supported_kwargs(operator, {"filepath": path, **axis}))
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


def _schedule_new_file(empty: bool) -> bool:
    """Reload as a new file *after* the response leaves the socket.

    read_homefile reloads prefs and scripts, which stops and restarts this
    add-on (and its server); deferring keeps the reply from being lost.
    """
    try:
        handle = bpy.app.timers.register(lambda: (_new_file(empty), None)[1], first_interval=0.15)
    except (AttributeError, RuntimeError):
        return False
    return handle is not None


def _file_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "save":
        path = str(props.get("path") or bpy.data.filepath or "")
        if not path:
            raise CommandError("E_BAD_ARGS", "this .blend has no path yet; use file.save_as")
        path = plan.absolute_path(path, "path")
        _check_directory(path)
        before = bpy.data.filepath
        existed = os.path.exists(path)
        bpy.ops.wm.save_mainfile(filepath=path)
        return {"saved": path, "bytes": _file_size(path), "existed": existed,
                "previous": before or None}
    if verb == "save_as":
        path = plan.absolute_path(props.get("path"), "path")
        _check_directory(path)
        existed = os.path.exists(path)
        copy = bool(props.get("copy", False))
        if existed and not copy and not props.get("overwrite"):
            raise CommandError("E_CONFLICT", f"{path} exists; pass overwrite=true or copy=true")
        before = bpy.data.filepath
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=copy,
                                    relative_remap=bool(props.get("relative", True)))
        return {"saved": path, "bytes": _file_size(path), "existed": existed,
                "copy": copy, "previous": before or None}
    if verb == "new":
        plan.require_discard_unsaved(bool(bpy.data.is_dirty), props.get("discard_unsaved"))
        empty = bool(props.get("empty", True))
        scheduled = _schedule_new_file(empty)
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


def _animation_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "keyframe":
        path = props["data_path"]
        frame = props["frame"]
        if "value" in props:
            setattr(obj, path, props["value"])
        obj.keyframe_insert(data_path=path, frame=frame)
        return {"keyframed": path, "frame": frame}
    if verb == "clear":
        obj.animation_data_clear()
        return {"cleared": True}
    bag = _channelbag(obj)
    if bag is None:
        if verb == "list":
            return {"channels": []}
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
            })
        return {"channels": channels}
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


def _camera_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        data = bpy.data.cameras.new(target)
        if "lens" in props:
            data.lens = float(props["lens"])
        created = bpy.data.objects.new(target, data)
        if "location" in props:
            created.location = props["location"]
        if "rotation" in props:
            created.rotation_euler = props["rotation"]
        bpy.context.scene.collection.objects.link(created)
        return {"created": created.name, "lens": data.lens}
    if obj.type != "CAMERA":
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a CAMERA")
    if verb == "set":
        applied = []
        if "lens" in props:
            obj.data.lens = float(props["lens"])
            applied.append("lens")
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
}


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
        after = {
            "engine": scene.render.engine,
            "resolution": [scene.render.resolution_x, scene.render.resolution_y],
            "samples": getattr(scene.eevee, "taa_render_samples", None),
        }
        return {"scene": scene.name, "before": before, "after": after}
    raise CommandError("E_BAD_ARGS", f"unsupported scene verb {verb!r}")

# ------------------------------------------------------------------ precheck
#
# validate() runs before apply() for single steps and for txn dry runs, so a
# step that would fail on its arguments is rejected without touching the
# scene. These checks only look at props; datablock existence is still
# resolved in apply().


def _object_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create":
        plan.parse_mesh(props)


def _modifier_precheck(target: str, verb: str, props: dict) -> None:
    if verb != "add":
        return
    kind = str(props.get("type", ""))
    if not kind:
        raise CommandError("E_BAD_ARGS", "modifier add needs a type")
    if kind not in MODIFIER_TYPES:
        raise CommandError("E_BAD_ARGS", f"unsupported modifier type {kind!r}; see bkit_catalog")
    plan.modifier_props(kind, {key: value for key, value in props.items()
                               if key not in ("type", "name")})


def _material_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create":
        plan.material_params(props)


def _collection_precheck(target: str, verb: str, props: dict) -> None:
    if verb in ("assign", "unlink", "move"):
        plan.object_names(props)


def _io_precheck(target: str, verb: str, props: dict) -> None:
    if "path" not in props:
        raise CommandError("E_BAD_ARGS", "io needs a path")
    if verb == "import":
        plan.import_axis_kwargs(str(props.get("format", "obj")), props)


def _file_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "save_as" or (verb == "save" and "path" in props):
        plan.absolute_path(props.get("path"), "path")


# -------------------------------------------------------------------- domains

DOMAINS: dict[str, dict] = {
    "transform": {
        "label": "Object location, rotation and scale",
        "verbs": {"set": {"location": Vec3, "rotation_euler": Vec3, "scale": Vec3}},
        "apply": _transform_apply,
    },
    "modifier": {
        "label": "Modifier stack (add, set properties, remove, reorder)",
        "verbs": {
            "add": {"name": Str, "type": Str, "*": Any_},
            "set": {"name": Str, "*": Any_},
            "remove": {"name": Str},
            "move": {"name": Str, "index": Int},
        },
        "precheck": _modifier_precheck,
        "apply": _modifier_apply,
    },
    "object": {
        "label": "Object lifecycle (create from a primitive or verts+faces, rename, delete, duplicate)",
        "verbs": {
            "create": {"type": Str, "location": Vec3, "rotation": Vec3, "scale": Vec3,
                       "shape": Str, "size": Float, "collection": Str,
                       "verts": Any_, "faces": Any_, "edges": Any_},
            "rename": {"name": Str},
            "delete": {},
            "duplicate": {"collection": Str},
        },
        "no_target_verbs": ("create",),
        "precheck": _object_precheck,
        "apply": _object_apply,
    },
    "mesh": {
        "label": "Mesh topology edits (extrude, bevel, inset, triangulate) on all or selected elements",
        "verbs": {
            "extrude": {"offset": Vec3, "faces": Any_},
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
            "assign": {"name": Str},
            "clear": {},
            "remove": {},
        },
        "no_target_verbs": ("create", "remove"),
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
            "export": {"format": Str, "path": Str},
            "import": {"format": Str, "path": Str, "axis_forward": Str, "axis_up": Str,
                       "apply_rotation": Bool},
        },
        "target_kind": "file",
        "no_target_verbs": ("export", "import"),
        "precheck": _io_precheck,
        "apply": _io_apply,
    },
    "animation": {
        "label": "Keyframes (insert, list, delete, clear)",
        "verbs": {
            "keyframe": {"data_path": Str, "frame": Float, "value": Any_},
            "list": {"data_path": Str},
            "delete": {"data_path": Str, "frame": Float},
            "clear": {},
        },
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
            "create": {"lens": Float, "location": Vec3, "rotation": Vec3},
            "set": {"lens": Float, "location": Vec3, "rotation_euler": Vec3, "active": Bool},
            "remove": {},
        },
        "no_target_verbs": ("create",),
        "apply": _camera_apply,
    },
    "world": {
        "label": "World environment (create, set color and strength, activate)",
        "verbs": {
            "create": {},
            "set": {"color": Vec3, "strength": Float},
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
            "create": {"activate": Bool},
            "list": {},
            "delete": {"force": Bool},
        },
        "target_kind": "scene",
        "no_target_verbs": ("set", "create", "list"),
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
        "label": "The .blend on disk (save, save_as, new)",
        "verbs": {
            "save": {"path": Str},
            "save_as": {"path": Str, "copy": Bool, "relative": Bool, "overwrite": Bool},
            "new": {"empty": Bool, "discard_unsaved": Bool},
        },
        "target_kind": "file",
        "no_target_verbs": ("save", "save_as", "new"),
        "precheck": _file_precheck,
        "apply": _file_apply,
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
    data = DOMAINS.get(domain)
    if data is None:
        raise CommandError("E_BAD_ARGS", f"unknown domain {domain!r}")
    schema = data["verbs"].get(verb)
    if schema is None:
        raise CommandError("E_BAD_ARGS", f"{domain} has no verb {verb!r}")
    target_kind = data.get("target_kind", "object")
    optional = verb in data.get("no_target_verbs", ())
    if not isinstance(target, str) or (not target and not optional):
        raise CommandError("E_BAD_ARGS", "target must be one name")
    if not isinstance(props, dict):
        raise CommandError("E_BAD_ARGS", "props must be an object")
    unknown = [key for key in props if key not in schema and "*" not in schema]
    if unknown:
        raise CommandError("E_BAD_ARGS", f"unknown props for {domain}.{verb}: {sorted(unknown)}")
    checked = {}
    for key, value in props.items():
        kind = schema.get(key, Any_)
        checked[key] = _coerce(value, kind, key)
    if target_kind == "object":
        obj = None if optional else _object(target)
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

# --------------------------------------------------------------- extensions
# Domains that live in their own modules so this file's existing rows stay
# untouched; registered at the end of the table, in module import order.
from bkit import domains_geometry_nodes as _ext_geometry_nodes  # noqa: E402
DOMAINS.update(_ext_geometry_nodes.DOMAINS)

from bkit import domains_sculpt as _ext_sculpt  # noqa: E402
DOMAINS.update(_ext_sculpt.DOMAINS)

from bkit import domains_meshx as _ext_meshx  # noqa: E402
DOMAINS.update(_ext_meshx.DOMAINS)

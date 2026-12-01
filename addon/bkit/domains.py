"""Write domains: the data table that the tool surface reads from.

Adding capability means adding a row here, not a new tool. Every verb
declares its property types so a caller cannot silently pass a typo.
"""

from __future__ import annotations

from typing import Any, Callable

import bmesh
import bpy
from mathutils import Vector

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
        setattr(target, key, value)
        applied.append(key)
    return applied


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


def _modifier_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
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
        data = None
        if kind == "MESH":
            data = bpy.data.meshes.new(target)
            _fill_shape(data, str(props.get("shape", "cube")), float(props.get("size", 1.0)))
        created = bpy.data.objects.new(target, data)
        if "location" in props:
            created.location = props["location"]
        bpy.context.scene.collection.objects.link(created)
        return {"created": created.name, "type": kind}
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
        copy = obj.copy()
        if obj.data is not None:
            copy.data = obj.data.copy()
        bpy.context.scene.collection.objects.link(copy)
        return {"duplicated": copy.name}
    raise CommandError("E_BAD_ARGS", f"unsupported object verb {verb!r}")


# ----------------------------------------------------------------------- mesh


def _mesh_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if obj.type != "MESH" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{target!r} is {obj.type}, not a MESH")
    before = [len(obj.data.vertices), len(obj.data.polygons)]
    mesh = bmesh.new()
    try:
        mesh.from_mesh(obj.data)
        if verb == "extrude":
            offset = Vector(props.get("offset", (0.0, 0.0, 0.0)))
            grown = bmesh.ops.extrude_face_region(mesh, geom=list(mesh.faces))
            moved = [item for item in grown["geom"] if isinstance(item, bmesh.types.BMVert)]
            if offset.length > 0:
                bmesh.ops.translate(mesh, verts=moved, vec=offset)
        elif verb == "bevel":
            bmesh.ops.bevel(
                mesh,
                geom=list(mesh.edges),
                offset=float(props.get("width", 0.01)),
                segments=int(props.get("segments", 1)),
                affect="EDGES",
                clamp_overlap=True,
            )
        elif verb == "inset":
            bmesh.ops.inset_region(
                mesh,
                faces=list(mesh.faces),
                thickness=float(props.get("thickness", 0.01)),
                use_even_offset=True,
            )
        elif verb == "triangulate":
            bmesh.ops.triangulate(mesh, faces=list(mesh.faces))
        else:
            raise CommandError("E_BAD_ARGS", f"unsupported mesh verb {verb!r}")
        mesh.to_mesh(obj.data)
    finally:
        mesh.free()
    obj.data.update()
    after = [len(obj.data.vertices), len(obj.data.polygons)]
    return {"before": {"verts": before[0], "faces": before[1]},
            "after": {"verts": after[0], "faces": after[1]}}


# ------------------------------------------------------------------- material


def _material_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        if bpy.data.materials.get(target) is not None:
            raise CommandError("E_CONFLICT", f"a material named {target!r} already exists")
        material = bpy.data.materials.new(target)
        material.use_nodes = True
        color = props.get("color")
        if color is not None:
            node = None
            for candidate in material.node_tree.nodes:
                if candidate.type == "BSDF_PRINCIPLED":
                    node = candidate
                    break
            if node is None:
                raise CommandError("E_INTERNAL", "new material has no Principled BSDF")
            rgba = list(color) + [1.0] if len(color) == 3 else list(color)
            node.inputs["Base Color"].default_value = rgba
        return {"created": material.name, "color": list(color) if color else None}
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
        applied = _set_props(constraint, dict(props), set())
        return {"name": constraint.name, "type": constraint.type, "set": applied}
    name = props.pop("name", "")
    constraint = _constraint_find(obj, name)
    if verb == "set":
        applied = _set_props(constraint, dict(props), set())
        return {"name": constraint.name, "type": constraint.type, "set": applied}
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


def _io_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    path = props["path"]
    fmt = str(props.get("format", "obj"))
    if fmt not in IO_FORMATS:
        raise CommandError("E_BAD_ARGS", f"unsupported format {fmt!r}; use {list(IO_FORMATS)}")
    if verb == "export":
        if fmt == "obj":
            bpy.ops.wm.obj_export(filepath=path)
        elif fmt == "fbx":
            bpy.ops.export_scene.fbx(filepath=path)
        elif fmt == "gltf":
            bpy.ops.export_scene.gltf(filepath=path)
        else:
            bpy.ops.wm.stl_export(filepath=path)
        return {"exported": path, "format": fmt}
    if verb == "import":
        if fmt == "obj":
            bpy.ops.wm.obj_import(filepath=path)
        elif fmt == "fbx":
            bpy.ops.import_scene.fbx(filepath=path)
        elif fmt == "gltf":
            bpy.ops.import_scene.gltf(filepath=path)
        else:
            bpy.ops.wm.stl_import(filepath=path)
        return {"imported": path, "format": fmt}
    raise CommandError("E_BAD_ARGS", f"unsupported io verb {verb!r}")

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
    node = tree.nodes.get(props.get("name", ""))
    if node is None:
        raise CommandError("E_NOT_FOUND", f"no node named {props.get('name')!r}")
    if verb == "remove":
        removed = node.name
        tree.nodes.remove(node)
        return {"removed": removed}
    if verb == "set":
        applied = []
        for key, value in props.items():
            if key == "name":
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
        "apply": _modifier_apply,
    },
    "object": {
        "label": "Object lifecycle (create, rename, delete, duplicate)",
        "verbs": {
            "create": {"type": Str, "location": Vec3, "shape": Str, "size": Float},
            "rename": {"name": Str},
            "delete": {},
            "duplicate": {},
        },
        "no_target_verbs": ("create",),
        "apply": _object_apply,
    },
    "mesh": {
        "label": "Mesh topology edits on all faces/edges (extrude, bevel, inset, triangulate)",
        "verbs": {
            "extrude": {"offset": Vec3},
            "bevel": {"width": Float, "segments": Int},
            "inset": {"thickness": Float},
            "triangulate": {},
        },
        "apply": _mesh_apply,
    },
    "material": {
        "label": "Materials (create a Principled material, assign, clear slots)",
        "verbs": {
            "create": {"color": Vec3},
            "assign": {"name": Str},
            "clear": {},
            "remove": {},
        },
        "no_target_verbs": ("create", "remove"),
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
            "import": {"format": Str, "path": Str},
        },
        "target_kind": "file",
        "no_target_verbs": ("export", "import"),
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
            "set": {"name": Str, "*": Any_},
            "remove": {"name": Str},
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
        "label": "Scene render settings (engine, resolution, samples, filepath)",
        "verbs": {"set": SCENE_RENDER_PROPS},
        "target_kind": "scene",
        "no_target_verbs": ("set",),
        "apply": _scene_apply,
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
    return obj, checked


def edit(target: str, domain: str, verb: str, props: dict) -> dict:
    obj, checked = validate(target, domain, verb, props)
    result = DOMAINS[domain]["apply"](target, obj, verb, checked)
    return {"target": target, "domain": domain, "verb": verb, **result}
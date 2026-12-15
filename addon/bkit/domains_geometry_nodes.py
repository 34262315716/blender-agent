"""Geometry Nodes domain: node groups, interface sockets, links, assignment, bake.

Everything here is the data layer. Node editing operators need a NODE_EDITOR
area, which a background Blender does not have (docs/design/01-api-surface.md §4.6:
node ops pass 4% headless), so the tree is built through
bpy.data.node_groups / node_tree.nodes / node_tree.interface instead.

Socket addressing accepts socket.name first, then socket.identifier, which is
what the modifier props expose for group inputs.
"""

from __future__ import annotations

import time
from typing import Any

import bpy

from bkit import session
from bkit.protocol import CommandError

Str = "str"
Float = "float"
Int = "int"
Bool = "bool"
Vec3 = "vec3"
Any_ = "any"

TREE_TYPE = "GeometryNodeTree"


def _object(name: str) -> Any:
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
    return obj


def _group(name: str) -> Any:
    if not name:
        raise CommandError("E_BAD_ARGS",
                           "missing node group: pass props.group or use target as the group name")
    tree = bpy.data.node_groups.get(name)
    if tree is None:
        names = ", ".join(sorted(group.name for group in bpy.data.node_groups)) or "none"
        raise CommandError("E_NOT_FOUND", f"no node group named {name!r}; groups: {names}")
    if getattr(tree, "bl_idname", TREE_TYPE) != TREE_TYPE:
        raise CommandError("E_BAD_ARGS",
                           f"{name!r} is {tree.bl_idname}, not a geometry node tree")
    return tree


def _group_name(target: str, props: dict) -> str:
    name = props.get("group") or target
    if not name:
        raise CommandError("E_BAD_ARGS",
                           "missing node group: pass props.group or use target as the group name")
    return str(name)


def _node(tree: Any, name: str, where: str = "node") -> Any:
    node = tree.nodes.get(name) if name else None
    if node is None:
        available = ", ".join(sorted(item.name for item in tree.nodes)) or "none"
        raise CommandError("E_NOT_FOUND",
                           f"no {where} named {name!r} in group {tree.name!r}; nodes: {available}")
    return node


def _socket_find(sockets: Any, key: Any) -> Any:
    """Resolve a socket by name or identifier (modifier props use identifiers)."""
    if not isinstance(key, str) or not key:
        return None
    found = sockets.get(key)
    if found is not None:
        return found
    for socket in sockets:
        if getattr(socket, "identifier", "") == key:
            return socket
    return None


def _socket(sockets: Any, key: Any, where: str) -> Any:
    socket = _socket_find(sockets, key)
    if socket is None:
        names = ", ".join(sorted(str(getattr(item, "name", "")) for item in sockets
                                 if getattr(item, "name", "")))
        if not names:
            names = ("none - a group's Group Input/Output only exposes the sockets "
                     "declared with add_interface")
        raise CommandError("E_BAD_ARGS",
                           f"{where} has no socket {key!r}; sockets: {names}")
    return socket


def _socket_info(socket: Any) -> dict:
    kind = getattr(socket, "bl_idname", "") or getattr(socket, "socket_type", "")
    return {
        "name": str(getattr(socket, "name", "")),
        "identifier": str(getattr(socket, "identifier", "")),
        "type": str(kind),
        "linked": bool(getattr(socket, "is_linked", False)),
    }


def _node_info(node: Any) -> dict:
    return {
        "name": str(node.name),
        "type": str(getattr(node, "bl_idname", "") or getattr(node, "type", "")),
        "location": [round(float(value), 3) for value in list(getattr(node, "location", (0.0, 0.0)))[:2]],
        # The "+" extend socket is a UI affordance, not a linkable socket.
        "inputs": [_socket_info(socket) for socket in node.inputs
                   if getattr(socket, "identifier", "") != "__extend__"],
        "outputs": [_socket_info(socket) for socket in node.outputs
                    if getattr(socket, "identifier", "") != "__extend__"],
    }


def _set_default(socket: Any, value: Any, where: str) -> None:
    try:
        socket.default_value = value
    except (AttributeError, TypeError, ValueError) as exc:
        raise CommandError("E_BAD_ARGS",
                           f"cannot set default of {where!r}: {exc}") from exc


def _interface_sockets(tree: Any) -> list:
    items = getattr(tree.interface, "items_tree", None)
    if items is None:
        items = getattr(tree.interface, "items", ())
    return [item for item in items
            if getattr(item, "in_out", "") in ("INPUT", "OUTPUT")]


def _jsonable_default(socket: Any) -> Any:
    value = getattr(socket, "default_value", None)
    if isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)) and all(
            isinstance(item, (bool, int, float)) for item in value):
        return [float(item) if not isinstance(item, bool) else item for item in value]
    return None


def _run_object_operator(obj: Any, operator: Any, **kwargs: Any) -> dict:
    """Run an object-mode operator with obj active and selected.

    Setting the real context (active object + selection) is what the headless
    probes used; temp_override on mode/join operators is not reliable because
    their poll reads the window's mode enum. A background Blender has a real
    (empty) window, so the plain context is the stable path.
    """
    context = bpy.context
    view_layer = getattr(context, "view_layer", None)
    objects = getattr(view_layer, "objects", None)
    if objects is not None and hasattr(objects, "active"):
        try:
            objects.active = obj
        except (AttributeError, TypeError):
            pass
    try:
        obj.select_set(True)
    except (AttributeError, RuntimeError):
        pass
    try:
        return operator(**kwargs)
    except RuntimeError as exc:
        raise CommandError("E_CONFLICT", f"operator {operator} failed: {exc}") from exc


def _nodes_modifier(obj: Any, name: str = "") -> Any:
    candidates = [modifier for modifier in obj.modifiers
                  if getattr(modifier, "type", "") == "NODES"]
    if name:
        for modifier in candidates:
            if modifier.name == name:
                return modifier
        names = ", ".join(modifier.name for modifier in candidates) or "none"
        raise CommandError("E_NOT_FOUND",
                           f"{obj.name!r} has no NODES modifier {name!r}; modifiers: {names}")
    if not candidates:
        raise CommandError("E_NOT_FOUND", f"{obj.name!r} has no NODES modifier")
    if len(candidates) > 1:
        names = ", ".join(modifier.name for modifier in candidates)
        raise CommandError("E_BAD_ARGS",
                           f"{obj.name!r} has {len(candidates)} NODES modifiers; name one: {names}")
    return candidates[0]


def _geometry_nodes_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create_group":
        name = str(props.get("name") or target or "")
        if not name:
            raise CommandError("E_BAD_ARGS", "create_group needs a name")
        if bpy.data.node_groups.get(name) is not None:
            raise CommandError("E_CONFLICT", f"a node group named {name!r} already exists")
        tree = bpy.data.node_groups.new(name, TREE_TYPE)
        description = props.get("description")
        if description:
            if not hasattr(tree, "description"):
                raise CommandError("E_BAD_ARGS", "this Blender has no NodeTree.description")
            tree.description = str(description)
        # Match what "New" does in the node editor: a Group Input/Output pair
        # is what makes the tree usable as a modifier without further setup.
        created = []
        try:
            for node_type in ("NodeGroupInput", "NodeGroupOutput"):
                node = tree.nodes.new(node_type)
                created.append(node.name)
        except (AttributeError, RuntimeError) as exc:
            bpy.data.node_groups.remove(tree)
            raise CommandError("E_INTERNAL",
                               f"cannot create the default group nodes: {exc}") from exc
        return {"created": tree.name, "type": str(getattr(tree, "bl_idname", TREE_TYPE)),
                "description": str(getattr(tree, "description", "")),
                "nodes": created}

    if verb == "add_interface":
        tree = _group(_group_name(target, props))
        name = str(props.get("name", ""))
        if not name:
            raise CommandError("E_BAD_ARGS", "add_interface needs a name")
        socket_type = str(props.get("socket_type", "NodeSocketFloat"))
        in_out = str(props.get("in_out", "INPUT")).upper()
        if in_out not in ("INPUT", "OUTPUT"):
            raise CommandError("E_BAD_ARGS", f"in_out must be INPUT or OUTPUT, not {in_out!r}")
        try:
            socket = tree.interface.new_socket(
                name=name, in_out=in_out, socket_type=socket_type)
        except (AttributeError, TypeError, RuntimeError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS",
                               f"cannot add a {socket_type} socket: {exc}") from exc
        if "default" in props:
            _set_default(socket, props["default"], name)
        return {"group": tree.name, "name": str(socket.name),
                "identifier": str(getattr(socket, "identifier", "")),
                "socket_type": str(getattr(socket, "socket_type", socket_type)),
                "in_out": str(getattr(socket, "in_out", in_out))}

    if verb == "add_node":
        tree = _group(_group_name(target, props))
        kind = str(props.get("type", ""))
        if not kind:
            raise CommandError("E_BAD_ARGS", "add_node needs a node type")
        try:
            node = tree.nodes.new(kind)
        except (AttributeError, TypeError, RuntimeError) as exc:
            raise CommandError("E_BAD_ARGS",
                               f"cannot create node type {kind!r}: {exc}") from exc
        if "name" in props:
            node.name = str(props["name"])
        if "location" in props:
            node.location = list(props["location"])[:2]
        return {"group": tree.name, **_node_info(node)}

    if verb == "link":
        tree = _group(_group_name(target, props))
        from_node = _node(tree, str(props.get("from_node", "")), "output node")
        to_node = _node(tree, str(props.get("to_node", "")), "input node")
        from_socket = _socket(from_node.outputs, props.get("from_socket", ""),
                              f"outputs of {from_node.name!r}")
        to_socket = _socket(to_node.inputs, props.get("to_socket", ""),
                            f"inputs of {to_node.name!r}")
        tree.links.new(from_socket, to_socket)
        return {"group": tree.name,
                "linked": [from_node.name, str(from_socket.name),
                           to_node.name, str(to_socket.name)]}

    if verb == "set_node":
        tree = _group(_group_name(target, props))
        node = _node(tree, str(props.get("name", "")))
        applied = []
        for key, value in props.items():
            if key in ("group", "name"):
                continue
            socket = _socket_find(node.inputs, key)
            if socket is not None:
                _set_default(socket, value, key)
                applied.append(key)
                continue
            if hasattr(node, key):
                try:
                    setattr(node, key, value)
                except (AttributeError, TypeError, ValueError) as exc:
                    raise CommandError("E_BAD_ARGS",
                                       f"cannot set node property {key!r}: {exc}") from exc
                applied.append(key)
                continue
            names = ", ".join(sorted(str(getattr(item, "name", "?"))
                                     for item in node.inputs)) or "none"
            raise CommandError("E_BAD_ARGS",
                               f"node {node.name!r} has no input or property {key!r}; "
                               f"inputs: {names}")
        return {"group": tree.name, "name": node.name, "set": applied}

    if verb == "remove_node":
        tree = _group(_group_name(target, props))
        node = _node(tree, str(props.get("name", "")))
        removed = node.name
        tree.nodes.remove(node)
        return {"group": tree.name, "removed": removed}

    if verb == "node_types":
        pattern = str(props.get("pattern", "")).lower()
        names = sorted(name for name in dir(bpy.types)
                       if name.startswith("GeometryNode") and pattern in name.lower())
        return {"node_types": names, "count": len(names)}

    if verb == "list":
        name = str(props.get("group") or target or "")
        if not name:
            groups = [{"name": group.name,
                       "type": str(getattr(group, "bl_idname", "")),
                       "is_modifier": bool(getattr(group, "is_modifier", False)),
                       "nodes": len(group.nodes)}
                      for group in bpy.data.node_groups
                      if getattr(group, "bl_idname", TREE_TYPE) == TREE_TYPE]
            return {"groups": groups}
        tree = _group(name)
        links = []
        for link in tree.links:
            links.append({
                "from_node": str(getattr(getattr(link, "from_node", None), "name", "")),
                "from_socket": str(getattr(getattr(link, "from_socket", None), "name", "")),
                "to_node": str(getattr(getattr(link, "to_node", None), "name", "")),
                "to_socket": str(getattr(getattr(link, "to_socket", None), "name", "")),
            })
        interface = []
        for socket in _interface_sockets(tree):
            entry = {
                "name": str(socket.name),
                "identifier": str(getattr(socket, "identifier", "")),
                "in_out": str(getattr(socket, "in_out", "")),
                "socket_type": str(getattr(socket, "socket_type", "")),
            }
            default = _jsonable_default(socket)
            if default is not None:
                entry["default"] = default
            interface.append(entry)
        return {"group": tree.name,
                "type": str(getattr(tree, "bl_idname", TREE_TYPE)),
                "nodes": [_node_info(node) for node in tree.nodes],
                "links": links,
                "interface": interface}

    if verb == "assign":
        object_name = str(props.get("object") or target or "")
        group_name = str(props.get("group") or (target if props.get("object") else "") or "")
        if not object_name:
            raise CommandError("E_BAD_ARGS",
                               "assign needs an object: pass props.object or use target as the object")
        if not group_name:
            raise CommandError("E_BAD_ARGS", "assign needs a node group: pass props.group")
        obj = _object(object_name)
        tree = _group(group_name)
        for modifier in getattr(obj, "modifiers", []):
            if getattr(modifier, "type", "") == "NODES" and \
                    getattr(modifier, "node_group", None) is tree:
                return {"object": obj.name, "modifier": modifier.name,
                        "group": tree.name, "existing": True}
        name = str(props.get("name") or tree.name)
        try:
            modifier = obj.modifiers.new(name, "NODES")
        except (AttributeError, RuntimeError, TypeError) as exc:
            raise CommandError(
                "E_BAD_ARGS",
                f"{obj.name!r} cannot take a nodes modifier: {exc}") from exc
        modifier.node_group = tree
        session.modifier_changed(obj)
        return {"object": obj.name, "modifier": modifier.name, "group": tree.name,
                "existing": False}

    if verb == "apply":
        object_name = str(props.get("object") or target or "")
        if not object_name:
            raise CommandError("E_BAD_ARGS",
                               "apply needs an object: pass props.object or use target as the object")
        obj = _object(object_name)
        if obj.data is None:
            raise CommandError("E_BAD_ARGS", f"{obj.name!r} has no mesh data")
        modifier = _nodes_modifier(obj, str(props.get("modifier", "")))
        started = time.perf_counter()
        result = _run_object_operator(obj, bpy.ops.object.modifier_apply,
                                      modifier=modifier.name)
        elapsed = round(time.perf_counter() - started, 3)
        if "FINISHED" not in result:
            raise CommandError("E_CONFLICT",
                               f"modifier_apply on {modifier.name!r} returned {result}")
        data = getattr(obj, "data", None)
        return {"object": obj.name, "modifier": modifier.name, "applied": True,
                "seconds": elapsed,
                "verts": len(getattr(data, "vertices", [])),
                "faces": len(getattr(data, "polygons", [])),
                "note": "modifier_apply is synchronous and destructive; "
                        "heavy node graphs block the main thread - snapshot first"}

    if verb == "delete_group":
        tree = _group(_group_name(target, props))
        users = []
        for obj in list(bpy.data.objects):
            for modifier in list(obj.modifiers):
                if getattr(modifier, "type", "") == "NODES" and \
                        getattr(modifier, "node_group", None) is tree:
                    users.append((obj.name, modifier.name))
        if users and not props.get("force", False):
            names = ", ".join(f"{obj}.{modifier}" for obj, modifier in users)
            raise CommandError("E_CONFLICT",
                               f"group {tree.name!r} is still used by {names}; pass force=true")
        unlinked = []
        for obj_name, modifier_name in users:
            obj = bpy.data.objects.get(obj_name)
            if obj is None:
                continue
            for modifier in list(obj.modifiers):
                if modifier.name == modifier_name:
                    obj.modifiers.remove(modifier)
                    unlinked.append(f"{obj_name}.{modifier_name}")
        deleted = tree.name
        bpy.data.node_groups.remove(tree)
        return {"deleted": deleted, "unlinked": unlinked}

    raise CommandError("E_BAD_ARGS", f"unsupported geometry_nodes verb {verb!r}")


DOMAINS: dict[str, dict] = {
    "geometry_nodes": {
        "label": "Geometry node groups (create, interface sockets, nodes, links, "
                 "assign to an object, apply/bake, delete)",
        "verbs": {
            "create_group": {"name": Str, "description": Str},
            "add_interface": {"group": Str, "name": Str, "socket_type": Str,
                              "in_out": Str, "default": Any_},
            "add_node": {"group": Str, "type": Str, "name": Str, "location": Vec3},
            "link": {"group": Str, "from_node": Str, "from_socket": Str,
                     "to_node": Str, "to_socket": Str},
            "set_node": {"group": Str, "name": Str, "*": Any_},
            "remove_node": {"group": Str, "name": Str},
            "node_types": {"pattern": Str},
            "list": {"group": Str},
            "assign": {"object": Str, "group": Str, "name": Str},
            "apply": {"object": Str, "modifier": Str},
            "delete_group": {"group": Str, "force": Bool},
        },
        "target_kind": "node_group",
        # Every verb can be addressed either by target or by the group/object
        # prop in its schema, so no verb requires a non-empty target.
        "no_target_verbs": ("create_group", "add_interface", "add_node", "link",
                            "set_node", "remove_node", "node_types", "list", "assign",
                            "apply", "delete_group"),
        "apply": _geometry_nodes_apply,
    },
}

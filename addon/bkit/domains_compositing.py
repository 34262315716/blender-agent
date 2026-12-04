"""Compositing domain: the scene compositor node group.

Blender 5.3 moved the compositor from `scene.node_tree` (removed) to
`scene.compositing_node_group`, a `CompositorNodeTree`.  Everything here uses
the node-group data API, so it works headless; no NODE_EDITOR is required.
"""

from __future__ import annotations

import os
import time
from typing import Any

import bpy

from bkit import plan
from bkit.protocol import CommandError

Str = "str"
Int = "int"
Bool = "bool"
Vec3 = "vec3"
Any_ = "any"

DEFAULT_GROUP = "Compositing"


def _scene(target: str) -> Any:
    if target:
        scene = bpy.data.scenes.get(target)
        if scene is None:
            raise CommandError("E_NOT_FOUND", f"no scene named {target!r}")
        return scene
    scene = bpy.context.scene
    if scene is None:
        raise CommandError("E_NOT_FOUND", "no active scene")
    return scene


def _group(scene: Any, required: bool = True) -> Any:
    group = getattr(scene, "compositing_node_group", None)
    if group is None and required:
        raise CommandError("E_NOT_FOUND",
                           "the scene has no compositing node group; "
                           "call compositing.create first")
    return group


def _node_summary(node: Any) -> dict:
    return {
        "name": node.name,
        "type": node.type,
        "location": [float(node.location[0]), float(node.location[1])],
        "inputs": list(node.inputs.keys()),
        "outputs": list(node.outputs.keys()),
    }


def _link_summary(link: Any) -> dict:
    return {
        "from_node": getattr(link.from_socket.node, "name", None),
        "from_socket": link.from_socket.name,
        "to_node": getattr(link.to_socket.node, "name", None),
        "to_socket": link.to_socket.name,
    }


def _tree_snapshot(group: Any) -> dict:
    return {
        "nodes": [_node_summary(node) for node in group.nodes],
        "links": [_link_summary(link) for link in group.links],
    }


def _create(scene: Any, props: dict) -> dict:
    name = props.get("name") or DEFAULT_GROUP
    replace = bool(props.get("replace", False))
    existing = bpy.data.node_groups.get(name)
    if existing is not None:
        if not replace:
            if scene.compositing_node_group is existing:
                return {"created": existing.name, "reused": True, "group": existing.name,
                        "enabled": bool(scene.use_nodes), **_tree_snapshot(existing)}
            raise CommandError("E_CONFLICT",
                               f"a node group named {name!r} already exists; "
                               "pass replace=true or another name")
        if scene.compositing_node_group is existing:
            scene.compositing_node_group = None
        bpy.data.node_groups.remove(existing)
    group = bpy.data.node_groups.new(name, "CompositorNodeTree")
    group.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    scene.compositing_node_group = group
    scene.use_nodes = True
    layers = group.nodes.new("CompositorNodeRLayers")
    output = group.nodes.new("NodeGroupOutput")
    layers.location = [0.0, 0.0]
    output.location = [300.0, 0.0]
    group.links.new(layers.outputs["Image"], output.inputs["Image"])
    return {
        "created": group.name,
        "group": group.name,
        "type": group.type,
        "enabled": bool(scene.use_nodes),
        **_tree_snapshot(group),
    }


def _enable(scene: Any, props: dict) -> dict:
    enabled = bool(props["enabled"])
    scene.use_nodes = enabled
    group = _group(scene, required=False)
    return {
        "scene": scene.name,
        "enabled": bool(scene.use_nodes),
        "node_tree": group.name if group is not None else None,
        "has_group": group is not None,
    }


def _locate(group: Any, props: dict, name_key: str = "name",
            type_key: str = "node_type") -> Any:
    name = props.get(name_key, "")
    if name:
        node = group.nodes.get(name)
        if node is None:
            raise CommandError("E_NOT_FOUND", f"no compositor node named {name!r}")
        return node
    kind = props.get(type_key, "")
    if kind:
        matches = [node for node in group.nodes if node.type == kind]
        if not matches:
            raise CommandError("E_NOT_FOUND", f"no compositor node of type {kind!r}")
        if len(matches) > 1:
            raise CommandError("E_CONFLICT",
                               f"{len(matches)} compositor nodes of type {kind!r}; "
                               "pass name")
        return matches[0]
    raise CommandError("E_BAD_ARGS", f"pass {name_key} or {type_key}")


def _node_add(scene: Any, props: dict) -> dict:
    group = _group(scene)
    kind = props["type"]
    try:
        node = group.nodes.new(kind)
    except (RuntimeError, TypeError) as exc:
        raise CommandError("E_BAD_ARGS",
                           f"unknown compositor node type {kind!r}: {exc}") from exc
    if "name" in props:
        node.name = props["name"]
    if "location" in props:
        node.location = props["location"][:2]
    return {"group": group.name, **_node_summary(node)}


def _node_link(scene: Any, props: dict) -> dict:
    group = _group(scene)
    from_node = _locate(group, props, "from_node", "from_node_type")
    to_node = _locate(group, props, "to_node", "to_node_type")
    from_socket = from_node.outputs.get(props["from_socket"])
    to_socket = to_node.inputs.get(props["to_socket"])
    if from_socket is None:
        raise CommandError("E_BAD_ARGS",
                           f"node {from_node.name!r} has no output {props['from_socket']!r}; "
                           f"outputs: {list(from_node.outputs.keys())}")
    if to_socket is None:
        raise CommandError("E_BAD_ARGS",
                           f"node {to_node.name!r} has no input {props['to_socket']!r}; "
                           f"inputs: {list(to_node.inputs.keys())}")
    try:
        group.links.new(from_socket, to_socket)
    except (RuntimeError, TypeError) as exc:
        raise CommandError(
            "E_CONFLICT",
            f"cannot link {from_node.name}.{from_socket.name} -> "
            f"{to_node.name}.{to_socket.name}: {exc}") from exc
    return {"linked": [from_node.name, props["from_socket"],
                       to_node.name, props["to_socket"]], "group": group.name}


def _node_remove(scene: Any, props: dict) -> dict:
    group = _group(scene)
    node = _locate(group, props)
    removed = node.name
    group.nodes.remove(node)
    return {"removed": removed, "group": group.name, **_tree_snapshot(group)}


def _node_set(scene: Any, props: dict) -> dict:
    group = _group(scene)
    node = _locate(group, props)
    applied: list[str] = []
    for key, value in props.items():
        if key in ("name", "node_type"):
            continue
        socket = node.inputs.get(key)
        try:
            if socket is not None:
                socket.default_value = value
            elif hasattr(node, key):
                setattr(node, key, value)
            else:
                raise CommandError(
                    "E_BAD_ARGS",
                    f"node {node.name!r} has no input or property {key!r}; "
                    f"inputs: {list(node.inputs.keys())}")
        except CommandError:
            raise
        except (TypeError, ValueError, AttributeError) as exc:
            raise CommandError(
                "E_BAD_ARGS",
                f"node {node.name!r} rejected {key}={value!r}: {exc}") from exc
        applied.append(key)
    return {"name": node.name, "type": node.type, "set": applied, "group": group.name}


def _node_list(scene: Any) -> dict:
    group = _group(scene, required=False)
    if group is None:
        return {"group": None, "enabled": bool(scene.use_nodes),
                "nodes": [], "links": []}
    return {
        "group": group.name,
        "enabled": bool(scene.use_nodes),
        **_tree_snapshot(group),
    }


def _written_file(path: str, since: float) -> str | None:
    if os.path.isfile(path):
        return path
    folder = os.path.dirname(path) or "."
    stem = os.path.splitext(os.path.basename(path))[0]
    try:
        entries = os.listdir(folder)
    except OSError:
        return None
    best = None
    best_mtime = since - 1.0
    for entry in entries:
        if not entry.startswith(stem):
            continue
        candidate = os.path.join(folder, entry)
        if not os.path.isfile(candidate):
            continue
        mtime = os.path.getmtime(candidate)
        if mtime >= best_mtime:
            best, best_mtime = candidate, mtime
    return best


def _preview(scene: Any, props: dict) -> dict:
    group = _group(scene)
    path = plan.absolute_path(props.get("path"), "path")
    previous_path = scene.render.filepath
    previous_enabled = bool(scene.use_nodes)
    started = time.monotonic()
    try:
        scene.use_nodes = True
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
    finally:
        scene.render.filepath = previous_path
        scene.use_nodes = previous_enabled
    elapsed = time.monotonic() - started
    written = _written_file(path, started)
    if written is None:
        raise CommandError("E_INTERNAL",
                           f"composited render finished but no file appeared at {path!r}")
    return {
        "rendered": written,
        "bytes": os.path.getsize(written),
        "seconds": round(elapsed, 3),
        "group": group.name,
        "enabled": previous_enabled,
        "format": scene.render.image_settings.file_format,
    }


def _compositing_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    scene = _scene(target)
    if verb == "enable":
        return _enable(scene, props)
    if verb == "create":
        return _create(scene, props)
    if verb == "node_add":
        return _node_add(scene, props)
    if verb == "node_link":
        return _node_link(scene, props)
    if verb == "node_set":
        return _node_set(scene, props)
    if verb == "node_remove":
        return _node_remove(scene, props)
    if verb == "node_list":
        return _node_list(scene)
    if verb == "preview":
        return _preview(scene, props)
    raise CommandError("E_BAD_ARGS", f"unsupported compositing verb {verb!r}")


def _compositing_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "node_add" and not props.get("type"):
        raise CommandError("E_BAD_ARGS", "node_add needs a type")
    if verb == "node_link":
        for key in ("from_node", "from_socket", "to_node", "to_socket"):
            if not props.get(key) and not props.get(key + "_type"):
                raise CommandError("E_BAD_ARGS", f"node_link needs {key} (or {key}_type)")
    if (verb in ("node_set", "node_remove")
            and not props.get("name") and not props.get("node_type")):
        raise CommandError("E_BAD_ARGS", f"{verb} needs name or node_type")
    if verb == "preview":
        plan.absolute_path(props.get("path"), "path")


DOMAINS = {
    "compositing": {
        "label": "Compositor node group (enable, create, nodes, links, preview)",
        "verbs": {
            "enable": {"enabled": Bool},
            "create": {"name": Str, "replace": Bool},
            "node_add": {"type": Str, "name": Str, "location": Vec3},
            "node_link": {"from_node": Str, "from_socket": Str, "to_node": Str,
                          "to_socket": Str, "from_node_type": Str, "to_node_type": Str},
            "node_set": {"name": Str, "node_type": Str, "*": Any_},
            "node_remove": {"name": Str, "node_type": Str},
            "node_list": {},
            "preview": {"path": Str, "frame": Int},
        },
        "target_kind": "scene",
        "no_target_verbs": ("enable", "create", "node_add", "node_link", "node_set",
                            "node_remove", "node_list", "preview"),
        "precheck": _compositing_precheck,
        "apply": _compositing_apply,
    },
}

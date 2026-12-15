"""Rigging, physics and particle domains.

Three domains that all need a guarded context:

* armature — edit_bones only exist while the armature object is in EDIT mode,
  so every bone edit goes through _edit_bones(): it checks the mode gate, sets
  the active object, enters EDIT and restores mode/active in a finally block.
  A refused gate is E_FORBIDDEN, never a silent no-op.
* physics — rigid_body / field / particle systems have no data-API constructor;
  they are created by operators (or by the modifier that owns the cache).
  Baking writes cache files, blocks the main thread and cannot be undone, so
  the bake verbs report blocking=True and accept a frame range.
* particles — obj.particle_systems with psys.settings; the system is created
  by adding a PARTICLE_SYSTEM modifier to the emitter object.

Evidence for the gates is docs/design/01-api-surface.md: armature ops 0/49 in OBJECT
mode vs 42/49 in EDIT_ARMATURE, pose 5/51 vs 43/51, fluid ops 14/14,
rigidbody 4/13, particle 12/37, object.mode_set works headless (0.5 ms).
"""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Callable
from typing import Any

import bpy

from bkit import session
from bkit.protocol import CommandError

Vec3 = "vec3"
Float = "float"
Int = "int"
Str = "str"
Bool = "bool"
Any_ = "any"

EPSILON = 1e-6

BIND_TYPES = {
    # name used by callers -> parent_set type argument
    "AUTO": "ARMATURE_AUTO",
    "ENVELOPE": "ARMATURE_ENVELOPE",
    "EMPTY": "ARMATURE_NAME",
    "ARMATURE_AUTO": "ARMATURE_AUTO",
    "ARMATURE_ENVELOPE": "ARMATURE_ENVELOPE",
    "ARMATURE_NAME": "ARMATURE_NAME",
}

COLLISION_SHAPES = ("BOX", "SPHERE", "CAPSULE", "CYLINDER", "CONE",
                    "CONVEX_HULL", "MESH")

FIELD_TYPES = ("FORCE", "WIND", "VORTEX", "TURBULENCE", "DRAG", "MAGNET",
               "HARMONIC", "CHARGE", "LENNARDJ", "TEXTURE", "SMOKE",
               "FLUIDFLOW", "BOOLEAN")

FLUID_TYPES = ("DOMAIN", "FLOW", "EFFECTOR")

BAKE_SCOPES = ("rigidbody", "fluid", "cloth")

PARTICLE_TYPES = ("EMITTER", "HAIR")

# Callers name the UI concept; the RNA property is the longer identifier.
PARTICLE_ALIASES = {"size": "particle_size"}

# Baking writes cache files and blocks the main thread; the frame ceiling is
# only advisory (the caller can override it) but keeps a typo from baking a
# 10 000 frame simulation.
MAX_BAKE_FRAMES = 2000


# ------------------------------------------------------------------ helpers


def _vec3(value: Any, name: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise CommandError("E_BAD_ARGS", f"{name} must be three numbers")
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError) as exc:
        raise CommandError("E_BAD_ARGS", f"{name} must be three numbers") from exc


def _object(name: Any) -> Any:
    if not isinstance(name, str) or not name:
        raise CommandError("E_BAD_ARGS", "object name is required")
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
    return obj


def _mesh_object(name: Any) -> Any:
    obj = _object(name)
    if obj.type != "MESH" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{obj.name!r} is {obj.type}, not a MESH")
    return obj


def _armature_name(target: str, props: dict) -> str:
    name = props.get("armature") or target
    if not isinstance(name, str) or not name:
        raise CommandError("E_BAD_ARGS",
                           "armature name is required (pass target or props.armature)")
    return name


def _armature(target: str, props: dict) -> Any:
    obj = _object(_armature_name(target, props))
    if obj.type != "ARMATURE" or obj.data is None:
        raise CommandError("E_BAD_ARGS", f"{obj.name!r} is {obj.type}, not an ARMATURE")
    return obj


def _context_mode() -> str:
    return str(getattr(bpy.context, "mode", "OBJECT"))


def _check_finished(result: Any, what: str) -> None:
    if isinstance(result, set) and "FINISHED" not in result:
        raise CommandError("E_FORBIDDEN", f"{what} was refused ({sorted(result)})")


@contextlib.contextmanager
def _active(obj: Any):
    """Make obj the active object and restore the previous one."""
    view_layer = bpy.context.view_layer
    previous = getattr(view_layer.objects, "active", None)
    try:
        view_layer.objects.active = obj
        yield
    finally:
        view_layer.objects.active = previous


def _edit_bones(arm_obj: Any, work: Callable[[Any], Any]) -> Any:
    """Run *work* with arm_obj in EDIT mode; restore mode and active object.

    The gate is strict on purpose: another object's edit session (mesh, curve,
    sculpt, pose...) is not discarded because that would silently lose edits
    the user has not applied yet. A refused gate raises E_FORBIDDEN.
    """
    view_layer = bpy.context.view_layer
    previous_active = getattr(view_layer.objects, "active", None)
    previous_mode = _context_mode()
    if arm_obj.name not in view_layer.objects:
        raise CommandError("E_FORBIDDEN",
                           f"{arm_obj.name!r} is not linked into the current view layer")
    if previous_mode == "EDIT_ARMATURE" and previous_active is arm_obj:
        return work(arm_obj.data.edit_bones)
    if previous_mode != "OBJECT":
        raise CommandError(
            "E_FORBIDDEN",
            f"bone editing needs OBJECT mode; Blender is in {previous_mode}. "
            "Leave that edit session first (bkit will not discard it for you)")
    restore_failure: list[BaseException] = []
    entered_edit = False
    try:
        view_layer.objects.active = arm_obj
        try:
            result = bpy.ops.object.mode_set(mode="EDIT")
        except RuntimeError as exc:
            raise CommandError("E_FORBIDDEN", f"cannot enter EDIT mode: {exc}") from exc
        _check_finished(result, "mode_set(EDIT)")
        entered_edit = True
        if _context_mode() != "EDIT_ARMATURE":
            raise CommandError("E_FORBIDDEN",
                               f"mode gate did not open (context mode {_context_mode()})")
        return work(arm_obj.data.edit_bones)
    finally:
        try:
            # leave EDIT only when this call opened it: an edit session the
            # caller was already in must survive
            if entered_edit and _context_mode() != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
        except BaseException as exc:  # noqa: BLE001 - reported below
            restore_failure.append(exc)
        finally:
            try:
                view_layer.objects.active = previous_active
            except BaseException:  # noqa: BLE001, S110 - a dead active object is not fatal
                pass
        if restore_failure and sys.exc_info()[0] is None:
            raise CommandError("E_INTERNAL",
                               f"could not leave EDIT mode: {restore_failure[0]}")


def _bone_records(arm_obj: Any) -> list[dict]:
    view_layer = bpy.context.view_layer
    editing = (_context_mode() == "EDIT_ARMATURE"
               and getattr(view_layer.objects, "active", None) is arm_obj)
    bones = list(arm_obj.data.edit_bones) if editing else list(arm_obj.data.bones)
    records = []
    for bone in bones:
        # EditBone.head is armature space; Bone.head is parent space, so the
        # rest-space projection (head_local) is the one that matches add_bone.
        head = getattr(bone, "head_local", None)
        tail = getattr(bone, "tail_local", None)
        if head is None:
            head = bone.head
        if tail is None:
            tail = bone.tail
        records.append({
            "name": bone.name,
            "head": [round(float(value), 6) for value in head],
            "tail": [round(float(value), 6) for value in tail],
            "roll": round(float(getattr(bone, "roll", 0.0)), 6),
            "parent": bone.parent.name if bone.parent else None,
            "connected": bool(getattr(bone, "use_connect", False)),
            "deform": bool(getattr(bone, "use_deform", True)),
        })
    return records


def _bone_tree(register: list[dict]) -> list[dict]:
    nodes = {entry["name"]: {**entry, "children": []} for entry in register}
    roots = []
    for entry in register:
        node = nodes[entry["name"]]
        parent = nodes.get(entry["parent"]) if entry["parent"] else None
        if parent is None:
            roots.append(node)
        else:
            parent["children"].append(node)
    return roots


def _bone_or_404(bones: Any, name: Any, where: str) -> Any:
    if not isinstance(name, str) or not name:
        raise CommandError("E_BAD_ARGS", f"bone name is required ({where})")
    bone = bones.get(name)
    if bone is None:
        raise CommandError("E_NOT_FOUND", f"no bone named {name!r} in {where}")
    return bone


# ------------------------------------------------------------------ armature


def _armature_create(target: str, props: dict) -> dict:
    name = props.get("name") or target
    if not isinstance(name, str) or not name:
        raise CommandError("E_BAD_ARGS", "armature create needs a name")
    if bpy.data.objects.get(name) is not None or bpy.data.armatures.get(name) is not None:
        raise CommandError("E_CONFLICT", f"an object or armature named {name!r} already exists")
    armature = bpy.data.armatures.new(name)
    obj = bpy.data.objects.new(name, armature)
    try:
        bpy.context.scene.collection.objects.link(obj)
    except RuntimeError as exc:
        raise CommandError("E_INTERNAL", f"cannot link {name!r} into the scene: {exc}") from exc
    if "location" in props:
        obj.location = _vec3(props["location"], "location")
    return {"created": obj.name, "armature": armature.name, "bones": 0, "in_scene": True}


def _armature_add_bone(target: str, props: dict) -> dict:
    arm_obj = _armature(target, props)
    name = props.get("name")
    if not isinstance(name, str) or not name:
        raise CommandError("E_BAD_ARGS", "add_bone needs a bone name")
    head = _vec3(props.get("head"), "head")
    tail = _vec3(props.get("tail"), "tail")
    distance = sum((a - b) ** 2 for a, b in zip(head, tail)) ** 0.5
    if distance < EPSILON:
        raise CommandError("E_BAD_ARGS", "head and tail must differ")
    parent_name = props.get("parent")
    connected = bool(props.get("connected", False))
    if connected and not parent_name:
        raise CommandError("E_BAD_ARGS", "connected=true needs a parent bone")

    def work(edit_bones: Any) -> dict:
        if edit_bones.get(name) is not None:
            raise CommandError("E_CONFLICT", f"bone {name!r} already exists in {arm_obj.name!r}")
        parent = None
        if parent_name:
            parent = _bone_or_404(edit_bones, parent_name, arm_obj.name)
        bone = edit_bones.new(name)
        bone.head = head
        bone.tail = tail
        if "roll" in props:
            bone.roll = float(props["roll"])
        if parent is not None:
            bone.parent = parent
            bone.use_connect = connected
        if "deform" in props:
            bone.use_deform = bool(props["deform"])
        return {
            "armature": arm_obj.name,
            "bone": bone.name,
            "head": [round(float(value), 6) for value in bone.head],
            "tail": [round(float(value), 6) for value in bone.tail],
            "parent": parent.name if parent else None,
            "connected": bool(bone.use_connect),
            "mode_restored": True,
        }

    return _edit_bones(arm_obj, work)


def _armature_set_bone(target: str, props: dict) -> dict:
    arm_obj = _armature(target, props)
    name = props.get("name")
    parent_name = props.get("parent")
    clear_parent = bool(props.get("clear_parent", False))
    if clear_parent and parent_name:
        raise CommandError("E_BAD_ARGS", "pass either parent or clear_parent, not both")
    touched = [key for key in ("head", "tail", "roll", "parent", "connected", "clear_parent")
               if key in props]
    if not touched:
        raise CommandError("E_BAD_ARGS",
                           "set_bone needs at least one of head, tail, roll, parent, connected")

    def work(edit_bones: Any) -> dict:
        bone = _bone_or_404(edit_bones, name, arm_obj.name)
        before = {
            "head": [round(float(value), 6) for value in bone.head],
            "tail": [round(float(value), 6) for value in bone.tail],
            "roll": round(float(bone.roll), 6),
            "parent": bone.parent.name if bone.parent else None,
        }
        if "head" in props:
            bone.head = _vec3(props["head"], "head")
        if "tail" in props:
            bone.tail = _vec3(props["tail"], "tail")
        if "roll" in props:
            bone.roll = float(props["roll"])
        if clear_parent:
            bone.parent = None
            bone.use_connect = False
        elif parent_name:
            if parent_name == bone.name:
                raise CommandError("E_BAD_ARGS", "a bone cannot parent itself")
            bone.parent = _bone_or_404(edit_bones, parent_name, arm_obj.name)
        if "connected" in props:
            if bool(props["connected"]) and bone.parent is None:
                raise CommandError("E_BAD_ARGS", "connected=true needs a parent bone")
            bone.use_connect = bool(props["connected"])
        after = {
            "head": [round(float(value), 6) for value in bone.head],
            "tail": [round(float(value), 6) for value in bone.tail],
            "roll": round(float(bone.roll), 6),
            "parent": bone.parent.name if bone.parent else None,
        }
        return {"armature": arm_obj.name, "bone": bone.name, "before": before,
                "after": after, "mode_restored": True}

    return _edit_bones(arm_obj, work)


def _armature_remove_bone(target: str, props: dict) -> dict:
    arm_obj = _armature(target, props)
    name = props.get("name")

    def work(edit_bones: Any) -> dict:
        bone = _bone_or_404(edit_bones, name, arm_obj.name)
        children = [child.name for child in edit_bones if child.parent is bone]
        edit_bones.remove(bone)
        return {"armature": arm_obj.name, "removed": name, "orphaned_children": children,
                "remaining": len(list(edit_bones)), "mode_restored": True}

    return _edit_bones(arm_obj, work)


def _armature_list_bones(target: str, props: dict) -> dict:
    arm_obj = _armature(target, props)
    records = _bone_records(arm_obj)
    return {"armature": arm_obj.name, "count": len(records),
            "bones": records, "tree": _bone_tree(records)}


def _armature_pose_bone(target: str, props: dict) -> dict:
    arm_obj = _armature(target, props)
    name = props.get("name")
    if not isinstance(name, str) or not name:
        raise CommandError("E_BAD_ARGS", "pose_bone needs a bone name")
    pose_bone = arm_obj.pose.bones.get(name)
    if pose_bone is None:
        raise CommandError("E_NOT_FOUND", f"no pose bone named {name!r} in {arm_obj.name!r}")
    changed = [key for key in ("rotation_euler", "rotation_quaternion", "location", "scale")
               if key in props]
    if not changed:
        raise CommandError("E_BAD_ARGS",
                           "pose_bone needs rotation_euler, rotation_quaternion, location "
                           "or scale")
    before = {
        "rotation_mode": pose_bone.rotation_mode,
        "location": [round(float(value), 6) for value in pose_bone.location],
        "scale": [round(float(value), 6) for value in pose_bone.scale],
    }
    if "rotation_euler" in props:
        pose_bone.rotation_mode = "XYZ"
        pose_bone.rotation_euler = _vec3(props["rotation_euler"], "rotation_euler")
    if "rotation_quaternion" in props:
        value = props["rotation_quaternion"]
        if not isinstance(value, (list, tuple)) or len(value) != 4:
            raise CommandError("E_BAD_ARGS", "rotation_quaternion must be four numbers")
        pose_bone.rotation_mode = "QUATERNION"
        pose_bone.rotation_quaternion = [float(item) for item in value]
    if "location" in props:
        pose_bone.location = _vec3(props["location"], "location")
    if "scale" in props:
        pose_bone.scale = _vec3(props["scale"], "scale")
    after = {
        "rotation_mode": pose_bone.rotation_mode,
        "rotation_euler": [round(float(value), 6) for value in pose_bone.rotation_euler],
        "location": [round(float(value), 6) for value in pose_bone.location],
        "scale": [round(float(value), 6) for value in pose_bone.scale],
    }
    return {"armature": arm_obj.name, "bone": name, "before": before, "after": after}


def _armature_bind(target: str, props: dict) -> dict:
    mesh = _mesh_object(props.get("mesh"))
    arm_obj = _armature(target, props)
    kind = str(props.get("type", "AUTO")).upper()
    parent_type = BIND_TYPES.get(kind)
    if parent_type is None:
        raise CommandError("E_BAD_ARGS",
                           f"unsupported bind type {kind!r}; use {sorted(BIND_TYPES)}")
    if len(arm_obj.data.bones) == 0:
        raise CommandError("E_CONFLICT", f"armature {arm_obj.name!r} has no bones to bind to")
    view_layer = bpy.context.view_layer
    for candidate in (mesh, arm_obj):
        if candidate.name not in view_layer.objects:
            raise CommandError("E_FORBIDDEN",
                               f"{candidate.name!r} is not linked into the current view layer")
    previous_active = getattr(view_layer.objects, "active", None)
    selection = {obj.name: obj.select_get() for obj in view_layer.objects}
    try:
        for obj in view_layer.objects:
            obj.select_set(False)
        mesh.select_set(True)
        arm_obj.select_set(True)
        view_layer.objects.active = arm_obj
        try:
            result = bpy.ops.object.parent_set(type=parent_type)
        except RuntimeError as exc:
            raise CommandError("E_FORBIDDEN", f"parent_set({parent_type}) was refused: {exc}") from exc
        _check_finished(result, f"parent_set({parent_type})")
    finally:
        for name, selected in selection.items():
            obj = bpy.data.objects.get(name)
            if obj is not None:
                try:
                    obj.select_set(selected)
                except (AttributeError, RuntimeError):
                    pass
        try:
            view_layer.objects.active = previous_active
        except (AttributeError, RuntimeError):
            pass
    modifiers = [modifier.type for modifier in mesh.modifiers]
    return {
        "mesh": mesh.name,
        "armature": arm_obj.name,
        "bind": kind,
        "parent_set": parent_type,
        "vertex_groups": len(mesh.vertex_groups),
        "armature_modifier": "ARMATURE" in modifiers,
    }


def _armature_parent_to_bone(target: str, props: dict) -> dict:
    child = _object(props.get("object"))
    arm_obj = _armature(target, props)
    bone_name = props.get("bone")
    bone = _bone_or_404(arm_obj.data.bones, bone_name, arm_obj.name)
    if child is arm_obj:
        raise CommandError("E_BAD_ARGS", "an armature cannot be parented to its own bone")
    before = child.matrix_world.copy()
    child.parent = arm_obj
    child.parent_type = "BONE"
    child.parent_bone = bone.name
    child.matrix_world = before
    bpy.context.view_layer.update()
    return {"object": child.name, "armature": arm_obj.name, "bone": bone.name,
            "parent_type": "BONE", "transform_kept": True}


def _armature_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        return _armature_create(target, props)
    if verb == "add_bone":
        return _armature_add_bone(target, props)
    if verb == "set_bone":
        return _armature_set_bone(target, props)
    if verb == "remove_bone":
        return _armature_remove_bone(target, props)
    if verb == "list_bones":
        return _armature_list_bones(target, props)
    if verb == "pose_bone":
        return _armature_pose_bone(target, props)
    if verb == "bind":
        return _armature_bind(target, props)
    if verb == "parent_to_bone":
        return _armature_parent_to_bone(target, props)
    raise CommandError("E_BAD_ARGS", f"unsupported armature verb {verb!r}")


# -------------------------------------------------------------------- physics


def _scene() -> Any:
    scene = bpy.context.scene
    if scene is None:
        raise CommandError("E_INTERNAL", "no active scene")
    return scene


def _temp_override(**overrides: Any):
    """bpy.context.temp_override when the build has it, else a no-op."""
    helper = getattr(bpy.context, "temp_override", None)
    if helper is None:
        return contextlib.nullcontext()
    return helper(**overrides)


def _world(props: dict) -> dict:
    scene = _scene()
    if not bool(props.get("enabled", True)):
        removed = False
        if getattr(scene, "rigidbody_world", None) is not None:
            try:
                result = bpy.ops.rigidbody.world_remove()
            except RuntimeError as exc:
                raise CommandError("E_FORBIDDEN", f"rigidbody.world_remove was refused: {exc}") from exc
            _check_finished(result, "rigidbody.world_remove")
            removed = getattr(scene, "rigidbody_world", None) is None
        return {"enabled": False, "removed": removed}
    created = False
    if getattr(scene, "rigidbody_world", None) is None:
        try:
            result = bpy.ops.rigidbody.world_add()
        except RuntimeError as exc:
            raise CommandError("E_FORBIDDEN", f"rigidbody.world_add was refused: {exc}") from exc
        _check_finished(result, "rigidbody.world_add")
        if getattr(scene, "rigidbody_world", None) is None:
            raise CommandError("E_INTERNAL", "rigidbody.world_add did not create a world")
        created = True
    world = scene.rigidbody_world
    if "gravity" in props:
        scene.gravity = _vec3(props["gravity"], "gravity")
    if "substeps" in props:
        world.substeps_per_frame = int(props["substeps"])
    if "time_scale" in props:
        world.time_scale = float(props["time_scale"])
    return {
        "enabled": True,
        "created": created,
        "gravity": [round(float(value), 6) for value in scene.gravity],
        "substeps": int(getattr(world, "substeps_per_frame", 0)),
        "time_scale": float(getattr(world, "time_scale", 1.0)),
    }


def _ensure_world() -> bool:
    scene = _scene()
    if getattr(scene, "rigidbody_world", None) is not None:
        return False
    try:
        result = bpy.ops.rigidbody.world_add()
    except RuntimeError as exc:
        raise CommandError("E_FORBIDDEN", f"could not create a rigid body world: {exc}") from exc
    _check_finished(result, "rigidbody.world_add")
    if getattr(scene, "rigidbody_world", None) is None:
        raise CommandError("E_INTERNAL", "rigidbody.world_add did not create a world")
    return True


def _rigid_body(props: dict) -> dict:
    obj = _object(props.get("object"))
    if obj.type not in ("MESH", "EMPTY", "CURVE", "FONT"):
        raise CommandError("E_BAD_ARGS", f"rigid bodies need geometry, {obj.name!r} is {obj.type}")
    kind = str(props.get("type", "ACTIVE")).upper()
    if kind not in ("ACTIVE", "PASSIVE"):
        raise CommandError("E_BAD_ARGS", f"unsupported rigid body type {kind!r}; use ACTIVE or PASSIVE")
    shape = props.get("collision_shape")
    if shape is not None:
        shape = str(shape).upper()
        if shape not in COLLISION_SHAPES:
            raise CommandError("E_BAD_ARGS",
                               f"unsupported collision_shape {shape!r}; use {list(COLLISION_SHAPES)}")
    created_world = _ensure_world()
    created = False
    if obj.rigid_body is None:
        with _active(obj):
            try:
                result = bpy.ops.rigidbody.object_add(type=kind)
            except RuntimeError as exc:
                raise CommandError("E_FORBIDDEN", f"rigidbody.object_add was refused: {exc}") from exc
            _check_finished(result, "rigidbody.object_add")
        if obj.rigid_body is None:
            raise CommandError("E_INTERNAL", "rigidbody.object_add did not attach a body")
        created = True
    body = obj.rigid_body
    body.type = kind
    if "mass" in props:
        body.mass = float(props["mass"])
    if "friction" in props:
        body.friction = float(props["friction"])
    if "restitution" in props:
        body.restitution = float(props["restitution"])
    if shape is not None:
        try:
            body.collision_shape = shape
        except (TypeError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS", f"cannot set collision_shape {shape!r}: {exc}") from exc
    if "kinematic" in props:
        body.kinematic = bool(props["kinematic"])
    return {
        "object": obj.name,
        "created": created,
        "created_world": created_world,
        "type": body.type,
        "mass": float(body.mass),
        "friction": float(body.friction),
        "restitution": float(body.restitution),
        "collision_shape": body.collision_shape,
        "kinematic": bool(getattr(body, "kinematic", False)),
    }


def _rigid_body_remove(props: dict) -> dict:
    obj = _object(props.get("object"))
    if obj.rigid_body is None:
        raise CommandError("E_NOT_FOUND", f"{obj.name!r} has no rigid body")
    with _active(obj):
        try:
            result = bpy.ops.rigidbody.object_remove()
        except RuntimeError as exc:
            raise CommandError("E_FORBIDDEN", f"rigidbody.object_remove was refused: {exc}") from exc
        _check_finished(result, "rigidbody.object_remove")
    return {"object": obj.name, "removed": obj.rigid_body is None}


def _collision(props: dict) -> dict:
    obj = _object(props.get("object"))
    enabled = bool(props.get("enabled", True))
    existing = next((item for item in obj.modifiers if item.type == "COLLISION"), None)
    if not enabled:
        if existing is None:
            return {"object": obj.name, "enabled": False, "removed": False, "created": False}
        obj.modifiers.remove(existing)
        return {"object": obj.name, "enabled": False, "removed": True, "created": False}
    created = False
    modifier = existing
    if modifier is None:
        modifier = obj.modifiers.new("Collision", "COLLISION")
        created = True
    settings = getattr(modifier, "settings", None)
    if settings is None:
        raise CommandError("E_UNSUPPORTED",
                           "this build exposes no CollisionSettings on the COLLISION modifier")
    applied = []
    for prop, attribute in (("damping", "damping"),
                            ("thickness", "thickness_outer"),
                            ("inner_thickness", "thickness_inner"),
                            ("friction", "cloth_friction")):
        if prop not in props:
            continue
        if not hasattr(settings, attribute):
            raise CommandError("E_UNSUPPORTED",
                               f"CollisionSettings has no property {attribute!r} in this build")
        try:
            setattr(settings, attribute, float(props[prop]))
        except (TypeError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS", f"cannot set {attribute}: {exc}") from exc
        applied.append(attribute)
    session.modifier_changed(obj)
    return {"object": obj.name, "enabled": True, "created": created, "modifier": modifier.name,
            "set": applied, "damping": float(getattr(settings, "damping", 0.0)),
            "thickness_outer": float(getattr(settings, "thickness_outer", 0.02))}


def _force_field(props: dict) -> dict:
    obj = _object(props.get("object"))
    kind = str(props.get("type", "FORCE")).upper()
    if kind not in FIELD_TYPES:
        raise CommandError("E_BAD_ARGS",
                           f"unsupported field type {kind!r}; use {list(FIELD_TYPES)}")
    created = False
    if obj.field is None:
        with _active(obj):
            try:
                result = bpy.ops.object.forcefield_toggle()
            except RuntimeError as exc:
                raise CommandError("E_FORBIDDEN",
                                   f"object.forcefield_toggle was refused: {exc}") from exc
            _check_finished(result, "object.forcefield_toggle")
        if obj.field is None:
            raise CommandError("E_INTERNAL", "forcefield_toggle did not create a field")
        created = True
    field = obj.field
    try:
        field.type = kind
        if "strength" in props:
            field.strength = float(props["strength"])
        if "falloff" in props:
            field.falloff = str(props["falloff"]).upper()
        if "shape" in props:
            field.shape = str(props["shape"]).upper()
        if "size" in props:
            field.size = float(props["size"])
    except (AttributeError, TypeError, ValueError) as exc:
        raise CommandError("E_BAD_ARGS", f"cannot configure the force field: {exc}") from exc
    return {"object": obj.name, "created": created, "type": field.type,
            "strength": float(field.strength),
            "falloff": getattr(field, "falloff", None),
            "shape": getattr(field, "shape", None)}


def _fluid(props: dict) -> dict:
    obj = _mesh_object(props.get("object"))
    kind = str(props.get("type", "DOMAIN")).upper()
    if kind not in FLUID_TYPES:
        raise CommandError("E_BAD_ARGS", f"unsupported fluid type {kind!r}; use {list(FLUID_TYPES)}")
    modifier = next((item for item in obj.modifiers if item.type == "FLUID"), None)
    created = False
    if modifier is None:
        modifier = obj.modifiers.new("Fluid", "FLUID")
        created = True
    if not hasattr(modifier, "fluid_type"):
        raise CommandError(
            "E_UNSUPPORTED",
            "this Blender build has no FLUID modifier settings (FluidModifier.fluid_type is "
            "missing); the legacy fluid domain is not available - use geometry nodes or a "
            "different build")
    try:
        modifier.fluid_type = kind
    except (AttributeError, TypeError) as exc:
        raise CommandError("E_UNSUPPORTED", f"cannot set fluid_type={kind!r}: {exc}") from exc
    settings_obj = getattr(modifier, kind.lower() + "_settings", None)
    if settings_obj is None:
        raise CommandError("E_UNSUPPORTED",
                           f"this build exposes no {kind.lower()}_settings on the FLUID modifier")
    raw = props.get("settings") or {}
    if not isinstance(raw, dict):
        raise CommandError("E_BAD_ARGS", "settings must be an object of property/value pairs")
    applied = []
    for key, value in raw.items():
        if not hasattr(settings_obj, key):
            raise CommandError("E_BAD_ARGS",
                               f"{type(settings_obj).__name__} has no property {key!r}")
        try:
            setattr(settings_obj, key, value)
        except (TypeError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS", f"cannot set {key}: {exc}") from exc
        applied.append(key)
    session.modifier_changed(obj)
    return {"object": obj.name, "created": created, "type": kind, "settings": applied,
            "modifier": modifier.name}


def _cache_frames(cache: Any, props: dict) -> int:
    if "frame_start" in props:
        cache.frame_start = int(props["frame_start"])
    if "frame_end" in props:
        cache.frame_end = int(props["frame_end"])
    start = int(getattr(cache, "frame_start", 1))
    end = int(getattr(cache, "frame_end", 250))
    if end < start:
        raise CommandError("E_BAD_ARGS", f"frame_end ({end}) is before frame_start ({start})")
    frames = end - start + 1
    if frames > MAX_BAKE_FRAMES:
        raise CommandError(
            "E_BAD_ARGS",
            f"refusing to bake {frames} frames in one call (limit {MAX_BAKE_FRAMES}); "
            "pass frame_start/frame_end to narrow the range")
    return frames


def _physics_bake(props: dict, free: bool) -> dict:
    scope = str(props.get("scope", "rigidbody")).lower()
    if scope not in BAKE_SCOPES:
        raise CommandError("E_BAD_ARGS", f"unsupported bake scope {scope!r}; use {list(BAKE_SCOPES)}")
    scene = _scene()
    obj = None
    if scope == "rigidbody":
        world = getattr(scene, "rigidbody_world", None)
        if world is None:
            raise CommandError("E_NOT_FOUND",
                               "this scene has no rigid body world; run physics.rigidbody_world "
                               "enabled=true first")
        cache = getattr(world, "point_cache", None)
        target_name = scene.name
    elif scope == "fluid":
        obj = _mesh_object(props.get("object"))
        modifier = next((item for item in obj.modifiers if item.type == "FLUID"), None)
        if modifier is None or getattr(modifier, "fluid_type", None) != "DOMAIN":
            raise CommandError("E_BAD_ARGS", f"{obj.name!r} has no FLUID DOMAIN modifier")
        cache = getattr(modifier, "point_cache", None)
        target_name = obj.name
    else:
        obj = _mesh_object(props.get("object"))
        modifier = next((item for item in obj.modifiers if item.type == "CLOTH"), None)
        if modifier is None:
            raise CommandError("E_NOT_FOUND", f"{obj.name!r} has no CLOTH modifier")
        cache = getattr(modifier, "point_cache", None)
        target_name = obj.name
    if cache is None:
        raise CommandError("E_UNSUPPORTED",
                           f"{target_name!r} has no point cache for scope {scope!r}")
    frames = _cache_frames(cache, props) if not free else 0
    try:
        if scope == "fluid":
            with _temp_override(object=obj, active_object=obj, selected_objects=[obj],
                                selected_editable_objects=[obj]):
                result = bpy.ops.fluid.free_all() if free else bpy.ops.fluid.bake_all()
        else:
            with _temp_override(point_cache=cache):
                result = bpy.ops.ptcache.free_bake() if free else bpy.ops.ptcache.bake(bake=True)
    except (AttributeError, RuntimeError) as exc:
        raise CommandError("E_UNSUPPORTED", f"bake operator is unavailable for {scope!r}: {exc}") from exc
    _check_finished(result, f"{scope} bake")
    if free:
        return {"scope": scope, "target": target_name, "cleared": True}
    return {
        "scope": scope,
        "target": target_name,
        "baked": True,
        "frames": frames,
        "blocking": True,
        "undoable": False,
        "warning": "baking ran on the main thread and writes cache files; it cannot be undone - "
                   "snapshot the .blend first if the result matters",
    }


def _physics_list(props: dict) -> dict:
    scene = _scene()
    limit = int(props.get("limit", 100))
    if limit <= 0:
        raise CommandError("E_BAD_ARGS", "limit must be a positive integer")
    world = getattr(scene, "rigidbody_world", None)
    payload: dict[str, Any] = {
        "scene": scene.name,
        "gravity": [round(float(value), 6) for value in getattr(scene, "gravity", [0.0, 0.0, 0.0])],
        "rigidbody_world": None,
        "objects": [],
        "count": 0,
        "truncated": False,
    }
    if world is not None:
        cache = getattr(world, "point_cache", None)
        payload["rigidbody_world"] = {
            "substeps": int(getattr(world, "substeps_per_frame", 0)),
            "time_scale": float(getattr(world, "time_scale", 1.0)),
            "collection": getattr(getattr(world, "collection", None), "name", None),
            "baked": bool(getattr(cache, "is_baked", False)),
        }
    entries = []
    for obj in scene.objects:
        entry: dict[str, Any] = {"name": obj.name, "type": obj.type}
        interesting = False
        if getattr(obj, "rigid_body", None) is not None:
            body = obj.rigid_body
            entry["rigid_body"] = {
                "type": body.type,
                "mass": float(body.mass),
                "friction": float(body.friction),
                "restitution": float(body.restitution),
                "collision_shape": body.collision_shape,
                "kinematic": bool(getattr(body, "kinematic", False)),
            }
            interesting = True
        collision = next((item for item in obj.modifiers if item.type == "COLLISION"), None)
        if collision is not None:
            entry["collision"] = True
            interesting = True
        field = getattr(obj, "field", None)
        if field is not None:
            entry["force_field"] = {"type": field.type, "strength": float(field.strength)}
            interesting = True
        fluid = next((item for item in obj.modifiers if item.type == "FLUID"), None)
        if fluid is not None:
            entry["fluid"] = getattr(fluid, "fluid_type", None)
            interesting = True
        systems = getattr(obj, "particle_systems", None)
        if systems is not None and len(systems):
            entry["particle_systems"] = len(systems)
            interesting = True
        if not interesting:
            continue
        entries.append(entry)
        if len(entries) >= limit:
            break
    payload["objects"] = entries
    payload["count"] = len(entries)
    payload["truncated"] = len(entries) >= limit
    return payload


def _soft_body(props: dict) -> dict:
    name = props.get("object")
    if not isinstance(name, str) or not name:
        raise CommandError("E_BAD_ARGS", "soft_body needs an object")
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
    enabled = props.get("enabled", True)
    if not isinstance(enabled, bool):
        raise CommandError("E_BAD_ARGS", "enabled must be a boolean")
    existing = next((modifier for modifier in obj.modifiers
                     if getattr(modifier, "type", None) == "SOFT_BODY"), None)
    if enabled:
        if existing is None:
            existing = obj.modifiers.new("Softbody", "SOFT_BODY")
        return {"object": obj.name, "modifier": existing.name, "enabled": True}
    if existing is not None:
        obj.modifiers.remove(existing)
    return {"object": obj.name, "enabled": False}


def _physics_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "rigidbody_world":
        return _world(props)
    if verb == "rigidbody":
        return _rigid_body(props)
    if verb == "rigidbody_remove":
        return _rigid_body_remove(props)
    if verb == "collision":
        return _collision(props)
    if verb == "force_field":
        return _force_field(props)
    if verb == "fluid":
        return _fluid(props)
    if verb == "bake":
        return _physics_bake(props, free=False)
    if verb == "bake_clear":
        return _physics_bake(props, free=True)
    if verb == "list":
        return _physics_list(props)
    if verb == "soft_body":
        return _soft_body(props)
    raise CommandError("E_BAD_ARGS", f"unsupported physics verb {verb!r}")


# ------------------------------------------------------------------ particles


def _particle_system_list(obj: Any) -> Any:
    systems = getattr(obj, "particle_systems", None)
    if systems is None:
        raise CommandError("E_INTERNAL", f"{obj.name!r} has no particle_systems collection")
    return systems


def _particle_system(obj: Any, name: Any) -> Any:
    systems = _particle_system_list(obj)
    if name:
        for system in systems:
            settings = getattr(system, "settings", None)
            if system.name == name or getattr(settings, "name", None) == name:
                return system
        raise CommandError("E_NOT_FOUND", f"no particle system named {name!r} on {obj.name!r}")
    if len(systems) == 0:
        raise CommandError("E_NOT_FOUND", f"{obj.name!r} has no particle systems")
    if len(systems) > 1:
        names = [system.name for system in systems]
        raise CommandError("E_BAD_ARGS",
                           f"{obj.name!r} has several particle systems {names}; name one")
    return systems[0]


def _particles_create(props: dict) -> dict:
    obj = _mesh_object(props.get("object"))
    name = props.get("name") or "ParticleSystem"
    if not isinstance(name, str) or not name:
        raise CommandError("E_BAD_ARGS", "particle system name must be a non-empty string")
    kind = str(props.get("type", "EMITTER")).upper()
    if kind not in PARTICLE_TYPES:
        raise CommandError("E_BAD_ARGS", f"unsupported particle type {kind!r}; use {list(PARTICLE_TYPES)}")
    count = props.get("count")
    if count is not None:
        count = int(count)
        if not 1 <= count <= 10_000_000:
            raise CommandError("E_BAD_ARGS", "count must be within 1..10000000")
    before = len(obj.particle_systems)
    try:
        modifier = obj.modifiers.new(name, "PARTICLE_SYSTEM")
    except (RuntimeError, TypeError) as exc:
        raise CommandError("E_INTERNAL", f"cannot add a particle system modifier: {exc}") from exc
    systems = obj.particle_systems
    if len(systems) == before:
        try:
            obj.modifiers.remove(modifier)
        except (ValueError, RuntimeError):
            pass
        raise CommandError("E_INTERNAL",
                           "the PARTICLE_SYSTEM modifier created no particle system in this "
                           "build; use bpy.ops.object.particle_system_add instead")
    system = systems[len(systems) - 1]
    settings = system.settings
    try:
        settings.type = kind
        if count is not None:
            settings.count = count
        if "seed" in props:
            system.seed = int(props["seed"])
    except (TypeError, ValueError, AttributeError) as exc:
        raise CommandError("E_BAD_ARGS", f"cannot configure the particle system: {exc}") from exc
    session.modifier_changed(obj)
    return {"object": obj.name, "system": system.name, "settings": settings.name,
            "type": settings.type, "count": int(settings.count), "modifier": modifier.name}


def _particles_set(props: dict) -> dict:
    obj = _mesh_object(props.get("object"))
    system = _particle_system(obj, props.get("system"))
    settings = system.settings
    applied = []
    for key, value in props.items():
        if key in ("object", "system"):
            continue
        key = PARTICLE_ALIASES.get(key, key)
        if hasattr(settings, key):
            try:
                setattr(settings, key, value)
            except (TypeError, ValueError) as exc:
                raise CommandError("E_BAD_ARGS",
                                   f"cannot set ParticleSettings.{key}: {exc}") from exc
        elif hasattr(system, key):
            try:
                setattr(system, key, value)
            except (TypeError, ValueError) as exc:
                raise CommandError("E_BAD_ARGS", f"cannot set ParticleSystem.{key}: {exc}") from exc
        else:
            raise CommandError("E_BAD_ARGS",
                               f"neither ParticleSettings nor ParticleSystem has {key!r}")
        applied.append(key)
    if not applied:
        raise CommandError("E_BAD_ARGS",
                           "particles.set needs at least one property beside object/system")
    return {"object": obj.name, "system": system.name, "set": applied,
            "type": settings.type, "count": int(settings.count)}


def _particles_list(props: dict) -> dict:
    obj = _object(props.get("object"))
    if obj.type != "MESH":
        raise CommandError("E_BAD_ARGS", f"{obj.name!r} is {obj.type}, not a MESH")
    entries = []
    for system in _particle_system_list(obj):
        settings = system.settings
        cache = getattr(system, "point_cache", None)
        entries.append({
            "name": system.name,
            "settings": getattr(settings, "name", None),
            "type": getattr(settings, "type", None),
            "count": int(getattr(settings, "count", 0)),
            "seed": int(getattr(system, "seed", 0)),
            "baked": bool(getattr(cache, "is_baked", False)),
            "modifier": getattr(getattr(system, "modifier", None), "name", None),
        })
    return {"object": obj.name, "count": len(entries), "systems": entries}


def _particles_remove(props: dict) -> dict:
    obj = _mesh_object(props.get("object"))
    system = _particle_system(obj, props.get("system"))
    name = system.name
    modifier = getattr(system, "modifier", None)
    if modifier is None:
        raise CommandError("E_UNSUPPORTED",
                           f"particle system {name!r} has no modifier to remove in this build")
    try:
        obj.modifiers.remove(modifier)
    except (ValueError, RuntimeError) as exc:
        raise CommandError("E_CONFLICT", f"cannot remove particle system {name!r}: {exc}") from exc
    if any(item == system for item in obj.particle_systems):
        raise CommandError("E_INTERNAL", f"particle system {name!r} is still present after removal")
    return {"object": obj.name, "removed": name, "remaining": len(obj.particle_systems)}


def _particles_bake(props: dict, free: bool) -> dict:
    obj = _mesh_object(props.get("object"))
    system = _particle_system(obj, props.get("system"))
    cache = getattr(system, "point_cache", None)
    if cache is None:
        raise CommandError("E_UNSUPPORTED", f"particle system {system.name!r} has no point cache")
    frames = _cache_frames(cache, props) if not free else 0
    try:
        with _temp_override(point_cache=cache):
            result = bpy.ops.ptcache.free_bake() if free else bpy.ops.ptcache.bake(bake=True)
    except (AttributeError, RuntimeError) as exc:
        raise CommandError("E_UNSUPPORTED", f"particle cache bake is unavailable: {exc}") from exc
    _check_finished(result, "particle bake")
    if free:
        return {"object": obj.name, "system": system.name, "cleared": True}
    return {
        "object": obj.name,
        "system": system.name,
        "baked": True,
        "frames": frames,
        "blocking": True,
        "undoable": False,
        "warning": "baking ran on the main thread and writes a cache file; it cannot be undone",
    }


def _particles_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "create":
        return _particles_create(props)
    if verb == "set":
        return _particles_set(props)
    if verb == "list":
        return _particles_list(props)
    if verb == "remove":
        return _particles_remove(props)
    if verb == "bake":
        return _particles_bake(props, free=False)
    if verb == "bake_clear":
        return _particles_bake(props, free=True)
    raise CommandError("E_BAD_ARGS", f"unsupported particles verb {verb!r}")


# ------------------------------------------------------------------ precheck


def _armature_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create":
        name = props.get("name") or target
        if not isinstance(name, str) or not name:
            raise CommandError("E_BAD_ARGS", "armature create needs a name")
        return
    if verb == "add_bone":
        if not isinstance(props.get("name"), str) or not props["name"]:
            raise CommandError("E_BAD_ARGS", "add_bone needs a bone name")
        head = props.get("head")
        tail = props.get("tail")
        if head is None or tail is None:
            raise CommandError("E_BAD_ARGS", "add_bone needs head and tail")
        if sum((a - b) ** 2 for a, b in zip(head, tail)) ** 0.5 < EPSILON:
            raise CommandError("E_BAD_ARGS", "head and tail must differ")
        if props.get("connected") and not props.get("parent"):
            raise CommandError("E_BAD_ARGS", "connected=true needs a parent bone")
        return
    if verb == "set_bone":
        if not isinstance(props.get("name"), str) or not props["name"]:
            raise CommandError("E_BAD_ARGS", "set_bone needs a bone name")
        if not any(key in props for key in
                   ("head", "tail", "roll", "parent", "connected", "clear_parent")):
            raise CommandError("E_BAD_ARGS",
                               "set_bone needs at least one of head, tail, roll, parent, connected")
        return
    if verb == "bind":
        if not isinstance(props.get("mesh"), str) or not props["mesh"]:
            raise CommandError("E_BAD_ARGS", "bind needs a mesh object name")
        kind = str(props.get("type", "AUTO")).upper()
        if kind not in BIND_TYPES:
            raise CommandError("E_BAD_ARGS",
                               f"unsupported bind type {kind!r}; use {sorted(BIND_TYPES)}")
        return
    if verb == "parent_to_bone":
        for key in ("object", "armature", "bone"):
            if not isinstance(props.get(key), str) or not props[key]:
                raise CommandError("E_BAD_ARGS", f"parent_to_bone needs {key}")
        return


def _physics_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "rigidbody":
        if not isinstance(props.get("object"), str) or not props["object"]:
            raise CommandError("E_BAD_ARGS", "rigidbody needs an object")
        kind = str(props.get("type", "ACTIVE")).upper()
        if kind not in ("ACTIVE", "PASSIVE"):
            raise CommandError("E_BAD_ARGS", f"unsupported rigid body type {kind!r}")
        shape = props.get("collision_shape")
        if shape is not None and str(shape).upper() not in COLLISION_SHAPES:
            raise CommandError("E_BAD_ARGS",
                               f"unsupported collision_shape {shape!r}; use {list(COLLISION_SHAPES)}")
        return
    if (verb in ("rigidbody_remove", "collision", "force_field")
            and (not isinstance(props.get("object"), str) or not props["object"])):
        raise CommandError("E_BAD_ARGS", f"{verb} needs an object")
    if verb == "force_field":
        kind = str(props.get("type", "FORCE")).upper()
        if kind not in FIELD_TYPES:
            raise CommandError("E_BAD_ARGS", f"unsupported field type {kind!r}")
    if verb == "fluid":
        if not isinstance(props.get("object"), str) or not props["object"]:
            raise CommandError("E_BAD_ARGS", "fluid needs an object")
        kind = str(props.get("type", "DOMAIN")).upper()
        if kind not in FLUID_TYPES:
            raise CommandError("E_BAD_ARGS", f"unsupported fluid type {kind!r}")
        if "settings" in props and not isinstance(props["settings"], dict):
            raise CommandError("E_BAD_ARGS", "settings must be an object")
    if verb == "soft_body":
        if not isinstance(props.get("object"), str) or not props["object"]:
            raise CommandError("E_BAD_ARGS", "soft_body needs an object")
        if "enabled" in props and not isinstance(props["enabled"], bool):
            raise CommandError("E_BAD_ARGS", "enabled must be a boolean")
    if verb in ("bake", "bake_clear"):
        scope = str(props.get("scope", "rigidbody")).lower()
        if scope not in BAKE_SCOPES:
            raise CommandError("E_BAD_ARGS", f"unsupported bake scope {scope!r}")
        if scope in ("fluid", "cloth") and not props.get("object"):
            raise CommandError("E_BAD_ARGS", f"{scope} bake needs an object")
        if ("frame_start" in props and "frame_end" in props
                and int(props["frame_end"]) < int(props["frame_start"])):
            raise CommandError("E_BAD_ARGS", "frame_end is before frame_start")


def _particles_precheck(target: str, verb: str, props: dict) -> None:
    if verb == "create":
        if not isinstance(props.get("object"), str) or not props["object"]:
            raise CommandError("E_BAD_ARGS", "particles create needs an object")
        kind = str(props.get("type", "EMITTER")).upper()
        if kind not in PARTICLE_TYPES:
            raise CommandError("E_BAD_ARGS", f"unsupported particle type {kind!r}")
        count = props.get("count")
        if count is not None and not 1 <= int(count) <= 10_000_000:
            raise CommandError("E_BAD_ARGS", "count must be within 1..10000000")
        return
    if (verb in ("set", "list", "remove", "bake", "bake_clear")
            and (not isinstance(props.get("object"), str) or not props["object"])):
        raise CommandError("E_BAD_ARGS", f"particles {verb} needs an object")
    if verb == "set" and not any(key not in ("object", "system") for key in props):
        raise CommandError("E_BAD_ARGS",
                           "particles.set needs at least one property beside object/system")


# -------------------------------------------------------------------- domains

DOMAINS: dict[str, dict] = {
    "armature": {
        "label": "Armatures and bones (create, edit bones in EDIT mode, pose, skin, bone parenting)",
        "verbs": {
            "create": {"name": Str, "location": Vec3},
            "add_bone": {"armature": Str, "name": Str, "head": Vec3, "tail": Vec3,
                         "parent": Str, "connected": Bool, "roll": Float, "deform": Bool},
            "set_bone": {"armature": Str, "name": Str, "head": Vec3, "tail": Vec3,
                         "roll": Float, "parent": Str, "connected": Bool, "clear_parent": Bool},
            "remove_bone": {"armature": Str, "name": Str},
            "list_bones": {"armature": Str},
            "pose_bone": {"armature": Str, "name": Str, "rotation_euler": Vec3,
                          "rotation_quaternion": Any_, "location": Vec3, "scale": Vec3},
            "bind": {"mesh": Str, "armature": Str, "type": Str},
            "parent_to_bone": {"object": Str, "armature": Str, "bone": Str},
        },
        "target_kind": "object",
        "no_target_verbs": ("create", "add_bone", "set_bone", "remove_bone", "list_bones",
                            "pose_bone", "bind", "parent_to_bone"),
        "precheck": _armature_precheck,
        "apply": _armature_apply,
    },
    "physics": {
        "label": "Rigid bodies, collision, force fields, fluid and cache baking",
        "verbs": {
            "rigidbody_world": {"enabled": Bool, "gravity": Vec3, "substeps": Int,
                                "time_scale": Float},
            "rigidbody": {"object": Str, "type": Str, "mass": Float, "friction": Float,
                          "restitution": Float, "collision_shape": Str, "kinematic": Bool},
            "rigidbody_remove": {"object": Str},
            "collision": {"object": Str, "enabled": Bool, "damping": Float, "thickness": Float,
                          "inner_thickness": Float, "friction": Float},
            "force_field": {"object": Str, "type": Str, "strength": Float, "falloff": Str,
                            "shape": Str, "size": Float},
            "fluid": {"object": Str, "type": Str, "settings": Any_},
            "bake": {"scope": Str, "object": Str, "frame_start": Int, "frame_end": Int},
            "bake_clear": {"scope": Str, "object": Str},
            "list": {"limit": Int},
            "soft_body": {"object": Str, "enabled": Bool},
        },
        "target_kind": "scene",
        "no_target_verbs": ("rigidbody_world", "rigidbody", "rigidbody_remove", "collision",
                            "force_field", "fluid", "bake", "bake_clear", "list",
                            "soft_body"),
        "precheck": _physics_precheck,
        "apply": _physics_apply,
    },
    "particles": {
        "label": "Particle systems (create emitter/hair, set settings, list, remove, bake)",
        "verbs": {
            "create": {"object": Str, "name": Str, "type": Str, "count": Int, "seed": Int},
            "set": {"object": Str, "system": Str, "*": Any_},
            "list": {"object": Str},
            "remove": {"object": Str, "system": Str},
            "bake": {"object": Str, "system": Str, "frame_start": Int, "frame_end": Int},
            "bake_clear": {"object": Str, "system": Str},
        },
        "target_kind": "object",
        "no_target_verbs": ("create", "set", "list", "remove", "bake", "bake_clear"),
        "precheck": _particles_precheck,
        "apply": _particles_apply,
    },
}

"""In-memory bpy surface for the armature / physics / particles domains.

Kept in its own module (instead of growing tests/fake_bpy.py) so concurrent
work on the shared fake cannot collide with it. install() patches the shared
fakes with the collections, object attributes and operators the three rig
domains touch:

* bpy.data.armatures / bpy.data.particles / bpy.data.rigidbody_worlds
* Object.mode, pose.bones, particle_systems, rigid_body, field, vertex_groups
* Scene.rigidbody_world / gravity
* object.mode_set, object.parent_set, object.forcefield_toggle,
  rigidbody.world_add/remove/object_add/remove, ptcache.bake/free_bake,
  fluid.bake_all/free_all
* bpy.context.mode, bpy.context.view_layer.objects, bpy.context.temp_override

The editor state is modelled rather than stubbed: edit_bones only exist while
the armature is in EDIT mode, which is what the mode gate in domains_rig.py
protects against.
"""

from __future__ import annotations

import contextlib
import sys
import types
from typing import ClassVar

import fake_bpy

MARKER = "_bkit_fake_bpy_rig"
_MISSING = object()


# --------------------------------------------------------------------- bones


class FakeBone:
    def __init__(self, name):
        self.name = name
        self.head = [0.0, 0.0, 0.0]
        self.tail = [0.0, 0.0, 1.0]
        self.roll = 0.0
        self.parent = None
        self.use_connect = False
        self.use_deform = True

    @property
    def head_local(self):
        return list(self.head)

    @property
    def tail_local(self):
        return list(self.tail)


class FakeBoneCollection:
    def __init__(self, bones=None, editable=False):
        # share the armature's list: bones and edit_bones are two views of the
        # same collection across an edit session
        self._items = bones if bones is not None else []
        self._editable = editable

    def new(self, name):
        if not self._editable:
            raise RuntimeError("edit_bones is only writable in EDIT mode")
        if self.get(name) is not None:
            raise RuntimeError("bone " + name + " already exists")
        bone = FakeBone(name)
        self._items.append(bone)
        return bone

    def remove(self, bone):
        if not self._editable:
            raise RuntimeError("edit_bones is only writable in EDIT mode")
        if bone not in self._items:
            raise ValueError("bone is not in this armature")
        self._items.remove(bone)
        for child in self._items:
            if child.parent is bone:
                child.parent = None
                child.use_connect = False

    def get(self, name, default=None):
        for bone in self._items:
            if bone.name == name:
                return bone
        return default

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, index):
        if isinstance(index, str):
            bone = self.get(index)
            if bone is None:
                raise KeyError(index)
            return bone
        return self._items[index]

    def __contains__(self, item):
        if isinstance(item, str):
            return self.get(item) is not None
        return item in self._items


class FakeArmature:
    def __init__(self, name):
        self.name = name
        self.users = 1
        self._bones = []
        self._editing = False
        self._edit_collection = FakeBoneCollection(self._bones, editable=True)

    @property
    def bones(self):
        return FakeBoneCollection(self._bones, editable=False)

    @property
    def edit_bones(self):
        # Leaving EDIT mode empties edit_bones; the data survives in bones.
        if not self._editing:
            return FakeBoneCollection([], editable=False)
        return self._edit_collection


class FakePoseBone:
    def __init__(self, bone):
        self.name = bone.name
        self.bone = bone
        self.rotation_mode = "QUATERNION"
        self.rotation_euler = [0.0, 0.0, 0.0]
        self.rotation_quaternion = [1.0, 0.0, 0.0, 0.0]
        self.location = [0.0, 0.0, 0.0]
        self.scale = [1.0, 1.0, 1.0]


class FakePoseBones:
    def __init__(self, owner):
        self._owner = owner
        self._cache = {}

    def get(self, name, default=None):
        for bone in self._owner.data.bones:
            if bone.name == name:
                if name not in self._cache:
                    self._cache[name] = FakePoseBone(bone)
                return self._cache[name]
        return default

    def __iter__(self):
        for bone in self._owner.data.bones:
            yield self.get(bone.name)

    def __len__(self):
        return len(self._owner.data.bones)


class FakePose:
    def __init__(self, owner):
        self.bones = FakePoseBones(owner)


# ----------------------------------------------------------------- modifiers


class FakeCollisionSettings:
    def __init__(self):
        self.damping = 0.5
        self.thickness_outer = 0.02
        self.thickness_inner = 0.2
        self.cloth_friction = 5.0


class FakeFluidSettings:
    def __init__(self):
        self.resolution_max = 64
        self.domain_type = "GAS"
        self.use_flip_particles = True
        self.surface_tension = 0.0
        self.flow_type = "LIQUID"
        self.flow_behavior = "INFLOW"
        self.effector_type = "COLLISION"


class FakePointCache:
    def __init__(self):
        self.is_baked = False
        self.frame_start = 1
        self.frame_end = 250
        self.bake_calls = 0
        self.free_calls = 0

    def bake(self):
        self.bake_calls += 1
        self.is_baked = True

    def free(self):
        self.free_calls += 1
        self.is_baked = False


class FakeParticleSettings:
    _FIELDS: ClassVar[dict] = {
        "type": "EMITTER",
        "count": 1000,
        "lifetime": 50.0,
        "emit_from": "FACE",
        "velocity": 1.0,
        "size": 0.05,
        "particle_size": 0.05,
        "render_type": "HALO",
        "hair_length": 1.0,
        "use_advanced_hair": False,
        "use_emit_random": True,
    }

    def __init__(self, name):
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "_props", dict(self._FIELDS))
        self.users = 1

    def __getattr__(self, item):
        props = object.__getattribute__(self, "_props")
        if item in props:
            return props[item]
        raise AttributeError(item)

    def __setattr__(self, key, value):
        if key in ("name", "users"):
            object.__setattr__(self, key, value)
            return
        props = object.__getattribute__(self, "_props")
        if key not in props:
            raise AttributeError("ParticleSettings has no property " + key)
        props[key] = value


class FakeParticleSystem:
    def __init__(self, name, settings, modifier, owner):
        self.name = name
        self.settings = settings
        self.modifier = modifier
        self.owner = owner
        self.seed = 0
        self.point_cache = FakePointCache()


class FakeParticleSystemList:
    def __init__(self):
        self._items = []

    def get(self, name, default=None):
        for system in self._items:
            if system.name == name:
                return system
        return default

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, index):
        return self._items[index]

    def __contains__(self, item):
        return item in self._items


class RigModifier(fake_bpy.FakeModifier):
    def __init__(self, name, type_):
        super().__init__(name, type_)
        props = object.__getattribute__(self, "_props")
        if type_ == "COLLISION":
            props["settings"] = FakeCollisionSettings()
        elif type_ == "FLUID":
            props.update({
                "fluid_type": "DOMAIN",
                "domain_settings": FakeFluidSettings(),
                "flow_settings": FakeFluidSettings(),
                "effector_settings": FakeFluidSettings(),
                "point_cache": FakePointCache(),
            })


class RigModifierList(fake_bpy.FakeModifierList):
    def __init__(self):
        super().__init__()
        self.owner = None

    def new(self, name, type_):
        modifier = RigModifier(name, type_)
        self._items.append(modifier)
        if type_ == "SKIN":
            # Keep the base fake's SKIN side effect when the rig extension is
            # installed; discover imports every test module before running.
            self._enable_skin()
        if type_ == "PARTICLE_SYSTEM" and self.owner is not None:
            settings = FakeParticleSettings(name)
            fake_bpy._DATA.particles._items.append(settings)
            system = FakeParticleSystem(name, settings, modifier, self.owner)
            self.owner.particle_systems._items.append(system)
        return modifier

    def remove(self, modifier):
        super().remove(modifier)
        owner = self.owner
        if owner is None:
            return
        for system in list(owner.particle_systems._items):
            if system.modifier is modifier:
                owner.particle_systems._items.remove(system)


# ------------------------------------------------------------------- objects


class FakeVertexGroup:
    def __init__(self, name, index=0):
        self.name = name
        self.index = index
        self._weights = {}

    def add(self, indices, weight, mode="REPLACE"):
        for index in indices:
            self._weights[int(index)] = float(weight)

    def remove(self, indices):
        for index in indices:
            self._weights.pop(int(index), None)

    def weight(self, index):
        return self._weights.get(int(index), 0.0)


class FakeVertexGroupList:
    def __init__(self):
        self._items = []
        self.active = None

    def new(self, name):
        group = FakeVertexGroup(name, len(self._items))
        self._items.append(group)
        if self.active is None:
            self.active = group
        return group

    def remove(self, group):
        self._items.remove(group)
        if self.active is group:
            self.active = self._items[0] if self._items else None

    def get(self, name, default=None):
        for group in self._items:
            if group.name == name:
                return group
        return default

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class FakeRigidBody:
    def __init__(self, type_="ACTIVE"):
        self.type = type_
        self.mass = 1.0
        self.friction = 0.5
        self.restitution = 0.0
        self.collision_shape = "BOX"
        self.kinematic = False
        self.mesh_source = "BASE"


class FakeField:
    def __init__(self):
        self.type = "FORCE"
        self.strength = 1.0
        self.falloff = "CONE"
        self.shape = "POINT"
        self.size = 1.0


class FakeRigidBodyWorld:
    def __init__(self, name):
        self.name = name
        self.substeps_per_frame = 10
        self.time_scale = 1.0
        self.point_cache = FakePointCache()
        self.collection = None
        self.enabled = True


class FakeViewLayerObjects:
    def __init__(self):
        self.active = None

    def _items(self):
        scene = getattr(fake_bpy._DATA, "scenes", None)
        if scene is None:
            return []
        active = fake_bpy._DATA.scenes[0] if len(fake_bpy._DATA.scenes) else None
        return list(active.objects) if active is not None else []

    def __iter__(self):
        return iter(self._items())

    def __len__(self):
        return len(self._items())

    def __contains__(self, item):
        name = item if isinstance(item, str) else getattr(item, "name", None)
        return any(obj.name == name for obj in self._items())


# ----------------------------------------------------------------------- ops


def _context():
    return sys.modules["bpy"].context


def _mode_set(mode="OBJECT"):
    context = _context()
    active = getattr(context.view_layer.objects, "active", None)
    if mode == "OBJECT":
        for obj in sys.modules["bpy"].data.objects:
            obj.mode = "OBJECT"
            data = getattr(obj, "data", None)
            if isinstance(data, FakeArmature):
                data._editing = False
            if isinstance(data, fake_bpy.FakeMesh):
                data.is_editmode = False
        context.mode = "OBJECT"
        return {"FINISHED"}
    if active is None:
        raise RuntimeError("mode_set needs an active object")
    if mode == "EDIT":
        data = getattr(active, "data", None)
        if isinstance(data, FakeArmature):
            data._editing = True
            context.mode = "EDIT_ARMATURE"
            active.mode = "EDIT"
        elif active.type == "MESH":
            context.mode = "EDIT_MESH"
            active.mode = "EDIT"
            if isinstance(data, fake_bpy.FakeMesh):
                data.is_editmode = True
        else:
            context.mode = "EDIT"
            active.mode = "EDIT"
        return {"FINISHED"}
    if mode == "POSE":
        if active.type != "ARMATURE":
            raise RuntimeError("pose mode needs an armature")
        context.mode = "POSE"
        active.mode = "POSE"
        return {"FINISHED"}
    context.mode = mode
    return {"FINISHED"}


def _parent_set(type="OBJECT", keep_transform=False):
    context = _context()
    active = getattr(context.view_layer.objects, "active", None)
    if active is None:
        raise RuntimeError("parent_set needs an active object")
    for child in list(context.view_layer.objects):
        if child is active or not child.select_get():
            continue
        child.parent = active
        if type.startswith("ARMATURE"):
            child.parent_type = "OBJECT"
            modifier = next((item for item in child.modifiers if item.type == "ARMATURE"), None)
            if modifier is None:
                modifier = child.modifiers.new("Armature", "ARMATURE")
            modifier.object = active
            if type in ("ARMATURE_AUTO", "ARMATURE_NAME"):
                for bone in active.data.bones:
                    if child.vertex_groups.get(bone.name) is None:
                        child.vertex_groups.new(bone.name)
    return {"FINISHED"}


def _forcefield_toggle():
    active = getattr(_context().view_layer.objects, "active", None)
    if active is None:
        raise RuntimeError("forcefield_toggle needs an active object")
    active.field = None if active.field is not None else FakeField()
    return {"FINISHED"}


def _world_add():
    scene = _context().scene
    if getattr(scene, "rigidbody_world", None) is not None:
        raise RuntimeError("the scene already has a rigid body world")
    world = FakeRigidBodyWorld(scene.name + "RigidBodyWorld")
    fake_bpy._DATA.rigidbody_worlds._items.append(world)
    scene.rigidbody_world = world
    return {"FINISHED"}


def _world_remove():
    scene = _context().scene
    world = getattr(scene, "rigidbody_world", None)
    if world is None:
        raise RuntimeError("the scene has no rigid body world")
    scene.rigidbody_world = None
    if world in fake_bpy._DATA.rigidbody_worlds._items:
        fake_bpy._DATA.rigidbody_worlds._items.remove(world)
    return {"FINISHED"}


def _object_add(type="ACTIVE"):
    active = getattr(_context().view_layer.objects, "active", None)
    if active is None:
        raise RuntimeError("rigidbody.object_add needs an active object")
    if getattr(active, "rigid_body", None) is not None:
        raise RuntimeError("the object already has a rigid body")
    active.rigid_body = FakeRigidBody(type)
    return {"FINISHED"}


def _object_remove():
    active = getattr(_context().view_layer.objects, "active", None)
    if active is None:
        raise RuntimeError("rigidbody.object_remove needs an active object")
    if getattr(active, "rigid_body", None) is None:
        raise RuntimeError("the object has no rigid body")
    active.rigid_body = None
    return {"FINISHED"}


def _point_cache():
    cache = getattr(_context(), "point_cache", None)
    if cache is None:
        raise RuntimeError("no point_cache in the operator context")
    return cache


def _ptcache_bake(bake=True):
    cache = _point_cache()
    if bake:
        cache.bake()
    else:
        cache.free()
    return {"FINISHED"}


def _ptcache_free_bake():
    _point_cache().free()
    return {"FINISHED"}


def _fluid_cache():
    context = _context()
    active = getattr(context, "active_object", None) or getattr(
        context.view_layer.objects, "active", None)
    if active is None:
        raise RuntimeError("the fluid operator needs an active object")
    modifier = next((item for item in active.modifiers if item.type == "FLUID"), None)
    if modifier is None:
        raise RuntimeError("the active object has no FLUID modifier")
    return modifier.point_cache


def _fluid_bake_all():
    _fluid_cache().bake()
    return {"FINISHED"}


def _fluid_free_all():
    _fluid_cache().free()
    return {"FINISHED"}


class FakeWorldMatrix(fake_bpy.Matrix):
    """Read/write stand-in for Object.matrix_world.

    The shared fake exposes a read-only matrix_world whose .translation is the
    object location; keeping that contract while allowing assignment lets
    parent_to_bone keep the world transform.
    """

    def __init__(self, location=(0.0, 0.0, 0.0), rows=None):
        if rows is None:
            rows = [[1.0 if row == col else 0.0 for col in range(4)] for row in range(4)]
        super().__init__(rows)
        self.location = list(location)

    @property
    def translation(self):
        return fake_bpy.Vector(self.location)


def _matrix_world_get(self):
    stored = getattr(self, "_matrix_world", None)
    if stored is not None:
        return stored
    return FakeWorldMatrix(location=self.location)


def _matrix_world_set(self, value):
    if isinstance(value, FakeWorldMatrix):
        self._matrix_world = value
        return
    location = getattr(value, "translation", None)
    if location is None:
        try:
            location = [value.rows[row][3] for row in range(3)]
        except (AttributeError, IndexError, TypeError):
            location = self.location
    self._matrix_world = FakeWorldMatrix(location=location, rows=getattr(value, "rows", None))


# -------------------------------------------------------------------- install


def install():
    if MARKER in sys.modules:
        return sys.modules["bpy"]
    fake_bpy.install()
    bpy = sys.modules["bpy"]
    data = bpy.data
    context = bpy.context

    # datablocks
    data.armatures = fake_bpy.FakeNamedList(FakeArmature)
    data.particles = fake_bpy.FakeNamedList(FakeParticleSettings)
    data.rigidbody_worlds = fake_bpy.FakeNamedList(FakeRigidBodyWorld)

    # Matrix.copy, used when a bone parent has to keep its world transform
    if not hasattr(fake_bpy.Matrix, "copy"):
        fake_bpy.Matrix.copy = lambda self: fake_bpy.Matrix([row[:] for row in self.rows])

    # scene attributes
    original_scene_init = fake_bpy.FakeScene.__init__

    def scene_init(self, name):
        original_scene_init(self, name)
        self.rigidbody_world = None
        self.gravity = [0.0, 0.0, -9.81]

    fake_bpy.FakeScene.__init__ = scene_init
    for scene in data.scenes:
        if not hasattr(scene, "rigidbody_world"):
            scene.rigidbody_world = None
        if not hasattr(scene, "gravity"):
            scene.gravity = [0.0, 0.0, -9.81]

    # object attributes
    original_object_init = fake_bpy.FakeObject.__init__

    def object_init(self, name, obj_data=None):
        original_object_init(self, name, obj_data)
        self.mode = "OBJECT"
        self.particle_systems = FakeParticleSystemList()
        self.rigid_body = None
        self.field = None
        self.vertex_groups = FakeVertexGroupList()
        self.parent_type = "OBJECT"
        self.parent_bone = ""
        self._selected = False
        if isinstance(obj_data, FakeArmature):
            self.type = "ARMATURE"
            self.pose = FakePose(self)
        modifiers = RigModifierList()
        modifiers.owner = self
        self.modifiers = modifiers

    fake_bpy.FakeObject.__init__ = object_init

    def select_get(self):
        return bool(getattr(self, "_selected", False))

    def select_set(self, value):
        self._selected = bool(value)

# matrix_world: keep the shared fake's .translation contract, allow assignment
    if isinstance(fake_bpy.FakeObject.matrix_world, property) and             fake_bpy.FakeObject.matrix_world.fset is None:
        fake_bpy.FakeObject.matrix_world = property(_matrix_world_get, _matrix_world_set)

    fake_bpy.FakeObject.select_get = select_get
    fake_bpy.FakeObject.select_set = select_set

    # context: mode, view layer object collection, temp_override
    context.mode = "OBJECT"
    objects = FakeViewLayerObjects()
    context.view_layer.objects = objects

    @contextlib.contextmanager
    def temp_override(**overrides):
        saved = {}
        for key, value in overrides.items():
            saved[key] = getattr(context, key, _MISSING)
            setattr(context, key, value)
        try:
            yield
        finally:
            for key, previous in saved.items():
                if previous is _MISSING:
                    try:
                        delattr(context, key)
                    except AttributeError:
                        pass
                else:
                    setattr(context, key, previous)

    context.temp_override = temp_override

    # operators
    ops = bpy.ops
    object_ops = getattr(ops, "object", None)
    if object_ops is None:
        object_ops = types.SimpleNamespace()
        ops.object = object_ops
    object_ops.mode_set = fake_bpy.FakeOperator("mode_set", ("mode",), _mode_set)
    object_ops.parent_set = fake_bpy.FakeOperator("parent_set", ("type", "keep_transform"),
                                                  _parent_set)
    object_ops.forcefield_toggle = fake_bpy.FakeOperator("forcefield_toggle", (),
                                                         _forcefield_toggle)
    object_ops.vertex_group_normalize_all = fake_bpy.FakeOperator(
        "vertex_group_normalize_all", ("group_select_mode", "lock_active"),
        lambda **kwargs: {"FINISHED"})
    object_ops.vertex_group_clean = fake_bpy.FakeOperator(
        "vertex_group_clean", ("group_select_mode", "limit", "keep_single"),
        lambda **kwargs: {"FINISHED"})
    object_ops.vertex_group_limit_total = fake_bpy.FakeOperator(
        "vertex_group_limit_total", ("group_select_mode", "limit"),
        lambda **kwargs: {"FINISHED"})
    object_ops.vertex_group_smooth = fake_bpy.FakeOperator(
        "vertex_group_smooth", ("group_select_mode", "factor", "repeat", "expand"),
        lambda **kwargs: {"FINISHED"})

    ops.rigidbody = types.SimpleNamespace(
        world_add=fake_bpy.FakeOperator("world_add", (), _world_add),
        world_remove=fake_bpy.FakeOperator("world_remove", (), _world_remove),
        object_add=fake_bpy.FakeOperator("object_add", ("type",), _object_add),
        object_remove=fake_bpy.FakeOperator("object_remove", (), _object_remove),
    )
    ops.ptcache = types.SimpleNamespace(
        bake=fake_bpy.FakeOperator("bake", ("bake",), _ptcache_bake),
        free_bake=fake_bpy.FakeOperator("free_bake", (), _ptcache_free_bake),
    )
    ops.fluid = types.SimpleNamespace(
        bake_all=fake_bpy.FakeOperator("bake_all", (), _fluid_bake_all),
        free_all=fake_bpy.FakeOperator("free_all", (), _fluid_free_all),
    )

    # reset_scene also has to clear the rig datablocks
    original_reset = fake_bpy.reset_scene

    def reset_scene():
        original_reset()
        for collection in (data.armatures, data.particles, data.rigidbody_worlds):
            for item in list(collection):
                collection.remove(item)
        scene = data.scenes[0]
        scene.rigidbody_world = None
        scene.gravity = [0.0, 0.0, -9.81]
        context.mode = "OBJECT"
        context.view_layer.objects.active = None

    fake_bpy.reset_scene = reset_scene

    sys.modules[MARKER] = bpy
    return bpy
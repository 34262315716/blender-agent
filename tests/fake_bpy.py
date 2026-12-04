"""In-memory stand-ins for the slice of bpy/bmesh/mathutils that bkit uses.

bkit's add-on modules import bpy at module level, so they can only be loaded
tests/test_domains.py calls install() first; afterwards "from bkit import domains"
works in a plain "python -m unittest" run.

The fakes are deliberately small: they implement the attributes the domains
touch, plus enough bookkeeping (collection membership, mesh geometry, op call
records) to make assertions meaningful. They are not a Blender emulator.
"""

from __future__ import annotations

import math
import sys
import types

MARKER = "_bkit_fake_bpy"


# --------------------------------------------------------------- mathutils


class Vector(list):
    def __init__(self, values=()):
        super().__init__(float(value) for value in values)

    @property
    def length(self):
        return math.sqrt(sum(value * value for value in self))

    def to_4d(self):
        return Vector(list(self) + [1.0])

    def to_3d(self):
        return Vector(list(self)[:3])

    def copy(self):
        return Vector(self)

    def __add__(self, other):
        return Vector([a + b for a, b in zip(self, other)])

    def __sub__(self, other):
        return Vector([a - b for a, b in zip(self, other)])


class Matrix:
    def __init__(self, rows):
        self.rows = [[float(value) for value in row] for row in rows]
        self.size = len(self.rows)

    @classmethod
    def Identity(cls, size):
        return cls([[1.0 if row == col else 0.0 for col in range(size)] for row in range(size)])

    @classmethod
    def Diagonal(cls, values):
        values = list(values)
        size = len(values)
        return cls([[values[row] if row == col else 0.0 for col in range(size)]
                    for row in range(size)])

    def to_4x4(self):
        if self.size == 4:
            return self
        return Matrix([[self.rows[row][col] if row < self.size and col < self.size
                        else (1.0 if row == col else 0.0) for col in range(4)] for row in range(4)])

    def __getitem__(self, index):
        return self.rows[index]

    def __matmul__(self, other):
        if isinstance(other, Vector):
            values = []
            for row in range(self.size):
                total = 0.0
                for col in range(self.size):
                    component = other[col] if col < len(other) else (1.0 if col == 3 else 0.0)
                    total += self.rows[row][col] * component
                values.append(total)
            return Vector(values[:3] if self.size == 4 else values)
        size = self.size
        return Matrix([[sum(self.rows[row][k] * other.rows[k][col] for k in range(size))
                        for col in range(size)] for row in range(size)])

    def __repr__(self):
        return "Matrix(" + repr(self.rows) + ")"


class Euler(list):
    def __init__(self, values=(0.0, 0.0, 0.0), order="XYZ"):
        super().__init__(float(value) for value in values)
        self.order = order

    def to_matrix(self):
        x, y, z = self
        cx, sx = math.cos(x), math.sin(x)
        cy, sy = math.cos(y), math.sin(y)
        cz, sz = math.cos(z), math.sin(z)
        rx = Matrix([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
        ry = Matrix([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
        rz = Matrix([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
        return rx @ ry @ rz


class Quaternion(list):
    def __init__(self, *args):
        if len(args) == 1:
            super().__init__(float(value) for value in args[0])
        else:
            axis, angle = args
            axis = Vector(axis)
            norm = axis.length or 1.0
            half = float(angle) / 2.0
            scale = math.sin(half) / norm
            super().__init__([math.cos(half), axis[0] * scale, axis[1] * scale, axis[2] * scale])

    @property
    def angle(self):
        return 2.0 * math.acos(max(-1.0, min(1.0, self[0])))

    def to_matrix(self):
        w, x, y, z = self
        return Matrix([
            [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
            [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
            [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
        ])


# -------------------------------------------------------------------- bmesh


class FakeBMVert:
    pass


class FakeBMLayerCollection(list):
    def ensure_lookup_table(self):
        return None


class FakeBMesh:
    def __init__(self):
        self.verts = []
        self.faces = FakeBMLayerCollection()
        self.edges = FakeBMLayerCollection()

    def to_mesh(self, mesh):
        mesh.from_pydata([tuple(vert) for vert in self.verts], [],
                         [list(face) for face in self.faces])
        mesh.update()

    def from_mesh(self, mesh):
        self.verts = [tuple(vertex.co) for vertex in mesh.vertices]
        self.faces = FakeBMLayerCollection(
            [tuple(polygon.vertices) for polygon in mesh.polygons])
        self.edges = FakeBMLayerCollection(
            [tuple(edge.vertices) for edge in mesh.edges])

    def free(self):
        return None


def _cube(bm, size=2.0):
    half = size / 2.0
    bm.verts = [(-half, -half, -half), (half, -half, -half), (half, half, -half),
                (-half, half, -half), (-half, -half, half), (half, -half, half),
                (half, half, half), (-half, half, half)]
    bm.faces = FakeBMLayerCollection([
        (0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
        (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0),
    ])


def _grid(bm, x_segments=1, y_segments=1, size=1.0):
    bm.verts = [(-size, -size, 0.0), (size, -size, 0.0), (size, size, 0.0), (-size, size, 0.0)]
    bm.faces = FakeBMLayerCollection([(0, 1, 2, 3)])


def _cone(bm, cap_ends=True, segments=16, radius1=1.0, radius2=1.0, depth=2.0):
    bm.verts = [(radius1, 0.0, -depth / 2.0), (0.0, radius1, -depth / 2.0),
                (radius2, 0.0, depth / 2.0), (0.0, radius2, depth / 2.0)]
    bm.faces = FakeBMLayerCollection([(0, 1, 3, 2)])


def _uvsphere(bm, u_segments=16, v_segments=8, radius=1.0):
    bm.verts = [(radius, 0.0, 0.0), (0.0, radius, 0.0), (0.0, 0.0, radius)]
    bm.faces = FakeBMLayerCollection([(0, 1, 2)])


class _BmeshOps:
    @staticmethod
    def create_cube(mesh, size=2.0):
        _cube(mesh, size)

    @staticmethod
    def create_grid(mesh, x_segments=1, y_segments=1, size=1.0):
        _grid(mesh, x_segments, y_segments, size)

    @staticmethod
    def create_cone(mesh, **kwargs):
        _cone(mesh, **kwargs)

    @staticmethod
    def create_uvsphere(mesh, **kwargs):
        _uvsphere(mesh, **kwargs)


# ------------------------------------------------------------------- bpy.data


class FakeVertex:
    def __init__(self, co):
        self.co = Vector(co)


class FakeEdge:
    def __init__(self, vertices):
        self.vertices = tuple(vertices)


class FakePolygon:
    def __init__(self, vertices):
        self.vertices = tuple(vertices)
        self.material_index = 0


class FakeMesh:
    def __init__(self, name):
        self.name = name
        self.vertices = []
        self.edges = []
        self.polygons = []
        self.users = 1
        self.shape_keys = None

    def from_pydata(self, verts, edges, faces):
        self.vertices = [FakeVertex(vertex) for vertex in verts]
        if edges:
            self.edges = [FakeEdge(edge) for edge in edges]
        else:
            pairs = []
            for face in faces:
                for index in range(len(face)):
                    pair = tuple(sorted((face[index], face[(index + 1) % len(face)])))
                    if pair not in pairs:
                        pairs.append(pair)
            self.edges = [FakeEdge(pair) for pair in pairs]
        self.polygons = [FakePolygon(face) for face in faces]

    def validate(self, verbose=False):
        for polygon in self.polygons:
            for index in polygon.vertices:
                if index >= len(self.vertices):
                    raise ValueError("polygon index out of range")
        return False

    def update(self):
        return None

    def transform(self, matrix):
        self.vertices = [FakeVertex(matrix @ vertex.co) for vertex in self.vertices]

    def copy(self):
        clone = FakeMesh(self.name)
        clone.vertices = [FakeVertex(vertex.co) for vertex in self.vertices]
        clone.edges = list(self.edges)
        clone.polygons = list(self.polygons)
        return clone


MODIFIER_ATTRS = {
    "BEVEL": {"width": 0.1, "segments": 1, "affect": "EDGES"},
    "BOOLEAN": {"object": None, "collection": None, "operation": "DIFFERENCE",
                "solver": "EXACT"},
    "MIRROR": {"mirror_object": None, "merge_threshold": 0.001},
    "ARRAY": {"count": 2, "relative_offset_factor": [1.0, 0.0, 0.0],
              "constant_offset_displace": [0.0, 0.0, 0.0],
              "use_relative_offset": True, "use_constant_offset": False,
              "offset_object": None, "curve": None, "merge_threshold": 0.01},
    "SUBSURF": {"levels": 1, "render_levels": 2},
    "SOLIDIFY": {"thickness": 0.01, "offset": -1.0},
    "WELD": {"merge_threshold": 0.001},
    "SCREW": {"steps": 16, "iterations": 1, "screw_offset": 0.0},
    "SMOOTH": {"iterations": 1, "factor": 0.5},
    "DISPLACE": {"strength": 1.0, "mid_level": 0.5, "texture_coords_object": None},
    "CURVE": {"object": None},
    "LATTICE": {"object": None},
    "SHRINKWRAP": {"target": None},
    "ARMATURE": {"object": None},
    "HOOK": {"object": None},
    "CAST": {"object": None},
    "MESH_DEFORM": {"object": None},
    "SURFACE_DEFORM": {"target": None},
    "VOLUME_DISPLACE": {"object": None},
    "WARP": {"object_from": None, "object_to": None},
}


class FakeModifier:
    def __init__(self, name, type_):
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "type", type_)
        object.__setattr__(self, "show_viewport", True)
        object.__setattr__(self, "_props", dict(MODIFIER_ATTRS.get(type_, {})))

    def __getattr__(self, item):
        props = object.__getattribute__(self, "_props")
        if item in props:
            return props[item]
        raise AttributeError(item)

    def __setattr__(self, key, value):
        if key in ("name", "type", "show_viewport"):
            object.__setattr__(self, key, value)
            return
        props = object.__getattribute__(self, "_props")
        if key not in props:
            raise AttributeError(object.__getattribute__(self, "type") + " has no property " + key)
        props[key] = value


class FakeModifierList:
    def __init__(self):
        self._items = []

    def new(self, name, type_):
        modifier = FakeModifier(name, type_)
        self._items.append(modifier)
        return modifier

    def remove(self, modifier):
        self._items.remove(modifier)

    def move(self, index, target):
        item = self._items.pop(index)
        self._items.insert(target, item)

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, index):
        return self._items[index]


class FakeConstraint:
    def __init__(self, name, type_):
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "type", type_)
        object.__setattr__(self, "_props", {"target": None, "pole_target": None,
                                            "influence": 1.0, "subtarget": ""})

    def __getattr__(self, item):
        props = object.__getattribute__(self, "_props")
        if item in props:
            return props[item]
        raise AttributeError(item)

    def __setattr__(self, key, value):
        if key in ("name", "type"):
            object.__setattr__(self, key, value)
            return
        props = object.__getattribute__(self, "_props")
        if key not in props:
            raise AttributeError(object.__getattribute__(self, "type") + " has no property " + key)
        props[key] = value


class FakeConstraintList:
    def __init__(self):
        self._items = []

    def new(self, type_):
        constraint = FakeConstraint(type_.title(), type_)
        self._items.append(constraint)
        return constraint

    def remove(self, constraint):
        self._items.remove(constraint)

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class FakeSocket:
    def __init__(self, name, default=None):
        self.name = name
        self.default_value = default
        self.links = []
        self.node = None


class FakeSocketMap(dict):
    pass


class FakeNode:
    def __init__(self, type_, name, inputs=None, outputs=None):
        self.type = type_
        self.name = name
        self.inputs = FakeSocketMap(inputs or {})
        self.outputs = FakeSocketMap(outputs or {})
        self.location = [0.0, 0.0]
        for socket in list(self.inputs.values()) + list(self.outputs.values()):
            socket.node = self


_NODE_RNA_TYPE = {
    "ShaderNodeBsdfPrincipled": "BSDF_PRINCIPLED",
    "ShaderNodeOutputMaterial": "OUTPUT_MATERIAL",
}


class FakeNodes:
    def __init__(self, tree):
        self.tree = tree
        self._items = []

    def new(self, type_):
        name = _node_name(type_)
        if any(node.name == name for node in self._items):
            index = 1
            while any(node.name == name + "." + f"{index:03d}" for node in self._items):
                index += 1
            name = name + "." + f"{index:03d}"
        node = FakeNode(_NODE_RNA_TYPE.get(type_, type_), name,
                        _node_inputs(type_), _node_outputs(type_))
        self._items.append(node)
        return node

    def get(self, name, default=None):
        for node in self._items:
            if node.name == name:
                return node
        return default

    def remove(self, node):
        self._items.remove(node)
        self.tree.links.remove_node(node)

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class FakeLink:
    def __init__(self, from_socket, to_socket):
        self.from_socket = from_socket
        self.to_socket = to_socket


class FakeLinks:
    def __init__(self):
        self._items = []

    def new(self, from_socket, to_socket):
        link = FakeLink(from_socket, to_socket)
        to_socket.links.append(from_socket)
        self._items.append(link)
        return link

    def remove_node(self, node):
        self._items = [link for link in self._items
                       if link.from_socket.node is not node and link.to_socket.node is not node]

    def __iter__(self):
        return iter(self._items)


class FakeInterfaceSocket:
    def __init__(self, name, in_out, socket_type):
        self.name = name
        self.in_out = in_out
        self.socket_type = socket_type


class FakeInterface:
    """The subset of NodeTreeInterface the compositor domain touches."""

    def __init__(self):
        self.items_tree = []

    def new_socket(self, name, in_out="INPUT", socket_type="NodeSocket", description=""):
        socket = FakeInterfaceSocket(name, in_out, socket_type)
        self.items_tree.append(socket)
        return socket


class FakeNodeTree:
    def __init__(self, name, type_="ShaderNodeTree"):
        self.name = name
        self.type = type_
        self.nodes = FakeNodes(self)
        self.links = FakeLinks()
        self.interface = FakeInterface()


def _node_name(type_):
    return {
        "BSDF_PRINCIPLED": "Principled BSDF",
        "OUTPUT_MATERIAL": "Material Output",
        "ShaderNodeBsdfPrincipled": "Principled BSDF",
        "ShaderNodeOutputMaterial": "Material Output",
        "CompositorNodeRLayers": "Render Layers",
        "CompositorNodeComposite": "Composite",
        "CompositorNodeViewer": "Viewer",
        "NodeGroupOutput": "Group Output",
        "NodeGroupInput": "Group Input",
    }.get(type_, type_)


def _node_inputs(type_):
    if type_ in ("BSDF_PRINCIPLED", "ShaderNodeBsdfPrincipled"):
        return {
            "Base Color": FakeSocket("Base Color", [0.8, 0.8, 0.8, 1.0]),
            "Metallic": FakeSocket("Metallic", 0.0),
            "Roughness": FakeSocket("Roughness", 0.5),
            "Alpha": FakeSocket("Alpha", 1.0),
        }
    if type_ in ("OUTPUT_MATERIAL", "ShaderNodeOutputMaterial"):
        return {"Surface": FakeSocket("Surface"), "Volume": FakeSocket("Volume")}
    if type_ in ("NodeGroupOutput", "CompositorNodeComposite"):
        return {"Image": FakeSocket("Image"), "Alpha": FakeSocket("Alpha"),
                "Depth": FakeSocket("Depth")}
    return {}


def _node_outputs(type_):
    if type_ in ("BSDF_PRINCIPLED", "ShaderNodeBsdfPrincipled"):
        return {"BSDF": FakeSocket("BSDF")}
    if type_ == "CompositorNodeRLayers":
        return {"Image": FakeSocket("Image"), "Alpha": FakeSocket("Alpha"),
                "Depth": FakeSocket("Depth")}
    return {}


class FakeMaterial:
    def __init__(self, name):
        self.name = name
        self._use_nodes = False
        self.node_tree = None
        self.users = 1

    @property
    def use_nodes(self):
        return self._use_nodes

    @use_nodes.setter
    def use_nodes(self, value):
        self._use_nodes = bool(value)
        if self._use_nodes and self.node_tree is None:
            tree = FakeNodeTree(self.name)
            tree.nodes.new("ShaderNodeOutputMaterial")
            tree.nodes.new("ShaderNodeBsdfPrincipled")
            principled = tree.nodes.get("Principled BSDF")
            output = tree.nodes.get("Material Output")
            tree.links.new(principled.outputs["BSDF"], output.inputs["Surface"])
            self.node_tree = tree


class FakeCollectionObjects:
    def __init__(self, collection):
        self.collection = collection
        self._items = []

    def link(self, obj):
        if obj in self._items:
            raise RuntimeError("Object " + obj.name + " already in collection")
        self._items.append(obj)

    def unlink(self, obj):
        if obj not in self._items:
            raise RuntimeError("Object " + obj.name + " not in collection")
        self._items.remove(obj)

    def __contains__(self, item):
        if isinstance(item, str):
            return any(obj.name == item for obj in self._items)
        return item in self._items

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class FakeCollectionChildren:
    def __init__(self):
        self._items = []

    def link(self, collection):
        if collection in self._items:
            raise RuntimeError("collection already linked")
        self._items.append(collection)

    def unlink(self, collection):
        self._items.remove(collection)

    def __contains__(self, item):
        if isinstance(item, str):
            return any(child.name == item for child in self._items)
        return item in self._items

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class FakeCollection:
    def __init__(self, name):
        self.name = name
        self.objects = FakeCollectionObjects(self)
        self.children = FakeCollectionChildren()
        self.hide_viewport = False
        self.hide_render = False


class FakeObject:
    def __init__(self, name, data=None):
        self.name = name
        if isinstance(data, FakeGreasePencil):
            self.type = "GREASEPENCIL"
        elif data is not None:
            self.type = "MESH"
        else:
            self.type = "EMPTY"
        self.data = data
        self.location = [0.0, 0.0, 0.0]
        self._rotation_euler = Euler([0.0, 0.0, 0.0])
        self.rotation_mode = "XYZ"
        self.rotation_quaternion = [1.0, 0.0, 0.0, 0.0]
        self.rotation_axis_angle = [0.0, 0.0, 1.0, 0.0]
        self.scale = [1.0, 1.0, 1.0]
        self.modifiers = FakeModifierList()
        self.constraints = FakeConstraintList()
        self.material_slots = []
        self.parent = None
        self.dimensions = Vector([1.0, 1.0, 1.0])

    @property
    def matrix_world(self):
        return types.SimpleNamespace(translation=Vector(self.location))

    @property
    def rotation_euler(self):
        return self._rotation_euler

    @rotation_euler.setter
    def rotation_euler(self, value):
        self._rotation_euler = Euler([float(item) for item in value])

    @property
    def users_collection(self):
        return [collection for collection in _DATA.collections
                if self in collection.objects]

    def copy(self):
        clone = FakeObject(self.name + ".001", self.data)
        clone.location = list(self.location)
        clone.rotation_euler = list(self.rotation_euler)
        clone.scale = list(self.scale)
        return clone

    def hide_get(self):
        return False

    def select_set(self, value):
        self._selected = bool(value)

    def select_get(self):
        return getattr(self, "_selected", False)


class FakeObjectList:
    def __init__(self):
        self._items = []

    def new(self, name, data=None):
        if self.get(name) is not None:
            raise RuntimeError("object " + name + " exists")
        obj = FakeObject(name, data)
        self._items.append(obj)
        return obj

    def get(self, name, default=None):
        for obj in self._items:
            if obj.name == name:
                return obj
        return default

    def keys(self):
        return [obj.name for obj in self._items]

    def values(self):
        return list(self._items)

    def remove(self, obj, do_unlink=True):
        if do_unlink:
            for collection in list(_DATA.collections):
                if obj in collection.objects:
                    collection.objects.unlink(obj)
            for scene in _DATA.scenes:
                if obj in scene.collection.objects:
                    scene.collection.objects.unlink(obj)
        self._items.remove(obj)

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, index):
        return self._items[index]


class FakeNamedList:
    """meshes / materials / collections / worlds / texts share this shape."""

    def __init__(self, factory):
        self._factory = factory
        self._items = []

    def new(self, name, *args, **kwargs):
        item = self._factory(name, *args, **kwargs)
        self._items.append(item)
        return item

    def get(self, name, default=None):
        for item in self._items:
            if item.name == name:
                return item
        return default

    def remove(self, item, do_unlink=True):
        if item in self._items:
            if do_unlink and hasattr(item, "children"):
                for collection in self._items:
                    if item in collection.children:
                        collection.children.unlink(item)
            self._items.remove(item)

    def keys(self):
        return [item.name for item in self._items]

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, index):
        return self._items[index]


class FakeRenderSettings:
    # The RNA enum below deliberately mirrors Blender 5.3: it only reports
    # EEVEE, while assigning CYCLES / WORKBENCH still works.  Unknown values
    # raise like RNA does.
    ENGINES = ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "BLENDER_WORKBENCH",
               "BLENDER_WORKBENCH_NEXT", "CYCLES")

    def __init__(self):
        self.engine = "BLENDER_EEVEE_NEXT"
        self.resolution_x = 1920
        self.resolution_y = 1080
        self.resolution_percentage = 100
        self.filepath = "/tmp/untitled.png"
        self.film_transparent = False
        self.fps = 24
        self.image_settings = types.SimpleNamespace(file_format="PNG", color_mode="RGBA")
        self.bl_rna = types.SimpleNamespace(properties={
            "engine": types.SimpleNamespace(enum_items=[
                types.SimpleNamespace(identifier="BLENDER_EEVEE_NEXT"),
                types.SimpleNamespace(identifier="BLENDER_WORKBENCH"),
                types.SimpleNamespace(identifier="CYCLES"),
            ]),
        })

    @property
    def engine(self):
        return self._engine

    @engine.setter
    def engine(self, value):
        if value not in self.ENGINES:
            raise TypeError("enum " + repr(value) + " not found in ('BLENDER_EEVEE', ...)")
        self._engine = value


class FakeScene:
    def __init__(self, name):
        self.name = name
        self.render = FakeRenderSettings()
        self.camera = None
        self.eevee = types.SimpleNamespace(taa_render_samples=64)
        self.cycles = types.SimpleNamespace(samples=128)
        self.collection = FakeCollection(name + " Collection")
        self.sequence_editor = None
        self.frame_start = 1
        self.frame_end = 250
        self.frame_current = 1
        _DATA.collections._items.append(self.collection)
        self.use_nodes = False
        self.compositing_node_group = None
        self.unit_settings = types.SimpleNamespace(system="METRIC", scale_length=1.0,
                                                   length_unit="ADAPTIVE")
        self.gravity = [0.0, 0.0, -9.81]
        self.frame_start = 1
        self.frame_end = 250
        self.frame_current = 1
        self.frame_set_calls = []

    def frame_set(self, frame, subframe=0.0):
        self.frame_current = int(frame)
        self.frame_set_calls.append((frame, subframe))

    def sequence_editor_create(self):
        self.sequence_editor = FakeSequenceEditor()
        return self.sequence_editor

    @property
    def objects(self):
        found = []
        stack = [self.collection]
        while stack:
            current = stack.pop()
            found.extend(current.objects)
            stack.extend(current.children)
        return found


class FakeSceneList(FakeNamedList):
    def __init__(self):
        super().__init__(FakeScene)

    def remove(self, scene, do_unlink=True):
        self._items.remove(scene)


# ------------------------------------------------------------------ fake VSE


class FakeStrip:
    """Movie/sound/image/effect strip with the writable/read-only split of 5.x."""

    def __init__(self, name, type_, channel, frame_start, length=10, filepath=""):
        self.name = name
        self.type = type_
        self.channel = channel
        self._frame_start = int(frame_start)
        self._length = max(1, int(length))
        self.max_length = 100
        self.mute = False
        self.blend_type = "ALPHA_OVER"
        self.blend_alpha = 1.0
        self.filepath = filepath
        self.select = False

    @property
    def frame_start(self):
        return self._frame_start

    @frame_start.setter
    def frame_start(self, value):
        self._frame_start = int(value)

    @property
    def frame_final_start(self):
        return self._frame_start

    @property
    def frame_final_end(self):
        return self._frame_start + self._length

    @property
    def frame_end(self):
        return self._frame_start + self._length - 1

    @frame_end.setter
    def frame_end(self, value):
        length = int(value) - self._frame_start + 1
        self._length = max(1, min(length, self.max_length))


class FakeStrips:
    def __init__(self):
        self._items = []

    def _add(self, strip):
        self._items.append(strip)
        return strip

    def new_movie(self, name, filepath, channel, frame_start):
        return self._add(FakeStrip(name, "MOVIE", channel, frame_start, 24, filepath))

    def new_image(self, name, filepath, channel, frame_start):
        return self._add(FakeStrip(name, "IMAGE", channel, frame_start, 12, filepath))

    def new_sound(self, name, filepath, channel, frame_start):
        return self._add(FakeStrip(name, "SOUND", channel, frame_start, 24, filepath))

    def new_effect(self, name, type, channel, frame_start, length=10):
        return self._add(FakeStrip(name, type, channel, frame_start, length))

    def remove(self, strip):
        self._items.remove(strip)

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, index):
        return self._items[index]


class FakeSequenceEditor:
    def __init__(self):
        self.strips = FakeStrips()


class FakeSequenceEditorLegacy(FakeSequenceEditor):
    """Blender 4.x shape: no .strips, only .sequences."""

    def __init__(self):
        super().__init__()
        self.sequences = self.strips
        del self.strips


# --------------------------------------------------------- fake grease pencil


class FakeGPPoint:
    def __init__(self):
        self.position = [0.0, 0.0, 0.0]
        self.radius = 0.01
        self.opacity = 1.0
        self.vertex_color = [0.0, 0.0, 0.0, 0.0]


class FakeGPStroke:
    def __init__(self, count):
        self.points = [FakeGPPoint() for _ in range(count)]
        self.cyclic = False


class FakeGPDrawing:
    def __init__(self):
        self.strokes = []
        self.bl_rna = types.SimpleNamespace(
            properties={"strokes": None, "add_strokes": None, "attributes": None})

    def add_strokes(self, counts):
        for count in counts:
            self.strokes.append(FakeGPStroke(count))

    def tag_update(self):
        return None


class FakeGPFrame:
    def __init__(self, frame_number):
        self.frame_number = frame_number
        self.drawing = FakeGPDrawing()


class FakeGPFrames:
    def __init__(self):
        self._items = []

    def new(self, frame_number):
        if any(frame.frame_number == frame_number for frame in self._items):
            raise RuntimeError("frame already exists")
        frame = FakeGPFrame(frame_number)
        self._items.append(frame)
        return frame

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, index):
        return self._items[index]


class FakeGPLayer:
    def __init__(self, name):
        self.name = name
        self.opacity = 1.0
        self.frames = FakeGPFrames()
        self.bl_rna = types.SimpleNamespace(
            properties={"name": None, "frames": None, "opacity": None})


class FakeGPLayers:
    def __init__(self):
        self._items = []

    def new(self, name):
        if self.get(name) is not None:
            raise RuntimeError("layer already exists")
        layer = FakeGPLayer(name)
        self._items.append(layer)
        return layer

    def get(self, name, default=None):
        for layer in self._items:
            if layer.name == name:
                return layer
        return default

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, index):
        return self._items[index]


class FakeGreasePencil:
    def __init__(self, name):
        self.name = name
        self.layers = FakeGPLayers()


class FakeMeshList(FakeNamedList):
    """meshes.new_from_object is how grease_pencil.to_mesh asks for geometry."""

    def new_from_object(self, obj, preserve_all_data_layers=False, depsgraph=None):
        count = 0
        if getattr(obj, "type", "") == "GREASEPENCIL" and obj.data is not None:
            for layer in obj.data.layers:
                for frame in layer.frames:
                    for stroke in frame.drawing.strokes:
                        count += len(stroke.points)
        mesh = FakeMesh(obj.name + "_mesh")
        mesh.from_pydata([[index * 0.01, 0.0, 0.0] for index in range(count)], [], [])
        return mesh


# ------------------------------------------------------------ fake UI surface


class FakeShading:
    def __init__(self):
        self.type = "SOLID"
        self.bl_rna = types.SimpleNamespace(properties={
            "type": types.SimpleNamespace(enum_items=[
                types.SimpleNamespace(identifier=name)
                for name in ("WIREFRAME", "SOLID", "MATERIAL", "RENDERED")
            ]),
        })


class FakeSpaceView3D:
    def __init__(self):
        self.type = "VIEW_3D"
        self.shading = FakeShading()
        self.view_location = [0.0, 0.0, 0.0]
        self.view_distance = 10.0


class FakeSpaceOther:
    def __init__(self, type_):
        self.type = type_


class FakeSpaces(list):
    @property
    def active(self):
        return self[0] if self else None


class FakeArea:
    def __init__(self, type_):
        self.type = type_
        self.ui_type = type_
        self.x = 0
        self.y = 0
        self.width = 400
        self.height = 300
        self.regions = [types.SimpleNamespace(type="WINDOW")]
        self.spaces = FakeSpaces([FakeSpaceView3D() if type_ == "VIEW_3D"
                                  else FakeSpaceOther(type_)])


AREA_TYPES = ("VIEW_3D", "OUTLINER", "SEQUENCE_EDITOR", "NODE_EDITOR", "CONSOLE",
              "TEXT_EDITOR", "PROPERTIES", "INFO", "DOPESHEET_EDITOR", "IMAGE_EDITOR")


class FakeAreaType:
    """Stand-in for bpy.types.Area, only its type enum is used."""

    bl_rna = types.SimpleNamespace(properties={
        "type": types.SimpleNamespace(enum_items=[
            types.SimpleNamespace(identifier=name) for name in AREA_TYPES
        ]),
    })


class FakeScreen:
    def __init__(self, name="Layout"):
        self.name = name
        self.areas = [FakeArea("VIEW_3D"), FakeArea("OUTLINER"), FakeArea("SEQUENCE_EDITOR")]


class FakeWorkspace:
    def __init__(self, name):
        self.name = name


class FakeWindow:
    def __init__(self):
        self.screen = FakeScreen()
        self.workspace = FakeWorkspace("Layout")


# ------------------------------------------------------------ fake preferences


class FakeAddonPreferences:
    def __init__(self):
        self.exec_allowed = False
        self.allow_exec = False


class FakeAddon:
    def __init__(self, module, name=None, version=(1, 0, 0)):
        self.module = module
        self.bl_info = {"name": name or module, "version": version}
        self.preferences = FakeAddonPreferences()


class FakeAddons(dict):
    pass


class FakeViewPreferences:
    def __init__(self):
        self.ui_scale = 1.0
        self.use_tooltips = True
        self.ui_line_width = 1


class FakeThemeProperty:
    def __init__(self, identifier, readonly=False):
        self.identifier = identifier
        self.is_readonly = readonly


class FakeTheme:
    def __init__(self, name):
        self.name = name
        self.background = [0.1, 0.1, 0.1, 1.0]
        self.selection = [0.2, 0.2, 0.4, 1.0]

    @property
    def bl_rna(self):
        return types.SimpleNamespace(properties=[
            FakeThemeProperty("name", True),
            FakeThemeProperty("background"),
            FakeThemeProperty("selection"),
        ])


class FakePreferences:
    def __init__(self):
        self.view = FakeViewPreferences()
        self.addons = FakeAddons()
        self.themes = [FakeTheme("Default"), FakeTheme("Dark")]


class FakeViewLayerObjects:
    def __init__(self, scene):
        self.scene = scene
        self.active = None

    def __iter__(self):
        return iter(self.scene.objects)

    def __len__(self):
        return len(self.scene.objects)


class FakeData:
    def __init__(self):
        self.objects = FakeObjectList()
        self.meshes = FakeMeshList(FakeMesh)
        self.materials = FakeNamedList(FakeMaterial)
        self.node_groups = FakeNamedList(FakeNodeTree)
        self.collections = FakeNamedList(FakeCollection)
        self.worlds = FakeNamedList(lambda name: types.SimpleNamespace(name=name))
        self.texts = FakeNamedList(lambda name: types.SimpleNamespace(name=name))
        self.grease_pencils = FakeNamedList(FakeGreasePencil)
        self.workspaces = FakeNamedList(FakeWorkspace)
        self.scenes = FakeSceneList()
        self.is_dirty = False
        self.filepath = ""


_DATA = FakeData()


_MISSING = object()


class FakeContext:
    def __init__(self):
        self.scene = None
        self.window = None
        self.window_manager = types.SimpleNamespace(windows=[])
        self.view_layer = types.SimpleNamespace(update=lambda: None, objects=None)
        self.preferences = FakePreferences()

    def temp_override(self, **kwargs):
        import contextlib

        @contextlib.contextmanager
        def _override():
            saved = {}
            for key, value in kwargs.items():
                saved[key] = getattr(self, key, _MISSING)
                setattr(self, key, value)
            try:
                yield
            finally:
                for key, value in saved.items():
                    if value is _MISSING:
                        try:
                            delattr(self, key)
                        except AttributeError:
                            pass
                    else:
                        setattr(self, key, value)

        return _override()

    def evaluated_depsgraph_get(self):
        return types.SimpleNamespace()


# -------------------------------------------------------------------- bpy.ops


class FakeOperator:
    def __init__(self, name, params, handler=None):
        self.name = name
        self.params = list(params)
        self.handler = handler
        self.calls = []

    def get_rna_type(self):
        return types.SimpleNamespace(properties={key: None for key in self.params})

    def __call__(self, **kwargs):
        self.calls.append(dict(kwargs))
        if self.handler is not None:
            return self.handler(**kwargs)
        return {"FINISHED"}


def _write_blend(filepath):
    with open(filepath, "wb") as stream:
        stream.write(b"BLENDER")
    return {"FINISHED"}


def _import_handler(fmt):
    def handler(filepath=None, **kwargs):
        mesh = _DATA.meshes.new("imported_" + fmt)
        mesh.from_pydata([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)],
                         [], [[0, 1, 2]])
        obj = _DATA.objects.new("imported_" + fmt, mesh)
        obj.rotation_euler = [math.pi / 2.0, 0.0, 0.0]
        _DATA.scenes[0].collection.objects.link(obj)
        return {"FINISHED"}
    return handler


def _export_handler(filepath=None, **kwargs):
    with open(filepath, "wb") as stream:
        stream.write(b"exported")
    return {"FINISHED"}


class FakeOps:
    def __init__(self, context=None):
        self.context = context
        self.save_userpref_calls = 0
        self.wm = types.SimpleNamespace(
            save_userpref=FakeOperator("save_userpref", (), self._save_userpref),
            save_mainfile=FakeOperator("save_mainfile", ("filepath",), self._save_mainfile),
            save_as_mainfile=FakeOperator("save_as_mainfile",
                                          ("filepath", "copy", "relative_remap"),
                                          self._save_as_mainfile),
            read_homefile=FakeOperator("read_homefile", ("use_empty", "load_ui"),
                                       lambda **kwargs: {"FINISHED"}),
            obj_import=FakeOperator("obj_import",
                                    ("filepath", "forward_axis", "up_axis"),
                                    _import_handler("obj")),
            obj_export=FakeOperator("obj_export", ("filepath",), _export_handler),
            stl_import=FakeOperator("stl_import",
                                    ("filepath", "forward_axis", "up_axis"),
                                    _import_handler("stl")),
            stl_export=FakeOperator("stl_export", ("filepath",), _export_handler),
        )
        self.import_scene = types.SimpleNamespace(
            fbx=FakeOperator("fbx", ("filepath", "axis_forward", "axis_up"),
                             _import_handler("fbx")),
            gltf=FakeOperator("gltf", ("filepath",), _import_handler("gltf")),
        )
        self.export_scene = types.SimpleNamespace(
            fbx=FakeOperator("fbx", ("filepath",), _export_handler),
            gltf=FakeOperator("gltf", ("filepath",), _export_handler),
        )
        self.render = types.SimpleNamespace(
            render=FakeOperator("render", ("write_still", "animation"), self._render),
            cancel=FakeOperator("cancel", (), lambda **kwargs: {"FINISHED"}),
        )
        self.screen = types.SimpleNamespace(
            screenshot_area=FakeOperator("screenshot_area", ("filepath",),
                                         self._screenshot_area))
        self.preferences = types.SimpleNamespace(
            addon_enable=FakeOperator("addon_enable", ("module",), self._addon_enable),
            addon_disable=FakeOperator("addon_disable", ("module",), self._addon_disable))
        self.sequencer = types.SimpleNamespace(
            split=FakeOperator("split", ("frame", "type"), lambda **kwargs: {"FINISHED"}))
        self.object = types.SimpleNamespace(
            convert=FakeOperator("convert", ("target",), self._convert))

    def _save_userpref(self):
        self.save_userpref_calls += 1
        return {"FINISHED"}

    def _screenshot_area(self, filepath):
        with open(filepath, "wb") as stream:
            stream.write(b"\x89PNG\r\n\x1a\nfake-area")
        return {"FINISHED"}

    def _addon_enable(self, module):
        addons = self.context.preferences.addons
        addons.setdefault(module, FakeAddon(module))
        return {"FINISHED"}

    def _addon_disable(self, module):
        addons = self.context.preferences.addons
        if module not in addons:
            raise RuntimeError("add-on is not enabled")
        del addons[module]
        return {"FINISHED"}

    def _convert(self, target="MESH"):
        active = getattr(self.context.view_layer.objects, "active", None)
        if active is None:
            raise RuntimeError("poll failed: no active object")
        active.type = "MESH"
        active.data = FakeMesh(active.name + "_converted")
        return {"FINISHED"}

    def _save_mainfile(self, filepath):
        _write_blend(filepath)
        _DATA.filepath = filepath
        _DATA.is_dirty = False
        return {"FINISHED"}

    def _save_as_mainfile(self, filepath, copy=False, relative_remap=True):
        _write_blend(filepath)
        if not copy:
            _DATA.filepath = filepath
        _DATA.is_dirty = False
        return {"FINISHED"}

    def _render(self, write_still=False, animation=False):
        scene = _DATA.scenes[0]
        path = scene.render.filepath
        targets = []
        if animation:
            for frame in range(scene.frame_start, scene.frame_end + 1):
                targets.append(_animation_frame_path(path, frame))
        else:
            targets.append(path)
        for target in targets:
            with open(target, "wb") as stream:
                stream.write(b"\x89PNG\r\n\x1a\nfake")
        return {"FINISHED"}


def _animation_frame_path(path, frame):
    """Mirror Blender 5.1: the filepath is a prefix, then frame and extension.

    Measured on the real build: filepath '.../anim.png' produces
    '.../anim.png0001.png'.  A '#' template is substituted in place.
    """
    if "#" in path:
        digits = path.count("#")
        return path.replace("#" * digits, str(frame).zfill(digits), 1)
    return path + f"{frame:04d}.png"


# -------------------------------------------------------------------- bpy.app


class FakeTimers:
    def __init__(self):
        self.registered = []

    def register(self, function, first_interval=0.0, persistent=False):
        self.registered.append((function, first_interval))
        return len(self.registered)

    def unregister(self, handle):
        return None


def install():
    """Install the fakes into sys.modules and return the fake bpy module."""
    if MARKER in sys.modules:
        return sys.modules["bpy"]

    bpy = types.ModuleType("bpy")
    bpy.data = _DATA
    bpy.context = FakeContext()
    bpy.ops = FakeOps(bpy.context)
    bpy.app = types.SimpleNamespace(version_string="9.9.9-fake", version=(9, 9, 9),
                                    timers=FakeTimers())

    def _property(**kwargs):
        return None

    bpy.props = types.SimpleNamespace(
        StringProperty=_property, BoolProperty=_property, IntProperty=_property,
        FloatProperty=_property, EnumProperty=_property, FloatVectorProperty=_property,
    )
    bpy.types = types.SimpleNamespace(
        Operator=type("Operator", (), {}),
        AddonPreferences=type("AddonPreferences", (), {}),
        Menu=type("Menu", (), {}),
        Panel=type("Panel", (), {}),
        Area=FakeAreaType,
    )

    scene = _DATA.scenes.new("Scene")
    del scene
    bpy.context.scene = _DATA.scenes[0]
    bpy.context.view_layer.objects = FakeViewLayerObjects(bpy.context.scene)

    bmesh = types.ModuleType("bmesh")
    bmesh.new = FakeBMesh
    bmesh.ops = _BmeshOps
    bmesh.types = types.SimpleNamespace(BMVert=FakeBMVert)

    mathutils = types.ModuleType("mathutils")
    mathutils.Vector = Vector
    mathutils.Matrix = Matrix
    mathutils.Euler = Euler
    mathutils.Quaternion = Quaternion

    sys.modules["bpy"] = bpy
    sys.modules["bmesh"] = bmesh
    sys.modules["mathutils"] = mathutils
    sys.modules[MARKER] = bpy
    return bpy


def link_new_object(name, type_="MESH", rotation=None):
    """Test helper: create an object in the scene collection."""
    data = _DATA.meshes.new(name) if type_ == "MESH" else None
    obj = _DATA.objects.new(name, data)
    obj.type = type_
    if rotation is not None:
        obj.rotation_euler = list(rotation)
    _DATA.scenes[0].collection.objects.link(obj)
    return obj


def _bpy_module():
    return sys.modules.get(MARKER)


def enable_window(screen=None):
    """Test helper: pretend bkit runs in a GUI session with editors."""
    bpy = _bpy_module()
    window = FakeWindow()
    if screen is not None:
        window.screen = screen
    bpy.context.window = window
    bpy.context.window_manager.windows = [window]
    return window


def disable_window():
    """Test helper: back to a headless/background context (no window)."""
    bpy = _bpy_module()
    bpy.context.window = None
    bpy.context.window_manager.windows = []


def reset_scene():
    """Test helper: empty the file between tests."""
    bpy = _bpy_module()
    if bpy is not None:
        disable_window()
        bpy.context.preferences = FakePreferences()
    if hasattr(_DATA, "grease_pencils_v3"):
        del _DATA.grease_pencils_v3
    masters = {scene.collection for scene in _DATA.scenes}
    for obj in list(_DATA.objects):
        _DATA.objects.remove(obj, do_unlink=True)
    for collection in list(_DATA.collections):
        if collection in masters:
            continue
        _DATA.collections.remove(collection)
    for material in list(_DATA.materials):
        _DATA.materials.remove(material)
    for mesh in list(_DATA.meshes):
        _DATA.meshes.remove(mesh)
    for gpencil in list(_DATA.grease_pencils):
        _DATA.grease_pencils.remove(gpencil)
    for workspace in list(_DATA.workspaces):
        _DATA.workspaces.remove(workspace)
    for scene in list(_DATA.scenes)[1:]:
        _DATA.scenes.remove(scene)
    scene = _DATA.scenes[0]
    scene.camera = None
    scene.sequence_editor = None
    scene.use_nodes = False
    scene.compositing_node_group = None
    scene.unit_settings = types.SimpleNamespace(system="METRIC", scale_length=1.0,
                                                length_unit="ADAPTIVE")
    scene.gravity = [0.0, 0.0, -9.81]
    scene.frame_start = 1
    scene.frame_end = 250
    scene.frame_current = 1
    scene.frame_set_calls = []
    for group in list(_DATA.node_groups):
        _DATA.node_groups.remove(group)
    _DATA.filepath = ""
    _DATA.is_dirty = False
    scene.render = FakeRenderSettings()
    installed = sys.modules.get("bpy")
    if installed is not None:
        installed.context.scene = scene
        window = getattr(installed.context, "window", None)
        if window is not None and hasattr(window, "scene"):
            window.scene = scene

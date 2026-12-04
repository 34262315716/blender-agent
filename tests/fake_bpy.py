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

    def __neg__(self):
        return Vector([-value for value in self])

    def __mul__(self, other):
        if isinstance(other, (int, float)):
            return Vector([value * other for value in self])
        return NotImplemented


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

    @classmethod
    def Translation(cls, vector):
        rows = [[1.0 if row == col else 0.0 for col in range(4)] for row in range(4)]
        for row in range(3):
            rows[row][3] = float(vector[row])
        return cls(rows)

    def copy(self):
        return Matrix([[value for value in row] for row in self.rows])

    @property
    def translation(self):
        return Vector([self.rows[row][3] for row in range(min(3, self.size))])

    @translation.setter
    def translation(self, vector):
        for row in range(min(3, self.size)):
            self.rows[row][3] = float(vector[row])

    def inverted(self):
        """Gauss-Jordan inverse; tests only need small, non-singular matrices."""
        size = self.size
        work = [list(self.rows[row]) + [1.0 if row == col else 0.0 for col in range(size)]
                for row in range(size)]
        for column in range(size):
            pivot = max(range(column, size), key=lambda row: abs(work[row][column]))
            if abs(work[pivot][column]) < 1e-12:
                raise ValueError("matrix is singular")
            work[column], work[pivot] = work[pivot], work[column]
            scale = work[column][column]
            work[column] = [value / scale for value in work[column]]
            for row in range(size):
                if row == column:
                    continue
                factor = work[row][column]
                if factor:
                    work[row] = [work[row][index] - factor * work[column][index]
                                 for index in range(size * 2)]
        return Matrix([row[size:] for row in work])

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
        self._verts = FakeBMLayerCollection()
        self.faces = FakeBMLayerCollection()
        self.edges = FakeBMLayerCollection()

    @property
    def verts(self):
        return self._verts

    @verts.setter
    def verts(self, value):
        self._verts = FakeBMLayerCollection(value)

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


def _cone(bm, cap_ends=True, segments=16, radius1=1.0, radius2=1.0, depth=2.0, **kwargs):
    bm.verts = [(radius1, 0.0, -depth / 2.0), (0.0, radius1, -depth / 2.0),
                (radius2, 0.0, depth / 2.0), (0.0, radius2, depth / 2.0)]
    bm.faces = FakeBMLayerCollection([(0, 1, 3, 2)])


def _icosphere(bm, subdivisions=2, radius=1.0, **kwargs):
    r = radius
    bm.verts = [(r, 0.0, 0.0), (-r, 0.0, 0.0), (0.0, r, 0.0),
                (0.0, -r, 0.0), (0.0, 0.0, r), (0.0, 0.0, -r)]
    bm.faces = FakeBMLayerCollection([
        (0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4),
        (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5),
    ])


def _circle(bm, cap_ends=False, cap_tris=False, segments=32, radius=1.0, **kwargs):
    bm.verts = [(radius * math.cos(2.0 * math.pi * index / segments),
                 radius * math.sin(2.0 * math.pi * index / segments), 0.0)
                for index in range(segments)]
    bm.faces = FakeBMLayerCollection([tuple(range(segments))] if cap_ends else [])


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

    @staticmethod
    def create_icosphere(mesh, **kwargs):
        _icosphere(mesh, **kwargs)

    @staticmethod
    def create_circle(mesh, **kwargs):
        _circle(mesh, **kwargs)

    @staticmethod
    def subdivide_edges(mesh, edges=None, cuts=1, use_grid_fill=False, **kwargs):
        # Approximate: split every edge into cuts+1 segments and insert the new
        # points along each face boundary. Real Blender also grid-fills faces.
        edges = list(mesh.edges if edges is None else edges)
        verts = [tuple(float(value) for value in vert) for vert in mesh.verts]
        replacements = {}
        for edge in edges:
            a, b = int(edge[0]), int(edge[1])
            points = []
            for step in range(1, int(cuts) + 1):
                t = step / (float(cuts) + 1.0)
                verts.append(tuple(verts[a][axis] + (verts[b][axis] - verts[a][axis]) * t
                                   for axis in range(3)))
                points.append(len(verts) - 1)
            replacements[(a, b)] = points
            replacements[(b, a)] = list(reversed(points))
        faces = []
        for face in mesh.faces:
            polygon = []
            for index in range(len(face)):
                a, b = int(face[index]), int(face[(index + 1) % len(face)])
                polygon.append(a)
                polygon.extend(replacements.get((a, b), []))
            if len(polygon) >= 3:
                faces.append(tuple(polygon))
        mesh.verts = verts
        mesh.faces = FakeBMLayerCollection(faces)
        mesh.edges = FakeBMLayerCollection([])

    @staticmethod
    def remove_doubles(mesh, verts=None, dist=0.0001, **kwargs):
        limit = float(dist) * float(dist)
        coordinates = [tuple(float(value) for value in vert) for vert in mesh.verts]
        kept = []
        remap = {}
        for index, coordinate in enumerate(coordinates):
            found = None
            for other in kept:
                if sum((coordinate[axis] - coordinates[other][axis]) ** 2
                       for axis in range(3)) <= limit:
                    found = other
                    break
            if found is None:
                kept.append(index)
                remap[index] = index
            else:
                remap[index] = found
        new_index = {old: new for new, old in enumerate(kept)}
        faces = []
        seen = set()
        for face in mesh.faces:
            mapped = []
            for item in face:
                target = new_index[remap[int(item)]]
                if not mapped or mapped[-1] != target:
                    mapped.append(target)
            if len(mapped) > 1 and mapped[0] == mapped[-1]:
                mapped.pop()
            if len(mapped) >= 3:
                key = tuple(sorted(mapped))
                if key not in seen:
                    seen.add(key)
                    faces.append(tuple(mapped))
        mesh.verts = [coordinates[index] for index in kept]
        mesh.faces = FakeBMLayerCollection(faces)
        mesh.edges = FakeBMLayerCollection([])

    @staticmethod
    def recalc_face_normals(mesh, faces=None, **kwargs):
        return {"faces": list(faces or [])}

    @staticmethod
    def delete(mesh, geom=None, context="FACES", **kwargs):
        geom = list(geom or [])
        doomed = {index for index, face in enumerate(mesh.faces)
                  if any(face is item for item in geom)}
        remaining = [face for index, face in enumerate(mesh.faces)
                     if index not in doomed]
        used = sorted({int(item) for face in remaining for item in face})
        remap = {old: new for new, old in enumerate(used)}
        mesh.verts = [mesh.verts[index] for index in used]
        mesh.faces = FakeBMLayerCollection(
            [tuple(remap[int(item)] for item in face) for face in remaining])
        mesh.edges = FakeBMLayerCollection([])
        return {}


# ------------------------------------------------------------------- bpy.data


class FakeVertex:
    def __init__(self, co):
        self._co = Vector(co)

    @property
    def co(self):
        return self._co

    @co.setter
    def co(self, value):
        self._co = Vector(value)


class FakeEdge:
    def __init__(self, vertices):
        self.vertices = tuple(vertices)


class FakePolygon:
    def __init__(self, vertices):
        self.vertices = tuple(vertices)
        self.material_index = 0
        self.use_smooth = False
        # Blender's from_pydata() leaves every polygon selected.
        self.select = True


class FakeMaterialSlotList(list):
    def append(self, item):
        list.append(self, item)

    def clear(self):
        del self[:]


class FakeMesh:
    def __init__(self, name):
        self.name = name
        self.vertices = []
        self.edges = []
        self.polygons = []
        self.materials = FakeMaterialSlotList()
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
    "DISPLACE": {"texture": None, "strength": 1.0, "mid_level": 0.5,
                 "texture_coords_object": None},
    "NODES": {"node_group": None},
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
    def __init__(self, name, default=None, identifier=None, socket_type=None):
        self.name = name
        self.default_value = default
        self.identifier = identifier or name
        self.socket_type = socket_type or "NodeSocketFloat"
        self.bl_idname = self.socket_type
        self.links = []

    @property
    def is_linked(self):
        return bool(self.links)


class FakeSocketMap(dict):
    """A node socket collection: keyed lookup, but iteration yields sockets."""

    def __iter__(self):
        return iter(self.values())


class FakeNode:
    def __init__(self, type_, name, inputs=None, outputs=None, bl_idname=None):
        self.type = type_
        self.name = name
        self.inputs = FakeSocketMap(inputs or {})
        self.outputs = FakeSocketMap(outputs or {})
        self.location = [0.0, 0.0]
        self.bl_idname = bl_idname or type_


_NODE_RNA_TYPE = {
    "ShaderNodeBsdfPrincipled": "BSDF_PRINCIPLED",
    "ShaderNodeOutputMaterial": "OUTPUT_MATERIAL",
}

# A few geometry node types with the sockets the domain tests address. This is
# not the 292-class library; unknown types simply get an empty socket map.
_GEOMETRY_SOCKETS = {
    "GeometryNodeDistributePointsOnFaces": (
        [("Mesh", "NodeSocketGeometry", None),
         ("Density", "NodeSocketFloat", 10.0),
         ("Seed", "NodeSocketInt", 0),
         ("Selection", "NodeSocketBool", True)],
        [("Points", "NodeSocketGeometry", None),
         ("Normal", "NodeSocketVector", None)],
    ),
    "GeometryNodeInstanceOnPoints": (
        [("Points", "NodeSocketGeometry", None),
         ("Instance", "NodeSocketGeometry", None),
         ("Rotation", "NodeSocketVector", [0.0, 0.0, 0.0]),
         ("Scale", "NodeSocketFloat", 1.0)],
        [("Instances", "NodeSocketGeometry", None)],
    ),
    "GeometryNodeSetPosition": (
        [("Geometry", "NodeSocketGeometry", None),
         ("Offset", "NodeSocketVector", [0.0, 0.0, 0.0])],
        [("Geometry", "NodeSocketGeometry", None)],
    ),
    "NodeGroupInput": ([], [("Geometry", "NodeSocketGeometry", None)]),
    "NodeGroupOutput": ([("Geometry", "NodeSocketGeometry", None)], []),
}


def _socket_map(specs):
    mapping = FakeSocketMap()
    for index, (name, socket_type, default) in enumerate(specs):
        mapping[name] = FakeSocket(name, default,
                                   identifier="Socket_" + str(index + 1),
                                   socket_type=socket_type)
    return mapping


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
                        _node_inputs(type_), _node_outputs(type_), bl_idname=type_)
        self._items.append(node)
        return node

    def get(self, name, default=None):
        for node in self._items:
            if node.name == name:
                return node
        return default

    def remove(self, node):
        self._items.remove(node)

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class FakeLink:
    def __init__(self, from_socket, to_socket):
        self.from_socket = from_socket
        self.to_socket = to_socket
        self.from_node = None
        self.to_node = None


class FakeLinks:
    def __init__(self, tree=None):
        self.tree = tree
        self._items = []

    def _owner(self, socket):
        if self.tree is None:
            return None
        for node in self.tree.nodes:
            for candidate in node.inputs.values():
                if candidate is socket:
                    return node
            for candidate in node.outputs.values():
                if candidate is socket:
                    return node
        return None

    def new(self, from_socket, to_socket):
        link = FakeLink(from_socket, to_socket)
        link.from_node = self._owner(from_socket)
        link.to_node = self._owner(to_socket)
        to_socket.links.append(from_socket)
        self._items.append(link)
        return link

    def __iter__(self):
        return iter(self._items)


class FakeInterfaceSocket:
    def __init__(self, name, in_out, socket_type, identifier):
        self.name = name
        self.in_out = in_out
        self.socket_type = socket_type
        self.bl_idname = socket_type
        self.identifier = identifier
        self.item_type = "SOCKET"
        self.default_value = {
            "NodeSocketFloat": 0.0,
            "NodeSocketInt": 0,
            "NodeSocketBool": False,
            "NodeSocketVector": [0.0, 0.0, 0.0],
            "NodeSocketColor": [1.0, 1.0, 1.0, 1.0],
            "NodeSocketString": "",
            "NodeSocketMenu": "",
        }.get(socket_type)


_SOCKET_TYPES = {
    "NodeSocketFloat", "NodeSocketInt", "NodeSocketBool", "NodeSocketVector",
    "NodeSocketColor", "NodeSocketString", "NodeSocketGeometry",
    "NodeSocketObject", "NodeSocketMaterial", "NodeSocketCollection",
    "NodeSocketTexture", "NodeSocketImage", "NodeSocketShader",
    "NodeSocketMenu", "NodeSocketRotation", "NodeSocketMatrix",
    "NodeSocketVirtual",
}


class FakeInterface:
    def __init__(self, tree):
        self.tree = tree
        self.items_tree = []

    def new_socket(self, name, in_out="INPUT", socket_type="NodeSocketFloat",
                   description="", parent=None):
        if in_out not in ("INPUT", "OUTPUT"):
            raise ValueError("in_out must be INPUT or OUTPUT")
        if not name:
            raise ValueError("socket name must not be empty")
        if socket_type not in _SOCKET_TYPES:
            raise TypeError("socket_type " + str(socket_type) + " not found")
        socket = FakeInterfaceSocket(name, in_out, socket_type,
                                     "Socket_" + str(len(self.items_tree) + 1))
        self.items_tree.append(socket)
        return socket


class FakeNodeGroup:
    def __init__(self, name, tree_type="GeometryNodeTree"):
        self.name = name
        self.bl_idname = tree_type
        self.nodes = FakeNodes(self)
        self.links = FakeLinks(self)
        self.interface = FakeInterface(self)
        self.description = ""
        self.is_modifier = False


class FakeNodeTree:
    def __init__(self, name):
        self.name = name
        self.nodes = FakeNodes(self)
        self.links = FakeLinks(self)


def _node_name(type_):
    return {
        "BSDF_PRINCIPLED": "Principled BSDF",
        "OUTPUT_MATERIAL": "Material Output",
        "ShaderNodeBsdfPrincipled": "Principled BSDF",
        "ShaderNodeOutputMaterial": "Material Output",
        "GeometryNodeDistributePointsOnFaces": "Distribute Points on Faces",
        "GeometryNodeInstanceOnPoints": "Instance on Points",
        "GeometryNodeSetPosition": "Set Position",
        "NodeGroupInput": "Group Input",
        "NodeGroupOutput": "Group Output",
    }.get(type_, type_)


def _node_inputs(type_):
    if type_ in _GEOMETRY_SOCKETS:
        return _socket_map(_GEOMETRY_SOCKETS[type_][0])
    if type_ in ("BSDF_PRINCIPLED", "ShaderNodeBsdfPrincipled"):
        return {
            "Base Color": FakeSocket("Base Color", [0.8, 0.8, 0.8, 1.0]),
            "Metallic": FakeSocket("Metallic", 0.0),
            "Roughness": FakeSocket("Roughness", 0.5),
            "Alpha": FakeSocket("Alpha", 1.0),
        }
    if type_ in ("OUTPUT_MATERIAL", "ShaderNodeOutputMaterial"):
        return {"Surface": FakeSocket("Surface"), "Volume": FakeSocket("Volume")}
    return {}


def _node_outputs(type_):
    if type_ in _GEOMETRY_SOCKETS:
        return _socket_map(_GEOMETRY_SOCKETS[type_][1])
    if type_ in ("BSDF_PRINCIPLED", "ShaderNodeBsdfPrincipled"):
        return {"BSDF": FakeSocket("BSDF")}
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
        self.type = "MESH" if data is not None else "EMPTY"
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
        self.select = False
        self._matrix_world = None

    def select_set(self, value):
        self.select = bool(value)

    @property
    def matrix_world(self):
        if self._matrix_world is not None:
            return self._matrix_world
        rotation = self._rotation_euler.to_matrix().to_4x4()
        scale = Matrix.Diagonal([self.scale[0], self.scale[1], self.scale[2], 1.0])
        return Matrix.Translation(self.location) @ rotation @ scale

    @matrix_world.setter
    def matrix_world(self, value):
        self._matrix_world = value
        self.location = list(value.translation)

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
    def __init__(self):
        self.engine = "BLENDER_EEVEE_NEXT"
        self.resolution_x = 1920
        self.resolution_y = 1080
        self.resolution_percentage = 100
        self.filepath = "/tmp/untitled.png"
        self.image_settings = types.SimpleNamespace(file_format="PNG")
        self.bl_rna = types.SimpleNamespace(properties={
            "engine": types.SimpleNamespace(enum_items=[
                types.SimpleNamespace(identifier="BLENDER_EEVEE_NEXT"),
                types.SimpleNamespace(identifier="BLENDER_WORKBENCH"),
                types.SimpleNamespace(identifier="CYCLES"),
            ]),
        })


class FakeScene:
    def __init__(self, name):
        self.name = name
        self.render = FakeRenderSettings()
        self.camera = None
        self.eevee = types.SimpleNamespace(taa_render_samples=64)
        self.cycles = types.SimpleNamespace(samples=128)
        self.cursor = types.SimpleNamespace(location=[0.0, 0.0, 0.0])
        self.collection = FakeCollection(name + " Collection")
        _DATA.collections._items.append(self.collection)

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


class FakeTexture:
    def __init__(self, name):
        self.name = name
        self.type = "CLOUDS"
        self.users = 1


class FakeData:
    def __init__(self):
        self.objects = FakeObjectList()
        self.meshes = FakeNamedList(FakeMesh)
        self.materials = FakeNamedList(FakeMaterial)
        self.collections = FakeNamedList(FakeCollection)
        self.worlds = FakeNamedList(lambda name: types.SimpleNamespace(name=name))
        self.texts = FakeNamedList(lambda name: types.SimpleNamespace(name=name))
        self.textures = FakeNamedList(FakeTexture)
        self.node_groups = FakeNamedList(FakeNodeGroup)
        self.scenes = FakeSceneList()
        self.is_dirty = False
        self.filepath = ""


_DATA = FakeData()


class FakeContext:
    def __init__(self):
        self.scene = None
        self.window = None
        self.mode = "OBJECT"
        self.object = None
        self.view_layer = types.SimpleNamespace(
            update=lambda: None,
            objects=types.SimpleNamespace(active=None))
        self.preferences = types.SimpleNamespace(addons={})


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
    def __init__(self):
        self.wm = types.SimpleNamespace(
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
        self.object = types.SimpleNamespace(
            mode_set=FakeOperator("mode_set", ("mode",), self._mode_set),
            join=FakeOperator("join", (), self._join),
            modifier_apply=FakeOperator("modifier_apply", ("modifier",),
                                        self._modifier_apply),
        )
        self.render = types.SimpleNamespace(render=self._render)

    def _mode_set(self, mode="OBJECT"):
        context = sys.modules["bpy"].context
        active = context.view_layer.objects.active
        if active is None and mode != "OBJECT":
            raise RuntimeError("Operator bpy.ops.object.mode_set.poll() failed, "
                               "context is incorrect")
        context.mode = {
            "OBJECT": "OBJECT",
            "EDIT": "EDIT_MESH",
            "SCULPT": "SCULPT",
            "POSE": "POSE",
            "VERTEX_PAINT": "VERTEX_PAINT",
            "WEIGHT_PAINT": "WEIGHT_PAINT",
            "TEXTURE_PAINT": "TEXTURE_PAINT",
            "PARTICLE_EDIT": "PARTICLE_EDIT",
        }.get(mode, mode)
        return {"FINISHED"}

    def _modifier_apply(self, modifier):
        context = sys.modules["bpy"].context
        obj = context.view_layer.objects.active
        if obj is None:
            raise RuntimeError("no active object")
        for candidate in list(obj.modifiers):
            if candidate.name == modifier:
                obj.modifiers.remove(candidate)
                return {"FINISHED"}
        raise RuntimeError("modifier " + modifier + " not found")

    def _join(self):
        context = sys.modules["bpy"].context
        active = context.view_layer.objects.active
        if active is None or active.data is None:
            return {"CANCELLED"}
        selected = [obj for obj in _DATA.objects if getattr(obj, "select", False)]
        if active not in selected:
            selected.append(active)
        if len(selected) < 2:
            return {"CANCELLED"}
        verts = [(float(vertex.co[0]), float(vertex.co[1]), float(vertex.co[2]))
                 for vertex in active.data.vertices]
        faces = [tuple(polygon.vertices) for polygon in active.data.polygons]
        for other in selected:
            if other is active or other.data is None:
                continue
            offset = len(verts)
            dx, dy, dz = other.location
            for vertex in other.data.vertices:
                verts.append((float(vertex.co[0]) + dx,
                              float(vertex.co[1]) + dy,
                              float(vertex.co[2]) + dz))
            for polygon in other.data.polygons:
                faces.append(tuple(offset + index for index in polygon.vertices))
        active.data.from_pydata(verts, [], faces)
        active.data.update()
        for other in selected:
            if other is not active:
                _DATA.objects.remove(other, do_unlink=True)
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

    def _render(self, write_still=False):
        path = _DATA.scenes[0].render.filepath
        with open(path, "wb") as stream:
            stream.write(b"\x89PNG\r\n\x1a\nfake")
        return {"FINISHED"}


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
    bpy.ops = FakeOps()
    bpy.app = types.SimpleNamespace(version_string="9.9.9-fake", timers=FakeTimers())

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
    )

    scene = _DATA.scenes.new("Scene")
    del scene
    bpy.context.scene = _DATA.scenes[0]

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


def reset_scene():
    """Test helper: empty the file between tests."""
    masters = {scene.collection for scene in _DATA.scenes}
    for obj in list(_DATA.objects):
        _DATA.objects.remove(obj, do_unlink=True)
    for collection in list(_DATA.collections):
        if collection in masters:
            continue
        _DATA.collections.remove(collection)
    for material in list(_DATA.materials):
        _DATA.materials.remove(material)
    for group in list(_DATA.node_groups):
        _DATA.node_groups.remove(group)
    for texture in list(_DATA.textures):
        _DATA.textures.remove(texture)
    for mesh in list(_DATA.meshes):
        _DATA.meshes.remove(mesh)
    for scene in list(_DATA.scenes)[1:]:
        _DATA.scenes.remove(scene)
    _DATA.scenes[0].camera = None
    _DATA.filepath = ""
    _DATA.is_dirty = False
    _DATA.scenes[0].render = FakeRenderSettings()
    context = sys.modules["bpy"].context
    context.mode = "OBJECT"
    context.object = None
    context.view_layer.objects.active = None

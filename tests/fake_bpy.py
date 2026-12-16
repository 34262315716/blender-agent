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
import os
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

    def normalized(self):
        length = self.length or 1.0
        return Vector([value / length for value in self])

    def cross(self, other):
        return Vector([
            self[1] * other[2] - self[2] * other[1],
            self[2] * other[0] - self[0] * other[2],
            self[0] * other[1] - self[1] * other[0],
        ])

    def dot(self, other):
        return sum(a * b for a, b in zip(self, other))

    def to_track_quat(self, track="-Z", up="Y"):
        if track != "-Z" or up != "Y":
            raise ValueError("fake Vector.to_track_quat only supports -Z/Y")
        forward = self.normalized()
        z_axis = -forward
        x_axis = Vector((0.0, 0.0, 1.0)).cross(z_axis)
        if x_axis.length < 1e-9:
            x_axis = Vector((1.0, 0.0, 0.0))
        x_axis = x_axis.normalized()
        y_axis = z_axis.cross(x_axis)
        matrix = Matrix([[x_axis[0], y_axis[0], z_axis[0]],
                         [x_axis[1], y_axis[1], z_axis[1]],
                         [x_axis[2], y_axis[2], z_axis[2]]])
        return _quat_from_matrix(matrix)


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


def _quat_from_matrix(matrix):
    """Rotation matrix -> quaternion (w, x, y, z), for fake Vector.to_track_quat."""
    m = matrix.rows
    trace = m[0][0] + m[1][1] + m[2][2]
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2.0
        w = 0.25 * s
        x = (m[2][1] - m[1][2]) / s
        y = (m[0][2] - m[2][0]) / s
        z = (m[1][0] - m[0][1]) / s
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2.0
        w = (m[2][1] - m[1][2]) / s
        x = 0.25 * s
        y = (m[0][1] + m[1][0]) / s
        z = (m[0][2] + m[2][0]) / s
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2.0
        w = (m[0][2] - m[2][0]) / s
        x = (m[0][1] + m[1][0]) / s
        y = 0.25 * s
        z = (m[1][2] + m[2][1]) / s
    else:
        s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2.0
        w = (m[1][0] - m[0][1]) / s
        x = (m[0][2] + m[2][0]) / s
        y = (m[1][2] + m[2][1]) / s
        z = 0.25 * s
    return Quaternion([w, x, y, z])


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
    def __init__(self, co, select=False):
        self.co = Vector(co)
        self.index = -1
        self.select = bool(select)

    def __iter__(self):
        return iter(self.co)

    def __len__(self):
        return len(self.co)

    def __getitem__(self, key):
        return self.co[key]


class FakeBMFace(tuple):
    """Face index tuple that also carries Blender's per-face select flag."""

    def __new__(cls, values, select=False):
        obj = super().__new__(cls, (int(value) for value in values))
        obj.select = bool(select)
        return obj


class FakeBMEdge(tuple):
    """Edge endpoint tuple that also carries Blender's per-edge select flag."""

    def __new__(cls, values, select=False):
        obj = super().__new__(cls, (int(value) for value in values))
        obj.select = bool(select)
        return obj


class FakeBMLayerCollection(list):
    def ensure_lookup_table(self):
        return None


class FakeBMVertCollection(FakeBMLayerCollection):
    def new(self, co):
        vert = FakeBMVert(co)
        vert.index = len(self)
        self.append(vert)
        return vert

    def index_update(self):
        for index, vert in enumerate(self):
            vert.index = index


class FakeBMFaceCollection(FakeBMLayerCollection):
    def __init__(self, verts_collection=None, values=()):
        super().__init__(values)
        self.verts_collection = verts_collection

    def new(self, verts):
        indices = []
        for vert in verts:
            if isinstance(vert, int):
                indices.append(vert)
            else:
                indices.append(self.verts_collection.index(vert))
        face = FakeBMFace(indices)
        self.append(face)
        return face


class FakeBMesh:
    def __init__(self):
        self._verts = FakeBMVertCollection()
        self._faces = FakeBMFaceCollection(self._verts)
        self.edges = FakeBMLayerCollection()

    @property
    def verts(self):
        return self._verts

    @verts.setter
    def verts(self, value):
        self._verts = FakeBMVertCollection(
            [item if isinstance(item, FakeBMVert) else FakeBMVert(item)
             for item in value])
        if getattr(self, "_faces", None) is not None:
            self._faces.verts_collection = self._verts

    @property
    def faces(self):
        return self._faces

    @faces.setter
    def faces(self, value):
        self._faces = FakeBMFaceCollection(
            getattr(self, "_verts", None),
            [face if isinstance(face, FakeBMFace) else FakeBMFace(face)
             for face in value])

    def to_mesh(self, mesh):
        mesh.from_pydata([tuple(vert) for vert in self.verts], [],
                         [list(face) for face in self.faces])
        mesh.update()
        for index, vertex in enumerate(self.verts):
            if index < len(mesh.vertices):
                mesh.vertices[index].select = bool(getattr(vertex, "select", False))
        for index, face in enumerate(self.faces):
            if index < len(mesh.polygons):
                mesh.polygons[index].select = bool(getattr(face, "select", False))
        for index, edge in enumerate(self.edges):
            if index < len(mesh.edges):
                mesh.edges[index].select = bool(getattr(edge, "select", False))

    def from_mesh(self, mesh):
        self.verts = [FakeBMVert(tuple(vertex.co), getattr(vertex, "select", False))
                      for vertex in mesh.vertices]
        self.faces = [FakeBMFace(polygon.vertices, getattr(polygon, "select", False))
                      for polygon in mesh.polygons]
        self.edges = FakeBMLayerCollection(
            [FakeBMEdge(edge.vertices, getattr(edge, "select", False))
             for edge in mesh.edges])

    def free(self):
        return None


_EDIT_BMESHES = {}


def _fake_from_edit_mesh(mesh):
    bm = FakeBMesh()
    bm.from_mesh(mesh)
    bm._edit_mesh = mesh
    _EDIT_BMESHES[id(mesh)] = bm
    return bm


def _fake_update_edit_mesh(mesh):
    bm = _EDIT_BMESHES.get(id(mesh))
    if bm is not None:
        bm.to_mesh(mesh)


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
    def join_triangles(mesh, faces=None, **kwargs):
        faces = list(mesh.faces if faces is None else faces)
        merged = []
        used = set()
        for index, face in enumerate(faces):
            if index in used or len(face) != 3:
                continue
            for other_index in range(index + 1, len(faces)):
                if other_index in used or len(faces[other_index]) != 3:
                    continue
                other = faces[other_index]
                shared = [vertex for vertex in face if vertex in other]
                if len(shared) == 2:
                    third = next(vertex for vertex in other if vertex not in shared)
                    merged.append(tuple(face) + (third,))
                    used.add(index)
                    used.add(other_index)
                    break
            else:
                merged.append(tuple(face))
        for index, face in enumerate(faces):
            if index not in used and len(face) != 3:
                merged.append(tuple(face))
        mesh.faces = FakeBMLayerCollection(merged)
        return {"faces": []}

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
    def reverse_faces(mesh, faces=None, **kwargs):
        targets = [tuple(face) for face in (faces or [])]
        rebuilt = []
        for face in mesh.faces:
            current = tuple(face)
            rebuilt.append(tuple(reversed(current)) if current in targets else current)
        mesh.faces = rebuilt
        return None

    @staticmethod
    def delete(mesh, geom=None, context="FACES", **kwargs):
        geom = list(geom or [])
        faces = [tuple(face) for face in mesh.faces]
        face_targets = [tuple(item) for item in geom
                        if not isinstance(item, FakeBMVert) and len(item) >= 3]
        vert_targets = {mesh.verts.index(item) for item in geom
                        if isinstance(item, FakeBMVert)}
        edge_targets = {tuple(sorted(int(value) for value in item)) for item in geom
                        if not isinstance(item, FakeBMVert) and len(item) == 2}
        doomed = set()
        for index, face in enumerate(faces):
            if context in ("FACES_ONLY", "FACES", "FACES_KEEP_BOUNDARY"):
                if face in face_targets:
                    doomed.add(index)
            elif context == "VERTS":
                if any(vertex in vert_targets for vertex in face):
                    doomed.add(index)
            else:  # EDGES / EDGES_FACES
                pairs = {tuple(sorted((face[position],
                                       face[(position + 1) % len(face)])))
                         for position in range(len(face))}
                if pairs & edge_targets:
                    doomed.add(index)
        remaining = [face for index, face in enumerate(faces) if index not in doomed]
        mesh.faces = remaining
        if context != "FACES_ONLY":
            used = sorted({int(item) for face in remaining for item in face})
            remap = {old: new for new, old in enumerate(used)}
            mesh.verts = [mesh.verts[index] for index in used]
            mesh.faces = [tuple(remap[int(item)] for item in face) for face in remaining]
        mesh.edges = FakeBMLayerCollection([])
        return {}

    @staticmethod
    def holes_fill(mesh, edges=None, sides=0, **kwargs):
        cycles = _bm_cycles([tuple(edge) for edge in (edges or [])])
        if len(cycles) != 1:
            return {"faces": []}
        face = tuple(cycles[0])
        mesh.faces = list(mesh.faces) + [face]
        return {"faces": [face]}

    @staticmethod
    def bridge_loops(mesh, edges=None, **kwargs):
        cycles = _bm_cycles([tuple(edge) for edge in (edges or [])])
        if len(cycles) != 2:
            return {"faces": []}
        first, second = cycles
        count = min(len(first), len(second))
        created = []
        for index in range(count):
            following = (index + 1) % count
            created.append((first[index], first[following],
                            second[following], second[index]))
        mesh.faces = list(mesh.faces) + created
        return {"faces": created, "edges": []}

    @staticmethod
    def pointmerge(mesh, verts=None, merge_co=(0.0, 0.0, 0.0), **kwargs):
        for vert in verts or []:
            if isinstance(vert, FakeBMVert):
                vert.co = Vector(merge_co)
        _BmeshOps.remove_doubles(mesh, dist=1e-9)
        return None

    @staticmethod
    def convex_hull(mesh, input=None, **kwargs):
        # Fake keeps the input geometry; real Blender builds the hull faces.
        return {"geom": list(input or []), "geom_interior": [], "geom_unused": []}

    @staticmethod
    def collapse(mesh, edges=None, uvs=False, **kwargs):
        for edge in edges or []:
            first, second = int(edge[0]), int(edge[1])
            mesh.verts[second].co = Vector(mesh.verts[first].co)
        _BmeshOps.remove_doubles(mesh, dist=1e-9)
        return None

    @staticmethod
    def extrude_face_region(mesh, geom=None, use_keep_orig=False, **kwargs):
        """Copy the selected faces and stitch side walls around the opening.

        Mirrors the bmesh contract bkit relies on: the returned "geom" holds the
        freshly created vertices, so translating them moves the extruded cap.
        The original faces are removed unless use_keep_orig is set.
        """
        targets = [tuple(int(item) for item in face) for face in (geom or [])]
        targets = [face for face in targets if len(face) >= 3]
        if not targets:
            return {"geom": [], "faces": []}
        original = [tuple(int(index) for index in face) for face in mesh.faces]
        if use_keep_orig:
            remaining = original
        else:
            # Real Blender keeps the source face in place and flips it, then
            # adds the new cap and its side walls on top. Deleting it made the
            # fake disagree with the real face count (10 vs 11 for one face).
            remaining = [tuple(reversed(face)) if face in targets else face
                         for face in original]
        created_verts = []
        by_old = {}
        for face in targets:
            for index in face:
                if index not in by_old:
                    vertex = mesh._verts.new(tuple(mesh.verts[index].co))
                    by_old[index] = vertex.index
                    created_verts.append(vertex)
        created_faces = []
        caps = []
        for face in targets:
            cap = tuple(by_old[index] for index in face)
            caps.append(cap)
            created_faces.append(cap)
            for position in range(len(face)):
                first = face[position]
                second = face[(position + 1) % len(face)]
                created_faces.append((first, second, by_old[second], by_old[first]))
        mesh._faces = FakeBMFaceCollection(mesh._verts, remaining + created_faces)
        mesh.edges = FakeBMLayerCollection([])
        return {"geom": created_verts, "faces": created_faces, "caps": caps}

    @staticmethod
    def extrude_discrete_faces(mesh, faces=None, **kwargs):
        """Per-face extrusion: every face gets its own copy, no shared walls."""
        targets = [tuple(int(item) for item in face) for face in (faces or [])]
        targets = [face for face in targets if len(face) >= 3]
        if not targets:
            return {"faces": []}
        result = _BmeshOps.extrude_face_region(mesh, geom=targets)
        return {"faces": result["caps"]}

    @staticmethod
    def translate(mesh, verts=None, vec=(0.0, 0.0, 0.0), **kwargs):
        offset = [float(value) for value in vec]
        for vertex in verts or []:
            if isinstance(vertex, FakeBMVert):
                vertex.co = Vector([value + delta
                                    for value, delta in zip(vertex.co, offset)])
        return None

    @staticmethod
    def split_edges(mesh, edges=None, **kwargs):
        """Rip: give every face on the selected edges its own copy of the seam."""
        targets = {tuple(sorted((int(edge[0]), int(edge[1])))) for edge in (edges or [])}
        if not targets:
            return {}
        # Real BM_mesh_edgesplit groups the faces around a vertex by the edges
        # that are NOT marked. One lone marked edge leaves every face in the
        # same group, so a vertex only separates when marked edges pass through
        # it at least twice. Mirror that or the fake splits where Blender won't.
        crossings = {}
        for first, second in targets:
            crossings[first] = crossings.get(first, 0) + 1
            crossings[second] = crossings.get(second, 0) + 1
        faces = []
        created = []
        owners = {}
        duplicates = {}
        for face in mesh.faces:
            face = tuple(int(index) for index in face)
            pairs = [tuple(sorted((face[position], face[(position + 1) % len(face)])))
                     for position in range(len(face))]
            seam = [pair for pair in pairs if pair in targets]
            if not seam:
                faces.append(face)
                continue
            corners = {index for pair in seam for index in pair}
            rebuilt = []
            for index in face:
                if (index not in corners or crossings.get(index, 0) < 2
                        or owners.setdefault(index, face) == face):
                    rebuilt.append(index)
                    continue
                if index not in duplicates:
                    vertex = mesh._verts.new(tuple(mesh.verts[index].co))
                    duplicates[index] = vertex.index
                    created.append(vertex)
                rebuilt.append(duplicates[index])
            faces.append(tuple(rebuilt))
        mesh._faces = FakeBMFaceCollection(mesh._verts, faces)
        mesh.edges = FakeBMLayerCollection([])
        return {"geom": created}

    @staticmethod
    def spin(mesh, geom=None, cent=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0),
             dvec=(0.0, 0.0, 0.0), angle=0.0, steps=1, use_merge=False,
             use_duplicate=False, **kwargs):
        """Sweep the picked faces: one rotated copy per step around the axis.

        Copies faces only; real bmesh.ops.spin also bridges consecutive steps
        with side walls, so real face counts run higher. Assert rotation and
        vertex positions here, not face totals.
        """
        targets = [tuple(int(item) for item in face) for face in (geom or [])]
        targets = [face for face in targets if len(face) >= 3]
        count = int(steps)
        if not targets or count < 1:
            return {"geom_last": []}
        centre = [float(value) for value in cent]
        normal = [float(value) for value in axis]
        length = math.sqrt(sum(value * value for value in normal))
        if length == 0.0:
            return {"geom_last": []}
        normal = [value / length for value in normal]
        created = []
        last_faces = []
        for step in range(count):
            # bmesh.ops.spin takes radians, not degrees; converting again here
            # silently halved every unit-test rotation.
            radians = float(angle) * float(step + 1) / float(count)
            mapping = {}
            for face in targets:
                for index in face:
                    if index not in mapping:
                        vertex = mesh._verts.new(_rotate_point(
                            [float(value) for value in mesh.verts[index].co],
                            centre, normal, radians))
                        mapping[index] = vertex.index
                        created.append(vertex)
            last_faces = [tuple(mapping[index] for index in face) for face in targets]
            mesh._faces = FakeBMFaceCollection(
                mesh._verts, list(mesh.faces) + last_faces)
        mesh.edges = FakeBMLayerCollection([])
        return {"geom_last": last_faces}

    @staticmethod
    def bisect_plane(mesh, geom=None, plane_co=(0.0, 0.0, 0.0), plane_no=(0.0, 0.0, 1.0),
                     clear_inner=False, clear_outer=False, **kwargs):
        """Cut the mesh with a plane by inserting a point on every crossing edge.

        Real bmesh also splits the faces along the cut and can delete one side;
        the fake only inserts the cut ring so tests can assert the ring without
        depending on triangulation details.
        """
        coordinates = [tuple(float(value) for value in vert) for vert in mesh.verts]
        normal = [float(value) for value in plane_no]
        length = sum(value * value for value in normal) ** 0.5
        if length == 0.0:
            return {"geom_cut": [], "geom": []}
        normal = [value / length for value in normal]
        offset = sum(normal[axis] * float(plane_co[axis]) for axis in range(3))
        side = [sum(normal[axis] * point[axis] for axis in range(3)) - offset
                for point in coordinates]
        new_points = []
        cut_index = {}
        for face in mesh.faces:
            face = tuple(int(index) for index in face)
            for position in range(len(face)):
                first = face[position]
                second = face[(position + 1) % len(face)]
                key = (first, second) if first < second else (second, first)
                if key in cut_index:
                    continue
                if side[first] * side[second] < 0.0:
                    factor = side[first] / (side[first] - side[second])
                    point = [coordinates[first][axis]
                             + (coordinates[second][axis] - coordinates[first][axis]) * factor
                             for axis in range(3)]
                    cut_index[key] = len(coordinates) + len(new_points)
                    new_points.append(point)
        rebuilt = []
        for face in mesh.faces:
            face = tuple(int(index) for index in face)
            polygon = []
            for position in range(len(face)):
                first = face[position]
                second = face[(position + 1) % len(face)]
                key = (first, second) if first < second else (second, first)
                polygon.append(first)
                if key in cut_index:
                    polygon.append(cut_index[key])
            rebuilt.append(tuple(polygon))
        mesh.verts = coordinates + new_points
        mesh.faces = rebuilt
        mesh.edges = FakeBMLayerCollection([])
        return {"geom_cut": [cut_index[key] for key in cut_index], "geom": []}


def _rotate_point(point, centre, axis, radians):
    """Rodrigues rotation of one point around an axis through centre."""
    px, py, pz = (point[0] - centre[0], point[1] - centre[1], point[2] - centre[2])
    ax, ay, az = axis
    cos_a = math.cos(radians)
    sin_a = math.sin(radians)
    dot = px * ax + py * ay + pz * az
    cross = [ay * pz - az * py, az * px - ax * pz, ax * py - ay * px]
    factor = 1.0 - cos_a
    return [
        centre[0] + px * cos_a + cross[0] * sin_a + ax * dot * factor,
        centre[1] + py * cos_a + cross[1] * sin_a + ay * dot * factor,
        centre[2] + pz * cos_a + cross[2] * sin_a + az * dot * factor,
    ]


def _bm_cycles(edges):
    """Closed vertex cycles in a list of (a, b) edges; [] when not closed."""
    adjacency = {}
    for edge in edges:
        a, b = int(edge[0]), int(edge[1])
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)
    if not adjacency or any(len(neighbours) != 2
                            for neighbours in adjacency.values()):
        return []
    seen = set()
    cycles = []
    for start in adjacency:
        if start in seen:
            continue
        cycle = [start]
        seen.add(start)
        previous = None
        current = start
        while True:
            options = [item for item in adjacency[current] if item != previous]
            if not options:
                break
            following = options[0]
            if following == start:
                break
            cycle.append(following)
            seen.add(following)
            previous, current = current, following
        if len(cycle) >= 3:
            cycles.append(cycle)
    return cycles


# ------------------------------------------------------------------- bpy.data


class FakeVertex:
    def __init__(self, co):
        self._co = Vector(co)
        self.select = False

    @property
    def co(self):
        return self._co

    @co.setter
    def co(self, value):
        self._co = Vector(value)


class FakeEdge:
    def __init__(self, vertices):
        self.vertices = tuple(vertices)
        self.select = False


class FakePolygon:
    def __init__(self, vertices):
        self.vertices = tuple(vertices)
        self.material_index = 0
        self.use_smooth = False
        self.select = False


class FakeMaterialSlotList(list):
    def append(self, item):
        list.append(self, item)

    def clear(self):
        del self[:]


class FakeSkinVertex:
    def __init__(self, radius=(0.25, 0.25)):
        self._radius = [float(radius[0]), float(radius[1])]
        self.use_root = False

    @property
    def radius(self):
        return self._radius

    @radius.setter
    def radius(self, value):
        self._radius = [float(value[0]), float(value[1])]


class FakeSkinVertexLayer:
    def __init__(self, count=0, name="Skin"):
        self.name = name
        self.data = [FakeSkinVertex() for _ in range(count)]


class FakeSkinVertexLayers(list):
    pass


class FakeColorElement:
    def __init__(self, color=(0.0, 0.0, 0.0, 1.0)):
        self.color = [float(value) for value in color]
        self.color_srgb = [float(value) for value in color]


class FakeColorAttribute:
    def __init__(self, name, data_type, domain, count):
        self.name = name
        self.data_type = data_type
        self.domain = domain
        self.data = [FakeColorElement() for _ in range(count)]


class FakeColorAttributes:
    def __init__(self, mesh):
        self.mesh = mesh
        self._items = []
        self.active_color = None

    def new(self, name, data_type, domain):
        if domain == "POINT":
            count = len(getattr(self.mesh, "vertices", []))
        else:
            count = sum(len(polygon.vertices) for polygon in getattr(self.mesh, "polygons", []))
        attribute = FakeColorAttribute(name, data_type, domain, count)
        self._items.append(attribute)
        if self.active_color is None:
            self.active_color = attribute
        return attribute

    def get(self, name):
        for attribute in self._items:
            if attribute.name == name:
                return attribute
        return None

    def remove(self, attribute):
        self._items.remove(attribute)
        if self.active_color is attribute:
            self.active_color = self._items[0] if self._items else None

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class FakeMesh:
    def __init__(self, name):
        self.name = name
        self.is_editmode = False
        self.vertices = []
        self.edges = []
        self.polygons = []
        self.materials = FakeMaterialSlotList()
        self.skin_vertices = FakeSkinVertexLayers()
        self.color_attributes = FakeColorAttributes(self)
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
        self.polygons = [FakePolygon(polygon.vertices) for polygon in self.polygons]

    def copy(self):
        clone = FakeMesh(self.name)
        clone.vertices = [FakeVertex(vertex.co) for vertex in self.vertices]
        clone.edges = list(self.edges)
        clone.polygons = list(self.polygons)
        return clone


MODIFIER_ATTRS = {
    "BEVEL": {"width": 0.1, "segments": 1, "affect": "EDGES"},
    "DECIMATE": {"ratio": 0.5, "use_collapse_triangulate": False},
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
    "SIMPLE_DEFORM": {"origin": None, "angle": 0.0, "deform_method": "TWIST",
                      "deform_axis": "X", "limits": [0.0, 1.0],
                      "use_relative": True},
    "SOFT_BODY": {},
    "CLOTH": {},
    "COLLISION": {},
    "FLUID": {},
    "DATA_TRANSFER": {},
    "VOLUME_TO_MESH": {},
    "SURFACE_DEFORM": {},
    "WIREFRAME": {},
    "BUILD": {},
    "CORRECTIVE_SMOOTH": {},
    "LAPLACIANSMOOTH": {},
    "LAPLACIANDEFORM": {},
    "MULTIRES": {},
    "SKIN": {"branch_smoothing": 0.5, "use_smooth_shade": False,
             "use_x_symmetry": True, "use_y_symmetry": True,
             "use_z_symmetry": True},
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
        object.__setattr__(self, "show_render", True)
        object.__setattr__(self, "_props", dict(MODIFIER_ATTRS.get(type_, {})))

    def __getattr__(self, item):
        props = object.__getattribute__(self, "_props")
        if item in props:
            return props[item]
        raise AttributeError(item)

    def __setattr__(self, key, value):
        if key in ("name", "type", "show_viewport", "show_render"):
            object.__setattr__(self, key, value)
            return
        props = object.__getattribute__(self, "_props")
        if key not in props:
            raise AttributeError(object.__getattribute__(self, "type") + " has no property " + key)
        props[key] = value


class FakeModifierList:
    def __init__(self):
        self._items = []
        self.owner = None

    def new(self, name, type_):
        modifier = FakeModifier(name, type_)
        self._items.append(modifier)
        if type_ == "SKIN":
            self._enable_skin()
        return modifier

    def _enable_skin(self):
        """Mirror Blender: adding SKIN creates the per-vertex skin layer."""
        owner = self.owner
        if owner is None or getattr(owner, "data", None) is None:
            return
        mesh = owner.data
        layers = getattr(mesh, "skin_vertices", None)
        if layers is None:
            layers = FakeSkinVertexLayers()
            mesh.skin_vertices = layers
        if not layers:
            layers.append(FakeSkinVertexLayer(len(getattr(mesh, "vertices", []))))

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
        self.node = None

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
        for socket in list(self.inputs.values()) + list(self.outputs.values()):
            socket.node = self


_NODE_RNA_TYPE = {
    "ShaderNodeBsdfPrincipled": "BSDF_PRINCIPLED",
    "ShaderNodeOutputMaterial": "OUTPUT_MATERIAL",
    "ShaderNodeBackground": "BACKGROUND",
    "ShaderNodeOutputWorld": "OUTPUT_WORLD",
    "ShaderNodeTexEnvironment": "TEX_ENVIRONMENT",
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
        if node.type in ("NodeGroupOutput", "NodeGroupInput"):
            self._refresh_group_io(node)
        return node

    def _refresh_group_io(self, node):
        """Rebuild a Group Input/Output node's sockets from tree.interface."""
        interface = getattr(getattr(self, "tree", None), "interface", None)
        items = list(getattr(interface, "items_tree", []))
        def build(specs):
            sockets = FakeSocketMap()
            for name, socket_type, identifier in specs:
                socket = FakeSocket(name, None, identifier=identifier,
                                    socket_type=socket_type)
                socket.node = node
                sockets[name] = socket
            return sockets

        if node.type == "NodeGroupOutput":
            specs = [(item.name, item.socket_type, item.identifier)
                     for item in items if item.in_out == "OUTPUT"]
            node.inputs = build(specs)
        else:
            specs = [(item.name, item.socket_type, item.identifier)
                     for item in items if item.in_out == "INPUT"]
            node.outputs = build(specs)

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

    def remove_node(self, node):
        self._items = [link for link in self._items
                       if link.from_socket.node is not node and link.to_socket.node is not node]

    def __iter__(self):
        return iter(self._items)


class FakeInterfaceSocket:
    def __init__(self, name, in_out, socket_type, identifier=None):
        self.name = name
        self.in_out = in_out
        self.socket_type = socket_type
        self.bl_idname = socket_type
        self.identifier = identifier or name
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
    "NodeSocketVirtual", "NodeSocket",
}


class FakeInterface:
    """NodeTreeInterface: compositor panels and modifier sockets share it."""

    def __init__(self, tree=None):
        self.tree = tree
        self.items_tree = []

    def new_socket(self, name, in_out="INPUT", socket_type="NodeSocket",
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
        # Group Input/Output nodes mirror the interface; refresh them so the
        # sockets declared after the nodes were created become linkable.
        tree = getattr(self, "tree", None)
        if tree is not None:
            for node in getattr(tree, "nodes", []):
                if getattr(node, "type", "") in ("NodeGroupOutput", "NodeGroupInput"):
                    tree.nodes._refresh_group_io(node)
        return socket


class FakeNodeTree:
    def __init__(self, name, type_="ShaderNodeTree"):
        self.name = name
        self.type = type_
        self.nodes = FakeNodes(self)
        self.links = FakeLinks(self)
        self.interface = FakeInterface(self)


class FakeNodeGroup(FakeNodeTree):
    """GeometryNodeTree: FakeNodeTree plus what the geometry domain reports."""

    def __init__(self, name, tree_type="GeometryNodeTree"):
        super().__init__(name, tree_type)
        self.bl_idname = tree_type
        self.description = ""
        self.is_modifier = False


def _node_name(type_):
    return {
        "BSDF_PRINCIPLED": "Principled BSDF",
        "OUTPUT_MATERIAL": "Material Output",
        "ShaderNodeBsdfPrincipled": "Principled BSDF",
        "ShaderNodeOutputMaterial": "Material Output",
        "CompositorNodeRLayers": "Render Layers",
        "CompositorNodeComposite": "Composite",
        "CompositorNodeViewer": "Viewer",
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
    if type_ in ("BACKGROUND", "ShaderNodeBackground"):
        return {"Color": FakeSocket("Color", [0.05, 0.05, 0.05, 1.0]),
                "Strength": FakeSocket("Strength", 1.0)}
    if type_ in ("OUTPUT_WORLD", "ShaderNodeOutputWorld"):
        return {"Surface": FakeSocket("Surface"), "Volume": FakeSocket("Volume")}
    if type_ in ("NodeGroupOutput", "CompositorNodeComposite"):
        return {"Image": FakeSocket("Image"), "Alpha": FakeSocket("Alpha"),
                "Depth": FakeSocket("Depth")}
    return {}


def _node_outputs(type_):
    if type_ in _GEOMETRY_SOCKETS:
        return _socket_map(_GEOMETRY_SOCKETS[type_][1])
    if type_ in ("BSDF_PRINCIPLED", "ShaderNodeBsdfPrincipled"):
        return {"BSDF": FakeSocket("BSDF")}
    if type_ == "CompositorNodeRLayers":
        return {"Image": FakeSocket("Image"), "Alpha": FakeSocket("Alpha"),
                "Depth": FakeSocket("Depth")}
    if type_ in ("BACKGROUND", "ShaderNodeBackground"):
        return {"Background": FakeSocket("Background")}
    if type_ in ("TEX_ENVIRONMENT", "ShaderNodeTexEnvironment"):
        return {"Color": FakeSocket("Color"), "Alpha": FakeSocket("Alpha")}
    return {}


class FakeMaterial:
    def __init__(self, name):
        self.name = name
        self._use_nodes = False
        self.node_tree = None
        self.users = 1

    def copy(self):
        clone = FakeMaterial(self.name + ".001")
        clone._use_nodes = self._use_nodes
        clone.node_tree = self.node_tree
        _DATA.materials._items.append(clone)
        return clone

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
        elif isinstance(data, FakeCameraData):
            self.type = "CAMERA"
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
        self.modifiers.owner = self
        self.constraints = FakeConstraintList()
        self.material_slots = []
        self.parent = None
        self.parent_type = "OBJECT"
        self.parent_bone = ""
        self.parent_vertices = [0, 0, 0]
        self.matrix_parent_inverse = Matrix.Identity(4)
        self._dimensions = None
        self.select = False
        self._selected = False
        self.hide_viewport = False
        self.hide_render = False
        self.hide_select = False
        self.empty_display_type = "PLAIN_AXES"
        self.empty_display_size = 1.0
        self.empty_image_offset = [0.0, 0.0]
        self.use_empty_image_alpha = False
        self.show_in_front = False
        self.color = [1.0, 1.0, 1.0, 1.0]
        self.instance_type = "NONE"
        self.instance_collection = None
        self._matrix_world = None

    @property
    def matrix_world(self):
        if self._matrix_world is not None:
            return self._matrix_world
        rotation = self._rotation_euler.to_matrix().to_4x4()
        scale = Matrix.Diagonal([self.scale[0], self.scale[1], self.scale[2], 1.0])
        basis = Matrix.Translation(self.location) @ rotation @ scale
        if self.parent is not None:
            return self.parent.matrix_world @ self.matrix_parent_inverse @ basis
        return basis

    @matrix_world.setter
    def matrix_world(self, value):
        self._matrix_world = None
        self.location = list(value.translation)

    @property
    def dimensions(self):
        if self._dimensions is not None:
            return self._dimensions
        vertices = getattr(self.data, "vertices", None)
        if not vertices:
            # Legacy fake behaviour: an object without geometry reports 1x1x1.
            return Vector([1.0, 1.0, 1.0])
        axes = [[float(vertex.co[axis]) for vertex in vertices] for axis in range(3)]
        return Vector([(max(values) - min(values)) * abs(self.scale[axis])
                       for axis, values in enumerate(axes)])

    @dimensions.setter
    def dimensions(self, value):
        self._dimensions = Vector(value)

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
        clone.parent = self.parent
        clone.parent_type = self.parent_type
        clone.parent_bone = self.parent_bone
        clone.parent_vertices = list(self.parent_vertices)
        clone.matrix_parent_inverse = self.matrix_parent_inverse
        clone.hide_viewport = self.hide_viewport
        clone.hide_render = self.hide_render
        clone.hide_select = self.hide_select
        # Real Blender registers a copied object in bpy.data.objects; keep the
        # fake consistent so reset_scene() clears it and conflict checks see it.
        _DATA.objects._items.append(clone)
        return clone

    def closest_point_on_mesh(self, point, distance=None):
        """Nearest point on the local surface; the fake clamps to the bbox."""
        vertices = getattr(self.data, "vertices", None)
        if not vertices:
            return (False, Vector([0.0, 0.0, 0.0]), Vector([0.0, 0.0, 1.0]), -1)
        axes = [[float(vertex.co[axis]) for vertex in vertices] for axis in range(3)]
        low = [min(values) for values in axes]
        high = [max(values) for values in axes]
        closest = Vector([min(max(float(point[axis]), low[axis]), high[axis])
                          for axis in range(3)])
        return (True, closest, Vector([0.0, 0.0, 1.0]), 0)

    def hide_get(self):
        return False

    def visible_get(self):
        return not self.hide_viewport and not self.hide_get()

    def select_set(self, value):
        # Several fake extensions wrap selection, so keep both spellings in sync.
        self._selected = bool(value)
        self.select = bool(value)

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
        self.cycles = types.SimpleNamespace(samples=128, use_denoising=False)
        self.view_settings = types.SimpleNamespace(view_transform="AgX", look="None",
                                                   exposure=0.0, gamma=1.0)
        self.cursor = types.SimpleNamespace(
            location=[0.0, 0.0, 0.0],
            rotation_euler=Euler([0.0, 0.0, 0.0]),
            rotation_quaternion=[1.0, 0.0, 0.0, 0.0],
            rotation_mode="XYZ",
        )
        self.display = types.SimpleNamespace(
            shading=types.SimpleNamespace(color_type="MATERIAL", light="STUDIO"))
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


def _modifier_effect(mesh, modifier):
    """Crude but deterministic geometry growth so apply-path tests can count.

    The fake cannot evaluate real modifiers; each enabled one changes the
    vertex count in a recognisable way.
    """
    if modifier.type == "NODES":
        # Geometry nodes cannot be evaluated here; the fake node groups are
        # identity operations, matching the old new_from_object behaviour.
        return
    if modifier.type == "SUBSURF":
        mesh.vertices = [FakeVertex(vertex.co) for vertex in mesh.vertices
                         for _ in range(4)]
    elif modifier.type == "ARRAY":
        count = max(1, int(getattr(modifier, "count", 2)))
        mesh.vertices = [FakeVertex(vertex.co) for vertex in mesh.vertices] * count
    else:
        mesh.vertices = list(mesh.vertices) + [FakeVertex([0.0, 0.0, 0.0])]


class FakeMeshList(FakeNamedList):
    """meshes.new_from_object is how grease_pencil.to_mesh asks for geometry."""

    def new_from_object(self, obj, preserve_all_data_layers=False, depsgraph=None):
        if getattr(obj, "type", "") == "MESH" and obj.data is not None:
            mesh = FakeMesh(obj.name + "_evaluated")
            mesh.from_pydata([list(vertex.co)[:3] for vertex in obj.data.vertices], [],
                             [list(polygon.vertices) for polygon in obj.data.polygons])
            for modifier in obj.modifiers:
                if getattr(modifier, "show_viewport", True):
                    _modifier_effect(mesh, modifier)
            return mesh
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


class FakeRegionView3D:
    def __init__(self):
        self.view_rotation = Quaternion([1.0, 0.0, 0.0, 0.0])
        self.view_location = Vector([0.0, 0.0, 0.0])
        self.view_distance = 10.0
        self.view_perspective = "PERSP"


class FakeSpaceView3D:
    def __init__(self):
        self.type = "VIEW_3D"
        self.shading = FakeShading()
        self.region_3d = FakeRegionView3D()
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
    """The view layer's object table, always derived from the scene."""

    def __init__(self, scene):
        self.scene = scene
        self.active = None

    def _items(self):
        return list(self.scene.objects) if self.scene is not None else []

    def __iter__(self):
        return iter(self._items())

    def __len__(self):
        return len(self._items())

    def __contains__(self, item):
        name = item if isinstance(item, str) else getattr(item, "name", None)
        return any(obj.name == name for obj in self._items())


class FakeTexture:
    def __init__(self, name, type="CLOUDS"):
        self.name = name
        self.type = type
        self.users = 1
        self.image = None




class FakeImage:
    def __init__(self, name, filepath=""):
        self.name = name
        self.filepath = filepath
        self.source = "FILE"
        self.file_format = "PNG"
        self.size = [64, 64]
        self.has_data = True


class FakeImageList(FakeNamedList):
    """bpy.data.images: load() is how an empty_image verb gets its datablock."""

    def load(self, filepath, check_existing=True):
        path = str(filepath)
        name = os.path.basename(path) or path
        if check_existing:
            found = self.get(name)
            if found is not None:
                return found
        image = FakeImage(name, path)
        self._items.append(image)
        return image


class FakeCameraData:
    def __init__(self, name):
        self.name = name
        self.lens = 50.0
        self.sensor_width = 36.0
        self.sensor_height = 24.0
        self.sensor_fit = "AUTO"
        self.shift_x = 0.0
        self.shift_y = 0.0
        self.clip_start = 0.1
        self.clip_end = 100.0
        self.dof = types.SimpleNamespace(use_dof=False, focus_distance=10.0,
                                         aperture_fstop=2.8)


class FakeWorld:
    def __init__(self, name):
        self.name = name
        self.color = [0.05, 0.05, 0.05]
        self._use_nodes = False
        self._node_tree = None

    @property
    def use_nodes(self):
        return self._use_nodes

    @use_nodes.setter
    def use_nodes(self, value):
        self._use_nodes = bool(value)
        if self._use_nodes and self._node_tree is None:
            self._node_tree = FakeNodeTree(self.name + " World", "ShaderNodeTree")
            background = self._node_tree.nodes.new("ShaderNodeBackground")
            output = self._node_tree.nodes.new("ShaderNodeOutputWorld")
            self._node_tree.links.new(background.outputs["Background"], output.inputs["Surface"])

    @property
    def node_tree(self):
        return self._node_tree

    @node_tree.setter
    def node_tree(self, value):
        self._node_tree = value


class FakeData:
    def __init__(self):
        self.objects = FakeObjectList()
        self.cameras = FakeNamedList(FakeCameraData)
        self.images = FakeImageList(FakeImage)
        self.meshes = FakeMeshList(FakeMesh)
        self.materials = FakeNamedList(FakeMaterial)
        self.node_groups = FakeNamedList(FakeNodeGroup)
        self.collections = FakeNamedList(FakeCollection)
        self.worlds = FakeNamedList(FakeWorld)
        self.texts = FakeNamedList(lambda name: types.SimpleNamespace(name=name))
        self.grease_pencils = FakeNamedList(FakeGreasePencil)
        self.workspaces = FakeNamedList(FakeWorkspace)
        self.textures = FakeNamedList(FakeTexture)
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
        self.mode = "OBJECT"
        self.object = None
        self.view_layer = types.SimpleNamespace(
            update=lambda: None, objects=None,
            use_pass_combined=False, use_pass_z=False, use_pass_mist=False,
            use_pass_normal=False,
            use_pass_diffuse_direct=False, use_pass_diffuse_indirect=False,
            use_pass_diffuse_color=False,
            use_pass_glossy_direct=False, use_pass_glossy_indirect=False,
            use_pass_glossy_color=False,
            use_pass_transmission_direct=False, use_pass_transmission_indirect=False,
            use_pass_transmission_color=False,
            use_pass_subsurface_direct=False, use_pass_subsurface_indirect=False,
            use_pass_subsurface_color=False,
            use_pass_emit=False, use_pass_shadow=False, use_pass_ambient_occlusion=False,
            use_pass_environment=False, use_pass_material_index=False,
            use_pass_object_index=False, use_pass_position=False,
            use_pass_cryptomatte_object=False, use_pass_cryptomatte_material=False,
            use_pass_cryptomatte_asset=False,
            cycles=types.SimpleNamespace(
                use_pass_volume_direct=False, use_pass_volume_indirect=False,
                use_pass_volume_scatter=False, use_pass_volume_transmit=False))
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
            usd_import=FakeOperator("usd_import", ("filepath",), _import_handler("usd")),
            usd_export=FakeOperator("usd_export", ("filepath",), _export_handler),
            alembic_import=FakeOperator("alembic_import", ("filepath",),
                                        _import_handler("alembic")),
            alembic_export=FakeOperator("alembic_export", ("filepath",), _export_handler),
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
        self.mesh = types.SimpleNamespace(
            customdata_custom_splitnormals_clear=FakeOperator(
                "customdata_custom_splitnormals_clear", (), lambda **kwargs: {"FINISHED"}))
        self.object = types.SimpleNamespace(
            convert=FakeOperator("convert", ("target",), self._convert),
            mode_set=FakeOperator("mode_set", ("mode",), self._mode_set),
            shade_auto_smooth=FakeOperator("shade_auto_smooth",
                                           ("use_auto_smooth", "angle"),
                                           self._shade_auto_smooth),
            bake=FakeOperator("bake", ("type", "margin", "use_selected_to_active",
                                       "cage_extrusion", "max_ray_distance", "pass_filter"),
                              lambda **kwargs: {"FINISHED"}),
            join=FakeOperator("join", (), self._join),
            modifier_apply=FakeOperator("modifier_apply", ("modifier",),
                                        self._modifier_apply),
            transform_apply=FakeOperator("transform_apply",
                                         ("location", "rotation", "scale"),
                                         self._transform_apply),
        )

    def _save_userpref(self):
        self.save_userpref_calls += 1
        return {"FINISHED"}

    def _shade_auto_smooth(self, use_auto_smooth=True, angle=0.5235987755982988):
        active = getattr(self.context.view_layer.objects, "active", None)
        if active is None:
            raise RuntimeError("poll failed: no active object")
        active.modifiers.new("Smooth by Angle", "NODES")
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

    def _mode_set(self, mode="OBJECT"):
        context = sys.modules["bpy"].context
        active = context.view_layer.objects.active
        if active is None and mode != "OBJECT":
            raise RuntimeError("Operator bpy.ops.object.mode_set.poll() failed, "
                               "context is incorrect")
        if active is not None and getattr(active, "data", None) is not None:
            try:
                active.data.is_editmode = mode == "EDIT"
            except (AttributeError, TypeError):
                pass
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
        if not obj.select_get():
            raise RuntimeError("poll failed: object is not selected")
        for candidate in list(obj.modifiers):
            if candidate.name == modifier:
                if not getattr(candidate, "show_viewport", True):
                    raise RuntimeError("modifier is disabled")
                if obj.data is not None:
                    _modifier_effect(obj.data, candidate)
                obj.modifiers.remove(candidate)
                return {"FINISHED"}
        raise RuntimeError("modifier " + modifier + " not found")

    def _transform_apply(self, location=False, rotation=False, scale=False):
        context = sys.modules["bpy"].context
        selected = [item for item in _DATA.objects if item.select_get()]
        if not selected:
            raise RuntimeError("poll failed: no selected objects")
        for item in selected:
            if item.data is None:
                if location:
                    item.location = [0.0, 0.0, 0.0]
                if rotation:
                    item.rotation_euler = [0.0, 0.0, 0.0]
                if scale:
                    item.scale = [1.0, 1.0, 1.0]
                continue
            matrix = Matrix.Identity(4)
            if scale:
                matrix = Matrix.Diagonal([item.scale[0], item.scale[1],
                                          item.scale[2], 1.0]) @ matrix
            if rotation:
                matrix = item.rotation_euler.to_matrix().to_4x4() @ matrix
            if location:
                matrix = Matrix.Translation(list(item.location)) @ matrix
            if getattr(item.data, "users", 1) > 1:
                item.data = item.data.copy()
            item.data.transform(matrix)
            if location:
                item.location = [0.0, 0.0, 0.0]
            if rotation:
                item.rotation_euler = [0.0, 0.0, 0.0]
            if scale:
                item.scale = [1.0, 1.0, 1.0]
        del context
        return {"FINISHED"}

    def _join(self):
        context = sys.modules["bpy"].context
        active = context.view_layer.objects.active
        if active is None or active.data is None:
            return {"CANCELLED"}
        selected = [obj for obj in _DATA.objects if obj.select_get()]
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

    def is_registered(self, function):
        return any(fn is function for fn, _ in self.registered)

    def unregister(self, function):
        self.registered[:] = [item for item in self.registered if item[0] is not function]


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
        GeometryNodeDistributePointsOnFaces=type("GeometryNodeDistributePointsOnFaces", (), {}),
        GeometryNodeInstanceOnPoints=type("GeometryNodeInstanceOnPoints", (), {}),
        GeometryNodeSetPosition=type("GeometryNodeSetPosition", (), {}),
        ShaderNodeTexEnvironment=type("ShaderNodeTexEnvironment", (), {}),
    )

    scene = _DATA.scenes.new("Scene")
    del scene
    bpy.context.scene = _DATA.scenes[0]
    bpy.context.view_layer.objects = FakeViewLayerObjects(bpy.context.scene)

    bmesh = types.ModuleType("bmesh")
    bmesh.new = FakeBMesh
    bmesh.from_edit_mesh = _fake_from_edit_mesh
    bmesh.update_edit_mesh = _fake_update_edit_mesh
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
        bpy.app.timers = FakeTimers()
        if "bkit.session" in sys.modules:
            sys.modules["bkit.session"].loaded("")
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
    for group in list(_DATA.node_groups):
        _DATA.node_groups.remove(group)
    for texture in list(_DATA.textures):
        _DATA.textures.remove(texture)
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
        installed.context.mode = "OBJECT"
        installed.context.object = None
        view_layer = getattr(installed.context, "view_layer", None)
        objects = getattr(view_layer, "objects", None)
        if objects is not None:
            objects.active = None
        window = getattr(installed.context, "window", None)
        if window is not None and hasattr(window, "scene"):
            window.scene = scene

"""Read-only world-space measurements for one request."""

from __future__ import annotations

import math

import bpy

from bkit.protocol import CommandError


_MAX_VERTICES = 500_000
_MAX_TRIANGLES = 500_000
_MAX_COMBINATIONS = 64_000_000
_MAX_FACE_PAIRS = 250_000
_BLOCK = 512  # overlap() materializes all hits for a tree pair at once.


def _trees(mesh, points):
    from mathutils.bvhtree import BVHTree

    def block():
        coords = [points[i] for i in indices]
        low = tuple(map(min, zip(*coords)))
        high = tuple(map(max, zip(*coords)))
        return BVHTree.FromPolygons(coords, triangles, all_triangles=True), faces, low, high

    # Use Blender's evaluated tessellation even for non-planar n-gons.
    # Compact the vertex indices so each tree owns only its block's points.
    indices, triangles, faces = {}, [], []
    for tri in mesh.loop_triangles:
        triangles.append(tuple(indices.setdefault(i, len(indices)) for i in tri.vertices))
        faces.append(tri.polygon_index)
        if len(faces) == _BLOCK:
            yield block()
            indices, triangles, faces = {}, [], []
    if faces:
        yield block()


class Assembly:
    """Keep evaluated geometry only while serving a single read-only request."""

    def __init__(self):
        self._graph = bpy.context.evaluated_depsgraph_get()
        self._geometry = {}
        self._trees = {}
        self._overlaps = {}
        self._vertices = 0
        self._triangles = 0

    def _get(self, name):
        if not isinstance(name, str) or not name:
            raise CommandError("E_BAD_ARGS", "expected a non-empty mesh object name")
        if name in self._geometry:
            return self._geometry[name]
        obj = bpy.context.view_layer.objects.get(name)
        if obj is None or bpy.context.scene.objects.get(name) != obj:
            raise CommandError("E_NOT_FOUND", f"{name!r} is not in the current scene and view layer")
        if obj.type != "MESH":
            raise CommandError("E_BAD_ARGS", f"{name!r} must be a MESH")
        if obj.mode == "EDIT" or obj.data.is_editmode:
            raise CommandError("E_CONFLICT", f"leave edit mode before measuring {name!r}")

        evaluated = obj.evaluated_get(self._graph)
        mesh = evaluated.data  # Owned by the depsgraph, no temporary to_mesh() allocation.
        if not mesh or not mesh.vertices:
            raise CommandError("E_BAD_ARGS", f"{name!r} has no evaluated vertices")
        count = len(mesh.vertices)
        if self._vertices + count > _MAX_VERTICES:
            raise CommandError("E_LIMIT", f"assembly request exceeds {_MAX_VERTICES} vertices")
        matrix = evaluated.matrix_world
        points = [matrix @ vertex.co for vertex in mesh.vertices]
        if not all(math.isfinite(value) for point in points for value in point):
            raise CommandError("E_BAD_ARGS", f"{name!r} has non-finite world coordinates")
        low = [min(p[i] for p in points) for i in range(3)]
        high = [max(p[i] for p in points) for i in range(3)]
        self._vertices += count
        self._geometry[name] = mesh, points, low, high
        return self._geometry[name]

    def bounds(self, name: str) -> dict:
        _, _, low, high = self._get(name)
        return {
            "min": low.copy(), "max": high.copy(),
            "size": [b - a for a, b in zip(low, high)],
            "center": [(a + b) * 0.5 for a, b in zip(low, high)],
        }

    def _blocks(self, name):
        if name not in self._trees:
            mesh, points, _, _ = self._get(name)
            count = len(mesh.loop_triangles)
            if self._triangles + count > _MAX_TRIANGLES:
                raise CommandError("E_LIMIT", f"assembly request exceeds {_MAX_TRIANGLES} triangles")
            self._trees[name] = list(_trees(mesh, points))
            self._triangles += count
        return self._trees[name]

    def surface_overlap(self, name: str, other: str) -> dict:
        if name == other:
            raise CommandError("E_BAD_ARGS", "surface overlap requires two different objects")
        first, _, low, high = self._get(name)
        second, _, other_low, other_high = self._get(other)
        if not first.polygons or not second.polygons:
            raise CommandError("E_BAD_ARGS", "surface overlap requires faces on both meshes")
        if any(high[i] < other_low[i] or other_high[i] < low[i] for i in range(3)):
            return {"overlap": False, "face_pairs": 0, "samples": []}
        key = (name, other)
        if key in self._overlaps:
            return self._overlaps[key]
        # Charge only blocks with overlapping world bounds. Plan the full
        # cost before materializing any pairs, including for dense meshes.
        left, right = self._blocks(name), self._blocks(other)
        candidates = []
        cost = 0
        for tree, faces, lo, hi in left:
            for other_tree, other_faces, lo2, hi2 in right:
                if any(hi[i] < lo2[i] or hi2[i] < lo[i] for i in range(3)):
                    continue
                cost += len(faces) * len(other_faces)
                if cost > _MAX_COMBINATIONS:
                    raise CommandError("E_LIMIT", f"mesh pair exceeds {_MAX_COMBINATIONS} candidate triangle combinations")
                candidates.append((tree, faces, other_tree, other_faces))
        pairs = set()
        for tree, faces, other_tree, other_faces in candidates:
            for i, j in tree.overlap(other_tree):
                pairs.add((faces[i], other_faces[j]))
                if len(pairs) > _MAX_FACE_PAIRS:
                    raise CommandError("E_LIMIT", f"overlap exceeds {_MAX_FACE_PAIRS} face pairs")
        result = {"overlap": bool(pairs), "face_pairs": len(pairs),
                  "samples": [list(pair) for pair in sorted(pairs)[:8]]}
        self._overlaps[key] = result
        return result

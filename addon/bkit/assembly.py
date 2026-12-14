"""Read-only world-space measurements for one request."""

from __future__ import annotations

import heapq
import math
from itertools import count

import bpy

from bkit.protocol import CommandError

_MAX_VERTICES = 500_000
_MAX_TRIANGLES = 500_000
_MAX_COMBINATIONS = 64_000_000
_MAX_FACE_PAIRS = 250_000
_MAX_DISTANCE_PAIRS = 2_000_000
_BLOCK = 512  # overlap() materializes all hits for a tree pair at once.
_DISTANCE_LEAF = 8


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


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a, value):
    return (a[0] * value, a[1] * value, a[2] * value)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _length(a):
    return math.sqrt(_dot(a, a))


def _piercing_point(tri, other):
    """Handle an edge piercing a triangle away from all its boundary edges."""
    a, b, c = tri
    ab, ac = _sub(b, a), _sub(c, a)
    normal = _cross(ab, ac)
    signed = [_dot(normal, _sub(point, a)) for point in other]
    if min(signed) >= 0 or max(signed) <= 0:
        return None
    for i, start in enumerate(other):
        j = (i + 1) % 3
        if signed[i] * signed[j] >= 0:
            continue
        t = signed[i] / (signed[i] - signed[j])
        point = _add(start, _mul(_sub(other[j], start), t))
        if all(_dot(normal, _cross(_sub(end, begin), _sub(point, begin))) >= 0
               for begin, end in ((a, b), (b, c), (c, a))):
            return point
    return None


def _closest_segment_pair(p1, q1, p2, q2):
    u, v, w = _sub(q1, p1), _sub(q2, p2), _sub(p1, p2)
    a, b, c = _dot(u, u), _dot(u, v), _dot(v, v)
    d, e = _dot(u, w), _dot(v, w)
    if a <= 1e-30 and c <= 1e-30:
        return p1, p2
    if a <= 1e-30:
        s = 0.0
        t = min(1.0, max(0.0, e / c))
    elif c <= 1e-30:
        t = 0.0
        s = min(1.0, max(0.0, -d / a))
    else:
        denominator = a * c - b * b
        s = min(1.0, max(0.0, (b * e - c * d) / denominator)) if denominator > 1e-30 else 0.0
        t = (b * s + e) / c
        if t < 0.0:
            t = 0.0
            s = min(1.0, max(0.0, -d / a))
        elif t > 1.0:
            t = 1.0
            s = min(1.0, max(0.0, (b - d) / a))
    return _add(p1, _mul(u, s)), _add(p2, _mul(v, t))


def _triangle_distance(a, b):
    from bkit.domains import _closest_on_triangle

    crossing = _piercing_point(a, b) or _piercing_point(b, a)
    if crossing is not None:
        return 0.0, crossing, crossing
    best_sq = math.inf
    best_a = best_b = None

    def consider(pa, pb):
        nonlocal best_sq, best_a, best_b
        delta = _sub(pa, pb)
        distance_sq = _dot(delta, delta)
        if distance_sq < best_sq:
            best_sq, best_a, best_b = distance_sq, pa, pb

    for point in a:
        consider(point, _closest_on_triangle(point, *b))
    for point in b:
        consider(_closest_on_triangle(point, *a), point)
    for i in range(3):
        for j in range(3):
            consider(*_closest_segment_pair(a[i], a[(i + 1) % 3],
                                            b[j], b[(j + 1) % 3]))
    return best_sq, best_a, best_b


def _build_triangle_tree(triangles):
    centers = [tuple(sum(point[axis] for point in tri) / 3.0 for axis in range(3))
               for tri in triangles]

    def build(indices):
        points = [point for index in indices for point in triangles[index]]
        low = tuple(min(point[axis] for point in points) for axis in range(3))
        high = tuple(max(point[axis] for point in points) for axis in range(3))
        node = {"low": low, "high": high, "count": len(indices)}
        if len(indices) <= _DISTANCE_LEAF:
            node["indices"] = indices
            return node
        axis = max(range(3), key=lambda item: high[item] - low[item])
        ordered = sorted(indices, key=lambda index: centers[index][axis])
        middle = len(ordered) // 2
        node["left"] = build(ordered[:middle])
        node["right"] = build(ordered[middle:])
        return node

    return build(list(range(len(triangles))))


def _box_distance_sq(first, second):
    total = 0.0
    for axis in range(3):
        gap = max(first["low"][axis] - second["high"][axis],
                  second["low"][axis] - first["high"][axis], 0.0)
        total += gap * gap
    return total


def _tree_distance(first, first_tris, second, second_tris):
    serial = count()
    queue = [(_box_distance_sq(first, second), next(serial), first, second)]
    best_sq, best_points, tested = math.inf, None, 0
    while queue:
        if len(queue) > 100_000:
            raise CommandError("E_LIMIT", "surface distance search queue is too large")
        lower_bound, _, a, b = heapq.heappop(queue)
        if lower_bound >= best_sq:
            break
        a_leaf, b_leaf = "indices" in a, "indices" in b
        if a_leaf and b_leaf:
            tested += len(a["indices"]) * len(b["indices"])
            if tested > _MAX_DISTANCE_PAIRS:
                raise CommandError("E_LIMIT",
                                   f"surface distance exceeds {_MAX_DISTANCE_PAIRS} candidate triangle pairs")
            for i in a["indices"]:
                for j in b["indices"]:
                    distance_sq, point_a, point_b = _triangle_distance(
                        first_tris[i], second_tris[j])
                    if distance_sq < best_sq:
                        best_sq, best_points = distance_sq, (point_a, point_b)
                        if distance_sq <= 1e-24:
                            return 0.0, best_points
            continue
        split_a = not a_leaf and (b_leaf or a["count"] >= b["count"])
        children = ((a["left"], b), (a["right"], b)) if split_a else (
            (a, b["left"]), (a, b["right"]))
        for child_a, child_b in children:
            bound = _box_distance_sq(child_a, child_b)
            if bound < best_sq:
                heapq.heappush(queue, (bound, next(serial), child_a, child_b))
    if best_points is None:
        raise CommandError("E_BAD_ARGS", "surface distance found no triangle pair")
    return math.sqrt(best_sq), best_points


class Assembly:
    """Keep evaluated geometry only while serving a single read-only request."""

    def __init__(self):
        self._graph = bpy.context.evaluated_depsgraph_get()
        self._geometry = {}
        self._trees = {}
        self._overlaps = {}
        self._triangle_data = {}
        self._distance_trees = {}
        self._full_trees = {}
        self._components = {}
        self._mirrored = set()
        self._counted_triangles = set()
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
        if matrix.to_3x3().determinant() < 0:
            self._mirrored.add(name)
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
            self._count_mesh_triangles(name, count)
            self._trees[name] = list(_trees(mesh, points))
        return self._trees[name]

    def _count_mesh_triangles(self, name, count):
        if name in self._counted_triangles:
            return
        if self._triangles + count > _MAX_TRIANGLES:
            raise CommandError("E_LIMIT", f"assembly request exceeds {_MAX_TRIANGLES} triangles")
        self._triangles += count
        self._counted_triangles.add(name)

    def _triangle_points(self, name):
        if name not in self._triangle_data:
            mesh, points, _, _ = self._get(name)
            triangles = mesh.loop_triangles
            self._count_mesh_triangles(name, len(triangles))
            coords = [tuple(float(value) for value in point) for point in points]
            self._triangle_data[name] = (
                mesh, coords,
                [tuple(reversed(tri.vertices)) if name in self._mirrored else tuple(tri.vertices)
                 for tri in triangles],
                [int(tri.polygon_index) for tri in triangles],
            )
        return self._triangle_data[name]

    def _distance_tree(self, name):
        if name not in self._distance_trees:
            _, points, indices, _ = self._triangle_points(name)
            if not indices:
                raise CommandError("E_BAD_ARGS", f"{name!r} has no evaluated surface triangles")
            triangles = [tuple(points[index] for index in tri) for tri in indices]
            for a, b, c in triangles:
                if not _length(_cross(_sub(b, a), _sub(c, a))):
                    raise CommandError("E_BAD_ARGS", f"{name!r} has degenerate triangles; inspect mesh_quality")
            self._distance_trees[name] = (triangles, _build_triangle_tree(triangles))
        return self._distance_trees[name]

    def _full_tree(self, name):
        if name not in self._full_trees:
            from mathutils.bvhtree import BVHTree

            _, points, indices, _ = self._triangle_points(name)
            if not indices:
                raise CommandError("E_BAD_ARGS", f"{name!r} has no evaluated surface triangles")
            self._full_trees[name] = BVHTree.FromPolygons(
                points, indices, all_triangles=True)
        return self._full_trees[name]

    def _closed_representatives(self, name):
        from bkit.domains_mesh_editing import Topology

        mesh, _, _, _ = self._get(name)
        topology = Topology(mesh)
        closed = bool(mesh.polygons) and all(
            len(faces) == 2 for faces in topology.edge_faces)
        if not closed or any(not faces for faces in topology.v_faces):
            return None
        representatives = []
        seen = set()
        for start in range(topology.vertex_count):
            if start in seen:
                continue
            representatives.append(start)
            seen.add(start)
            stack = [start]
            while stack:
                vertex = stack.pop()
                for edge in topology.v_edges[vertex]:
                    a, b = topology.edge_verts[edge]
                    other = b if a == vertex else a
                    if other not in seen:
                        seen.add(other)
                        stack.append(other)
        return representatives

    def _point_inside(self, name, point):
        from mathutils import Vector

        tree = self._full_tree(name)
        mesh, _, low, high = self._get(name)
        if any(not lo <= value <= hi for value, lo, hi in zip(point, low, high)):
            return False
        epsilon = max(1e-10, max(map(abs, low + high)) * 3e-7)
        nearest = tree.find_nearest(Vector(point))
        if nearest[0] is not None and nearest[3] <= epsilon:
            return None
        directions = ((0.811107, 0.347617, 0.47083),
                      (-0.31783, 0.90113, 0.29527),
                      (0.47129, -0.22931, 0.85117))
        votes = []
        for direction in directions:
            origin = Vector(point)
            ray = Vector(direction).normalized()
            hits = 0
            for _ in range(len(mesh.loop_triangles) + 1):
                location, _normal, _index, distance = tree.ray_cast(origin, ray)
                if location is None or distance is None:
                    break
                hits += 1
                origin = location + ray * epsilon
            else:
                raise CommandError("E_LIMIT", "ray containment exceeded the face limit")
            votes.append(bool(hits % 2))
        return sum(votes) >= 2

    def _contains(self, outer, inner, *, contact=False):
        # A connected, closed shell can change sides only by crossing the
        # boundary. The caller has already ruled out surface contact.
        for name in (outer, inner):
            if name not in self._components:
                self._components[name] = self._closed_representatives(name)
            if self._components[name] is None:
                return None
        if contact:
            return False
        representatives = self._components[inner]
        if len(representatives) > 512:
            raise CommandError("E_LIMIT", "containment exceeds 512 connected components")
        _, points, _, _ = self._triangle_points(inner)
        statuses = [self._point_inside(outer, points[i]) for i in representatives]
        return None if None in statuses else all(statuses)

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

    def surface_relation(self, name: str, other: str, props: dict | None = None) -> dict:
        props = props or {}
        if name == other:
            raise CommandError("E_BAD_ARGS", "surface relation requires two different objects")
        tolerance = props.get("support_tolerance", 0.001)
        minimum_coverage = props.get("support_fraction", 0.5)
        normal_dot = props.get("support_normal_dot", 0.5)
        for key, value in (("support_tolerance", tolerance),
                           ("support_fraction", minimum_coverage),
                           ("support_normal_dot", normal_dot)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise CommandError("E_BAD_ARGS", f"{key} must be a finite number")
        if tolerance < 0 or not 0.0 <= minimum_coverage <= 1.0 or not -1.0 <= normal_dot <= 1.0:
            raise CommandError("E_BAD_ARGS", "invalid support tolerance, fraction or normal threshold")
        raw_direction = props.get("direction", [0.0, 0.0, -1.0])
        if (not isinstance(raw_direction, (list, tuple)) or len(raw_direction) != 3
                or any(isinstance(v, bool) or not isinstance(v, (int, float))
                       or not math.isfinite(v) for v in raw_direction)):
            raise CommandError("E_BAD_ARGS", "direction must be three finite numbers")
        direction = tuple(float(v) for v in raw_direction)
        direction_length = _length(direction)
        if not math.isfinite(direction_length) or direction_length <= 1e-12:
            raise CommandError("E_BAD_ARGS", "direction must not be zero")
        direction = tuple(value / direction_length for value in direction)
        self._get(name)
        self._get(other)
        overlap = self.surface_overlap(name, other)
        triangles_a, tree_a = self._distance_tree(name)
        triangles_b, tree_b = self._distance_tree(other)
        distance, witnesses = _tree_distance(tree_a, triangles_a, tree_b, triangles_b)
        # Strict containment excludes contact. Open shells stay indeterminate.
        contact = overlap["overlap"] or distance == 0
        contains = {}
        for key, outer, inner in (("target_contains_other", name, other),
                                  ("other_contains_target", other, name)):
            contains[key] = self._contains(outer, inner, contact=contact)

        from mathutils import Vector

        support_tree = self._full_tree(other)
        supported_area = candidate_area = 0.0
        support_samples = []
        eps = max(float(tolerance), 1.0) * 1e-7
        face_ids_a = self._triangle_points(name)[3]
        face_ids_b = self._triangle_points(other)[3]
        for tri_index, tri in enumerate(triangles_a):
            normal = _cross(_sub(tri[1], tri[0]), _sub(tri[2], tri[0]))
            double_area = _length(normal)
            if double_area <= 1e-20:
                continue
            normal = _mul(normal, 1.0 / double_area)
            if _dot(normal, direction) < normal_dot:
                continue
            area = double_area * 0.5
            candidate_area += area
            center = _mul(_add(_add(tri[0], tri[1]), tri[2]), 1.0 / 3.0)
            origin = Vector(_sub(center, _mul(direction, eps)))
            hit, hit_normal, hit_index, hit_distance = support_tree.ray_cast(
                origin, Vector(direction), float(tolerance) + 2.0 * eps)
            if (hit is not None and hit_distance is not None
                    and _dot(tuple(float(v) for v in hit_normal), _mul(direction, -1.0))
                    >= normal_dot):
                gap = max(0.0, float(hit_distance) - eps)
                supported_area += area
                if len(support_samples) < 8:
                    support_samples.append({"target_face": face_ids_a[tri_index],
                                            "support_face": face_ids_b[hit_index],
                                            "distance": gap})
        coverage = supported_area / candidate_area if candidate_area else 0.0
        support = {
            "supported": bool(supported_area and coverage >= minimum_coverage),
            "area_fraction": coverage,
            "supported_area": supported_area,
            "candidate_area": candidate_area,
            "minimum_fraction": minimum_coverage,
            "direction": list(direction),
            "tolerance": tolerance,
            "samples": support_samples,
            "note": "Geometric directional contact estimate; does not prove rigid-body stability.",
        }
        return {
            "target": name, "other": other,
            "surface_distance": distance,
            "closest_points": [list(witnesses[0]), list(witnesses[1])],
            "intersects": contact,
            "face_pairs": overlap["face_pairs"],
            "containment": contains,
            "support": support,
        }

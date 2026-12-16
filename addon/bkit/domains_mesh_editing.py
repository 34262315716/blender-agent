"""Mesh editing layer for the shared mesh domain.

The original mesh domain only had extrude / bevel / inset / triangulate. This
module adds the half of modelling that is about selecting, deleting, closing
and welding: selection sets, element deletion, face generation (fill /
grid fill / bridge), local vertex transforms and merge semantics, plus the
topology queries that bkit_query dispatches here.

Design notes
------------
* Element indices are the ones bkit_query hands out (mesh datablock order).
* Verbs read and write obj.data through bmesh and commit with to_mesh; a failed
  verb frees its bmesh without touching the mesh.
* grid_fill is hand-written (bmesh's grid_fill refused the 6-edge probe fill);
  fill and bridge use bmesh.ops.holes_fill / bmesh.ops.bridge_loops.
* Merge is deliberately separate from delete: delete removes elements, merge
  welds them into one (CENTER / CURSOR / COLLAPSE / DISTANCE).
"""

from __future__ import annotations

import contextlib
import math
from typing import Any

import bmesh
import bpy
from mathutils import Vector

from bkit import mesh_util
from bkit.protocol import CommandError

Str = "str"
Int = "int"
Float = "float"
Bool = "bool"
Vec3 = "vec3"
Any_ = "any"

VERBS: dict[str, dict] = {
    "select": {"verts": Any_, "edges": Any_, "faces": Any_, "mode": Str, "box": Any_},
    "delete": {"kind": Str, "indices": Any_, "context": Str},
    "fill": {"edges": Any_},
    "grid_fill": {"edges": Any_, "span": Int, "offset": Int, "simple_blend": Bool},
    "bridge": {"edges_a": Any_, "edges_b": Any_, "segments": Int},
    "bisect": {"plane_co": Vec3, "plane_no": Vec3, "clear_inner": Bool,
               "clear_outer": Bool},
    "free_cut": {"face": Int, "start_vert": Int, "end_vert": Int,
                 "points": Any_},
    "knife": {"face": Int, "points": Any_, "lines": Any_},
    "slide": {"edge": Int, "verts": Any_, "factor": Float},
    "circle": {"verts": Any_, "radius": Float},
    "transform": {"verts": Any_, "matrix": Any_, "offset": Vec3, "scale": Vec3,
                  "center": Vec3, "falloff_radius": Float, "falloff_type": Str,
                  "falloff_invert": Bool},
    "scale": {"verts": Any_, "scale": Vec3, "center": Vec3,
              "falloff_radius": Float, "falloff_type": Str, "falloff_invert": Bool},
    "merge": {"mode": Str, "verts": Any_, "distance": Float},
    "set_skin_vertex": {"verts": Any_, "radius": Any_},
    "rip": {"edges": Any_, "verts": Any_},
    "spin": {"center": Vec3, "axis": Any_, "steps": Int, "angle": Float,
             "faces": Any_, "use_duplicate": Bool},
}

SELECT_MODES = ("SET", "ADD", "SUB", "ALL", "NONE", "INVERT")
DELETE_KINDS = ("VERT", "EDGE", "FACE")
DELETE_CONTEXTS = ("ONLY", "FACES", "EDGES_VERTS")
DELETE_BM_CONTEXT = {
    ("VERT", "ONLY"): "VERTS",
    ("VERT", "FACES"): "VERTS",
    ("VERT", "EDGES_VERTS"): "VERTS",
    ("EDGE", "ONLY"): "EDGES",
    ("EDGE", "FACES"): "EDGES_FACES",
    ("EDGE", "EDGES_VERTS"): "EDGES_FACES",
    ("FACE", "ONLY"): "FACES_ONLY",
    ("FACE", "FACES"): "FACES",
    ("FACE", "EDGES_VERTS"): "FACES",
}
MERGE_MODES = ("CENTER", "CURSOR", "COLLAPSE", "DISTANCE")
FALLOFF_TYPES = ("SMOOTH", "LINEAR", "SPHERE", "ROOT", "CONSTANT")


# --------------------------------------------------------------------- basics


def _mesh(obj: Any) -> Any:
    if getattr(obj, "type", "") != "MESH" or getattr(obj, "data", None) is None:
        name = getattr(obj, "name", "?")
        raise CommandError("E_BAD_ARGS", f"{name!r} is not a MESH")
    return obj.data


def _mesh_name(obj: Any) -> str:
    return str(getattr(obj, "name", "?"))


def _indices(value: Any, total: int, name: str, allow_empty: bool = False) -> list[int]:
    if value is None:
        if allow_empty:
            return []
        raise CommandError("E_BAD_ARGS", f"{name} is required (a list of element indices)")
    if not isinstance(value, (list, tuple)):
        raise CommandError("E_BAD_ARGS", f"{name} must be a list of indices")
    picked: list[int] = []
    seen: set[int] = set()
    for position, raw in enumerate(value):
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise CommandError("E_BAD_ARGS", f"{name}[{position}] must be an integer index")
        if raw < 0 or raw >= total:
            raise CommandError(
                "E_BAD_ARGS", f"{name}[{position}] = {raw} is outside 0..{total - 1}")
        if raw not in seen:
            seen.add(raw)
            picked.append(raw)
    if not picked and not allow_empty:
        raise CommandError("E_BAD_ARGS", f"{name} must not be empty")
    return picked


def _single_index(value: Any, total: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CommandError("E_BAD_ARGS", f"{name} must be an integer index")
    if value < 0 or value >= total:
        raise CommandError("E_BAD_ARGS", f"{name} = {value} is outside 0..{total - 1}")
    return value


def _counts(mesh: Any) -> dict:
    return mesh_util.counts(mesh)


def _co(value: Any) -> tuple[float, float, float]:
    co = getattr(value, "co", None)
    if co is None:
        co = value
    return (float(co[0]), float(co[1]), float(co[2]))


@contextlib.contextmanager
def _bmesh(obj: Any):
    with mesh_util.edit_bmesh(obj) as mesh:
        yield mesh


def _selected_bm(bm: Any, kind: str) -> list[int]:
    """Indices of selected elements in a live BMesh (verts / edges / faces)."""
    items = getattr(bm, kind, [])
    return [index for index, item in enumerate(items)
            if getattr(item, "select", False)]


def _edge_verts(bmesh_mesh: Any, edge: Any) -> tuple[int, int]:
    verts = getattr(edge, "verts", None)
    if verts is None:  # fake bmesh keeps plain (a, b) tuples
        return int(edge[0]), int(edge[1])
    bmesh_mesh.verts.index_update()
    return int(verts[0].index), int(verts[1].index)


# ------------------------------------------------------------------ selection


def _apply_selection(collections: list, mode: str) -> None:
    if mode == "ALL":
        for _, items, _ in collections:
            for item in items:
                item.select = True
    elif mode == "NONE":
        for _, items, _ in collections:
            for item in items:
                item.select = False
    elif mode == "INVERT":
        for _, items, _ in collections:
            for item in items:
                item.select = not bool(getattr(item, "select", False))
    elif mode == "SUB":
        for _, items, picked in collections:
            for index in picked:
                items[index].select = False
    else:  # SET clears everything first; ADD only turns the given indices on
        if mode == "SET":
            for _, items, _ in collections:
                for item in items:
                    item.select = False
        for _, items, picked in collections:
            for index in picked:
                items[index].select = True


def _box_indices(props, vert_cos, edge_verts, face_verts, verts, edges, faces):
    """Narrow element index lists to elements wholly inside a local-space box."""
    box = props.get("box")
    if box is None:
        return verts, edges, faces
    if not isinstance(box, dict) or "min" not in box or "max" not in box:
        raise CommandError("E_BAD_ARGS", "box must be an object with min and max [x, y, z]")
    bounds = []
    for key in ("min", "max"):
        value = box[key]
        if (not isinstance(value, (list, tuple)) or len(value) != 3
                or any(isinstance(item, bool) or not isinstance(item, (int, float))
                       for item in value)):
            raise CommandError("E_BAD_ARGS", f"box.{key} must be three numbers")
        bounds.append([float(item) for item in value])
    low, high = bounds
    if any(low[i] > high[i] for i in range(3)):
        raise CommandError("E_BAD_ARGS", "box.min must not be greater than box.max")

    def inside(co):
        return all(low[i] <= float(co[i]) <= high[i] for i in range(3))

    allowed_v = {index for index, co in enumerate(vert_cos) if inside(co)}
    allowed_e = {index for index, item in enumerate(edge_verts)
                 if all(vertex in allowed_v for vertex in item)}
    allowed_f = {index for index, item in enumerate(face_verts)
                 if all(vertex in allowed_v for vertex in item)}

    def narrow(given, allowed):
        return sorted(allowed if not given else (set(given) & allowed))

    return narrow(verts, allowed_v), narrow(edges, allowed_e), narrow(faces, allowed_f)


def _select(obj: Any, props: dict) -> dict:
    mesh = _mesh(obj)
    mode = str(props.get("mode", "SET")).upper()
    if mode not in SELECT_MODES:
        raise CommandError("E_BAD_ARGS",
                           f"select mode must be one of {list(SELECT_MODES)}, not {mode!r}")
    if getattr(mesh, "is_editmode", False):
        bm = bmesh.from_edit_mesh(mesh)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        verts = _indices(props.get("verts"), len(bm.verts), "verts", allow_empty=True)
        edges = _indices(props.get("edges"), len(bm.edges), "edges", allow_empty=True)
        faces = _indices(props.get("faces"), len(bm.faces), "faces", allow_empty=True)
        vmap = {vertex: index for index, vertex in enumerate(bm.verts)}

        def _vertex_indices(element):
            verts_attr = getattr(element, "verts", None)
            if verts_attr is None:
                return [int(index) for index in element]
            return [vmap[vertex] for vertex in verts_attr]

        verts, edges, faces = _box_indices(
            props, [vertex.co for vertex in bm.verts],
            [_vertex_indices(edge) for edge in bm.edges],
            [_vertex_indices(face) for face in bm.faces],
            verts, edges, faces)
        collections = (("verts", list(bm.verts), verts),
                       ("edges", list(bm.edges), edges),
                       ("faces", list(bm.faces), faces))
        _apply_selection(collections, mode)
        bmesh.update_edit_mesh(mesh)
        selected = {"verts": sum(1 for item in bm.verts if getattr(item, "select", False)),
                    "edges": sum(1 for item in bm.edges if getattr(item, "select", False)),
                    "faces": sum(1 for item in bm.faces if getattr(item, "select", False))}
        total = {"verts": len(bm.verts), "edges": len(bm.edges), "faces": len(bm.faces)}
        return {"object": _mesh_name(obj), "mode": mode, "selected": selected,
                "total": total,
                "selected_verts": selected["verts"], "selected_edges": selected["edges"],
                "selected_faces": selected["faces"],
                "total_verts": total["verts"], "total_edges": total["edges"],
                "total_faces": total["faces"]}
    verts = _indices(props.get("verts"), len(mesh.vertices), "verts", allow_empty=True)
    edges = _indices(props.get("edges"), len(mesh.edges), "edges", allow_empty=True)
    faces = _indices(props.get("faces"), len(mesh.polygons), "faces", allow_empty=True)
    verts, edges, faces = _box_indices(
        props, [vertex.co for vertex in mesh.vertices],
        [list(edge.vertices) for edge in mesh.edges],
        [list(polygon.vertices) for polygon in mesh.polygons],
        verts, edges, faces)
    collections = (("verts", list(mesh.vertices), verts),
                   ("edges", list(mesh.edges), edges),
                   ("faces", list(mesh.polygons), faces))
    _apply_selection(collections, mode)
    mesh.update()
    selected = {"verts": sum(1 for item in mesh.vertices if getattr(item, "select", False)),
                "edges": sum(1 for item in mesh.edges if getattr(item, "select", False)),
                "faces": sum(1 for item in mesh.polygons if getattr(item, "select", False))}
    return {"object": _mesh_name(obj), "mode": mode, "selected": selected,
            "total": _counts(mesh),
            "selected_verts": selected["verts"], "selected_edges": selected["edges"],
            "selected_faces": selected["faces"],
            "total_verts": len(mesh.vertices), "total_edges": len(mesh.edges),
            "total_faces": len(mesh.polygons)}


# -------------------------------------------------------------------- deletion


def _delete(obj: Any, props: dict) -> dict:
    mesh = _mesh(obj)
    kind = str(props.get("kind", "FACE")).upper()
    context = str(props.get("context", "ONLY")).upper()
    if kind not in DELETE_KINDS:
        raise CommandError("E_BAD_ARGS",
                           f"delete kind must be one of {list(DELETE_KINDS)}, not {kind!r}")
    if context not in DELETE_CONTEXTS:
        raise CommandError("E_BAD_ARGS",
                           f"delete context must be one of {list(DELETE_CONTEXTS)}, "
                           f"not {context!r}")
    bm_context = DELETE_BM_CONTEXT[(kind, context)]
    before = _counts(mesh)
    with _bmesh(obj) as bm:
        collection = {"VERT": bm.verts, "EDGE": bm.edges, "FACE": bm.faces}[kind]
        raw = props.get("indices")
        if raw is None and getattr(mesh, "is_editmode", False):
            raw = _selected_bm(bm, {"VERT": "verts", "EDGE": "edges", "FACE": "faces"}[kind])
            if not raw:
                raise CommandError(
                    "E_BAD_ARGS",
                    f"delete needs indices=[...] or selected {kind.lower()}s in edit mode")
        indices = _indices(raw, len(collection), "indices")
        geom = [collection[index] for index in indices]
        bmesh.ops.delete(bm, geom=geom, context=bm_context)
    return {"object": _mesh_name(obj), "kind": kind, "context": context,
            "blender_context": bm_context, "deleted": len(indices),
            "before": before, "after": _counts(obj.data)}


# ------------------------------------------------------------ face generation


def _order_cycle(bm: Any, edges: list[Any]) -> list[int]:
    """Order a selection of edges into one closed vertex cycle."""
    pairs = [_edge_verts(bm, edge) for edge in edges]
    if len(pairs) < 3:
        raise CommandError("E_BAD_ARGS",
                           "at least three edges are needed to enclose a face")
    adjacency: dict[int, list[int]] = {}
    for a, b in pairs:
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)
    if len(adjacency) != len(pairs):
        raise CommandError("E_BAD_ARGS",
                           "edges must form a single closed loop (each vertex used twice)")
    for vertex, neighbours in adjacency.items():
        if len(neighbours) != 2:
            raise CommandError(
                "E_BAD_ARGS",
                f"vertex {vertex} touches {len(neighbours)} of the given edges; "
                "the selection must be one closed loop")
    start = pairs[0][0]
    cycle = [start]
    previous = None
    current = start
    for _ in range(len(pairs) + 1):
        options = [item for item in adjacency[current] if item != previous]
        if not options:
            break
        following = options[0]
        if following == start:
            break
        cycle.append(following)
        previous, current = current, following
    if len(cycle) != len(pairs):
        raise CommandError("E_BAD_ARGS", "edges do not form one closed cycle")
    return cycle


def _lerp_vert(bm: Any, first: Any, second: Any, factor: float) -> Any:
    a = _co(first)
    b = _co(second)
    co = tuple(a[axis] + (b[axis] - a[axis]) * factor for axis in range(3))
    return bm.verts.new(co)


def _fill(obj: Any, props: dict) -> dict:
    mesh = _mesh(obj)
    before = _counts(mesh)
    with _bmesh(obj) as bm:
        edges = props.get("edges")
        if edges:
            geom = [bm.edges[index] for index in
                    _indices(edges, len(bm.edges), "edges")]
        elif getattr(mesh, "is_editmode", False) and _selected_bm(bm, "edges"):
            geom = [bm.edges[index] for index in _selected_bm(bm, "edges")]
        else:
            geom = [edge for edge in bm.edges
                    if getattr(edge, "is_boundary", False)]
        if not geom:
            raise CommandError(
                "E_BAD_ARGS",
                "no boundary edges to fill; pass edges=[...] for a closed loop")
        result = bmesh.ops.holes_fill(bm, edges=geom, sides=0) or {}
        created = len(result.get("faces") or [])
        if not created:
            raise CommandError(
                "E_BAD_ARGS",
                "bmesh.ops.holes_fill created no face; edges must be one closed "
                "boundary loop")
    return {"object": _mesh_name(obj), "filled": created,
            "before": before, "after": _counts(obj.data)}


def _grid_fill(obj: Any, props: dict) -> dict:
    mesh = _mesh(obj)
    edges = props.get("edges")
    span = props.get("span", 1)
    offset = props.get("offset", 0)
    if isinstance(span, bool) or not isinstance(span, int) or not 1 <= span <= 64:
        raise CommandError("E_BAD_ARGS", "grid_fill span must be an integer between 1 and 64")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise CommandError("E_BAD_ARGS", "grid_fill offset must be a non-negative integer")
    simple = props.get("simple_blend", False)
    if not isinstance(simple, bool):
        raise CommandError("E_BAD_ARGS", "grid_fill simple_blend must be a boolean")
    before = _counts(mesh)
    with _bmesh(obj) as bm:
        picked = _indices(edges, len(bm.edges), "edges")
        cycle = _order_cycle(bm, [bm.edges[index] for index in picked])
        if len(cycle) % 2:
            raise CommandError(
                "E_BAD_ARGS",
                f"grid_fill needs an even number of edges, got {len(cycle)}; "
                "odd selections cannot be paired into a grid")
        if offset >= len(cycle):
            raise CommandError(
                "E_BAD_ARGS", f"grid_fill offset {offset} must be below {len(cycle)}")
        if offset:
            cycle = cycle[offset:] + cycle[:offset]
        half = len(cycle) // 2
        first_rail = cycle[:half]
        second_rail = list(reversed(cycle[half:]))

        # Materialise the rail vertices before adding new ones: bm.verts[index]
        # needs a fresh lookup table as soon as verts.new() runs.
        first = [bm.verts[index] for index in first_rail]
        second = [bm.verts[index] for index in second_rail]
        rows = [first]
        for step in range(1, span):
            factor = step / float(span)
            rows.append([_lerp_vert(bm, first[index], second[index], factor)
                         for index in range(half)])
        rows.append(second)
        created = []
        for row in range(len(rows) - 1):
            for column in range(half - 1):
                face = bm.faces.new([rows[row][column], rows[row][column + 1],
                                     rows[row + 1][column + 1], rows[row + 1][column]])
                created.append(face)
    return {"object": _mesh_name(obj), "created": len(created),
            "span": span, "offset": offset, "simple_blend": simple,
            "before": before, "after": _counts(obj.data)}


def _bridge(obj: Any, props: dict) -> dict:
    mesh = _mesh(obj)
    segments = props.get("segments", 0)
    if isinstance(segments, bool) or not isinstance(segments, int) or not 0 <= segments <= 64:
        raise CommandError("E_BAD_ARGS", "bridge segments must be an integer between 0 and 64")
    before = _counts(mesh)
    with _bmesh(obj) as bm:
        first = _indices(props.get("edges_a"), len(bm.edges), "edges_a")
        second = _indices(props.get("edges_b"), len(bm.edges), "edges_b")
        overlap = set(first) & set(second)
        if overlap:
            raise CommandError("E_BAD_ARGS",
                               f"edges_a and edges_b overlap at {sorted(overlap)}")
        loop_a = [bm.edges[index] for index in first]
        loop_b = [bm.edges[index] for index in second]
        cycle_a = _order_cycle(bm, loop_a)
        cycle_b = _order_cycle(bm, loop_b)
        if segments:
            if len(cycle_a) != len(cycle_b):
                raise CommandError(
                    "E_BAD_ARGS",
                    "bridge segments>0 needs two loops with the same number of "
                    f"vertices ({len(cycle_a)} vs {len(cycle_b)})")
            count = len(cycle_a)
            # Same lookup-table rule as grid_fill: capture the loop verts first.
            first_loop = [bm.verts[index] for index in cycle_a]
            second_loop = [bm.verts[index] for index in cycle_b]
            rows = [first_loop]
            for step in range(1, segments):
                factor = step / float(segments)
                rows.append([_lerp_vert(bm, first_loop[index],
                                        second_loop[index], factor)
                             for index in range(count)])
            rows.append(second_loop)
            created = []
            for row in range(len(rows) - 1):
                for column in range(count):
                    following = (column + 1) % count
                    created.append(bm.faces.new([rows[row][column],
                                                 rows[row][following],
                                                 rows[row + 1][following],
                                                 rows[row + 1][column]]))
        else:
            result = bmesh.ops.bridge_loops(bm, edges=loop_a + loop_b) or {}
            created = list(result.get("faces") or [])
            if not created:
                raise CommandError(
                    "E_BAD_ARGS",
                    "bmesh.ops.bridge_loops created no faces; edges_a and edges_b "
                    "must be two separate closed loops (non-manifold edges have no "
                    "two-sided pairing)")
    return {"object": _mesh_name(obj), "created": len(created), "segments": segments,
            "loop_a": len(cycle_a), "loop_b": len(cycle_b),
            "before": before, "after": _counts(obj.data)}


# ------------------------------------------------------------------- transform


def _matrix(values: Any) -> list[list[float]]:
    if not isinstance(values, (list, tuple)):
        raise CommandError("E_BAD_ARGS", "matrix must be a 4x4 nested list or 16 numbers")
    if len(values) == 16 and all(isinstance(item, (int, float)) and not isinstance(item, bool)
                                 for item in values):
        rows = [list(values[index * 4:index * 4 + 4]) for index in range(4)]
    elif len(values) == 4 and all(isinstance(row, (list, tuple)) and len(row) == 4
                                  for row in values):
        rows = [list(row) for row in values]
    else:
        raise CommandError("E_BAD_ARGS", "matrix must be 4 rows of 4 numbers")
    for row in rows:
        for item in row:
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                raise CommandError("E_BAD_ARGS", "matrix entries must be numbers")
    return [[float(item) for item in row] for row in rows]


def _vec3_value(value: Any, name: str) -> tuple[float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise CommandError("E_BAD_ARGS", f"{name} must be three numbers")
    try:
        numbers = tuple(float(item) for item in value)
    except (TypeError, ValueError) as exc:
        raise CommandError("E_BAD_ARGS", f"{name} must be three numbers") from exc
    # float("nan") parses without raising, so finiteness needs its own check.
    if not all(math.isfinite(number) for number in numbers):
        raise CommandError("E_BAD_ARGS", f"{name} must be three finite numbers")
    return numbers


def _bool_value(value: Any, name: str, default: bool = False) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        raise CommandError("E_BAD_ARGS", f"{name} must be a boolean")
    return value


def _falloff_weight(kind: str, distance: float) -> float:
    """Falloff weight: 1 at the centre, 0 at the radius and beyond."""
    if distance <= 0.0:
        return 1.0
    if distance >= 1.0:
        return 0.0
    if kind == "SMOOTH":
        return 1.0 - distance * distance * (3.0 - 2.0 * distance)
    if kind == "SPHERE":
        return math.sqrt(max(0.0, 1.0 - distance * distance))
    if kind == "ROOT":
        return math.sqrt(max(0.0, 1.0 - distance))
    if kind == "CONSTANT":
        return 1.0
    return 1.0 - distance  # LINEAR


def _transform(obj: Any, props: dict) -> dict:
    """Apply a 4x4 matrix to the picked vertices, with optional falloff.

    falloff_radius turns the plain matrix into a proportional edit: every
    vertex moves by weight * (matrix @ co - co), where the weight comes from
    the distance to center (normalised by the radius). Without a radius the
    matrix is applied verbatim, which keeps the pre-falloff behaviour.
    """
    mesh = _mesh(obj)
    matrix_given = props.get("matrix") is not None
    rows = _matrix(props.get("matrix")) if matrix_given else None
    raw_offset = props.get("offset")
    raw_scale = props.get("scale")
    if rows is None and raw_offset is None and raw_scale is None:
        raise CommandError("E_BAD_ARGS",
                           "mesh.transform needs matrix, offset or scale")
    offset_vec = _vec3_value(raw_offset, "offset") if raw_offset is not None else None
    scale_vec = _vec3_value(raw_scale, "scale") if raw_scale is not None else None
    with mesh_util.read_mesh(obj) as read:
        total = len(read.vertices)
        picked = props.get("verts")
        if picked is None:
            indices = selected_indices(obj, "verts")
            if not indices:
                indices = list(range(total))
        else:
            indices = _indices(picked, total, "verts", allow_empty=False)
        if not indices:
            raise CommandError("E_BAD_ARGS", "no vertices to transform")
        originals = [_co(read.vertices[index]) for index in indices]

    falloff_radius = props.get("falloff_radius")
    if falloff_radius is not None:
        try:
            falloff_radius = float(falloff_radius)
        except (TypeError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS", "falloff_radius must be a number") from exc
        if not math.isfinite(falloff_radius) or falloff_radius <= 0.0:
            raise CommandError(
                "E_BAD_ARGS", "falloff_radius must be a positive finite number")
    falloff_type = str(props.get("falloff_type", "LINEAR")).upper()
    if falloff_type not in FALLOFF_TYPES:
        raise CommandError(
            "E_BAD_ARGS",
            f"falloff_type must be one of {list(FALLOFF_TYPES)}, not {falloff_type!r}")
    falloff_invert = _bool_value(props.get("falloff_invert"), "falloff_invert")

    raw_center = props.get("center")
    if raw_center is None:
        center = tuple(sum(position[axis] for position in originals) / len(originals)
                       for axis in range(3))
    else:
        center = _vec3_value(raw_center, "center")

    affected = 0
    with mesh_util.edit_bmesh(obj) as bm:
        for index, (x, y, z) in zip(indices, originals):
            if falloff_radius is None:
                weight = 1.0
            else:
                distance = math.dist((x, y, z), center) / falloff_radius
                weight = _falloff_weight(falloff_type, distance)
                if falloff_invert:
                    weight = 1.0 - weight
            if weight > 0.0:
                affected += 1
            if rows is not None:
                target = (
                    rows[0][0] * x + rows[0][1] * y + rows[0][2] * z + rows[0][3],
                    rows[1][0] * x + rows[1][1] * y + rows[1][2] * z + rows[1][3],
                    rows[2][0] * x + rows[2][1] * y + rows[2][2] * z + rows[2][3],
                )
            else:
                original = (x, y, z)
                target = tuple(
                    center[axis] + (original[axis] - center[axis])
                    * (scale_vec[axis] if scale_vec is not None else 1.0)
                    + (offset_vec[axis] if offset_vec is not None else 0.0)
                    for axis in range(3))
            if falloff_radius is None:
                moved = target
            else:
                moved = tuple(original + (destination - original) * weight
                              for original, destination in zip((x, y, z), target))
            bm.verts[index].co = moved
    return {"object": _mesh_name(obj), "moved": len(indices), "affected": affected,
            "falloff": {"enabled": falloff_radius is not None,
                        "center": list(center), "radius": falloff_radius,
                        "type": falloff_type, "invert": falloff_invert},
            "total_verts": _counts(mesh)["verts"]}


# ----------------------------------------------------------------------- merge


def _merge(obj: Any, props: dict) -> dict:
    mesh = _mesh(obj)
    mode = str(props.get("mode", "CENTER")).upper()
    if mode not in MERGE_MODES:
        raise CommandError("E_BAD_ARGS",
                           f"merge mode must be one of {list(MERGE_MODES)}, not {mode!r}")
    before = _counts(mesh)
    if mode == "DISTANCE":
        distance = props.get("distance", 0.0001)
        if isinstance(distance, bool) or not isinstance(distance, (int, float)) or distance <= 0:
            raise CommandError("E_BAD_ARGS", "merge distance must be a positive number")
        with _bmesh(obj) as bm:
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=float(distance))
        return {"object": _mesh_name(obj), "mode": mode, "distance": float(distance),
                "before": before, "after": _counts(obj.data)}

    picked = props.get("verts")
    if picked is None:
        if getattr(mesh, "is_editmode", False):
            bm = bmesh.from_edit_mesh(mesh)
            bm.verts.ensure_lookup_table()
            indices = [index for index, vertex in enumerate(bm.verts)
                       if getattr(vertex, "select", False)]
        else:
            indices = [index for index, vertex in enumerate(mesh.vertices)
                       if getattr(vertex, "select", False)]
        if not indices:
            raise CommandError(
                "E_BAD_ARGS",
                "merge needs verts=[...] or vertices selected in the mesh; "
                "merge welds elements and is not the same as delete")
    else:
        indices = _indices(picked, before["verts"], "verts")
    merge_target = None
    with _bmesh(obj) as bm:
        verts = [bm.verts[index] for index in indices]
        if mode == "CENTER":
            center = tuple(sum(_co(vert)[axis] for vert in verts) / len(verts)
                           for axis in range(3))
            bmesh.ops.pointmerge(bm, verts=verts, merge_co=center)
            merge_target = center
        elif mode == "CURSOR":
            cursor = Vector(bpy.context.scene.cursor.location)
            merge_target = tuple(obj.matrix_world.inverted() @ cursor)
            bmesh.ops.pointmerge(bm, verts=verts, merge_co=merge_target)
        else:  # COLLAPSE
            wanted = set(indices)
            edges = [edge for edge in bm.edges
                     if set(_edge_verts(bm, edge)) <= wanted]
            if not edges:
                raise CommandError(
                    "E_BAD_ARGS",
                    "collapse needs edges whose both vertices are in verts")
            bmesh.ops.collapse(bm, edges=edges, uvs=False)
    return {"object": _mesh_name(obj), "mode": mode, "marked": len(indices),
            "merge_target": list(merge_target) if merge_target is not None else None,
            "before": before, "after": _counts(obj.data)}


# ------------------------------------------------------------------ topology


class Topology:
    """One adjacency graph per query call (built with foreach_get when present)."""

    def __init__(self, mesh: Any):
        self.mesh = mesh
        self.vertex_count = len(mesh.vertices)
        self.edge_count = len(mesh.edges)
        self.face_count = len(mesh.polygons)
        self.edge_verts = self._read_edges(mesh)
        self.face_verts = self._read_faces(mesh)
        self.v_edges: list[list[int]] = [[] for _ in range(self.vertex_count)]
        self.lookup: dict[tuple[int, int], int] = {}
        for index, (a, b) in enumerate(self.edge_verts):
            self.v_edges[a].append(index)
            self.v_edges[b].append(index)
            self.lookup[(a, b) if a < b else (b, a)] = index
        self.edge_faces: list[list[int]] = [[] for _ in range(self.edge_count)]
        self.face_edges: list[list[int]] = []
        self.v_faces: list[list[int]] = [[] for _ in range(self.vertex_count)]
        for face_index, verts in enumerate(self.face_verts):
            keys = []
            count = len(verts)
            for position in range(count):
                a = verts[position]
                b = verts[(position + 1) % count]
                edge_index = self.lookup.get((a, b) if a < b else (b, a))
                if edge_index is None:
                    continue
                keys.append(edge_index)
                self.edge_faces[edge_index].append(face_index)
            self.face_edges.append(keys)
            for vertex in verts:
                self.v_faces[vertex].append(face_index)

    @staticmethod
    def _read_edges(mesh: Any) -> list[tuple[int, int]]:
        total = len(mesh.edges)
        try:
            raw = [0] * (total * 2)
            mesh.edges.foreach_get("vertices", raw)
            return [(int(raw[index * 2]), int(raw[index * 2 + 1]))
                    for index in range(total)]
        except (AttributeError, TypeError):
            return [tuple(int(item) for item in edge.vertices) for edge in mesh.edges]

    @staticmethod
    def _read_faces(mesh: Any) -> list[list[int]]:
        total = len(mesh.polygons)
        try:
            starts = [0] * total
            lengths = [0] * total
            mesh.polygons.foreach_get("loop_start", starts)
            mesh.polygons.foreach_get("loop_total", lengths)
            loops = [0] * len(mesh.loops)
            mesh.loops.foreach_get("vertex_index", loops)
            return [[int(item) for item in loops[starts[index]:starts[index] + lengths[index]]]
                    for index in range(total)]
        except (AttributeError, TypeError):
            return [[int(item) for item in polygon.vertices] for polygon in mesh.polygons]


def _edge_loop(topology: Topology, start: int) -> list[int]:
    """Follow the straight continuation through valence-four vertices."""
    loop = [start]
    seen = {start}
    for first_vertex in topology.edge_verts[start]:
        current_edge = start
        current_vertex = first_vertex
        for _ in range(topology.edge_count + 1):
            candidates = [edge for edge in topology.v_edges[current_vertex]
                          if edge != current_edge]
            straight = [edge for edge in candidates
                        if not (set(topology.edge_faces[edge])
                                & set(topology.edge_faces[current_edge]))]
            if len(straight) != 1:
                break
            following = straight[0]
            if following in seen:
                break
            loop.append(following)
            seen.add(following)
            a, b = topology.edge_verts[following]
            current_vertex = b if a == current_vertex else a
            current_edge = following
    return loop


def _neighbors(topology: Topology, props: dict) -> dict:
    element = str(props.get("element", "vert")).lower()
    if element == "vert":
        index = _single_index(props.get("index"), topology.vertex_count, "index")
        return {"element": "vert", "index": index,
                "verts": sorted({other for edge in topology.v_edges[index]
                                 for other in topology.edge_verts[edge]
                                 if other != index}),
                "edges": sorted(topology.v_edges[index]),
                "faces": sorted(topology.v_faces[index])}
    if element == "edge":
        index = _single_index(props.get("index"), topology.edge_count, "index")
        a, b = topology.edge_verts[index]
        sharing = {edge for vertex in (a, b) for edge in topology.v_edges[vertex]}
        sharing.discard(index)
        return {"element": "edge", "index": index, "verts": [a, b],
                "edges": sorted(sharing),
                "faces": sorted(topology.edge_faces[index])}
    if element == "face":
        index = _single_index(props.get("index"), topology.face_count, "index")
        sharing = {other for edge in topology.face_edges[index]
                   for other in topology.edge_faces[edge]}
        sharing.discard(index)
        return {"element": "face", "index": index,
                "verts": list(topology.face_verts[index]),
                "edges": list(topology.face_edges[index]),
                "faces": sorted(sharing)}
    raise CommandError("E_BAD_ARGS", "neighbors element must be vert, edge or face")


def _connected(topology: Topology) -> dict:
    seen = [False] * topology.vertex_count
    components = []
    for start in range(topology.vertex_count):
        if seen[start]:
            continue
        stack = [start]
        seen[start] = True
        group = []
        while stack:
            vertex = stack.pop()
            group.append(vertex)
            for edge in topology.v_edges[vertex]:
                a, b = topology.edge_verts[edge]
                other = b if a == vertex else a
                if not seen[other]:
                    seen[other] = True
                    stack.append(other)
        group.sort()
        faces = sorted({face for vertex in group for face in topology.v_faces[vertex]})
        components.append({"verts": group, "faces": faces})
    return {"count": len(components), "components": components}


def _path(topology: Topology, props: dict) -> dict:
    start = _single_index(props.get("from"), topology.vertex_count, "from")
    end = _single_index(props.get("to"), topology.vertex_count, "to")
    if start == end:
        return {"from": start, "to": end, "verts": [start], "edges": [], "length": 0}
    previous: dict[int, int] = {start: -1}
    queue = [start]
    head = 0
    while head < len(queue):
        vertex = queue[head]
        head += 1
        for edge in topology.v_edges[vertex]:
            a, b = topology.edge_verts[edge]
            other = b if a == vertex else a
            if other not in previous:
                previous[other] = vertex
                queue.append(other)
            if other == end:
                head = len(queue)
                break
        if end in previous:
            break
    if end not in previous:
        raise CommandError("E_NOT_FOUND",
                           f"no edge path between vertices {start} and {end}")
    verts = [end]
    while verts[-1] != start:
        verts.append(previous[verts[-1]])
    verts.reverse()
    edges = []
    for index in range(len(verts) - 1):
        a, b = verts[index], verts[index + 1]
        edge_index = topology.lookup.get((a, b) if a < b else (b, a))
        if edge_index is not None:
            edges.append(edge_index)
    return {"from": start, "to": end, "verts": verts, "edges": edges,
            "length": len(edges)}


def _face_geometry(mesh: Any, index: int) -> dict:
    polygon = mesh.polygons[index]
    verts = [_co(mesh.vertices[int(vertex)]) for vertex in polygon.vertices]
    center = getattr(polygon, "center", None)
    normal = getattr(polygon, "normal", None)
    area = getattr(polygon, "area", None)
    if center is None or normal is None or area is None:
        count = len(verts)
        cx = sum(vertex[0] for vertex in verts) / count
        cy = sum(vertex[1] for vertex in verts) / count
        cz = sum(vertex[2] for vertex in verts) / count
        nx = ny = nz = 0.0
        for position in range(count):
            a = verts[position]
            b = verts[(position + 1) % count]
            nx += (a[1] - b[1]) * (a[2] + b[2])
            ny += (a[2] - b[2]) * (a[0] + b[0])
            nz += (a[0] - b[0]) * (a[1] + b[1])
        length = math.sqrt(nx * nx + ny * ny + nz * nz)
        if length > 1e-12:
            nx, ny, nz = nx / length, ny / length, nz / length
            area = length / 2.0
        else:
            area = 0.0
        center = (cx, cy, cz)
        normal = (nx, ny, nz)
    return {"index": index, "vertices": [int(vertex) for vertex in polygon.vertices],
            "center": [round(float(item), 6) for item in center],
            "normal": [round(float(item), 6) for item in normal],
            "area": round(float(area), 9)}


def _edge_geometry(mesh: Any, index: int) -> dict:
    edge = mesh.edges[index]
    a = _co(mesh.vertices[int(edge.vertices[0])])
    b = _co(mesh.vertices[int(edge.vertices[1])])
    length = math.sqrt(sum((b[axis] - a[axis]) ** 2 for axis in range(3)))
    return {"index": index, "vertices": [int(edge.vertices[0]), int(edge.vertices[1])],
            "length": round(length, 9)}


def vertex_query(obj: Any, props: dict, limit: int = 200, offset: int = 0) -> dict:
    """Page original or evaluated vertex coordinates with an optional axis filter."""
    source = str(props.get("source", "ORIGINAL")).upper()
    space = str(props.get("space", "LOCAL")).upper()
    if source not in ("ORIGINAL", "EVALUATED"):
        raise CommandError("E_BAD_ARGS", "source must be ORIGINAL or EVALUATED")
    if space not in ("LOCAL", "WORLD"):
        raise CommandError("E_BAD_ARGS", "space must be LOCAL or WORLD")
    axis = props.get("axis")
    if axis is not None:
        axis = str(axis).upper()
        if axis not in ("X", "Y", "Z"):
            raise CommandError("E_BAD_ARGS", "axis must be X, Y or Z")
    low, high = props.get("min"), props.get("max")
    for key, value in (("min", low), ("max", high)):
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise CommandError("E_BAD_ARGS", f"{key} must be a finite number")
            if not math.isfinite(float(value)):
                raise CommandError("E_BAD_ARGS", f"{key} must be a finite number")
    if (low is not None or high is not None) and axis is None:
        raise CommandError("E_BAD_ARGS", "axis is required with min or max")
    if low is not None and high is not None and float(low) > float(high):
        raise CommandError("E_BAD_ARGS", "min must not exceed max")

    edit_mode = getattr(_mesh(obj), "is_editmode", False)
    if edit_mode and source == "EVALUATED":
        raise CommandError("E_CONFLICT",
                           "leave edit mode before reading evaluated vertices")
    mesh_obj = obj
    if source == "EVALUATED":
        mesh_obj = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = getattr(mesh_obj, "data", None)
    if edit_mode:
        bm = bmesh.from_edit_mesh(mesh)
        bm.verts.ensure_lookup_table()
        vertices = list(bm.verts)
    else:
        vertices = getattr(mesh, "vertices", None)
    if vertices is None:
        raise CommandError("E_BAD_ARGS", f"{_mesh_name(obj)!r} has no mesh vertices")
    matrix = mesh_obj.matrix_world
    axis_index = ("X", "Y", "Z").index(axis) if axis else None
    items = []
    total = 0
    end = offset + limit
    filtered = low is not None or high is not None
    if not filtered:
        total = len(vertices)
    indices = range(len(vertices)) if filtered else range(offset, min(end, total))
    for index in indices:
        vertex = vertices[index]
        coordinate = [float(value) for value in vertex.co]
        if space == "WORLD":
            coordinate = [float(value) for value in matrix @ Vector(coordinate)]
        if axis_index is not None:
            value = coordinate[axis_index]
            if low is not None and value < float(low):
                continue
            if high is not None and value > float(high):
                continue
        if not filtered or offset <= total < end:
            items.append({"index": index, "co": coordinate})
        if filtered:
            total += 1
    return {"name": _mesh_name(obj), "what": "vertices", "source": source,
            "index_source": source, "editable": source == "ORIGINAL",
            "space": space, "axis": axis, "min": low, "max": high,
            "total": total, "offset": offset, "items": items}


def _mesh_quality(mesh: Any, topology: Topology, props: dict) -> dict:
    area_epsilon = props.get("area_epsilon", 1e-12)
    if isinstance(area_epsilon, bool) or not isinstance(area_epsilon, (int, float)):
        raise CommandError("E_BAD_ARGS", "area_epsilon must be a finite number >= 0")
    area_epsilon = float(area_epsilon)
    if not math.isfinite(area_epsilon) or area_epsilon < 0:
        raise CommandError("E_BAD_ARGS", "area_epsilon must be a finite number >= 0")
    sample_limit = props.get("sample_limit", 20)
    if (isinstance(sample_limit, bool) or not isinstance(sample_limit, int)
            or not 0 <= sample_limit <= 100):
        raise CommandError("E_BAD_ARGS", "sample_limit must be an integer within 0..100")

    edge_faces = [len(faces) for faces in topology.edge_faces]
    counts = {
        "boundary_edges": sum(count == 1 for count in edge_faces),
        "non_manifold_edges": sum(count > 2 for count in edge_faces),
        "loose_edges": sum(count == 0 for count in edge_faces),
        "isolated_vertices": sum(not edges for edges in topology.v_edges),
    }
    samples = {
        "boundary_edges": [i for i, count in enumerate(edge_faces) if count == 1],
        "non_manifold_edges": [i for i, count in enumerate(edge_faces) if count > 2],
        "loose_edges": [i for i, count in enumerate(edge_faces) if count == 0],
        "isolated_vertices": [i for i, edges in enumerate(topology.v_edges) if not edges],
    }
    zero_area_faces = []
    for index, polygon in enumerate(mesh.polygons):
        if hasattr(polygon, "area"):
            if not math.isfinite(polygon.area) or polygon.area <= area_epsilon:
                zero_area_faces.append(index)
            continue
        points = [_co(mesh.vertices[int(vertex)]) for vertex in polygon.vertices]
        if len(points) < 3:
            area = 0.0
        else:
            normal = [0.0, 0.0, 0.0]
            for position, point in enumerate(points):
                following = points[(position + 1) % len(points)]
                normal[0] += (point[1] - following[1]) * (point[2] + following[2])
                normal[1] += (point[2] - following[2]) * (point[0] + following[0])
                normal[2] += (point[0] - following[0]) * (point[1] + following[1])
            area = math.sqrt(sum(value * value for value in normal)) * 0.5
        if not math.isfinite(area) or area <= area_epsilon:
            zero_area_faces.append(index)
    counts["zero_area_faces"] = len(zero_area_faces)
    samples["zero_area_faces"] = zero_area_faces
    return {
        "counts": {"vertices": len(mesh.vertices), "edges": len(mesh.edges),
                   "faces": len(mesh.polygons)},
        **{name: {"count": count, "samples": samples[name][:sample_limit],
                  "truncated": count > sample_limit}
           for name, count in counts.items()},
        "area_epsilon": area_epsilon,
        "area_space": "LOCAL",
    }


def _uv_loop_indices(polygon: Any) -> list[int]:
    indices = getattr(polygon, "loop_indices", None)
    if indices is not None:
        return [int(index) for index in indices]
    start = int(getattr(polygon, "loop_start", 0))
    total = int(getattr(polygon, "loop_total", len(polygon.vertices)))
    return list(range(start, start + total))


def _uv_polygon_points(mesh: Any, polygon: Any, uv_data: Any,
                       flat_uv: list[float] | None = None) -> list[tuple[float, float]]:
    indices = _uv_loop_indices(polygon)
    if flat_uv is not None:
        return [(flat_uv[index * 2], flat_uv[index * 2 + 1]) for index in indices]
    points = []
    for loop_index in indices:
        uv = uv_data[loop_index].uv
        points.append((float(uv[0]), float(uv[1])))
    return points


def _uv_triangles(points: list[tuple[float, float]]) -> list:
    triangles = []
    if len(points) < 3:
        return triangles
    first = points[0]
    for index in range(1, len(points) - 1):
        triangles.append((first, points[index], points[index + 1]))
    return triangles


def _uv_triangle_area(triangle: Any) -> float:
    (ax, ay), (bx, by), (cx, cy) = triangle
    return abs((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)) * 0.5


def _polygon_area_3d(mesh: Any, polygon: Any) -> float:
    if hasattr(polygon, "area"):
        try:
            value = float(polygon.area)
            if math.isfinite(value):
                return value
        except (TypeError, ValueError):
            pass
    points = [_co(mesh.vertices[int(vertex)]) for vertex in polygon.vertices]
    if len(points) < 3:
        return 0.0
    normal = [0.0, 0.0, 0.0]
    for position, point in enumerate(points):
        following = points[(position + 1) % len(points)]
        normal[0] += (point[1] - following[1]) * (point[2] + following[2])
        normal[1] += (point[2] - following[2]) * (point[0] + following[0])
        normal[2] += (point[0] - following[0]) * (point[1] + following[1])
    return math.sqrt(sum(value * value for value in normal)) * 0.5


def _triangles_separated(first: Any, second: Any) -> bool:
    """2D SAT with a small tolerance so shared edges do not count as overlap."""
    for triangle in (first, second):
        for index in range(3):
            x1, y1 = triangle[index]
            x2, y2 = triangle[(index + 1) % 3]
            ax, ay = y2 - y1, x1 - x2
            if ax == 0.0 and ay == 0.0:
                continue
            first_proj = [p[0] * ax + p[1] * ay for p in first]
            second_proj = [p[0] * ax + p[1] * ay for p in second]
            if max(first_proj) <= min(second_proj) + 1e-9 or max(second_proj) <= min(first_proj) + 1e-9:
                return True
    return False


def _uv_quality(mesh: Any, props: dict) -> dict:
    layers = getattr(mesh, "uv_layers", None)
    if layers is None or len(layers) == 0:
        raise CommandError("E_BAD_ARGS", "mesh has no UV layer")
    layer_name = props.get("uv_layer")
    if layer_name is not None:
        if not isinstance(layer_name, str) or not layer_name:
            raise CommandError("E_BAD_ARGS", "uv_layer must be a non-empty string")
        layer = layers.get(layer_name) if hasattr(layers, "get") else None
        if layer is None:
            raise CommandError("E_NOT_FOUND", f"no UV layer named {layer_name!r}")
    else:
        layer = getattr(layers, "active", None) or layers[0]
    resolution = props.get("resolution", 1024)
    if isinstance(resolution, bool) or not isinstance(resolution, (int, float)):
        raise CommandError("E_BAD_ARGS", "resolution must be a positive number")
    if not math.isfinite(float(resolution)) or float(resolution) <= 0:
        raise CommandError("E_BAD_ARGS", "resolution must be a positive number")
    resolution = float(resolution)
    sample_limit = props.get("sample_limit", 20)
    if (isinstance(sample_limit, bool) or not isinstance(sample_limit, int)
            or not 0 <= sample_limit <= 100):
        raise CommandError("E_BAD_ARGS", "sample_limit must be an integer within 0..100")
    uv_data = layer.data
    flat_uv = None
    if hasattr(uv_data, "foreach_get"):
        try:
            flat_uv = [0.0] * (len(uv_data) * 2)
            uv_data.foreach_get("uv", flat_uv)
        except (TypeError, ValueError, AttributeError):
            flat_uv = None
    polygons = list(mesh.polygons)
    parent = list(range(len(polygons)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    vertex_owner: dict[tuple[int, float, float], int] = {}
    uv_area = 0.0
    densities: list[float] = []
    triangles: list = []
    for face_index, polygon in enumerate(polygons):
        points = _uv_polygon_points(mesh, polygon, uv_data, flat_uv)
        for vertex_index, point in zip(polygon.vertices, points):
            key = (int(vertex_index), round(point[0], 6), round(point[1], 6))
            owner = vertex_owner.get(key)
            if owner is None:
                vertex_owner[key] = face_index
            else:
                union(owner, face_index)
        face_triangles = _uv_triangles(points)
        face_uv_area = sum(_uv_triangle_area(triangle) for triangle in face_triangles)
        uv_area += face_uv_area
        area_3d = _polygon_area_3d(mesh, polygon)
        if area_3d > 1e-12 and face_uv_area > 0.0:
            densities.append(math.sqrt(face_uv_area / area_3d) * resolution)
        for triangle in face_triangles:
            triangles.append((face_index, triangle))
    islands = len({find(index) for index in range(len(polygons))})

    bounds = []
    for _face, triangle in triangles:
        xs = [point[0] for point in triangle]
        ys = [point[1] for point in triangle]
        bounds.append((min(xs), max(xs), min(ys), max(ys)))
    if bounds:
        average_box = sum((box[1] - box[0]) * (box[3] - box[2]) for box in bounds) / len(bounds)
        cell_size = max(1e-5, math.sqrt(max(average_box, 1e-12) * 4.0))
    else:
        cell_size = 0.125
    cells: dict[tuple[int, int], list[int]] = {}
    for triangle_index, (min_x, max_x, min_y, max_y) in enumerate(bounds):
        for cell_x in range(math.floor(min_x / cell_size), math.floor(max_x / cell_size) + 1):
            for cell_y in range(math.floor(min_y / cell_size), math.floor(max_y / cell_size) + 1):
                cells.setdefault((cell_x, cell_y), []).append(triangle_index)
    pairs: set[tuple[int, int]] = set()
    for members in cells.values():
        if len(members) < 2:
            continue
        for left in range(len(members)):
            first = members[left]
            face_a, tri_a = triangles[first]
            for right in range(left + 1, len(members)):
                second = members[right]
                face_b, tri_b = triangles[second]
                if face_a == face_b:
                    continue
                a = bounds[first]
                b = bounds[second]
                if a[1] < b[0] - 1e-9 or b[1] < a[0] - 1e-9 or a[3] < b[2] - 1e-9 or b[3] < a[2] - 1e-9:
                    continue
                if _triangles_separated(tri_a, tri_b):
                    continue
                pairs.add((min(face_a, face_b), max(face_a, face_b)))
    overlap_faces = {face for pair in pairs for face in pair}
    density_summary = None
    if densities:
        density_summary = {"min": min(densities), "max": max(densities),
                           "mean": sum(densities) / len(densities)}
    return {
        "uv_layer": layer.name,
        "resolution": resolution,
        "polygons": len(polygons),
        "islands": islands,
        "uv_area": round(uv_area, 9),
        "texel_density": density_summary,
        "overlaps": {
            "face_pairs": len(pairs),
            "faces": len(overlap_faces),
            "samples": [list(pair) for pair in sorted(pairs)[:sample_limit]],
            "truncated": len(pairs) > sample_limit,
        },
    }


def element_geometry(obj: Any, what: str, limit: int = 200, offset: int = 0) -> dict:
    _mesh(obj)
    names = ["faces", "edges"] if what == "both" else [what]
    if any(name not in ("faces", "edges") for name in names):
        raise CommandError("E_BAD_ARGS", f"unsupported geometry query {what!r}")
    with mesh_util.read_mesh(obj) as mesh:
        collections = {"faces": mesh.polygons, "edges": mesh.edges}
        total = sum(len(collections[name]) for name in names)
        result = {"name": _mesh_name(obj), "what": what, "total": total,
                  "offset": offset}
        remaining = max(0, int(limit))
        # One cursor over faces-then-edges. Resetting it to 0 at the section
        # boundary restarted the edge page and re-served elements the caller had
        # already read; a cursor past the end must yield empty pages.
        cursor = int(offset)
        for name in names:
            collection = collections[name]
            items = []
            start = max(0, cursor)
            if remaining > 0 and start < len(collection):
                end = min(start + remaining, len(collection))
                for index in range(start, end):
                    if name == "faces":
                        items.append(_face_geometry(mesh, index))
                    else:
                        items.append(_edge_geometry(mesh, index))
                remaining -= end - start
            result[name] = items
            cursor -= len(collection)
        return result


def query(obj: Any, what: str, props: dict, cache: dict | None = None) -> dict:
    mesh = _mesh(obj)
    edit_mode = getattr(mesh, "is_editmode", False)
    if what == "uv_quality":
        with mesh_util.read_mesh(obj) as read:
            return {"name": _mesh_name(obj), "what": what, **_uv_quality(read, props)}
    source = "ORIGINAL"
    if what == "mesh_quality":
        source = str(props.get("source", "ORIGINAL")).upper()
        if source not in ("ORIGINAL", "EVALUATED"):
            raise CommandError("E_BAD_ARGS", "source must be ORIGINAL or EVALUATED")
        if source == "EVALUATED" and edit_mode:
            raise CommandError("E_CONFLICT",
                               "leave edit mode before measuring evaluated quality")
    if source == "EVALUATED":
        evaluated = _mesh(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        read_ctx = contextlib.nullcontext(evaluated)
    else:
        read_ctx = mesh_util.read_mesh(obj)
    with read_ctx as read:
        # Keep at most one graph, including for linked duplicates. Never retain
        # Blender data across commands, where a user may have changed the mesh.
        # Edit-mode snapshots are temporary, so they are never cached.
        topology = None if edit_mode else (cache.get("topology") if cache is not None else None)
        if topology is None or topology.mesh != read:
            topology = Topology(read)
            if cache is not None and not edit_mode:
                cache["topology"] = topology
        if what == "neighbors":
            return _neighbors(topology, props)
        if what == "loops":
            edge = _single_index(props.get("edge"), topology.edge_count, "edge")
            loop = _edge_loop(topology, edge)
            verts = list(dict.fromkeys(v for edge in loop for v in topology.edge_verts[edge]))
            return {"edge": edge, "loop": loop, "edges": loop, "verts": verts,
                    "length": len(loop)}
        if what == "connected":
            return _connected(topology)
        if what == "path":
            return _path(topology, props)
        if what == "mesh_quality":
            return {"name": _mesh_name(obj), "what": what, "source": source,
                    "index_source": source, "editable": source == "ORIGINAL",
                    **_mesh_quality(read, topology, props)}
    raise CommandError("E_BAD_ARGS", f"unsupported topology query {what!r}")


def selected_indices(obj: Any, kind: str) -> list[int]:
    """Indices of selected elements (verts/edges/faces) in the current mode."""
    mesh = getattr(obj, "data", None)
    if mesh is None:
        return []
    if getattr(mesh, "is_editmode", False):
        bm = bmesh.from_edit_mesh(mesh)
        items = getattr(bm, kind)
        return [index for index, item in enumerate(items)
                if getattr(item, "select", False)]
    attr = {"verts": "vertices", "edges": "edges", "faces": "polygons"}[kind]
    items = getattr(mesh, attr, [])
    return [index for index, item in enumerate(items)
            if getattr(item, "select", False)]


def selection_query(obj: Any) -> dict:
    """Read-only: current mode plus selected element indices and counts."""
    mesh = _mesh(obj)
    mode = str(getattr(obj, "mode", "OBJECT"))
    if mode == "OBJECT" and getattr(mesh, "is_editmode", False):
        mode = str(getattr(bpy.context, "mode", "EDIT_MESH")) or "EDIT_MESH"
    if getattr(mesh, "is_editmode", False):
        bm = bmesh.from_edit_mesh(mesh)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        lists = (("verts", list(bm.verts)), ("edges", list(bm.edges)),
                 ("faces", list(bm.faces)))
    else:
        lists = (("verts", list(mesh.vertices)), ("edges", list(mesh.edges)),
                 ("faces", list(mesh.polygons)))
    selected = {}
    total = {}
    for name, items in lists:
        picked = [index for index, item in enumerate(items)
                  if getattr(item, "select", False)]
        selected[name] = picked
        total[name] = len(items)
    return {"object": _mesh_name(obj), "mode": mode,
            "selected": selected,
            "counts": {name: len(picked) for name, picked in selected.items()},
            "total": total,
            "selected_verts": len(selected["verts"]),
            "selected_edges": len(selected["edges"]),
            "selected_faces": len(selected["faces"])}


# --------------------------------------------------------------------- install


MAX_SKIN_RADIUS = 1000.0


def _skin_radius(value: Any) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise CommandError("E_BAD_ARGS", "radius must be two numbers (x, y)")
    values: list[float] = []
    for index, item in enumerate(value):
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise CommandError("E_BAD_ARGS", f"radius[{index}] must be a number")
        number = float(item)
        if not math.isfinite(number) or number <= 0.0:
            raise CommandError("E_BAD_ARGS", f"radius[{index}] must be > 0, got {number:g}")
        if number > MAX_SKIN_RADIUS:
            raise CommandError(
                "E_BAD_ARGS",
                f"radius[{index}] must be <= {MAX_SKIN_RADIUS:g}, got {number:g}")
        values.append(number)
    return values


def _set_skin_vertex(obj: Any, props: dict) -> dict:
    """Write the per-vertex skin radius used by the SKIN modifier.

    The skin layer only exists once a SKIN modifier has been added; this verb
    refuses before that instead of silently creating an orphan layer.
    """
    mesh = _mesh(obj)
    layers = getattr(mesh, "skin_vertices", None)
    if not layers:
        raise CommandError("E_CONFLICT",
                           "skin data is not enabled; add a SKIN modifier first")
    layer = layers[0]
    radius = _skin_radius(props.get("radius"))
    total = _counts(mesh)["verts"]
    picked = props.get("verts")
    if picked is None:
        indices = selected_indices(obj, "verts")
        if not indices:
            indices = list(range(total))
    else:
        indices = _indices(picked, total, "verts", allow_empty=False)
    if not indices:
        raise CommandError("E_BAD_ARGS", "mesh has no vertices to skin")
    data = getattr(layer, "data", None)
    if data is None or len(data) != total:
        count = 0 if data is None else len(data)
        raise CommandError("E_CONFLICT",
                           f"skin layer has {count} entries for {total} vertices")
    for index in indices:
        data[index].radius = (radius[0], radius[1])
    mesh.update()
    return {"object": _mesh_name(obj), "skin_layer": getattr(layer, "name", None),
            "vertices": len(indices), "radius": radius,
            "total_verts": total}


# ------------------------------------------------------------------------ rip


def _rip(obj: Any, props: dict) -> dict:
    """Rip: split along the selected edges so each side owns its seam vertices."""
    mesh = _mesh(obj)
    before = _counts(mesh)
    with _bmesh(obj) as bm:
        edge_value = props.get("edges")
        vert_value = props.get("verts")
        if (edge_value is None and vert_value is None
                and getattr(mesh, "is_editmode", False)):
            edge_value = _selected_bm(bm, "edges") or None
            if edge_value is None:
                vert_value = _selected_bm(bm, "verts") or None
        if edge_value is None and vert_value is None:
            raise CommandError(
                "E_BAD_ARGS",
                "rip needs edges or verts (a rip selection), or selected edges in edit mode")
        picked: set[int] = set()
        if edge_value is not None:
            picked.update(_indices(edge_value, len(bm.edges), "edges", allow_empty=True))
        if vert_value is not None:
            vert_ids = set(_indices(vert_value, len(bm.verts), "verts"))
            for index, edge in enumerate(bm.edges):
                first, second = _edge_verts(bm, edge)
                if first in vert_ids or second in vert_ids:
                    picked.add(index)
        if not picked:
            raise CommandError("E_BAD_ARGS", "rip selection resolved to no edges")
        bm.edges.ensure_lookup_table()
        edges = [bm.edges[index] for index in sorted(picked)]
        bmesh.ops.split_edges(bm, edges=edges)
    after = _counts(obj.data)
    result = {"object": _mesh_name(obj), "edges": len(edges),
              "before": before, "after": after}
    if after["verts"] == before["verts"]:
        # BM_mesh_edgesplit groups a vertex's faces by the edges that are NOT
        # marked; one lone edge leaves a single group, so nothing splits.
        result["split"] = False
        result["warning"] = ("split_edges created no new vertices: a lone edge "
                             "cannot be ripped on real Blender — pass a connected "
                             "edge seam (two or more adjacent edges) or use verts")
    else:
        result["split"] = True
    return result


# ----------------------------------------------------------------------- spin

SPIN_AXES = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}


def _spin_vec3(value: Any, name: str) -> tuple[float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise CommandError("E_BAD_ARGS", f"{name} must be three numbers")
    numbers: list[float] = []
    for index, item in enumerate(value):
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise CommandError("E_BAD_ARGS", f"{name}[{index}] must be a number")
        number = float(item)
        if not math.isfinite(number):
            raise CommandError("E_BAD_ARGS",
                               f"{name}[{index}] must be finite, got {number!r}")
        numbers.append(number)
    return (numbers[0], numbers[1], numbers[2])


def _spin_axis(value: Any) -> tuple[float, float, float]:
    if value is None:
        return SPIN_AXES["Z"]
    if isinstance(value, str):
        key = value.strip().upper()
        if key not in SPIN_AXES:
            raise CommandError(
                "E_BAD_ARGS",
                f"spin axis must be 'X', 'Y', 'Z' or three numbers, not {value!r}")
        return SPIN_AXES[key]
    axis = _spin_vec3(value, "axis")
    if not any(axis):
        raise CommandError("E_BAD_ARGS", "spin axis must not be the zero vector")
    return axis


def _spin_center(value: Any) -> tuple[float, float, float]:
    if value is None:
        return (0.0, 0.0, 0.0)
    return _spin_vec3(value, "center")


MAX_SPIN_STEPS = 256


def _spin_steps(value: Any) -> int:
    if value is None:
        return 6
    if isinstance(value, bool) or not isinstance(value, int):
        raise CommandError("E_BAD_ARGS", "spin steps must be an integer >= 1")
    if value < 1:
        raise CommandError("E_BAD_ARGS", f"spin steps must be >= 1, got {value}")
    if value > MAX_SPIN_STEPS:
        # Every step copies the profile; unbounded steps would stall the main
        # thread on a big selection.
        raise CommandError("E_BAD_ARGS",
                           f"spin steps must be <= {MAX_SPIN_STEPS}, got {value}")
    return value


def _spin_angle(value: Any) -> float:
    if value is None:
        return 360.0
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CommandError("E_BAD_ARGS", "spin angle must be a number of degrees")
    angle = float(value)
    if not math.isfinite(angle):
        raise CommandError("E_BAD_ARGS", f"spin angle must be finite, got {angle!r}")
    return angle


def _spin_use_duplicate(value: Any) -> bool:
    if value is None:
        return False
    if not isinstance(value, bool):
        raise CommandError("E_BAD_ARGS", "spin use_duplicate must be a boolean")
    return value


def _spin(obj: Any, props: dict) -> dict:
    """Sweep the picked faces around an axis, like Blender's Spin tool.

    angle is in degrees (bmesh.ops.spin wants radians) and steps is the number
    of copies produced: steps=1 rotates one duplicate into place. The fake
    bmesh used by the unit tests only copies the profile faces; real Blender
    also bridges consecutive steps with side faces, so the real-machine smoke
    run is the authority on the resulting face count.
    """
    mesh = _mesh(obj)
    center = _spin_center(props.get("center"))
    axis = _spin_axis(props.get("axis"))
    steps = _spin_steps(props.get("steps"))
    angle = _spin_angle(props.get("angle"))
    duplicate = _spin_use_duplicate(props.get("use_duplicate"))
    before = _counts(mesh)
    if not before["faces"]:
        raise CommandError(
            "E_BAD_ARGS", "spin needs at least one face; the mesh has no faces")
    picked = props.get("faces")
    if picked is None:
        indices = None
    else:
        indices = _indices(picked, before["faces"], "faces")
    with _bmesh(obj) as bm:
        if indices is None:
            indices = _selected_bm(bm, "faces") if getattr(mesh, "is_editmode", False) else []
            if not indices:
                indices = list(range(len(bm.faces)))
        geom = [bm.faces[index] for index in indices]
        bmesh.ops.spin(bm, geom=geom, cent=center, axis=axis,
                       angle=math.radians(angle), steps=steps,
                       use_duplicate=duplicate)
    after = _counts(obj.data)
    return {"object": _mesh_name(obj), "steps": steps, "angle": angle,
            "faces": len(indices), "before": before, "after": after,
            "added": {"verts": after["verts"] - before["verts"],
                      "faces": after["faces"] - before["faces"]}}


# --------------------------------------------------------------- bisect/circle


def _cut_vert_count(result: Any) -> int:
    """Vertices created by bmesh.ops.bisect_plane.

    Real bmesh reports BMVert / BMEdge objects in geom_cut; the fake layer
    reports raw vertex indices, so both shapes are counted.
    """
    total = 0
    for item in (result or {}).get("geom_cut") or []:
        if isinstance(item, int) or isinstance(item, bmesh.types.BMVert):
            total += 1
    return total


def _bisect(obj: Any, props: dict) -> dict:
    """Cut the mesh with a plane, like Blender's Bisect tool.

    bmesh.ops.bisect_plane inserts the cut ring and optionally clears one side.
    The fake bmesh only inserts the cut points (no face splitting, no side
    removal), so the unit tests assert the cut vertices; the real-Blender smoke
    run is the authority on split faces and cleared sides.
    """
    mesh = _mesh(obj)
    plane_co = props.get("plane_co")
    plane_no = props.get("plane_no")
    if plane_co is None or plane_no is None:
        raise CommandError("E_BAD_ARGS", "bisect needs plane_co and plane_no")
    point = _vec3_value(plane_co, "plane_co")
    normal = _vec3_value(plane_no, "plane_no")
    if math.sqrt(sum(axis * axis for axis in normal)) <= 1e-12:
        raise CommandError("E_BAD_ARGS", "plane_no must not be a zero vector")
    clear_inner = _bool_value(props.get("clear_inner"), "clear_inner")
    clear_outer = _bool_value(props.get("clear_outer"), "clear_outer")
    if clear_inner and clear_outer:
        raise CommandError(
            "E_BAD_ARGS",
            "clear_inner and clear_outer cannot both be true (that removes the whole mesh)")
    before = _counts(mesh)
    with _bmesh(obj) as bm:
        geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
        result = bmesh.ops.bisect_plane(
            bm, geom=geom, plane_co=point, plane_no=normal,
            clear_inner=clear_inner, clear_outer=clear_outer) or {}
        cut_verts = _cut_vert_count(result)
    return {"object": _mesh_name(obj), "plane_co": list(point),
            "plane_no": list(normal), "before": before,
            "after": _counts(obj.data), "cut_verts": cut_verts}


def _free_cut(obj: Any, props: dict) -> dict:
    """Split one face from boundary vertex to boundary vertex via a polyline."""
    face_index = props.get("face")
    start_index = props.get("start_vert")
    end_index = props.get("end_vert")
    raw_points = props.get("points")
    for name, value in (("face", face_index), ("start_vert", start_index),
                        ("end_vert", end_index)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise CommandError("E_BAD_ARGS", f"{name} must be a non-negative vertex/face index")
    if start_index == end_index:
        raise CommandError("E_BAD_ARGS", "start_vert and end_vert must differ")
    if not isinstance(raw_points, list) or len(raw_points) > 128:
        raise CommandError("E_BAD_ARGS", "points must contain 1..128 local XYZ bend points")
    if not raw_points:
        raise CommandError("E_BAD_ARGS", "free_cut needs at least one bend point")
    points = []
    for position, raw in enumerate(raw_points):
        if (not isinstance(raw, (list, tuple)) or len(raw) != 3
                or any(isinstance(value, bool) or not isinstance(value, (int, float))
                       or not math.isfinite(value) for value in raw)):
            raise CommandError("E_BAD_ARGS", f"points[{position}] must be three finite numbers")
        points.append(Vector(raw))

    before = _counts(_mesh(obj))
    with _bmesh(obj) as bm:
        bm.verts.index_update()
        if face_index >= len(bm.faces):
            raise CommandError("E_BAD_ARGS", f"face {face_index} is out of range")
        if start_index >= len(bm.verts) or end_index >= len(bm.verts):
            raise CommandError("E_BAD_ARGS", "endpoint vertex index is out of range")
        face = bm.faces[face_index]
        start, end = bm.verts[start_index], bm.verts[end_index]
        if start not in face.verts or end not in face.verts:
            raise CommandError("E_BAD_ARGS", "both endpoints must be vertices of the selected face")
        if len(face.verts) < 3 or face.normal.length_squared <= 1e-20:
            raise CommandError("E_BAD_ARGS", "selected face must have a valid plane")
        origin = face.verts[0].co.copy()
        normal = face.normal.normalized()
        scale = max((vertex.co - origin).length for vertex in face.verts)
        tolerance = max(scale, 1.0) * 1e-6
        for vertex in face.verts:
            if abs((vertex.co - origin).dot(normal)) > tolerance:
                raise CommandError("E_BAD_ARGS", "selected face is not planar within tolerance")
        for position, point in enumerate(points):
            if abs((point - origin).dot(normal)) > tolerance:
                raise CommandError("E_BAD_ARGS", f"points[{position}] is outside the face plane")

        tangent = (face.verts[1].co - origin).normalized()
        bitangent = normal.cross(tangent).normalized()
        polygon_2d = [((vertex.co - origin).dot(tangent),
                       (vertex.co - origin).dot(bitangent)) for vertex in face.verts]
        projected = [((point - origin).dot(tangent),
                      (point - origin).dot(bitangent)) for point in points]

        def inside(point):
            x, y = point
            contained = False
            for index, (x1, y1) in enumerate(polygon_2d):
                x2, y2 = polygon_2d[(index + 1) % len(polygon_2d)]
                if (y1 > y) != (y2 > y):
                    crossing = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                    if x < crossing:
                        contained = not contained
            return contained

        for position, point_2d in enumerate(projected):
            if not inside(point_2d):
                raise CommandError(
                    "E_BAD_ARGS", f"points[{position}] must lie strictly inside the selected face")

        path_2d = [((start.co - origin).dot(tangent),
                    (start.co - origin).dot(bitangent)), *projected,
                   ((end.co - origin).dot(tangent),
                    (end.co - origin).dot(bitangent))]
        def cross2(first, second):
            return first[0] * second[1] - first[1] * second[0]

        for segment_index, (first, second) in enumerate(zip(path_2d, path_2d[1:])):
            direction = (second[0] - first[0], second[1] - first[1])
            if direction[0] * direction[0] + direction[1] * direction[1] <= tolerance * tolerance:
                raise CommandError("E_BAD_ARGS", f"polyline segment {segment_index} is too short")
            cuts = [0.0, 1.0]
            for edge_index, edge_start in enumerate(polygon_2d):
                edge_end = polygon_2d[(edge_index + 1) % len(polygon_2d)]
                edge_direction = (edge_end[0] - edge_start[0],
                                  edge_end[1] - edge_start[1])
                denominator = (direction[0] * edge_direction[1]
                               - direction[1] * edge_direction[0])
                if abs(denominator) <= 1e-12:
                    continue
                delta = (edge_start[0] - first[0], edge_start[1] - first[1])
                t = (delta[0] * edge_direction[1]
                     - delta[1] * edge_direction[0]) / denominator
                u = (delta[0] * direction[1] - delta[1] * direction[0]) / denominator
                if 0.0 < t < 1.0 and 0.0 <= u <= 1.0:
                    cuts.append(t)
            cuts = sorted(set(cuts))
            for left, right in zip(cuts, cuts[1:]):
                t = (left + right) * 0.5
                point = (first[0] + direction[0] * t,
                         first[1] + direction[1] * t)
                if not inside(point):
                    raise CommandError(
                        "E_BAD_ARGS",
                        f"polyline segment {segment_index} leaves the selected face")

        for first_index in range(len(path_2d) - 1):
            a, b = path_2d[first_index:first_index + 2]
            ab = (b[0] - a[0], b[1] - a[1])
            for second_index in range(first_index + 2, len(path_2d) - 1):
                c, d = path_2d[second_index:second_index + 2]
                cd = (d[0] - c[0], d[1] - c[1])
                ac = (c[0] - a[0], c[1] - a[1])
                denominator = cross2(ab, cd)
                if abs(denominator) <= 1e-12:
                    continue
                t = cross2(ac, cd) / denominator
                u = cross2(ac, ab) / denominator
                if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
                    raise CommandError("E_BAD_ARGS", "polyline must not self-intersect")

        try:
            bmesh.utils.face_split(face, start, end, coords=points, use_exist=False)
        except (ValueError, RuntimeError) as exc:
            raise CommandError("E_BAD_ARGS", f"polyline cannot split this face: {exc}") from exc
        if len(bm.faces) != before["faces"] + 1:
            raise CommandError("E_INTERNAL", "polyline cut did not create exactly two face regions")
        bm.normal_update()
    return {"object": _mesh_name(obj), "face": face_index,
            "start_vert": start_index, "end_vert": end_index,
            "bends": len(points), "before": before,
            "after": _counts(obj.data)}


def _segment_hits_polygon(a: tuple, b: tuple, polygon: list) -> bool:
    """True when the 2D segment a-b touches or crosses the polygon."""
    def cross(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])

    def on_segment(o, p, q):
        return (min(o[0], p[0]) - 1e-9 <= q[0] <= max(o[0], p[0]) + 1e-9
                and min(o[1], p[1]) - 1e-9 <= q[1] <= max(o[1], p[1]) + 1e-9)

    def intersects(p1, p2, p3, p4):
        d1 = cross(p3, p4, p1)
        d2 = cross(p3, p4, p2)
        d3 = cross(p1, p2, p3)
        d4 = cross(p1, p2, p4)
        if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and \
                ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
            return True
        if abs(d1) <= 1e-12 and on_segment(p3, p4, p1):
            return True
        if abs(d2) <= 1e-12 and on_segment(p3, p4, p2):
            return True
        if abs(d3) <= 1e-12 and on_segment(p1, p2, p3):
            return True
        if abs(d4) <= 1e-12 and on_segment(p1, p2, p4):
            return True
        return False

    def inside(point, poly):
        result = False
        count = len(poly)
        for index in range(count):
            x1, y1 = poly[index]
            x2, y2 = poly[(index + 1) % count]
            if (y1 > point[1]) != (y2 > point[1]):
                x = (x2 - x1) * (point[1] - y1) / (y2 - y1) + x1
                if point[0] < x:
                    result = not result
        return result

    if inside(a, polygon) or inside(b, polygon):
        return True
    count = len(polygon)
    for index in range(count):
        if intersects(a, b, polygon[index], polygon[(index + 1) % count]):
            return True
    return False


def _knife(obj: Any, props: dict) -> dict:
    """Cut a planar region along continuous polylines (scripted knife).

    Each polyline is cut only along its segments: the path becomes an edge
    network and the coplanar faces are split with face_split_edgenet. Open
    polylines must start and end on the boundary of the coplanar region.
    """
    mesh = _mesh(obj)
    face_index = props.get("face")
    if isinstance(face_index, bool) or not isinstance(face_index, int) or face_index < 0:
        raise CommandError("E_BAD_ARGS", "face must be a non-negative face index")
    lines = props.get("lines")
    points = props.get("points")
    if lines is None and points is None:
        raise CommandError("E_BAD_ARGS", "knife needs points or lines")
    if lines is not None and points is not None:
        raise CommandError("E_BAD_ARGS", "pass either points or lines, not both")
    if lines is None:
        lines = [points]
    if not isinstance(lines, list) or not lines:
        raise CommandError("E_BAD_ARGS", "lines must be a non-empty list of polylines")
    parsed: list[list[Any]] = []
    for line_index, line in enumerate(lines):
        if not isinstance(line, list) or len(line) < 2:
            raise CommandError("E_BAD_ARGS",
                               f"lines[{line_index}] needs at least two points")
        if len(line) > 128:
            raise CommandError("E_BAD_ARGS", f"lines[{line_index}] has too many points")
        parsed_line = []
        for point_index, raw in enumerate(line):
            if (not isinstance(raw, (list, tuple)) or len(raw) != 3
                    or any(isinstance(value, bool) or not isinstance(value, (int, float))
                           or not math.isfinite(value) for value in raw)):
                raise CommandError(
                    "E_BAD_ARGS",
                    f"lines[{line_index}][{point_index}] must be three finite numbers")
            parsed_line.append(Vector(raw))
        parsed.append(parsed_line)

    before = _counts(mesh)
    cuts = 0
    with _bmesh(obj) as bm:
        bm.faces.ensure_lookup_table()
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        if face_index >= len(bm.faces):
            raise CommandError("E_BAD_ARGS", f"face {face_index} is out of range")
        face = bm.faces[face_index]
        if face.normal.length_squared <= 1e-20:
            raise CommandError("E_BAD_ARGS", "selected face has no valid plane")
        origin = face.verts[0].co.copy()
        normal = face.normal.normalized()
        for line_index, line in enumerate(parsed):
            for point_index, point in enumerate(line):
                if abs((point - origin).dot(normal)) > 1e-4:
                    raise CommandError(
                        "E_BAD_ARGS",
                        f"lines[{line_index}][{point_index}] is outside the face plane")
        tangent = (face.verts[1].co - origin).normalized()
        bitangent = normal.cross(tangent)

        def to2d(co):
            delta = co - origin
            return (delta.dot(tangent), delta.dot(bitangent))

        def coplanar_faces():
            result = []
            for candidate in bm.faces:
                if abs(candidate.normal.dot(normal)) <= 0.9999:
                    continue
                if abs((candidate.calc_center_median() - origin).dot(normal)) >= 1e-4:
                    continue
                result.append(candidate)
            return result

        def point_in_polygon(point, polygon):
            x, y = point
            inside = False
            count = len(polygon)
            for index in range(count):
                x1, y1 = polygon[index]
                x2, y2 = polygon[(index + 1) % count]
                if (y1 > y) != (y2 > y):
                    crossing = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                    if x < crossing:
                        inside = not inside
            return inside

        def on_polygon_boundary(point, polygon, eps=1e-6):
            count = len(polygon)
            for index in range(count):
                a = polygon[index]
                b = polygon[(index + 1) % count]
                ab = (b[0] - a[0], b[1] - a[1])
                ap = (point[0] - a[0], point[1] - a[1])
                cross = ab[0] * ap[1] - ab[1] * ap[0]
                if abs(cross) > eps * max(1.0, math.hypot(*ab)):
                    continue
                dot = ap[0] * ab[0] + ap[1] * ab[1]
                if -eps <= dot <= ab[0] * ab[0] + ab[1] * ab[1] + eps:
                    return True
            return False

        def find_vertex(point, tol=1e-5):
            for vertex in bm.verts:
                if (vertex.co - point).length <= tol:
                    return vertex
            return None

        def find_edge_at(point, faces, tol=1e-5):
            for face_candidate in faces:
                for edge in face_candidate.edges:
                    a, b = edge.verts[0].co, edge.verts[1].co
                    ab = b - a
                    length2 = ab.length_squared
                    if length2 <= 1e-18:
                        continue
                    t = (point - a).dot(ab) / length2
                    if t < -1e-6 or t > 1 + 1e-6:
                        continue
                    closest = a + ab * max(0.0, min(1.0, t))
                    if (closest - point).length <= tol:
                        return edge, max(0.0, min(1.0, t))
            return None, None

        def ensure_vertex(point, faces):
            vertex = find_vertex(point)
            if vertex is not None:
                return vertex
            edge, t = find_edge_at(point, faces)
            if edge is not None:
                v1 = edge.verts[0]
                new_edge, new_vert = bmesh.utils.edge_split(edge, v1, t)
                return new_vert
            return bm.verts.new(point)

        def ensure_edge(a, b):
            edge = bm.edges.get((a, b))
            if edge is not None:
                return edge
            return bm.edges.new((a, b))

        def segment_intersections(p, q, faces):
            result = []
            px, py = p
            qx, qy = q
            dx, dy = qx - px, qy - py
            for face_candidate in faces:
                for edge in face_candidate.edges:
                    a = to2d(edge.verts[0].co)
                    b = to2d(edge.verts[1].co)
                    ex, ey = b[0] - a[0], b[1] - a[1]
                    denominator = dx * ey - dy * ex
                    if abs(denominator) <= 1e-12:
                        continue
                    t = ((a[0] - px) * ey - (a[1] - py) * ex) / denominator
                    u = ((a[0] - px) * dy - (a[1] - py) * dx) / denominator
                    if 1e-9 < t < 1 - 1e-9 and -1e-9 <= u <= 1 + 1e-9:
                        result.append((t, edge, u))
            return result

        for line in parsed:
            path2d = [to2d(point) for point in line]
            path_points = [line[0]]
            for index in range(len(line) - 1):
                p = line[index]
                q = line[index + 1]
                hits = segment_intersections(path2d[index], path2d[index + 1], coplanar_faces())
                hits.sort(key=lambda item: item[0])
                for t, edge, u in hits:
                    path_points.append(p + (q - p) * t)
                path_points.append(q)
            faces_now = coplanar_faces()
            verts = [ensure_vertex(point, faces_now) for point in path_points]
            path_edges = []
            for a, b in zip(verts, verts[1:]):
                if a is b:
                    continue
                path_edges.append(ensure_edge(a, b))
            closed = (line[0] - line[-1]).length <= 1e-5
            if closed and len(verts) >= 4:
                # face_split_edgenet ignores islands: connect the loop to the
                # face boundary with two bridges so the splitter accepts it.
                host = None
                for candidate in faces_now:
                    polygon = [to2d(vertex.co) for vertex in candidate.verts]
                    if point_in_polygon(path2d[0], polygon):
                        host = candidate
                        break
                if host is not None:
                    loop_set = set(verts)
                    boundary_verts = [v for v in host.verts if v not in loop_set]
                    if len(boundary_verts) >= 2:
                        first = verts[0]
                        second = verts[len(verts) // 2]
                        b1 = min(boundary_verts, key=lambda v: (v.co - first.co).length)
                        others = [v for v in boundary_verts if v is not b1]
                        b2 = min(others, key=lambda v: (v.co - second.co).length) if others else b1
                        for loop_vert, boundary_vert in ((first, b1), (second, b2)):
                            if loop_vert is not boundary_vert:
                                path_edges.append(ensure_edge(loop_vert, boundary_vert))
            bm.normal_update()
            for face_candidate in list(coplanar_faces()):
                if not face_candidate.is_valid:
                    continue
                polygon = [to2d(vertex.co) for vertex in face_candidate.verts]
                inside_edges = []
                for edge in path_edges:
                    if not edge.is_valid:
                        continue
                    mid = (edge.verts[0].co + edge.verts[1].co) * 0.5
                    m2 = to2d(mid)
                    if point_in_polygon(m2, polygon) or on_polygon_boundary(m2, polygon):
                        inside_edges.append(edge)
                if not inside_edges:
                    continue
                try:
                    new_faces = bmesh.utils.face_split_edgenet(face_candidate, inside_edges)
                except Exception:
                    continue
                if new_faces:
                    cuts += len(new_faces)
                    bm.normal_update()
    return {"object": _mesh_name(obj), "face": face_index, "lines": len(parsed),
            "cuts": cuts, "before": before, "after": _counts(mesh),
            "note": "cuts apply to faces coplanar with the selected face"}


def _slide(obj: Any, props: dict) -> dict:
    """Move one endpoint vertex along a specified edge by a 0..1 factor."""
    edge_index = props.get("edge")
    factor = props.get("factor")
    if isinstance(edge_index, bool) or not isinstance(edge_index, int) or edge_index < 0:
        raise CommandError("E_BAD_ARGS", "edge must be a non-negative edge index")
    if isinstance(factor, bool) or not isinstance(factor, (int, float)):
        raise CommandError("E_BAD_ARGS", "factor must be a finite number in 0..1")
    factor = float(factor)
    if not math.isfinite(factor) or not 0.0 <= factor <= 1.0:
        raise CommandError("E_BAD_ARGS", "factor must be a finite number in 0..1")
    with _bmesh(obj) as bm:
        bm.edges.ensure_lookup_table()
        bm.verts.ensure_lookup_table()
        if edge_index >= len(bm.edges):
            raise CommandError("E_BAD_ARGS", f"edge {edge_index} is out of range")
        edge = bm.edges[edge_index]
        bm.verts.index_update()
        chosen = _indices(props.get("verts"), len(bm.verts), "verts")
        if len(chosen) != 1:
            raise CommandError("E_BAD_ARGS", "slide needs exactly one endpoint in verts")
        moving = bm.verts[chosen[0]]
        if moving not in edge.verts:
            raise CommandError("E_BAD_ARGS", "verts must contain one endpoint of edge")
        target = edge.verts[1] if moving is edge.verts[0] else edge.verts[0]
        before = tuple(float(value) for value in moving.co)
        moving.co = moving.co.lerp(target.co, factor)
        after = tuple(float(value) for value in moving.co)
        target_co = tuple(float(value) for value in target.co)
    return {"object": _mesh_name(obj), "edge": edge_index, "vert": chosen[0],
            "factor": factor, "before": list(before), "after": list(after),
            "target": list(target_co)}


def _polygon_normal(points: list[tuple[float, float, float]]) -> tuple:
    """Newell normal of one polygon (the fake polygons carry no normal field)."""
    normal = [0.0, 0.0, 0.0]
    count = len(points)
    for index, current in enumerate(points):
        following = points[(index + 1) % count]
        normal[0] += (current[1] - following[1]) * (current[2] + following[2])
        normal[1] += (current[2] - following[2]) * (current[0] + following[0])
        normal[2] += (current[0] - following[0]) * (current[1] + following[1])
    return (normal[0], normal[1], normal[2])


def _dot(first: Any, second: Any) -> float:
    return first[0] * second[0] + first[1] * second[1] + first[2] * second[2]


def _cross(first: Any, second: Any) -> tuple:
    return (first[1] * second[2] - first[2] * second[1],
            first[2] * second[0] - first[0] * second[2],
            first[0] * second[1] - first[1] * second[0])


def _normalized(vector: Any) -> tuple:
    length = math.sqrt(_dot(vector, vector))
    if length <= 1e-12:
        return (0.0, 0.0, 0.0)
    return (vector[0] / length, vector[1] / length, vector[2] / length)


def _average_normal(mesh: Any, wanted: set[int]) -> tuple:
    """Area-weighted average normal of the faces touching the picked vertices."""
    total = [0.0, 0.0, 0.0]
    for polygon in mesh.polygons:
        verts = [int(item) for item in polygon.vertices]
        if not wanted.intersection(verts):
            continue
        normal = _polygon_normal([_co(mesh.vertices[index]) for index in verts])
        for axis in range(3):
            total[axis] += normal[axis]
    unit = _normalized(total)
    if unit == (0.0, 0.0, 0.0):
        return (0.0, 0.0, 1.0)
    return unit


def _circle(obj: Any, props: dict) -> dict:
    """Arrange the picked vertices into a circle, LoopTools-style.

    The centre is the average of the picked vertices and the plane normal is
    the average normal of the faces touching them (Z when there are no faces,
    which is what a cloud of loose vertices gets). The vertices keep their
    angular order around the centre but are then spread evenly: N points land
    on a regular N-gon, which is what "arrange into a circle" means and what
    uneven input needs (keeping raw angles would leave a lopsided ring).
    """
    mesh = _mesh(obj)
    with mesh_util.read_mesh(obj) as read:
        picked = props.get("verts")
        if picked is None:
            if getattr(mesh, "is_editmode", False):
                bm = bmesh.from_edit_mesh(mesh)
                bm.verts.ensure_lookup_table()
                indices = [index for index, vertex in enumerate(bm.verts)
                           if getattr(vertex, "select", False)]
            else:
                indices = [index for index, vertex in enumerate(read.vertices)
                           if getattr(vertex, "select", False)]
            if not indices:
                raise CommandError(
                    "E_BAD_ARGS",
                    "circle needs verts=[...] or vertices selected in the mesh")
        else:
            indices = _indices(picked, len(read.vertices), "verts")
        if len(indices) < 3:
            raise CommandError(
                "E_BAD_ARGS", f"circle needs at least 3 vertices, got {len(indices)}")
        points = [_co(read.vertices[index]) for index in indices]
        normal = _average_normal(read, set(indices))
    count = len(points)
    center = tuple(sum(point[axis] for point in points) / count
                   for axis in range(3))
    reference = (1.0, 0.0, 0.0)
    if abs(_dot(normal, reference)) > 0.9:
        reference = (0.0, 1.0, 0.0)
    projection = _dot(normal, reference)
    tangent = _normalized(tuple(reference[axis] - normal[axis] * projection
                                for axis in range(3)))
    if tangent == (0.0, 0.0, 0.0):  # reference parallel to the normal
        tangent = _normalized(tuple((0.0, 1.0, 0.0)[axis]
                                    - normal[axis] * _dot(normal, (0.0, 1.0, 0.0))
                                    for axis in range(3)))
    bitangent = _cross(normal, tangent)

    raw_radius = props.get("radius")
    if raw_radius is None:
        radius = sum(math.dist(point, center) for point in points) / count
        if not math.isfinite(radius) or radius <= 1e-9:
            raise CommandError(
                "E_BAD_ARGS",
                "all picked vertices sit on the centre; pass radius explicitly")
    else:
        try:
            radius = float(raw_radius)
        except (TypeError, ValueError) as exc:
            raise CommandError("E_BAD_ARGS", "circle radius must be a number") from exc
        if not math.isfinite(radius) or radius <= 0.0:
            raise CommandError(
                "E_BAD_ARGS", "circle radius must be a positive finite number")

    angles = []
    for point in points:
        offset = (point[0] - center[0], point[1] - center[1], point[2] - center[2])
        angles.append(math.atan2(_dot(offset, bitangent), _dot(offset, tangent)))
    # Keep the angular order (so the ring does not twist), then spread evenly.
    order = sorted(range(count), key=lambda position: angles[position])
    step = math.tau / count
    base = angles[order[0]]
    with mesh_util.edit_bmesh(obj) as bm:
        for position, source in enumerate(order):
            angle = base + position * step
            target = indices[source]
            placed = tuple(center[axis] + tangent[axis] * (radius * math.cos(angle))
                           + bitangent[axis] * (radius * math.sin(angle))
                           for axis in range(3))
            bm.verts[target].co = placed
    return {"object": _mesh_name(obj), "verts": len(indices),
            "center": list(center), "radius": radius}


def _scale(obj: Any, props: dict) -> dict:
    """Scale the picked vertices around center (edit-mode S); obj.scale stays."""
    if props.get("scale") is None:
        raise CommandError("E_BAD_ARGS", "mesh.scale needs scale")
    forwarded = {"scale": props.get("scale")}
    for key in ("verts", "center", "falloff_radius", "falloff_type", "falloff_invert"):
        if key in props:
            forwarded[key] = props[key]
    result = _transform(obj, forwarded)
    result["note"] = "vertices scaled; object scale unchanged"
    return result


_HANDLERS = {
    "select": _select,
    "delete": _delete,
    "fill": _fill,
    "grid_fill": _grid_fill,
    "bridge": _bridge,
    "bisect": _bisect,
    "free_cut": _free_cut,
    "knife": _knife,
    "slide": _slide,
    "circle": _circle,
    "transform": _transform,
    "scale": _scale,
    "merge": _merge,
    "set_skin_vertex": _set_skin_vertex,
    "rip": _rip,
    "spin": _spin,
}


def install(entry: dict) -> dict:
    """Add the editing verbs to the existing mesh domain without replacing it."""
    if entry.get("_mesh_editing"):
        return entry
    entry["verbs"].update(VERBS)
    entry["label"] = ("Mesh topology edits: extrude (region/normal/individual), "
                      "bevel/inset/triangulate, selection sets, delete, rip, spin, "
                      "bisect/free_cut/slide, circle, fill/grid_fill/bridge, local transform with "
                      "falloff, merge")
    fallback = entry["apply"]

    def apply(target: str, obj: Any, verb: str, props: dict) -> dict:
        handler = _HANDLERS.get(verb)
        if handler is not None:
            return handler(obj, props)
        return fallback(target, obj, verb, props)

    entry["apply"] = apply
    entry["_mesh_editing"] = True
    return entry

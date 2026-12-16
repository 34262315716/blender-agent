"""Mesh completion domain: modes, topology cleanup, primitives, joins, origins.

This is the gap-filler next to the original "mesh" domain, which only does
extrude/bevel/inset/triangulate. Everything here is the data layer (bmesh +
mesh datablocks); the two verbs that Blender only exposes as operators
(join, mode_set) set the active object and selection in the view layer and
then call the operator, which is what finishes in a background process
(probe/p9.json: join and mode_set FINISHED; probe/p8.json agrees).

Coordinate notes: set_origin works on the object matrix, join bakes each
source object's world transform into the base object's local space, and
primitives take a size equal to the bounding-box extent (diameter / width).
"""

from __future__ import annotations

import math
from typing import Any

import bmesh
import bpy
from mathutils import Matrix, Vector

from bkit import mesh_util
from bkit.protocol import CommandError

Str = "str"
Float = "float"
Int = "int"
Bool = "bool"
Vec3 = "vec3"
Any_ = "any"

MAX_SEGMENTS = 256
MAX_CUTS = 10
MAX_SUBDIVISIONS = 6

MODE_ALIASES = {
    "EDIT_MESH": "EDIT",
    "EDIT_CURVE": "EDIT",
    "EDIT_SURFACE": "EDIT",
    "EDIT_METABALL": "EDIT",
    "EDIT_ARMATURE": "EDIT",
    "EDIT_LATTICE": "EDIT",
    "EDIT_TEXT": "EDIT",
}

BASE_MODES = {"OBJECT", "EDIT", "SCULPT", "VERTEX_PAINT", "WEIGHT_PAINT",
              "TEXTURE_PAINT", "PARTICLE_EDIT", "POSE"}

SHAPES = {
    "uv_sphere": "UVSphere",
    "ico_sphere": "Icosphere",
    "torus": "Torus",
    "grid": "Grid",
    "cone": "Cone",
    "circle": "Circle",
    "plane": "Plane",
}


def _object(name: str) -> Any:
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise CommandError("E_NOT_FOUND", f"no object named {name!r}")
    return obj


def _mesh(name: str) -> Any:
    obj = _object(name)
    if getattr(obj, "type", "") != "MESH" or obj.data is None:
        raise CommandError("E_BAD_ARGS",
                           f"{name!r} is {getattr(obj, 'type', '?')}, not a MESH")
    return obj


def _active_object() -> Any:
    context = bpy.context
    obj = getattr(context, "object", None)
    if obj is not None:
        return obj
    view_layer = getattr(context, "view_layer", None)
    objects = getattr(view_layer, "objects", None)
    return getattr(objects, "active", None)


def _activate(obj: Any) -> None:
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


def _run_operator(operator: Any, obj: Any = None, selected: list | None = None,
                  **kwargs: Any) -> dict:
    """Run an operator against the real context.

    The active object and selection flags are set in the view layer instead of
    using temp_override: mode_set's dynamic enum and join's selection list are
    read from the window context, and probe/p9.json shows the plain context
    path finishing in background.
    """
    for item in selected or ():
        _activate(item)
    if obj is not None:
        _activate(obj)
    try:
        return operator(**kwargs)
    except RuntimeError as exc:
        raise CommandError("E_CONFLICT", f"operator failed: {exc}") from exc


def _int_prop(props: dict, key: str, default: int, low: int, high: int) -> int:
    value = props.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise CommandError("E_BAD_ARGS", f"{key} must be an integer")
    if value < low or value > high:
        raise CommandError("E_BAD_ARGS", f"{key} must be between {low} and {high}")
    return value


def _float_prop(props: dict, key: str, default: float) -> float:
    value = props.get(key, default)
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise CommandError("E_BAD_ARGS", f"{key} must be a number") from exc


def _counts(mesh: Any) -> dict:
    return mesh_util.counts(mesh)


def _bm_geometry(bm: Any) -> tuple[list, list, list]:
    """Read a bmesh back as plain lists (fake bmesh stores tuples, not BMVerts)."""
    if hasattr(bm.verts, "ensure_lookup_table"):
        bm.verts.ensure_lookup_table()
    if hasattr(bm.edges, "ensure_lookup_table"):
        bm.edges.ensure_lookup_table()
    if hasattr(bm.faces, "ensure_lookup_table"):
        bm.faces.ensure_lookup_table()
    verts = []
    for vertex in bm.verts:
        co = getattr(vertex, "co", vertex)
        verts.append([float(co[0]), float(co[1]), float(co[2])])
    edges = []
    for edge in bm.edges:
        if hasattr(edge, "verts"):
            edges.append([vertex.index for vertex in edge.verts])
        else:
            edges.append([int(index) for index in edge])
    faces = []
    for face in bm.faces:
        if hasattr(face, "verts"):
            faces.append([vertex.index for vertex in face.verts])
        else:
            faces.append([int(index) for index in face])
    return verts, edges, faces


def _torus_geometry(size: float, segments: int, rings: int, minor_radius: float):
    # size is the outer diameter: major + minor = size / 2
    outer = size / 2.0
    minor = minor_radius / 2.0 if minor_radius > 0 else size / 10.0
    major = outer - minor
    if major <= 0:
        raise CommandError("E_BAD_ARGS",
                           "minor_radius must be smaller than size (no hole left)")
    verts = []
    for i in range(segments):
        u = 2.0 * math.pi * i / segments
        for j in range(rings):
            v = 2.0 * math.pi * j / rings
            radius = major + minor * math.cos(v)
            verts.append([radius * math.cos(u), radius * math.sin(u), minor * math.sin(v)])
    faces = []
    for i in range(segments):
        for j in range(rings):
            a = i * rings + j
            b = i * rings + (j + 1) % rings
            c = ((i + 1) % segments) * rings + (j + 1) % rings
            d = ((i + 1) % segments) * rings + j
            faces.append([a, b, c, d])
    return verts, [], faces


def _new_mesh_object(name: str, verts: list, edges: list, faces: list,
                     collection_name: str = "") -> Any:
    if bpy.data.objects.get(name) is not None:
        raise CommandError("E_CONFLICT", f"an object named {name!r} already exists")
    if collection_name:
        collection = bpy.data.collections.get(collection_name)
        if collection is None:
            raise CommandError("E_NOT_FOUND",
                               f"no collection named {collection_name!r}")
    else:
        collection = bpy.context.scene.collection
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, edges, faces)
    mesh.validate(verbose=False)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def _mode_verb(props: dict, target: str) -> dict:
    mode = str(props.get("mode", "")).upper()
    if not mode:
        raise CommandError("E_BAD_ARGS", "mode needs a target mode, e.g. OBJECT or EDIT")
    operator_mode = MODE_ALIASES.get(mode, mode)
    if operator_mode not in BASE_MODES:
        raise CommandError("E_BAD_ARGS",
                           f"unsupported mode {mode!r}; use one of "
                           f"{', '.join(sorted(BASE_MODES))}")
    obj = _object(target) if target else _active_object()
    if operator_mode != "OBJECT" and obj is None:
        raise CommandError("E_BAD_ARGS",
                           f"no active object to enter {mode}; pass target")
    if obj is not None:
        _activate(obj)
    previous = str(getattr(bpy.context, "mode", "OBJECT"))
    result = _run_operator(bpy.ops.object.mode_set, obj, mode=operator_mode)
    if "FINISHED" not in result:
        raise CommandError("E_CONFLICT",
                           f"mode_set({operator_mode!r}) returned {result}")
    return {"object": obj.name if obj is not None else "",
            "previous": previous,
            "mode": str(getattr(bpy.context, "mode", operator_mode))}


def _face_groups(mesh: Any, kind: str) -> list[list[int]]:
    """Connected face islands (LOOSE), or the selected faces as one group."""
    if kind == "SELECTED":
        selected = [index for index, polygon in enumerate(mesh.polygons)
                    if getattr(polygon, "select", False)]
        return [selected] if selected else []
    parent = list(range(len(mesh.vertices)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    for edge in mesh.edges:
        a, b = int(edge.vertices[0]), int(edge.vertices[1])
        root_a, root_b = find(a), find(b)
        if root_a != root_b:
            parent[root_b] = root_a
    groups: dict[int, list[int]] = {}
    for index, polygon in enumerate(mesh.polygons):
        if not len(polygon.vertices):
            continue
        root = find(int(polygon.vertices[0]))
        groups.setdefault(root, []).append(index)
    return sorted(groups.values(), key=len, reverse=True)


def _delete_faces(obj: Any, indices: list[int]) -> None:
    if not indices:
        return
    wanted = set(indices)
    with mesh_util.edit_bmesh(obj) as mesh:
        doomed = [mesh.faces[index] for index in sorted(wanted)
                  if index < len(mesh.faces)]
        bmesh.ops.delete(mesh, geom=doomed, context="FACES")


def _split_faces(obj: Any, indices: list[int], suffix: str) -> Any:
    wanted = set(indices)
    part_mesh = bpy.data.meshes.new(obj.data.name + suffix)
    mesh = bmesh.new()
    try:
        with mesh_util.read_mesh(obj) as source:
            mesh.from_mesh(source)
        mesh.faces.ensure_lookup_table()
        keep = [mesh.faces[index] for index in range(len(mesh.faces))
                if index not in wanted]
        if keep:
            bmesh.ops.delete(mesh, geom=keep, context="FACES")
        mesh.to_mesh(part_mesh)
    finally:
        mesh.free()
    part_mesh.update()
    for material in list(getattr(obj.data, "materials", [])):
        part_mesh.materials.append(material)
    part = bpy.data.objects.new(part_mesh.name, part_mesh)
    part.matrix_world = obj.matrix_world.copy()
    linked = 0
    for collection in obj.users_collection:
        collection.objects.link(part)
        linked += 1
    if not linked:
        bpy.context.scene.collection.objects.link(part)
    return part


def _face_indices(value: Any, total: int) -> list[int]:
    if not isinstance(value, (list, tuple)) or not value:
        raise CommandError("E_BAD_ARGS", "faces must be a non-empty list of face indices")
    result = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int):
            raise CommandError("E_BAD_ARGS", f"face index must be an integer, not {item!r}")
        if item < 0 or item >= total:
            raise CommandError("E_BAD_ARGS",
                               f"face index {item} is out of range (0..{total - 1})")
        if item not in result:
            result.append(item)
    return result


def _separate(obj: Any, props: dict) -> dict:
    kind = str(props.get("type", "LOOSE")).upper()
    if kind not in ("LOOSE", "SELECTED"):
        raise CommandError("E_BAD_ARGS", f"separate type must be LOOSE or SELECTED, not {kind!r}")
    mesh = obj.data
    if not len(mesh.polygons):
        raise CommandError("E_BAD_ARGS", f"{obj.name!r} has no faces to separate")
    if "faces" in props:
        if kind != "SELECTED":
            raise CommandError("E_BAD_ARGS", "faces only applies to type SELECTED")
        # Explicit indices are the deterministic path: Blender deselects
        # nothing by default, so a fresh mesh has every polygon selected.
        groups = [_face_indices(props.get("faces"), len(mesh.polygons))]
    elif kind == "SELECTED" and getattr(mesh, "is_editmode", False):
        import bmesh
        live = bmesh.from_edit_mesh(mesh)
        live.faces.ensure_lookup_table()
        selected = [index for index, face in enumerate(live.faces)
                    if getattr(face, "select", False)]
        groups = [selected] if selected else []
    else:
        groups = _face_groups(mesh, kind)
    if not groups:
        reason = ("no polygon is selected; pass faces=[...] or clear polygon.select first"
                  if kind == "SELECTED" else "no connected faces found")
        raise CommandError("E_BAD_ARGS", f"{obj.name!r}: {reason}")
    if kind == "LOOSE":
        # The largest island stays in the original object; each other island
        # becomes its own object. This is the useful reading of LOOSE when the
        # caller wants a base mesh rather than N unlabeled objects.
        parts = groups[1:]
        if not parts:
            return {"object": obj.name, "type": kind, "parts": [],
                    "note": "the mesh is one connected island; nothing to separate"}
        separated = parts
    else:
        separated = groups
    created = []
    for index, faces in enumerate(separated):
        part = _split_faces(obj, faces, "_part" if len(separated) == 1
                            else f"_part{index + 1:03d}")
        created.append(part.name)
    if kind == "LOOSE":
        _delete_faces(obj, [index for faces in separated for index in faces])
    else:
        _delete_faces(obj, separated[0])
    return {"object": obj.name, "type": kind, "parts": created,
            "remaining": _counts(mesh),
            "note": "bmesh carries UV/color layers and material indices; "
                    "material slots are copied to the new objects"}


def _join(target: str, props: dict) -> dict:
    names = props.get("objects")
    if names is None:
        raise CommandError("E_BAD_ARGS", "join needs props.objects (a list of object names)")
    if not isinstance(names, list) or len(names) < 2:
        raise CommandError("E_BAD_ARGS", "join needs at least two object names")
    objects = []
    for name in names:
        if not isinstance(name, str) or not name:
            raise CommandError("E_BAD_ARGS", "every entry in objects must be a name")
        obj = _object(name)
        if getattr(obj, "type", "") != "MESH" or obj.data is None:
            raise CommandError("E_BAD_ARGS", f"{name!r} is not a MESH object")
        objects.append(obj)
    base = objects[0]
    for other in objects[1:]:
        if other is base:
            raise CommandError("E_BAD_ARGS", f"objects lists {base.name!r} twice")
    # Capture names before the operator: join removes the source objects and
    # their RNA pointers cannot be read afterwards.
    joined_names = [obj.name for obj in objects]
    for candidate in bpy.data.objects:
        try:
            candidate.select_set(False)
        except (AttributeError, RuntimeError):
            pass
    for obj in objects:
        _activate(obj)
    result = _run_operator(bpy.ops.object.join, base, selected=objects)
    if "FINISHED" not in result:
        raise CommandError("E_CONFLICT", f"object.join returned {result}")
    name = str(props.get("name", ""))
    if name:
        if bpy.data.objects.get(name) is not None and name != base.name:
            raise CommandError("E_CONFLICT", f"an object named {name!r} already exists")
        base.name = name
    base.data.name = base.name
    return {"object": base.name, "joined": joined_names,
            "removed": len(joined_names) - 1,
            "verts": len(base.data.vertices), "faces": len(base.data.polygons)}


def _primitives(target: str, props: dict) -> dict:
    shape = str(props.get("shape", "")).lower()
    if shape not in SHAPES:
        raise CommandError("E_BAD_ARGS",
                           f"unknown shape {shape!r}; use one of {', '.join(sorted(SHAPES))}")
    name = str(props.get("name") or target or SHAPES[shape])
    size = _float_prop(props, "size", 1.0)
    if size <= 0.0:
        raise CommandError("E_BAD_ARGS", f"size must be positive, not {size}")
    segments = _int_prop(props, "segments", 32, 3, MAX_SEGMENTS)
    rings = _int_prop(props, "rings", 16, 3, MAX_SEGMENTS)
    subdivisions = _int_prop(props, "subdivisions", 2, 1, MAX_SUBDIVISIONS)
    collection = str(props.get("collection", ""))

    if shape == "torus":
        verts, edges, faces = _torus_geometry(
            size, segments, rings, _float_prop(props, "minor_radius", 0.0))
    else:
        mesh = bmesh.new()
        try:
            if shape == "uv_sphere":
                bmesh.ops.create_uvsphere(mesh, u_segments=segments, v_segments=rings,
                                          radius=size / 2.0)
            elif shape == "ico_sphere":
                bmesh.ops.create_icosphere(mesh, subdivisions=subdivisions,
                                           radius=size / 2.0)
            elif shape == "grid":
                bmesh.ops.create_grid(mesh, x_segments=segments, y_segments=segments,
                                      size=size / 2.0)
            elif shape == "cone":
                bmesh.ops.create_cone(
                    mesh, cap_ends=True, cap_tris=False, segments=segments,
                    radius1=size / 2.0,
                    radius2=_float_prop(props, "radius2", 0.0),
                    depth=_float_prop(props, "depth", size))
            elif shape == "circle":
                bmesh.ops.create_circle(mesh, cap_ends=bool(props.get("cap", False)),
                                        cap_tris=False, segments=segments,
                                        radius=size / 2.0)
            elif shape == "plane":
                bmesh.ops.create_grid(mesh, x_segments=1, y_segments=1, size=size / 2.0)
            verts, edges, faces = _bm_geometry(mesh)
        finally:
            mesh.free()
    obj = _new_mesh_object(name, verts, edges, faces, collection)
    return {"object": obj.name, "shape": shape, "size": size,
            "collection": obj.users_collection[0].name if len(obj.users_collection) else "",
            **_counts(obj.data)}


def _subdivide(obj: Any, props: dict) -> dict:
    cuts = _int_prop(props, "cuts", 1, 0, MAX_CUTS)
    before = _counts(obj.data)
    with mesh_util.edit_bmesh(obj) as mesh:
        if cuts:
            bmesh.ops.subdivide_edges(mesh, edges=list(mesh.edges), cuts=cuts,
                                      use_grid_fill=True)
    return {"object": obj.name, "cuts": cuts, "before": before, "after": _counts(obj.data)}


def _weld(obj: Any, props: dict) -> dict:
    distance = _float_prop(props, "distance", 0.001)
    if distance < 0.0:
        raise CommandError("E_BAD_ARGS", f"distance must be >= 0, not {distance}")
    before = _counts(obj.data)
    with mesh_util.edit_bmesh(obj) as mesh:
        bmesh.ops.remove_doubles(mesh, verts=list(mesh.verts), dist=distance)
    return {"object": obj.name, "distance": distance, "before": before,
            "after": _counts(obj.data)}


def _recalc_normals(obj: Any, props: dict) -> dict:
    flip = props.get("flip", False)
    if not isinstance(flip, bool):
        raise CommandError("E_BAD_ARGS", "flip must be a boolean")
    with mesh_util.edit_bmesh(obj) as mesh:
        faces = list(mesh.faces)
        if faces:
            bmesh.ops.recalc_face_normals(mesh, faces=faces)
            if flip:
                bmesh.ops.reverse_faces(mesh, faces=faces)
    return {"object": obj.name, "faces": _counts(obj.data)["faces"],
            "recalculated": True, "flipped": bool(flip)}


def _shade(obj: Any, props: dict) -> dict:
    smooth = props.get("smooth", True)
    if not isinstance(smooth, bool):
        raise CommandError("E_BAD_ARGS", "smooth must be a boolean")
    if getattr(obj.data, "is_editmode", False):
        with mesh_util.edit_bmesh(obj) as mesh:
            for face in mesh.faces:
                if hasattr(face, "smooth"):
                    face.smooth = smooth
        return {"object": obj.name, "smooth": smooth, "faces": _counts(obj.data)["faces"]}
    for polygon in obj.data.polygons:
        polygon.use_smooth = smooth
    obj.data.update()
    return {"object": obj.name, "smooth": smooth, "faces": len(obj.data.polygons)}


def _angle_prop(props: dict, default: float) -> float:
    value = props.get("angle", default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CommandError("E_BAD_ARGS", "angle must be a number")
    if not 0.0 <= float(value) <= 180.0:
        raise CommandError("E_BAD_ARGS", "angle must be between 0 and 180")
    return float(value)


def _auto_smooth(obj: Any, props: dict) -> dict:
    angle = _angle_prop(props, 30.0)
    _activate(obj)
    try:
        result = bpy.ops.object.shade_auto_smooth(use_auto_smooth=True,
                                                  angle=math.radians(angle))
    except (AttributeError, RuntimeError) as exc:
        raise CommandError("E_UNSUPPORTED", f"shade_auto_smooth failed: {exc}") from exc
    if "FINISHED" not in result:
        raise CommandError("E_OPERATOR", f"shade_auto_smooth failed: {result}")
    return {"object": obj.name, "angle": angle,
            "modifiers": [modifier.name for modifier in obj.modifiers]}


def _clear_custom_normals(obj: Any, props: dict) -> dict:
    _activate(obj)
    try:
        result = bpy.ops.mesh.customdata_custom_splitnormals_clear()
    except (AttributeError, RuntimeError) as exc:
        raise CommandError("E_UNSUPPORTED",
                           f"custom normals clear failed: {exc}") from exc
    if "FINISHED" not in result:
        return {"object": obj.name, "cleared": False,
                "note": "no custom split normals to clear"}
    return {"object": obj.name, "cleared": True}


def _quad(obj: Any, props: dict) -> dict:
    angle = _angle_prop(props, 40.0)
    before = _counts(obj.data)["faces"]
    with mesh_util.edit_bmesh(obj) as mesh:
        triangles = [face for face in mesh.faces
                     if (len(face.verts) if hasattr(face, "verts") else len(face)) == 3]
        bmesh.ops.join_triangles(mesh, faces=triangles,
                                 angle_face_threshold=math.radians(angle),
                                 angle_shape_threshold=math.radians(angle))
    return {"object": obj.name, "faces_before": before,
            "faces_after": _counts(obj.data)["faces"]}


def _loop_cut(obj: Any, props: dict) -> dict:
    """Insert one ring of edges along an axis, like Blender's loop cut.

    The ring sits at `at` (0..1) of the object's local extent on `axis`.
    Nothing moves: a follow-up mesh.transform can slide that ring in or out.
    """
    axis = str(props.get("axis", "Z")).upper()
    if axis not in ("X", "Y", "Z"):
        raise CommandError("E_BAD_ARGS", f"axis must be X, Y or Z, not {axis!r}")
    at = props.get("at", 0.5)
    if not isinstance(at, (int, float)) or not (0.0 <= float(at) <= 1.0):
        raise CommandError("E_BAD_ARGS", "at must be a number between 0 and 1")
    index = {"X": 0, "Y": 1, "Z": 2}[axis]
    with mesh_util.edit_bmesh(obj) as mesh:
        coords = [float(vertex.co[index]) for vertex in mesh.verts]
        if not coords:
            raise CommandError("E_BAD_ARGS", "object has no vertices")
        low, high = min(coords), max(coords)
        if high - low < 1e-9:
            raise CommandError("E_BAD_ARGS", f"object has no extent along {axis}")
        position = low + (high - low) * float(at)
        plane_co = [0.0, 0.0, 0.0]
        plane_no = [0.0, 0.0, 0.0]
        plane_co[index] = position
        plane_no[index] = 1.0
        before = [len(mesh.verts), len(mesh.edges), len(mesh.faces)]
        cut = bmesh.ops.bisect_plane(
            mesh,
            geom=list(mesh.verts) + list(mesh.edges) + list(mesh.faces),
            plane_co=plane_co,
            plane_no=plane_no,
            clear_inner=False,
            clear_outer=False,
        )
        if hasattr(mesh.verts, "index_update"):
            mesh.verts.index_update()
        if hasattr(mesh.edges, "index_update"):
            mesh.edges.index_update()
        ring_verts = set()
        ring_edges = set()
        for item in cut.get("geom_cut", []):
            if isinstance(item, int):
                ring_verts.add(item)
            elif hasattr(item, "co"):
                ring_verts.add(item.index)
            elif hasattr(item, "verts"):
                ring_edges.add(item.index)
        ring_verts = sorted(ring_verts)
        ring_edges = sorted(ring_edges)
        after = [len(mesh.verts), len(mesh.edges), len(mesh.faces)]
    return {"object": obj.name, "axis": axis, "at": float(at),
            "position": position, "before": before, "after": after,
            "ring_verts": ring_verts, "ring_edges": ring_edges}


def _set_origin(obj: Any, props: dict) -> dict:
    kind = str(props.get("type", "GEOMETRY")).upper()
    if kind not in ("GEOMETRY", "CURSOR", "ORIGIN"):
        raise CommandError("E_BAD_ARGS",
                           f"origin type must be GEOMETRY, CURSOR or ORIGIN, not {kind!r}")
    mesh = obj.data
    matrix = obj.matrix_world.copy()
    if kind == "GEOMETRY":
        count = len(mesh.vertices)
        if count:
            local = Vector([sum(float(vertex.co[axis]) for vertex in mesh.vertices) / count
                            for axis in range(3)])
        else:
            local = Vector((0.0, 0.0, 0.0))
        target = matrix @ local
    elif kind == "CURSOR":
        target = Vector(bpy.context.scene.cursor.location)
    else:
        target = Vector((0.0, 0.0, 0.0))
    local_target = matrix.inverted() @ target
    mesh.transform(Matrix.Translation(-local_target))
    mesh.update()
    moved = matrix.copy()
    moved.translation = target
    previous = [float(value) for value in obj.location]
    obj.matrix_world = moved
    return {"object": obj.name, "type": kind, "previous_location": previous,
            "location": [float(value) for value in obj.location]}


MAX_LOD_LEVELS = 6


def _decimate_copy(obj: Any, name: str, ratio: float, collection: Any = None) -> Any:
    """Copy obj, link it, and bake a Decimate modifier at the given ratio."""
    copy = obj.copy()
    if copy.data is not None:
        with mesh_util.read_mesh(obj) as source:
            copy.data = source.copy()
    copy.name = name
    if collection is not None:
        collection.objects.link(copy)
    else:
        _link_like(obj, copy)
    modifier = copy.modifiers.new("bkit_decimate", "DECIMATE")
    modifier.ratio = ratio
    # The copy must be linked into a collection before the depsgraph evaluates
    # its modifier; an unlinked copy evaluates to its base mesh unchanged.
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    getter = getattr(copy, "evaluated_get", None)
    evaluated = getter(depsgraph) if callable(getter) else copy
    mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True,
                                           depsgraph=depsgraph)
    mesh.name = name
    copy.modifiers.remove(modifier)
    previous = copy.data
    copy.data = mesh
    if previous is not None and previous.users == 0:
        bpy.data.meshes.remove(previous)
    return copy


def _object_exists(name: str) -> bool:
    if bpy.data.objects.get(name) is not None:
        return True
    return any(obj.name == name for obj in bpy.context.scene.objects)


def _link_like(obj: Any, copy: Any) -> None:
    collections = list(obj.users_collection) or [bpy.context.scene.collection]
    for collection in collections:
        collection.objects.link(copy)


def _lod(obj: Any, props: dict) -> dict:
    levels = _int_prop(props, "levels", 3, 1, MAX_LOD_LEVELS)
    ratios = props.get("ratios")
    if ratios is None:
        ratios = [0.5 ** index for index in range(1, levels + 1)]
    else:
        if not isinstance(ratios, (list, tuple)) or len(ratios) != levels:
            raise CommandError("E_BAD_ARGS", "ratios must be a list with exactly 'levels' entries")
        checked = []
        for index, value in enumerate(ratios):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise CommandError("E_BAD_ARGS", f"ratios[{index}] must be a number")
            checked.append(float(value))
        ratios = checked
    for index, ratio in enumerate(ratios, 1):
        if not math.isfinite(ratio) or not 0.0 < ratio < 1.0:
            raise CommandError("E_BAD_ARGS", f"ratios[{index - 1}] must be in (0, 1), not {ratio!r}")
    names = [f"{obj.name}_LOD{index}" for index in range(1, levels + 1)]
    for name in names:
        if _object_exists(name):
            raise CommandError("E_CONFLICT", f"an object named {name!r} already exists")
    before = _counts(obj.data)
    lods = []
    for index, (name, ratio) in enumerate(zip(names, ratios), 1):
        copy = _decimate_copy(obj, name, ratio)
        copy.data.name = name
        lods.append({"name": copy.name, "index": index, "ratio": ratio,
                     **_counts(copy.data)})
    return {"source": obj.name, "before": before, "lods": lods}


def _hull_mesh(obj: Any, name: str) -> Any:
    mesh = bmesh.new()
    try:
        with mesh_util.read_mesh(obj) as source:
            for vertex in source.vertices:
                mesh.verts.new(vertex.co)
        mesh.verts.ensure_lookup_table()
        result = bmesh.ops.convex_hull(mesh, input=list(mesh.verts))
        interior = result.get("geom_interior", []) if isinstance(result, dict) else []
        if interior:
            bmesh.ops.delete(mesh, geom=interior, context="VERTS")
        data = bpy.data.meshes.new(name)
        mesh.to_mesh(data)
        data.update()
        return data
    finally:
        mesh.free()


def _collection_get_or_create(name: str) -> Any:
    collection = bpy.data.collections.get(name)
    if collection is not None:
        return collection
    collection = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(collection)
    return collection


def _collision_proxy(obj: Any, props: dict) -> dict:
    mode = str(props.get("mode", "HULL")).upper()
    if mode not in ("HULL", "DECIMATE"):
        raise CommandError("E_BAD_ARGS", f"mode must be HULL or DECIMATE, not {mode!r}")
    ratio = _float_prop(props, "ratio", 0.2)
    if not math.isfinite(ratio) or not 0.0 < ratio <= 1.0:
        raise CommandError("E_BAD_ARGS", "ratio must be in (0, 1]")
    collection_name = str(props.get("collection", "COL_Collision"))
    if not collection_name:
        raise CommandError("E_BAD_ARGS", "collection must be a non-empty string")
    name = f"{obj.name}_COL"
    if _object_exists(name):
        raise CommandError("E_CONFLICT", f"an object named {name!r} already exists")
    collection = _collection_get_or_create(collection_name)
    if mode == "HULL":
        mesh = _hull_mesh(obj, name)
        proxy = bpy.data.objects.new(name, mesh)
        proxy.location = list(obj.location)
        proxy.rotation_euler = list(obj.rotation_euler)
        proxy.scale = list(obj.scale)
        collection.objects.link(proxy)
    else:
        proxy = _decimate_copy(obj, name, ratio, collection=collection)
        mesh = proxy.data
    mesh.name = name
    return {"source": obj.name, "proxy": proxy.name, "mode": mode, "ratio": ratio,
            "collection": collection.name, "verts": len(mesh.vertices),
            "faces": len(mesh.polygons)}


def _meshx_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    if verb == "mode":
        return _mode_verb(props, target)
    if verb == "join":
        return _join(target, props)
    if verb == "primitives":
        return _primitives(target, props)
    obj = _mesh(target)
    if verb == "subdivide":
        return _subdivide(obj, props)
    if verb in ("weld", "merge_by_distance"):
        return _weld(obj, props)
    if verb == "recalc_normals":
        return _recalc_normals(obj, props)
    if verb == "shade":
        return _shade(obj, props)
    if verb == "auto_smooth":
        return _auto_smooth(obj, props)
    if verb == "clear_custom_normals":
        return _clear_custom_normals(obj, props)
    if verb == "quad":
        return _quad(obj, props)
    if verb == "loop_cut":
        return _loop_cut(obj, props)
    if verb == "set_origin":
        return _set_origin(obj, props)
    if verb == "separate":
        return _separate(obj, props)
    if verb == "lod":
        return _lod(obj, props)
    if verb == "collision_proxy":
        return _collision_proxy(obj, props)
    raise CommandError("E_BAD_ARGS", f"unsupported meshx verb {verb!r}")


DOMAINS: dict[str, dict] = {
    "meshx": {
        "label": "Mesh completion (mode switch, subdivide, weld, recalc normals, "
                 "shade, origin, join, separate, extra primitives)",
        "verbs": {
            "mode": {"mode": Str},
            "subdivide": {"cuts": Int},
            "weld": {"distance": Float},
            "merge_by_distance": {"distance": Float},
            "recalc_normals": {"flip": Bool},
            "shade": {"smooth": Bool},
            "auto_smooth": {"angle": Float},
            "clear_custom_normals": {},
            "quad": {"angle": Float},
            "loop_cut": {"axis": Str, "at": Float},
            "set_origin": {"type": Str},
            "join": {"objects": Any_, "name": Str},
            "separate": {"type": Str, "faces": Any_},
            "lod": {"levels": Int, "ratios": Any_},
            "collision_proxy": {"mode": Str, "ratio": Float, "collection": Str},
            "primitives": {"shape": Str, "name": Str, "size": Float, "segments": Int,
                           "rings": Int, "subdivisions": Int, "minor_radius": Float,
                           "radius2": Float, "depth": Float, "cap": Bool,
                           "collection": Str},
        },
        "no_target_verbs": ("mode", "join", "primitives"),
        "apply": _meshx_apply,
    },
}

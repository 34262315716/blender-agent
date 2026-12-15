"""BMesh and mesh-read helpers shared by the mesh domains.

bkit edits meshes through BMesh. In OBJECT mode a detached bmesh is built from
obj.data and copied back with to_mesh; in EDIT mode the live edit mesh must be
used instead (bmesh.from_edit_mesh / bmesh.update_edit_mesh), because
to_mesh() refuses a mesh that is currently in edit mode.
"""

from __future__ import annotations

import contextlib

import bmesh
import bpy


@contextlib.contextmanager
def edit_bmesh(obj):
    """Yield a BMesh for obj.data and commit it back (OBJECT or EDIT mode)."""
    mesh = obj.data
    if getattr(mesh, "is_editmode", False):
        bm = bmesh.from_edit_mesh(mesh)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        try:
            yield bm
        finally:
            bmesh.update_edit_mesh(mesh)
        return
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        yield bm
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()


def counts(mesh):
    """Element counts; in EDIT mode read the live BMesh (Mesh data is stale)."""
    if getattr(mesh, "is_editmode", False):
        bm = bmesh.from_edit_mesh(mesh)
        return {"verts": len(bm.verts), "edges": len(bm.edges), "faces": len(bm.faces)}
    return {"verts": len(mesh.vertices), "edges": len(mesh.edges),
            "faces": len(mesh.polygons)}


@contextlib.contextmanager
def read_mesh(obj):
    """Yield a Mesh datablock reflecting current geometry.

    In EDIT mode the Mesh datablock is stale until the edit session ends, so a
    temporary snapshot is built from the live BMesh and removed afterwards.
    """
    mesh = obj.data
    if getattr(mesh, "is_editmode", False):
        bm = bmesh.from_edit_mesh(mesh)
        snapshot = bpy.data.meshes.new("__bkit_edit_snapshot")
        try:
            bm.to_mesh(snapshot)
            yield snapshot
        finally:
            bpy.data.meshes.remove(snapshot)
        return
    yield mesh

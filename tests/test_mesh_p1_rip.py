"""Rip (P1): mesh.rip splits the mesh along selected edges.

Edges may be named directly, derived from selected vertices, or both (union).
A rip duplicates the seam vertices so the two sides stop sharing them; nothing
is moved, so the face count stays the same while the vertex count grows.

Real-Blender note: bmesh.ops.split_edges groups a vertex's faces with the
*unmarked* edges, so a seam needs at least two edges around a vertex before a
copy appears; a one-edge rip is a topological no-op there. The fake bmesh used
by these tests duplicates per edge, which is why the single-edge case adds two
vertices here. Multi-edge behaviour is covered by the real-machine smoke run.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_bpy  # noqa: E402

fake_bpy.install()

import bpy  # noqa: E402  (the fake installed above)
from bkit import domains  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def call(target, verb, props=None):
    return domains.edit(target, "mesh", verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


CUBE_VERTS = [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5),
              (-0.5, 0.5, -0.5), (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5),
              (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)]
CUBE_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
              (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


class RipCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def cube(self, name="Cube"):
        data = bpy.data.meshes.new(name)
        data.from_pydata(CUBE_VERTS, [], CUBE_FACES)
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    def non_mesh(self, name="Cam"):
        return fake_bpy.link_new_object(name, type_="CAMERA")


class RipSelectionTest(RipCase):
    def test_a_lone_edge_does_not_split(self):
        # Real BM_mesh_edgesplit leaves a single marked edge alone: the faces
        # around each endpoint stay connected by the unmarked edges. The verb
        # reports it instead of pretending the rip worked.
        self.cube()
        result = call("Cube", "rip", {"edges": [0]})
        self.assertEqual("Cube", result["object"])
        self.assertEqual(1, result["edges"])
        self.assertEqual({"verts": 8, "edges": 12, "faces": 6}, result["before"])
        self.assertFalse(result["split"])
        self.assertIn("warning", result)
        self.assertEqual(8, result["after"]["verts"])
        self.assertEqual(6, result["after"]["faces"])

    def test_verts_contribute_every_adjacent_edge(self):
        self.cube()
        result = call("Cube", "rip", {"verts": [0]})
        self.assertEqual(3, result["edges"])
        self.assertTrue(result["split"])
        self.assertGreater(result["after"]["verts"], result["before"]["verts"])
        self.assertEqual(6, result["after"]["faces"])

    def test_edges_and_verts_are_unioned(self):
        self.cube()
        result = call("Cube", "rip", {"edges": [0], "verts": [6]})
        self.assertEqual(4, result["edges"])
        self.assertTrue(result["split"])
        self.assertGreater(result["after"]["verts"], 8)
        self.assertEqual(6, result["after"]["faces"])


class RipRejectionTest(RipCase):
    def test_missing_selection_is_rejected(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "rip", {})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))
        self.assertEqual(8, len(bpy.data.objects.get("Cube").data.vertices))

    def test_empty_edge_list_resolves_to_no_edges(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "rip", {"edges": []})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))

    def test_out_of_range_indices_are_rejected_before_any_split(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "rip", {"edges": [99]})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))
        self.assertEqual(8, len(bpy.data.objects.get("Cube").data.vertices))

    def test_non_mesh_objects_are_rejected(self):
        self.non_mesh()
        with self.assertRaises(CommandError) as caught:
            call("Cam", "rip", {"edges": [0]})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))


if __name__ == "__main__":
    unittest.main()

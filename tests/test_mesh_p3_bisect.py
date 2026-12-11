"""Bisect (P3): mesh.bisect cuts a mesh with a plane.

The fake bmesh only inserts the cut points on crossing edges (it neither splits
the faces nor deletes a side), so these tests assert the cut ring and the
vertex count. Real Blender also splits faces and clears sides; the real-machine
smoke run is the authority on that part.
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

CUBE_VERTS = [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5),
              (-0.5, 0.5, -0.5), (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5),
              (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)]
CUBE_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
              (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]

FLAT_MATRIX = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]


def call(target, verb, props=None):
    return domains.edit(target, "mesh", verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class BisectCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def cube(self, name="Cube"):
        data = bpy.data.meshes.new(name)
        data.from_pydata(CUBE_VERTS, [], CUBE_FACES)
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    # ---------------------------------------------------------------- normal

    def test_bisect_z_plane_adds_cut_ring(self):
        self.cube()
        result = call("Cube", "bisect",
                      {"plane_co": [0, 0, 0], "plane_no": [0, 0, 1]})
        self.assertEqual(result["cut_verts"], 4)
        self.assertEqual(result["before"]["verts"], 8)
        self.assertEqual(result["after"]["verts"], 12)
        self.assertEqual(result["plane_co"], [0.0, 0.0, 0.0])
        self.assertEqual(result["plane_no"], [0.0, 0.0, 1.0])

    def test_bisect_cut_points_lie_on_the_plane(self):
        self.cube()
        call("Cube", "bisect", {"plane_co": [0, 0, 0], "plane_no": [0, 0, 1]})
        data = bpy.data.objects.get("Cube").data
        self.assertEqual(len(data.vertices), 12)
        for vertex in data.vertices[8:]:
            self.assertAlmostEqual(vertex.co[2], 0.0, places=6)
            self.assertAlmostEqual(abs(vertex.co[0]), 0.5, places=6)
            self.assertAlmostEqual(abs(vertex.co[1]), 0.5, places=6)

    def test_bisect_x_plane_cuts_the_x_edges(self):
        self.cube()
        result = call("Cube", "bisect",
                      {"plane_co": [0, 0, 0], "plane_no": [1, 0, 0]})
        self.assertEqual(result["cut_verts"], 4)
        data = bpy.data.objects.get("Cube").data
        for vertex in data.vertices[8:]:
            self.assertAlmostEqual(vertex.co[0], 0.0, places=6)

    def test_bisect_plane_that_misses_leaves_the_mesh_alone(self):
        self.cube()
        result = call("Cube", "bisect",
                      {"plane_co": [0, 0, 10], "plane_no": [0, 0, 1]})
        self.assertEqual(result["cut_verts"], 0)
        self.assertEqual(result["after"]["verts"], 8)
        self.assertEqual(result["after"]["faces"], 6)

    def test_bisect_accepts_clear_flags(self):
        self.cube()
        result = call("Cube", "bisect",
                      {"plane_co": [0, 0, 0], "plane_no": [0, 0, 1],
                       "clear_inner": True, "clear_outer": False})
        # The fake layer keeps both sides; only the call contract is pinned here.
        self.assertEqual(result["cut_verts"], 4)

    # ----------------------------------------------------------------- errors

    def test_bisect_rejects_zero_normal(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "bisect",
                 {"plane_co": [0, 0, 0], "plane_no": [0, 0, 0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_bisect_rejects_missing_plane_arguments(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "bisect", {"plane_no": [0, 0, 1]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cube", "bisect", {"plane_co": [0, 0, 0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_bisect_rejects_two_component_vectors(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "bisect", {"plane_co": [0, 0], "plane_no": [0, 0, 1]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cube", "bisect", {"plane_co": [0, 0, 0], "plane_no": [0, 1]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_bisect_rejects_non_boolean_clear_flags(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "bisect",
                 {"plane_co": [0, 0, 0], "plane_no": [0, 0, 1],
                  "clear_inner": "yes"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cube", "bisect",
                 {"plane_co": [0, 0, 0], "plane_no": [0, 0, 1],
                  "clear_outer": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_bisect_rejects_non_mesh_target(self):
        empty = bpy.data.objects.new("Empty1", None)
        bpy.context.scene.collection.objects.link(empty)
        with self.assertRaises(CommandError) as caught:
            call("Empty1", "bisect", {"plane_co": [0, 0, 0], "plane_no": [0, 0, 1]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_bisect_rejects_clearing_both_sides(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "bisect", {"plane_co": [0, 0, 0], "plane_no": [0, 0, 1],
                                    "clear_inner": True, "clear_outer": True})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_bisect_rejects_non_finite_plane(self):
        self.cube()
        for props in ({"plane_co": [0, 0, 0], "plane_no": ["nan", 0, 1]},
                      {"plane_co": ["inf", 0, 0], "plane_no": [0, 0, 1]}):
            with self.assertRaises(CommandError) as caught:
                call("Cube", "bisect", props)
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_bisect_is_in_the_catalog(self):
        verbs = domains.catalog("mesh")["verbs"]
        self.assertIn("bisect", verbs)
        self.assertEqual(sorted(domains.catalog("mesh", "bisect")["props"]),
                         ["clear_inner", "clear_outer", "plane_co", "plane_no"])


if __name__ == "__main__":
    unittest.main()

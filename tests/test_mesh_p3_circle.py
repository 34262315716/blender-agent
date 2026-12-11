"""Circle (P3): mesh.circle arranges picked vertices onto a circle.

LoopTools' Circle keeps every vertex's angle around the selection centre and
pushes it onto the requested radius. The plane comes from the average normal of
the touching faces (Z when the selection has no faces, e.g. loose points).
"""

from __future__ import annotations

import math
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

TAU = 2.0 * math.pi


def call(target, verb, props=None):
    return domains.edit(target, "mesh", verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


def scattered_ring(count=8):
    """Points every 45 degrees with alternating radii; the centre stays at 0."""
    points = []
    for index in range(count):
        angle = TAU * index / count
        radius = 0.5 if index % 2 == 0 else 1.0
        points.append((radius * math.cos(angle), radius * math.sin(angle), 0.0))
    return points


class CircleCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def make(self, name, verts, faces=None, edges=None):
        data = bpy.data.meshes.new(name)
        data.from_pydata(verts, edges or [], faces or [])
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    # ---------------------------------------------------------------- normal

    def test_circle_places_scattered_points_on_the_radius(self):
        self.make("Ring", scattered_ring())
        result = call("Ring", "circle", {"verts": list(range(8)), "radius": 1.0})
        self.assertEqual(result["verts"], 8)
        self.assertAlmostEqual(result["radius"], 1.0, places=9)
        data = bpy.data.objects.get("Ring").data
        center = result["center"]
        for vertex in data.vertices:
            self.assertAlmostEqual(math.dist(tuple(vertex.co), center), 1.0,
                                   places=6)
            self.assertAlmostEqual(vertex.co[2], 0.0, places=6)

    def test_circle_spacing_becomes_even(self):
        self.make("Ring", scattered_ring())
        result = call("Ring", "circle", {"verts": list(range(8)), "radius": 1.0})
        data = bpy.data.objects.get("Ring").data
        center = result["center"]
        angles = sorted(math.atan2(vertex.co[1] - center[1],
                                   vertex.co[0] - center[0])
                        for vertex in data.vertices)
        for index in range(8):
            gap = (angles[(index + 1) % 8] - angles[index]) % TAU
            self.assertAlmostEqual(gap, TAU / 8.0, places=4)

    def test_circle_default_radius_is_the_average(self):
        self.make("Ring", scattered_ring())
        result = call("Ring", "circle", {"verts": list(range(8))})
        self.assertAlmostEqual(result["radius"], 0.75, places=6)
        data = bpy.data.objects.get("Ring").data
        for vertex in data.vertices:
            self.assertAlmostEqual(math.dist(tuple(vertex.co), result["center"]),
                                   0.75, places=6)

    def test_circle_uses_the_plane_of_the_touching_faces(self):
        # A quad lying in the XZ plane must stay in that plane (normal = Y).
        self.make("Flat", [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)],
                  faces=[(0, 1, 2, 3)])
        result = call("Flat", "circle", {"verts": [0, 1, 2, 3], "radius": 2.0})
        self.assertAlmostEqual(result["center"][1], 0.0, places=9)
        data = bpy.data.objects.get("Flat").data
        for vertex in data.vertices:
            self.assertAlmostEqual(vertex.co[1], 0.0, places=6)
            self.assertAlmostEqual(math.dist(tuple(vertex.co), result["center"]),
                                   2.0, places=6)

    # ----------------------------------------------------------------- errors

    def test_circle_rejects_fewer_than_three_vertices(self):
        self.make("Pair", [(0, 0, 0), (1, 0, 0)])
        with self.assertRaises(CommandError) as caught:
            call("Pair", "circle", {"verts": [0, 1], "radius": 1.0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_circle_rejects_non_positive_radius(self):
        self.make("Ring", scattered_ring())
        for radius in (0.0, -1.0):
            with self.assertRaises(CommandError) as caught:
                call("Ring", "circle", {"verts": list(range(8)), "radius": radius})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_circle_rejects_out_of_range_index(self):
        self.make("Ring", scattered_ring())
        with self.assertRaises(CommandError) as caught:
            call("Ring", "circle", {"verts": [0, 1, 99], "radius": 1.0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_circle_rejects_non_mesh_target(self):
        empty = bpy.data.objects.new("Empty1", None)
        bpy.context.scene.collection.objects.link(empty)
        with self.assertRaises(CommandError) as caught:
            call("Empty1", "circle", {"verts": [0, 1, 2], "radius": 1.0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_circle_rejects_coincident_points_without_radius(self):
        self.make("Stack", [(1, 1, 1), (1, 1, 1), (1, 1, 1)])
        with self.assertRaises(CommandError) as caught:
            call("Stack", "circle", {"verts": [0, 1, 2]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_circle_spreads_uneven_points_evenly(self):
        # Irregular input angles must still yield a regular octagon; keeping
        # the raw angles would leave a lopsided ring.
        angles = [3, 41, 77, 130, 168, 205, 262, 330]
        points = [(math.cos(math.radians(angle)), math.sin(math.radians(angle)), 0.0)
                  for angle in angles]
        self.make("Ring", points)
        result = call("Ring", "circle", {"verts": list(range(8)), "radius": 1.0})
        data = bpy.data.objects.get("Ring").data
        # Angles are measured around the verb's own centre: the average of
        # irregular points is not the origin, so using (0, 0) would misread
        # a perfectly even ring.
        center = result["center"]
        placed = sorted(
            math.degrees(math.atan2(vertex.co[1] - center[1],
                                    vertex.co[0] - center[0])) % 360.0
            for vertex in data.vertices)
        gaps = [(placed[(index + 1) % 8] - placed[index]) % 360.0 for index in range(8)]
        for gap in gaps:
            self.assertAlmostEqual(gap, 45.0, places=4)

    def test_circle_rejects_non_finite_radius(self):
        self.make("Ring", scattered_ring())
        for bad in ("nan", "inf", float("inf")):
            with self.assertRaises(CommandError) as caught:
                call("Ring", "circle", {"verts": list(range(8)), "radius": bad})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_circle_is_in_the_catalog(self):
        verbs = domains.catalog("mesh")["verbs"]
        self.assertIn("circle", verbs)
        self.assertEqual(sorted(domains.catalog("mesh", "circle")["props"]),
                         ["radius", "verts"])


if __name__ == "__main__":
    unittest.main()

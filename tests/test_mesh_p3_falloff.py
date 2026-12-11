"""Falloff (P3): proportional editing on mesh.transform.

falloff_radius turns the 4x4 matrix into a proportional edit: every vertex
moves by weight * (matrix @ co - co), with the weight falling from 1 at the
center to 0 on the radius. Without a radius the matrix is applied verbatim,
which keeps the pre-falloff behaviour.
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


def lift(amount):
    return [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, amount], [0, 0, 0, 1]]


# Distances from the origin: 0, 1, 2, 3 and 4 units along different axes.
CROSS_VERTS = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 2.0, 0.0),
               (-3.0, 0.0, 0.0), (0.0, -4.0, 0.0)]


class FalloffCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def make(self, name, verts, faces=None):
        data = bpy.data.meshes.new(name)
        data.from_pydata(verts, [], faces or [])
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    def cross(self, name="Cross"):
        return self.make(name, CROSS_VERTS)

    # ---------------------------------------------------------------- normal

    def test_falloff_translation_decreases_with_distance(self):
        self.cross()
        result = call("Cross", "transform", {
            "verts": [0, 1, 2, 3, 4], "center": [0, 0, 0],
            "falloff_radius": 5.0, "falloff_type": "LINEAR",
            "matrix": lift(0.5)})
        self.assertEqual(result["moved"], 5)
        self.assertEqual(result["affected"], 5)
        self.assertTrue(result["falloff"]["enabled"])
        self.assertAlmostEqual(result["falloff"]["radius"], 5.0)
        data = bpy.data.objects.get("Cross").data
        expected = {0: 0.5, 1: 0.4, 2: 0.3, 3: 0.2, 4: 0.1}
        for index, height in expected.items():
            self.assertAlmostEqual(data.vertices[index].co[2], height, places=6)

    def test_falloff_radius_bounds_the_affected_vertices(self):
        self.cross()
        result = call("Cross", "transform", {
            "verts": [0, 1, 2, 3, 4], "center": [0, 0, 0],
            "falloff_radius": 2.5, "falloff_type": "LINEAR",
            "matrix": lift(0.5)})
        self.assertEqual(result["affected"], 3)
        data = bpy.data.objects.get("Cross").data
        self.assertAlmostEqual(data.vertices[3].co[2], 0.0, places=9)
        self.assertAlmostEqual(data.vertices[4].co[2], 0.0, places=9)

    def test_falloff_types_shape_the_weight(self):
        expected = {"LINEAR": 0.75, "SMOOTH": 0.84375, "SPHERE": 0.9682458,
                    "ROOT": 0.8660254, "CONSTANT": 1.0}
        for kind, weight in expected.items():
            name = "Probe" + kind
            self.make(name, [(1.0, 0.0, 0.0)])
            call(name, "transform", {
                "verts": [0], "center": [0, 0, 0], "falloff_radius": 4.0,
                "falloff_type": kind, "matrix": lift(1.0)})
            height = bpy.data.objects.get(name).data.vertices[0].co[2]
            self.assertAlmostEqual(height, weight, places=5,
                                   msg=f"{kind} weight")

    def test_falloff_invert_flips_the_weight(self):
        self.make("Pair", [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
        result = call("Pair", "transform", {
            "verts": [0, 1], "center": [0, 0, 0], "falloff_radius": 2.0,
            "falloff_type": "LINEAR", "falloff_invert": True,
            "matrix": lift(0.5)})
        self.assertTrue(result["falloff"]["invert"])
        data = bpy.data.objects.get("Pair").data
        self.assertAlmostEqual(data.vertices[0].co[2], 0.0, places=9)
        self.assertAlmostEqual(data.vertices[1].co[2], 0.5, places=9)

    def test_without_falloff_the_matrix_is_applied_verbatim(self):
        self.cross()
        result = call("Cross", "transform", {
            "verts": [0, 1, 2, 3, 4], "matrix": lift(0.5)})
        self.assertFalse(result["falloff"]["enabled"])
        self.assertEqual(result["affected"], 5)
        data = bpy.data.objects.get("Cross").data
        for vertex in data.vertices:
            self.assertAlmostEqual(vertex.co[2], 0.5, places=9)

    def test_default_center_is_the_selection_centre(self):
        # Symmetric plus sign: the average of the five vertices is the origin.
        self.make("Plus", [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (-1.0, 0.0, 0.0),
                           (0.0, 1.0, 0.0), (0.0, -1.0, 0.0)])
        result = call("Plus", "transform", {
            "verts": [0, 1, 2, 3, 4], "falloff_radius": 5.0,
            "matrix": lift(0.5)})
        for axis in range(3):
            self.assertAlmostEqual(result["falloff"]["center"][axis], 0.0,
                                   places=9)

    def test_cube_top_face_corners_lift_less_than_the_centre(self):
        # Top face of a unit cube plus its centre vertex: radius 1, centre +0.5.
        self.make("Top", [(0.0, 0.0, 0.0), (0.5, 0.5, 0.0), (-0.5, 0.5, 0.0),
                          (-0.5, -0.5, 0.0), (0.5, -0.5, 0.0)])
        result = call("Top", "transform", {
            "verts": [0, 1, 2, 3, 4], "center": [0, 0, 0],
            "falloff_radius": 1.0, "falloff_type": "LINEAR",
            "matrix": lift(0.5)})
        self.assertEqual(result["affected"], 5)
        data = bpy.data.objects.get("Top").data
        self.assertAlmostEqual(data.vertices[0].co[2], 0.5, places=6)
        corner = 0.5 * (1.0 - 0.70710678)
        for index in (1, 2, 3, 4):
            self.assertAlmostEqual(data.vertices[index].co[2], corner, places=6)
            self.assertLess(data.vertices[index].co[2], data.vertices[0].co[2])

    # ----------------------------------------------------------------- errors

    def test_falloff_rejects_non_positive_radius(self):
        self.cross()
        for radius in (0.0, -2.0):
            with self.assertRaises(CommandError) as caught:
                call("Cross", "transform", {
                    "verts": [0], "falloff_radius": radius,
                    "matrix": lift(0.5)})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_falloff_rejects_unknown_type(self):
        self.cross()
        with self.assertRaises(CommandError) as caught:
            call("Cross", "transform", {
                "verts": [0], "falloff_radius": 1.0,
                "falloff_type": "SHARP", "matrix": lift(0.5)})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cross", "transform", {
                "verts": [0], "falloff_type": "SHARP", "matrix": lift(0.5)})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_falloff_rejects_non_boolean_invert(self):
        self.cross()
        with self.assertRaises(CommandError) as caught:
            call("Cross", "transform", {
                "verts": [0], "falloff_radius": 1.0,
                "falloff_invert": "yes", "matrix": lift(0.5)})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_falloff_rejects_non_finite_inputs(self):
        # "nan"/"inf" parse through float() without raising, so the verb must
        # check finiteness itself or it writes NaN coordinates.
        self.cross()
        for bad_radius in ("nan", "inf", float("nan"), float("inf")):
            with self.assertRaises(CommandError) as caught:
                call("Cross", "transform", {
                    "verts": [0], "center": [0, 0, 0],
                    "falloff_radius": bad_radius, "matrix": lift(0.5)})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        for bad_center in ([float("inf"), 0.0, 0.0], ["nan", 0.0, 0.0]):
            with self.assertRaises(CommandError) as caught:
                call("Cross", "transform", {
                    "verts": [0], "center": bad_center,
                    "falloff_radius": 1.0, "matrix": lift(0.5)})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_falloff_is_in_the_catalog(self):
        props = domains.catalog("mesh", "transform")["props"]
        for key in ("center", "falloff_radius", "falloff_type", "falloff_invert"):
            self.assertIn(key, props)


if __name__ == "__main__":
    unittest.main()

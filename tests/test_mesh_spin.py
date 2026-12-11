"""Spin (P2): mesh.spin sweeps the picked faces around an axis.

Angles are degrees at the verb boundary and radians inside bmesh.ops.spin.
The fake bmesh's spin (tests/fake_bpy.py) applies math.radians() to whatever
angle it receives, so under the fake a radian value is converted twice and the
copies only move a few degrees. These tests therefore assert rotation-invariant
facts (counts, preserved radius / axial coordinate) and pin the radians
conversion with a spy on bmesh.ops.spin; the real-Blender smoke run is the
authority on the actual swept geometry. Real Blender also bridges consecutive
steps with side faces, while the fake only copies the profile faces.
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

import bmesh  # noqa: E402  (the fake installed above)
import bpy  # noqa: E402  (the fake installed above)
from bkit import domains  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402

CUBE_VERTS = [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5),
              (-0.5, 0.5, -0.5), (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5),
              (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)]
CUBE_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
              (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def call(target, verb, props=None):
    return domains.edit(target, "mesh", verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


def distance(point, other):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(point, other)))


class SpinCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def mesh_object(self, name, verts, faces=None, edges=None):
        data = bpy.data.meshes.new(name)
        data.from_pydata(verts, edges or [], faces or [])
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    def profile(self, name="Profile"):
        # A quad offset from the Z axis, so a spin leaves a visible ring.
        return self.mesh_object(name,
                                [(1.0, 0.0, -0.2), (1.0, 0.0, 0.2),
                                 (1.4, 0.0, 0.2), (1.4, 0.0, -0.2)],
                                [(0, 1, 2, 3)])

    def cube(self, name="Cube"):
        return self.mesh_object(name, CUBE_VERTS, CUBE_FACES)

    def vertices(self, name):
        return [tuple(vertex.co)
                for vertex in bpy.data.objects.get(name).data.vertices]

    def non_mesh(self, name="Cam"):
        return fake_bpy.link_new_object(name, type_="CAMERA")


class SpinSweepTest(SpinCase):
    def test_seven_steps_make_a_ring(self):
        self.profile()
        result = call("Profile", "spin", {"steps": 7, "angle": 350})
        self.assertEqual("Profile", result["object"])
        self.assertEqual(7, result["steps"])
        self.assertEqual(350.0, result["angle"])
        self.assertEqual(1, result["faces"])
        self.assertEqual({"verts": 4, "edges": 4, "faces": 1}, result["before"])
        self.assertEqual(32, result["after"]["verts"])
        self.assertEqual(8, result["after"]["faces"])
        self.assertEqual({"verts": 28, "faces": 7}, result["added"])
        verts = self.vertices("Profile")
        # Rotation about the default Z axis keeps the radius and the z level,
        # so the eight copies form one ring profile.
        self.assertEqual([1.0, 1.4],
                         sorted({round(math.hypot(x, y), 6) for x, y, _ in verts}))
        self.assertEqual([-0.2, 0.2], sorted({round(z, 6) for _, _, z in verts}))
        # Non-zero angle: every copy moved away from its source vertex.
        originals = verts[:4]
        for vertex in verts[4:]:
            self.assertTrue(all(distance(vertex, original) > 1e-4
                                for original in originals))

    def test_defaults_are_six_steps_and_360(self):
        self.cube()
        result = call("Cube", "spin", {})
        self.assertEqual(6, result["steps"])
        self.assertEqual(360.0, result["angle"])
        self.assertEqual(6, result["faces"])
        self.assertEqual({"verts": 8, "edges": 12, "faces": 6}, result["before"])
        self.assertEqual({"verts": 48, "faces": 36}, result["added"])
        self.assertEqual(56, result["after"]["verts"])
        self.assertEqual(42, result["after"]["faces"])

    def test_steps_one_is_a_single_rotated_copy(self):
        self.profile()
        result = call("Profile", "spin", {"steps": 1, "angle": 90})
        self.assertEqual({"verts": 4, "faces": 1}, result["added"])
        self.assertEqual(8, result["after"]["verts"])
        self.assertEqual(8, result["after"]["edges"])
        self.assertEqual(2, result["after"]["faces"])

    def test_custom_center_and_angle(self):
        self.mesh_object("Square", [(2, 1, 0), (3, 1, 0), (3, 2, 0), (2, 2, 0)],
                         [(0, 1, 2, 3)])
        result = call("Square", "spin",
                      {"steps": 1, "angle": 90, "center": [1, 1, 0]})
        self.assertEqual(8, result["after"]["verts"])
        verts = self.vertices("Square")
        # Rotation about the given centre preserves each vertex's distance to
        # it; spinning about the origin instead would change these distances.
        expected = [distance(vertex, (1, 1, 0)) for vertex in verts[:4]]
        actual = [distance(vertex, (1, 1, 0)) for vertex in verts[4:]]
        for want, got in zip(expected, actual):
            self.assertAlmostEqual(want, got, places=9)
        self.assertTrue(any(distance(vertex, source) > 1e-4
                            for source, vertex in zip(verts[:4], verts[4:])))

    def test_axis_x_rotates_in_the_yz_plane(self):
        self.mesh_object("Wall", [(0, 1, 0), (0, 2, 0), (0, 2, 1), (0, 1, 1)],
                         [(0, 1, 2, 3)])
        result = call("Wall", "spin", {"steps": 1, "angle": 90, "axis": "X"})
        self.assertEqual({"verts": 4, "faces": 1}, result["added"])
        verts = self.vertices("Wall")
        # An X spin keeps x fixed; if the axis were ignored (default Z) the
        # copies would pick up a non-zero x.
        self.assertTrue(all(abs(vertex[0]) <= 1e-9 for vertex in verts))
        expected = [math.hypot(y, z) for _, y, z in verts[:4]]
        actual = [math.hypot(y, z) for _, y, z in verts[4:]]
        for want, got in zip(expected, actual):
            self.assertAlmostEqual(want, got, places=9)
        self.assertTrue(any(distance(vertex, source) > 1e-4
                            for source, vertex in zip(verts[:4], verts[4:])))

    def test_axis_accepts_three_numbers(self):
        self.profile()
        result = call("Profile", "spin",
                      {"steps": 1, "angle": 90, "axis": [0, 0, 2]})
        self.assertEqual({"verts": 4, "faces": 1}, result["added"])

    def test_explicit_faces_only_spin_the_picked_face(self):
        self.cube()
        result = call("Cube", "spin", {"faces": [1], "steps": 2, "angle": 90})
        self.assertEqual(1, result["faces"])
        self.assertEqual({"verts": 8, "faces": 2}, result["added"])
        self.assertEqual(8, result["after"]["faces"])

    def test_use_duplicate_is_accepted(self):
        self.profile()
        result = call("Profile", "spin",
                      {"steps": 2, "angle": 90, "use_duplicate": True})
        self.assertEqual({"verts": 8, "faces": 2}, result["added"])

    def test_catalog_lists_spin(self):
        entry = domains.catalog("mesh")
        self.assertIn("spin", entry["verbs"])
        self.assertEqual(["angle", "axis", "center", "faces", "steps",
                          "use_duplicate"], entry["verbs"]["spin"])

    def test_spin_gets_radians_and_normalised_arguments(self):
        self.profile()
        captured = {}
        original = bmesh.ops.spin

        def spy(mesh, **kwargs):
            captured.update(kwargs)
            return original(mesh, **kwargs)

        bmesh.ops.spin = spy
        try:
            call("Profile", "spin", {"steps": 3, "angle": 90, "center": [1, 2, 3],
                                     "axis": "X", "faces": [0],
                                     "use_duplicate": True})
        finally:
            bmesh.ops.spin = staticmethod(original)
        self.assertAlmostEqual(math.radians(90), captured["angle"])
        self.assertEqual((1.0, 2.0, 3.0), tuple(captured["cent"]))
        self.assertEqual((1.0, 0.0, 0.0), tuple(captured["axis"]))
        self.assertEqual(3, captured["steps"])
        self.assertTrue(captured["use_duplicate"])


class SpinRejectionTest(SpinCase):
    def unchanged(self, name, counts):
        mesh = bpy.data.objects.get(name).data
        self.assertEqual(counts, {"verts": len(mesh.vertices),
                                  "edges": len(mesh.edges),
                                  "faces": len(mesh.polygons)})

    def test_non_mesh_objects_are_rejected(self):
        self.non_mesh()
        with self.assertRaises(CommandError) as caught:
            call("Cam", "spin", {})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))

    def test_mesh_without_faces_is_rejected(self):
        self.mesh_object("Wire", [(0, 0, 0), (1, 0, 0), (1, 1, 0)], [],
                         [(0, 1), (1, 2), (2, 0)])
        with self.assertRaises(CommandError) as caught:
            call("Wire", "spin", {})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))
        self.assertEqual(0, len(bpy.data.objects.get("Wire").data.polygons))

    def test_empty_face_list_is_rejected(self):
        self.profile()
        with self.assertRaises(CommandError) as caught:
            call("Profile", "spin", {"faces": []})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))
        self.unchanged("Profile", {"verts": 4, "edges": 4, "faces": 1})

    def test_out_of_range_face_is_rejected(self):
        self.profile()
        with self.assertRaises(CommandError) as caught:
            call("Profile", "spin", {"faces": [5]})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))
        self.unchanged("Profile", {"verts": 4, "edges": 4, "faces": 1})

    def test_zero_steps_are_rejected(self):
        self.profile()
        with self.assertRaises(CommandError) as caught:
            call("Profile", "spin", {"steps": 0})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))
        self.unchanged("Profile", {"verts": 4, "edges": 4, "faces": 1})

    def test_fractional_steps_are_rejected(self):
        self.profile()
        with self.assertRaises(CommandError) as caught:
            call("Profile", "spin", {"steps": 2.5})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))

    def test_non_finite_angle_is_rejected(self):
        self.profile()
        for angle in (float("inf"), float("-inf"), float("nan")):
            with self.subTest(angle=angle):
                with self.assertRaises(CommandError) as caught:
                    call("Profile", "spin", {"angle": angle})
                self.assertEqual("E_BAD_ARGS", code(caught.exception))
        self.unchanged("Profile", {"verts": 4, "edges": 4, "faces": 1})

    def test_bad_axis_is_rejected(self):
        self.profile()
        for axis in ("W", "Zebra", [0, 0, 0], [1, 2], [1, "a", 3]):
            with self.subTest(axis=axis):
                with self.assertRaises(CommandError) as caught:
                    call("Profile", "spin", {"axis": axis})
                self.assertEqual("E_BAD_ARGS", code(caught.exception))
        self.unchanged("Profile", {"verts": 4, "edges": 4, "faces": 1})

    def test_bad_center_is_rejected(self):
        self.profile()
        with self.assertRaises(CommandError) as caught:
            call("Profile", "spin", {"center": [1, 2]})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))

    def test_use_duplicate_must_be_boolean(self):
        self.profile()
        with self.assertRaises(CommandError) as caught:
            call("Profile", "spin", {"use_duplicate": "yes"})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))


if __name__ == "__main__":
    unittest.main()

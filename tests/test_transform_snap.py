"""transform.snap: move an object origin onto a grid point, the 3D cursor, a
reference vertex or a reference surface.

Runs against tests/fake_bpy.py so the real domain code executes in a plain
unittest process; the Blender-side behaviour is checked by tests/blender_p2_check.py.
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

import bpy  # noqa: E402  (the fake)
from bkit import domains  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class SnapTestCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        bpy.context.scene.cursor.location = [0.0, 0.0, 0.0]

    def tearDown(self):
        bpy.context.scene.cursor.location = [0.0, 0.0, 0.0]

    def mesh(self, name, verts, faces, location=(0.0, 0.0, 0.0)):
        return call(name, "object", "create", {"verts": verts, "faces": faces,
                                               "location": list(location)})

    def empty(self, name, location=(0.0, 0.0, 0.0)):
        return call(name, "object", "create", {"type": "EMPTY",
                                               "location": list(location)})

    def location(self, name):
        obj = bpy.data.objects.get(name)
        self.assertIsNotNone(obj, f"object {name!r} is missing")
        return [round(float(value), 6) for value in obj.location]

    def coords(self, name):
        obj = bpy.data.objects.get(name)
        self.assertIsNotNone(obj, f"object {name!r} is missing")
        return [[round(float(axis), 6) for axis in vertex.co]
                for vertex in obj.data.vertices]


class TransformSnapTest(SnapTestCase):
    def test_grid_mode_is_the_default_and_moves_only_the_origin(self):
        self.mesh("Box", [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], [[0, 1, 2, 3]],
                  location=[1.4, -2.6, 0.5])
        before_verts = self.coords("Box")
        result = call("Box", "transform", "snap", {})
        self.assertEqual(self.location("Box"), [1.0, -3.0, 1.0])
        self.assertEqual(result["snapped"], ["Box", "GRID"])
        self.assertEqual(result["mode"], "GRID")
        self.assertEqual(result["axis"], "ALL")
        self.assertEqual([round(value, 6) for value in result["before"]["location"]],
                         [1.4, -2.6, 0.5])
        for expected, actual in zip([-0.4, -0.4, 0.5], result["delta"]):
            self.assertAlmostEqual(expected, actual, places=5)
        # Snapping the origin must not weld or move the mesh vertices.
        self.assertEqual(self.coords("Box"), before_verts)

    def test_grid_size_scales_the_lattice(self):
        self.empty("Mover", location=[1.3, 0.2, -0.7])
        result = call("Mover", "transform", "snap",
                      {"mode": "grid", "grid_size": 0.5})
        self.assertEqual(result["mode"], "GRID")
        self.assertEqual(self.location("Mover"), [1.5, 0.0, -0.5])

    def test_cursor_mode_lands_on_the_3d_cursor(self):
        self.empty("Mover", location=[1.0, 2.0, 3.0])
        bpy.context.scene.cursor.location = [4.0, -5.0, 0.25]
        result = call("Mover", "transform", "snap", {"mode": "CURSOR"})
        self.assertEqual(self.location("Mover"), [4.0, -5.0, 0.25])
        self.assertEqual(result["snapped"], ["Mover", "CURSOR"])

    def test_vertex_mode_uses_the_nearest_vertex(self):
        self.mesh("Ref", [[5, 0, 0], [0, 0, 0], [0, 3, 0]], [[0, 1, 2]])
        self.empty("Mover", location=[4.6, 0.1, 0.0])
        result = call("Mover", "transform", "snap", {"mode": "VERTEX", "to": "Ref"})
        self.assertEqual(self.location("Mover"), [5.0, 0.0, 0.0])
        self.assertEqual(result["snapped"], ["Mover", "Ref"])

    def test_vertex_mode_converts_reference_vertices_to_world_space(self):
        self.mesh("Ref", [[0, 0, 0], [2, 0, 0], [0, 2, 0]], [[0, 1, 2]],
                  location=[10.0, 0.0, 0.0])
        self.empty("Mover", location=[11.6, 0.1, 0.0])
        call("Mover", "transform", "snap", {"mode": "VERTEX", "to": "Ref"})
        self.assertEqual(self.location("Mover"), [12.0, 0.0, 0.0])

    def test_surface_mode_lands_on_the_nearest_surface_point(self):
        self.mesh("Floor", [[0, 0, 0], [2, 0, 0], [2, 2, 0], [0, 2, 0]],
                  [[0, 1, 2, 3]], location=[10.0, 0.0, 0.0])
        self.empty("Mover", location=[11.0, 5.0, 4.0])
        result = call("Mover", "transform", "snap", {"mode": "SURFACE", "to": "Floor"})
        self.assertEqual(self.location("Mover"), [11.0, 2.0, 0.0])
        self.assertEqual(result["snapped"], ["Mover", "Floor"])

    def test_axis_limits_the_change_to_one_component(self):
        self.empty("Mover", location=[1.4, 2.6, 3.2])
        result = call("Mover", "transform", "snap", {"mode": "CURSOR", "axis": "X"})
        self.assertEqual(result["axis"], "X")
        self.assertEqual(self.location("Mover"), [0.0, 2.6, 3.2])
        self.assertEqual([round(value, 6) for value in result["delta"]], [-1.4, 0.0, 0.0])

    def test_axis_y_with_grid_keeps_the_other_components(self):
        self.empty("Mover", location=[1.4, 2.6, 3.2])
        call("Mover", "transform", "snap", {"mode": "GRID", "axis": "Y"})
        self.assertEqual(self.location("Mover"), [1.4, 3.0, 3.2])

    def test_snap_is_in_the_transform_catalog(self):
        self.assertIn("snap", domains.catalog("transform")["verbs"])
        props = domains.catalog("transform", "snap")["props"]
        self.assertEqual(sorted(props), ["align_axis", "axis", "grid_size", "mode", "space", "to"])

    def test_invalid_alignment_does_not_move_object(self):
        self.empty("Mover", [1, 2, 3])
        for props in ({"align_axis": "X"}, {"mode": "SURFACE", "align_axis": "W"},
                      {"mode": "SURFACE", "axis": "Y", "align_axis": "-Z"}):
            with self.assertRaises(CommandError):
                call("Mover", "transform", "snap", props)
            self.assertEqual(self.location("Mover"), [1, 2, 3])


class TransformSnapErrorTest(SnapTestCase):
    def test_unknown_mode_is_bad_args(self):
        self.empty("Mover")
        with self.assertRaises(CommandError) as caught:
            call("Mover", "transform", "snap", {"mode": "GLUE"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_vertex_without_to_is_bad_args(self):
        self.empty("Mover")
        with self.assertRaises(CommandError) as caught:
            call("Mover", "transform", "snap", {"mode": "VERTEX"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_surface_without_to_is_bad_args(self):
        self.empty("Mover")
        with self.assertRaises(CommandError) as caught:
            call("Mover", "transform", "snap", {"mode": "SURFACE"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_missing_reference_object_is_not_found(self):
        self.empty("Mover")
        with self.assertRaises(CommandError) as caught:
            call("Mover", "transform", "snap", {"mode": "VERTEX", "to": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_reference_without_geometry_is_bad_args(self):
        self.empty("Pivot")
        self.empty("Mover")
        with self.assertRaises(CommandError) as vertex:
            call("Mover", "transform", "snap", {"mode": "VERTEX", "to": "Pivot"})
        self.assertEqual(code(vertex.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as surface:
            call("Mover", "transform", "snap", {"mode": "SURFACE", "to": "Pivot"})
        self.assertEqual(code(surface.exception), "E_BAD_ARGS")

    def test_unknown_axis_is_bad_args(self):
        self.empty("Mover")
        with self.assertRaises(CommandError) as caught:
            call("Mover", "transform", "snap", {"mode": "GRID", "axis": "W"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_grid_size_must_be_positive_and_finite(self):
        self.empty("Mover")
        # inf slipped through the old "not > 0" check and turned the location
        # into NaN; nan is rejected by the float coercion before this verb.
        for bad in (0.0, -1.0, float("inf"), float("nan")):
            with self.assertRaises(CommandError) as caught:
                call("Mover", "transform", "snap", {"mode": "GRID", "grid_size": bad})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Tests for the curve.bevel profile/object parameters, NURBS point weights
and the lattice domain, all against the in-memory bpy.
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

import fake_bpy_objects  # noqa: E402

fake_bpy_objects.install()

import fake_bpy_lattice  # noqa: E402

fake_bpy_lattice.install()

import bpy  # noqa: E402  (the fake)
from bkit import domains, domains_curves, domains_lattice  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class FakeBpyTestCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        fake_bpy_objects.reset()
        fake_bpy_lattice.reset()

    def curve_data(self, name):
        return bpy.data.objects.get(name).data


class CurveBevelTest(FakeBpyTestCase):
    def make_path(self, name="Path", points=None):
        return call(name, "curve", "create", {
            "kind": "POLY",
            "points": points or [[0.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, 0.0, 2.0]],
        })

    def make_section(self, name="Section"):
        call(name, "curve", "create", {
            "kind": "POLY", "dimensions": "2D",
            "points": [[-0.2, -0.1, 0.0], [0.2, -0.1, 0.0],
                       [0.2, 0.1, 0.0], [-0.2, 0.1, 0.0]],
        })
        call(name, "curve", "cyclic", {"closed": True})
        return bpy.data.objects.get(name)

    def test_bevel_object_and_taper_object(self):
        self.make_path()
        section = self.make_section()
        result = call("Path", "curve", "bevel", {"bevel_object": "Section"})
        self.assertEqual(result["bevel_mode"], "OBJECT")
        self.assertEqual(result["bevel_object"], "Section")
        data = self.curve_data("Path")
        self.assertEqual(data.bevel_mode, "OBJECT")
        self.assertIs(data.bevel_object, section)
        tapered = call("Path", "curve", "bevel", {"taper_object": "Section"})
        self.assertEqual(tapered["taper_object"], "Section")
        self.assertIs(self.curve_data("Path").taper_object, section)

    def test_bevel_object_must_be_a_curve(self):
        self.make_path()
        fake_bpy.link_new_object("Mesh")
        with self.assertRaises(CommandError) as caught:
            call("Path", "curve", "bevel", {"bevel_object": "Mesh"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Path", "curve", "bevel", {"bevel_object": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        with self.assertRaises(CommandError) as caught:
            call("Path", "curve", "bevel", {"bevel_object": "Path"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.make_section()
        with self.assertRaises(CommandError) as caught:
            call("Path", "curve", "bevel",
                 {"bevel_object": "Section", "bevel_mode": "ROUND"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_bevel_profile_shapes_the_sweep(self):
        self.make_path("A")
        result = call("A", "curve", "bevel", {"bevel_profile": 0.25})
        self.assertEqual(result["bevel_mode"], "PROFILE")
        self.assertAlmostEqual(result["bevel_profile"], 0.25)
        data = self.curve_data("A")
        self.assertEqual(data.bevel_mode, "PROFILE")
        points = [(round(point.location[0], 3), round(point.location[1], 3))
                  for point in data.bevel_profile.points]
        self.assertIn((0.0, 0.0), points)
        self.assertIn((1.0, 1.0), points)
        self.assertIn((0.5, 0.25), points)

        self.make_path("B")
        call("B", "curve", "bevel", {"bevel_profile": 0.75})
        points = [(round(point.location[0], 3), round(point.location[1], 3))
                  for point in self.curve_data("B").bevel_profile.points]
        self.assertIn((0.5, 0.75), points)
        self.assertNotIn((0.5, 0.25), points)

    def test_bevel_profile_validation(self):
        self.make_path()
        for value in (-0.1, 1.5):
            with self.assertRaises(CommandError) as caught:
                call("Path", "curve", "bevel", {"bevel_profile": value})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Path", "curve", "bevel",
                 {"bevel_profile": 0.5, "bevel_mode": "ROUND"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Path", "curve", "bevel", {"bevel_mode": "SQUARE"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_bevel_keeps_round_parameters(self):
        self.make_path()
        result = call("Path", "curve", "bevel",
                      {"depth": 0.3, "resolution": 2, "fill_mode": "FULL"})
        self.assertEqual(result["bevel_mode"], "ROUND")
        self.assertAlmostEqual(result["bevel_depth"], 0.3)
        self.assertEqual(result["bevel_resolution"], 2)
        self.assertEqual(result["fill_mode"], "FULL")


class CurveWeightTest(FakeBpyTestCase):
    def test_nurbs_weight_roundtrip(self):
        call("Nurbs", "curve", "create", {
            "kind": "NURBS",
            "points": [[0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [1.0, 1.0, 0.0]],
        })
        result = call("Nurbs", "curve", "set_point", {"index": 1, "weight": 2.5})
        self.assertEqual(result["weight"], 2.5)
        point = self.curve_data("Nurbs").splines[0].points[1]
        self.assertAlmostEqual(point.weight, 2.5)

    def test_poly_weight_and_bezier_rejection(self):
        call("Poly", "curve", "create", {
            "kind": "POLY", "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
        })
        call("Poly", "curve", "set_point", {"index": 0, "weight": 0.5})
        self.assertAlmostEqual(self.curve_data("Poly").splines[0].points[0].weight, 0.5)
        with self.assertRaises(CommandError) as caught:
            call("Poly", "curve", "set_point", {"index": 0, "weight": -1.0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

        call("Bezier", "curve", "create", {
            "kind": "BEZIER", "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
        })
        with self.assertRaises(CommandError) as caught:
            call("Bezier", "curve", "set_point", {"index": 0, "weight": 2.0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_weight_survives_remove_point(self):
        call("Nurbs", "curve", "create", {
            "kind": "NURBS",
            "points": [[0.0, 0.0, 0.0], [0.0, 1.0, 0.0],
                       [1.0, 1.0, 0.0], [1.0, 0.0, 0.0]],
        })
        call("Nurbs", "curve", "set_point", {"index": 0, "weight": 2.0})
        call("Nurbs", "curve", "remove_point", {"index": 3})
        point = self.curve_data("Nurbs").splines[0].points[0]
        self.assertAlmostEqual(point.weight, 2.0)
        self.assertEqual(len(self.curve_data("Nurbs").splines[0].points), 3)


class LatticeDomainTest(FakeBpyTestCase):
    def test_create_sets_resolution_and_location(self):
        result = call("Cage", "lattice", "create", {
            "resolution": [3, 3, 3], "location": [1.0, 2.0, 3.0],
        })
        self.assertEqual(result["type"], "LATTICE")
        self.assertEqual(result["resolution"], [3, 3, 3])
        self.assertEqual(result["points"], 27)
        obj = bpy.data.objects.get("Cage")
        self.assertEqual(obj.type, "LATTICE")
        self.assertEqual((obj.data.points_u, obj.data.points_v, obj.data.points_w),
                         (3, 3, 3))
        self.assertEqual(len(obj.data.points), 27)
        self.assertEqual(list(obj.location), [1.0, 2.0, 3.0])
        names = [entry["name"] for entry in domains.catalog()["domains"]]
        self.assertIn("lattice", names)
        self.assertEqual(sorted(domains.catalog("lattice")["verbs"]),
                         ["create", "info", "list", "set", "set_point"])
        self.assertIn("resolution", domains.catalog("lattice", "create")["props"])

    def test_set_resolution_interpolation_and_outside(self):
        call("Cage", "lattice", "create", {})
        result = call("Cage", "lattice", "set", {
            "resolution_u": 5, "resolution_v": 5, "resolution_w": 5,
            "interpolation_type": "KEY_LINEAR", "use_outside": True,
        })
        self.assertEqual(result["resolution"], [5, 5, 5])
        self.assertEqual(result["points"], 125)
        self.assertTrue(result["points_reset"])
        self.assertEqual(result["interpolation_type"], ["KEY_LINEAR"] * 3)
        self.assertTrue(result["use_outside"])
        data = bpy.data.objects.get("Cage").data
        self.assertEqual(len(data.points), 125)
        self.assertEqual(data.interpolation_type_u, "KEY_LINEAR")
        with self.assertRaises(CommandError) as caught:
            call("Cage", "lattice", "set", {"resolution_u": 65})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cage", "lattice", "set", {"resolution_w": 0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cage", "lattice", "set", {"interpolation_type": "SMOOTH"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        per_axis = call("Cage", "lattice", "set", {"interpolation_type_u": "KEY_CARDINAL"})
        self.assertEqual(per_axis["interpolation_type"],
                         ["KEY_CARDINAL", "KEY_LINEAR", "KEY_LINEAR"])

    def test_set_point_uses_3d_index(self):
        call("Cage", "lattice", "create", {"resolution": [3, 3, 3]})
        result = call("Cage", "lattice", "set_point", {
            "index": [2, 1, 0], "co": [0.5, 0.6, 0.7],
        })
        self.assertEqual(result["index"], [2, 1, 0])
        self.assertEqual(result["linear_index"], 2 + 1 * 3 + 0 * 9)
        self.assertEqual(result["co_deform"], [0.5, 0.6, 0.7])
        point = bpy.data.objects.get("Cage").data.points[5]
        self.assertEqual(list(point.co_deform), [0.5, 0.6, 0.7])
        read = call("Cage", "lattice", "list")
        self.assertEqual(read["coords"][5], [0.5, 0.6, 0.7])

        call("Cage", "lattice", "set_point", {"index": [0, 0, 0], "co": [0, 0, 0], "radius": 1.0})
        with self.assertRaises(CommandError) as caught:
            call("Cage", "lattice", "set_point", {"index": [3, 0, 0], "co": [0, 0, 0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cage", "lattice", "set_point", {"index": [0, 0], "co": [0, 0, 0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cage", "lattice", "set_point", {"index": [0, 0, 0], "co": [0, 0, 0],
                                                   "radius": 0.5})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cage", "lattice", "set_point", {"index": [0, 0, 0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_list_named_and_all(self):
        call("Cage", "lattice", "create", {"resolution": [3, 3, 3]})
        call("Cage", "lattice", "set_point", {
            "index": [1, 1, 1], "co": [0.1, 0.2, 0.3],
        })
        detail = call("Cage", "lattice", "list")
        self.assertEqual(detail["resolution"], [3, 3, 3])
        self.assertEqual(detail["points"], 27)
        self.assertEqual(len(detail["coords"]), 27)
        self.assertEqual(detail["coords"][13], [0.1, 0.2, 0.3])
        self.assertFalse(detail["truncated"])
        every = call("", "lattice", "list")
        self.assertEqual(every["count"], 1)
        self.assertEqual(every["lattices"][0]["points"], 27)
        with self.assertRaises(CommandError) as caught:
            call("Ghost", "lattice", "list")
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_info_lists_modifier_users(self):
        call("Cage", "lattice", "create", {"resolution": [3, 3, 3]})
        cube = fake_bpy.link_new_object("Cube")
        modifier = cube.modifiers.new("Cage Deform", "LATTICE")
        modifier.object = bpy.data.objects.get("Cage")
        info = call("Cage", "lattice", "info")
        self.assertEqual(info["count"], 1)
        self.assertEqual(info["used_by"][0]["object"], "Cube")
        self.assertEqual(info["used_by"][0]["modifier"], "Cage Deform")
        self.assertEqual(info["used_by"][0]["kind"], "MODIFIER")
        call("Lonely", "lattice", "create", {})
        self.assertEqual(call("Lonely", "lattice", "info")["count"], 0)

    def test_type_guard(self):
        cube = fake_bpy.link_new_object("Cube")
        for verb, props in (("set", {"use_outside": True}),
                            ("set_point", {"index": [0, 0, 0], "co": [0, 0, 0]}),
                            ("info", {})):
            with self.assertRaises(CommandError) as caught:
                call("Cube", "lattice", verb, props)
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Ghost", "lattice", "set", {"use_outside": True})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        with self.assertRaises(CommandError) as caught:
            call("Duplicate", "lattice", "create", {})
            call("Duplicate", "lattice", "create", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

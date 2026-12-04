"""Tests for the curve / text_object / metaball / volume / pointcloud /
hair_curves domains against the in-memory bpy in tests/fake_bpy.py plus the
non-mesh datablocks in tests/fake_bpy_objects.py.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_bpy  # noqa: E402

fake_bpy.install()

import fake_bpy_objects  # noqa: E402

fake_bpy_objects.install()

import bpy  # noqa: E402  (the fake)
from bkit import domains, domains_curves  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class CurveTestCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        fake_bpy_objects.reset()
        self.tmpdir = tempfile.mkdtemp(prefix="bkit_curve_")

    def tearDown(self):
        for name in os.listdir(self.tmpdir):
            try:
                os.unlink(os.path.join(self.tmpdir, name))
            except OSError:
                pass
        try:
            os.rmdir(self.tmpdir)
        except OSError:
            pass

    def path(self, name="sample.ttf"):
        return os.path.join(self.tmpdir, name)


class CatalogTest(CurveTestCase):
    def test_six_domains_are_registered(self):
        names = [entry["name"] for entry in domains.catalog()["domains"]]
        for expected in ("curve", "text_object", "metaball", "volume",
                         "pointcloud", "hair_curves"):
            self.assertIn(expected, names)

    def test_verbs_match_the_contract(self):
        self.assertEqual(sorted(domains.catalog("curve")["verbs"]),
                         ["add_point", "bevel", "convert_to_mesh", "create",
                          "cyclic", "extrude", "list", "remove_point", "set_point"])
        self.assertEqual(sorted(domains.catalog("text_object")["verbs"]),
                         ["convert_to_mesh", "create", "list", "set",
                          "set_body", "set_font"])
        self.assertEqual(sorted(domains.catalog("metaball")["verbs"]),
                         ["add_element", "convert_to_mesh", "create", "list",
                          "set_element"])
        self.assertEqual(sorted(domains.catalog("volume")["verbs"]),
                         ["create", "list", "load_vdb", "set"])
        self.assertEqual(sorted(domains.catalog("pointcloud")["verbs"]),
                         ["add_points", "create", "list"])
        self.assertEqual(sorted(domains.catalog("hair_curves")["verbs"]),
                         ["create", "list", "set_points"])

    def test_text_block_domain_is_untouched(self):
        self.assertEqual(sorted(domains.catalog("text")["verbs"]),
                         ["create", "list", "remove", "run", "write"])

    def test_list_needs_no_target_but_edit_needs_one(self):
        self.assertIn("curves", call("", "curve", "list"))
        with self.assertRaises(CommandError) as caught:
            call("", "curve", "set_point", {"index": 0, "co": [0, 0, 0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class CurveDomainTest(CurveTestCase):
    def test_create_bezier(self):
        result = call("Path", "curve", "create", {
            "kind": "BEZIER",
            "points": [[0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [1.0, 1.0, 0.0]],
        })
        self.assertEqual(result["created"], "Path")
        self.assertEqual(result["kind"], "BEZIER")
        self.assertEqual(result["points"], 3)
        obj = bpy.data.objects.get("Path")
        self.assertEqual(obj.type, "CURVE")
        self.assertEqual(obj.data.type, "CURVE")
        spline = obj.data.splines[0]
        self.assertEqual(spline.type, "BEZIER")
        coords = [list(point.co) for point in spline.bezier_points]
        self.assertEqual(coords[1], [0.0, 1.0, 0.0])
        self.assertEqual(coords[2], [1.0, 1.0, 0.0])

    def test_add_set_remove_and_cyclic(self):
        call("Poly", "curve", "create", {
            "kind": "POLY", "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
        })
        added = call("Poly", "curve", "add_point", {"index": 1})
        self.assertEqual(added["points"], 3)
        call("Poly", "curve", "set_point", {
            "index": 1, "co": [0.5, 0.5, 0.0], "radius": 0.5, "tilt": 0.2,
        })
        spline = bpy.data.objects.get("Poly").data.splines[0]
        self.assertEqual(list(spline.points[1].co)[:3], [0.5, 0.5, 0.0])
        self.assertAlmostEqual(spline.points[1].radius, 0.5)
        self.assertAlmostEqual(spline.points[1].tilt, 0.2)
        removed = call("Poly", "curve", "remove_point", {"index": 1})
        self.assertEqual(removed["points"], 2)
        spline = bpy.data.objects.get("Poly").data.splines[0]
        self.assertEqual(list(spline.points[1].co)[:3], [1.0, 0.0, 0.0])
        call("Poly", "curve", "cyclic", {"closed": True})
        self.assertTrue(bpy.data.objects.get("Poly").data.splines[0].use_cyclic_u)
        listed = call("", "curve", "list")
        self.assertTrue(listed["curves"][0]["cyclic"])

    def test_remove_last_point_removes_the_spline(self):
        call("Dot", "curve", "create", {"kind": "POLY", "points": [[0.0, 0.0, 0.0]]})
        result = call("Dot", "curve", "remove_point", {})
        self.assertEqual(result["points"], 0)
        self.assertEqual(result["splines"], 0)

    def test_bevel_extrude_and_fill_mode_guard(self):
        call("Tube", "curve", "create", {"points": [[0.0, 0.0, 0.0], [0.0, 0.0, 1.0]]})
        result = call("Tube", "curve", "bevel",
                      {"depth": 0.1, "resolution": 2, "fill_mode": "FULL"})
        self.assertAlmostEqual(result["bevel_depth"], 0.1)
        self.assertEqual(result["bevel_resolution"], 2)
        self.assertEqual(result["fill_mode"], "FULL")
        call("Tube", "curve", "extrude", {"value": 0.05})
        self.assertAlmostEqual(bpy.data.objects.get("Tube").data.extrude, 0.05)
        with self.assertRaises(CommandError) as caught:
            call("Tube", "curve", "bevel", {"depth": 0.1, "fill_mode": "BOTH"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_convert_to_mesh_and_type_guard(self):
        call("Tube", "curve", "create", {"points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]]})
        with self.assertRaises(CommandError) as caught:
            call("Tube", "curve", "convert_to_mesh")
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        self.assertEqual(bpy.data.objects.get("Tube").type, "CURVE")
        call("Tube", "curve", "bevel", {"depth": 0.1})
        result = call("Tube", "curve", "convert_to_mesh")
        self.assertEqual(result["converted"], "Tube")
        self.assertEqual(result["from"], "CURVE")
        self.assertGreater(result["verts"], 0)
        self.assertEqual(bpy.data.objects.get("Tube").type, "MESH")
        with self.assertRaises(CommandError) as caught:
            call("Tube", "curve", "set_point", {"index": 0, "co": [0.0, 0.0, 0.0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_2d_curve_converts_without_bevel(self):
        result = call("Flat", "curve", "create", {
            "kind": "POLY", "dimensions": "2D",
            "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0]],
        })
        self.assertEqual(result["dimensions"], "2D")
        converted = call("Flat", "curve", "convert_to_mesh")
        self.assertGreater(converted["polys"], 0)

    def test_create_validation_and_point_limit(self):
        with self.assertRaises(CommandError) as caught:
            call("Bad", "curve", "create", {"kind": "SPLINE"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Bad", "curve", "create", {"points": [[0.0, 0.0], [1.0, 0.0]]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        call("Taken", "curve", "create", {})
        with self.assertRaises(CommandError) as caught:
            call("Taken", "curve", "create", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        with mock.patch.object(domains_curves, "MAX_POINTS", 2):
            with self.assertRaises(CommandError) as caught:
                call("Big", "curve", "create", {"points": [[0, 0, 0], [1, 0, 0], [2, 0, 0]]})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class TextObjectDomainTest(CurveTestCase):
    def test_create_and_list(self):
        result = call("Title", "text_object", "create", {
            "body": "Hello", "size": 2.0, "extrude": 0.1,
            "location": [0.0, 0.0, 3.0], "rotation": [0.0, 0.0, 0.5],
            "align_x": "CENTER", "align_y": "CENTER",
        })
        self.assertEqual(result["created"], "Title")
        self.assertEqual(result["type"], "FONT")
        obj = bpy.data.objects.get("Title")
        self.assertEqual(obj.type, "FONT")
        self.assertEqual(obj.data.body, "Hello")
        self.assertAlmostEqual(obj.data.size, 2.0)
        self.assertAlmostEqual(obj.data.extrude, 0.1)
        self.assertAlmostEqual(obj.location[2], 3.0)
        self.assertAlmostEqual(obj.rotation_euler[2], 0.5)
        listed = call("", "text_object", "list")
        entry = listed["texts"][0]
        self.assertEqual(entry["body"], "Hello")
        self.assertEqual(entry["align_x"], "CENTER")
        self.assertEqual(entry["body_chars"], 5)

    def test_set_body_and_set_props(self):
        call("Title", "text_object", "create", {"body": "A"})
        result = call("Title", "text_object", "set_body", {"body": "Long title"})
        self.assertEqual(result["body"], "Long title")
        applied = call("Title", "text_object", "set", {
            "size": 3.0, "extrude": 0.2, "bevel_depth": 0.01,
            "space_character": 1.2, "space_line": 1.5, "align_x": "RIGHT",
        })
        self.assertIn("size", applied["applied"])
        data = bpy.data.objects.get("Title").data
        self.assertAlmostEqual(data.size, 3.0)
        self.assertAlmostEqual(data.extrude, 0.2)
        self.assertAlmostEqual(data.space_character, 1.2)
        self.assertEqual(data.align_x, "RIGHT")
        with self.assertRaises(CommandError) as caught:
            call("Title", "text_object", "set", {"not_a_prop": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Title", "text_object", "set", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_set_font_paths(self):
        call("Title", "text_object", "create", {"body": "A"})
        with self.assertRaises(CommandError) as caught:
            call("Title", "text_object", "set_font", {"path": self.path("missing.ttf")})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        with self.assertRaises(CommandError) as caught:
            call("Title", "text_object", "set_font", {"path": self.path("font.woff")})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        path = self.path("custom.ttf")
        with open(path, "wb") as stream:
            stream.write(b"\x00")
        result = call("Title", "text_object", "set_font", {"path": path})
        self.assertEqual(result["font"], "custom")
        self.assertIsNotNone(bpy.data.objects.get("Title").data.font)
        self.assertEqual(os.path.abspath(result["filepath"]),
                         os.path.abspath(path))

    def test_convert_to_mesh_and_type_guard(self):
        call("Title", "text_object", "create", {"body": "OK"})
        result = call("Title", "text_object", "convert_to_mesh")
        self.assertEqual(result["from"], "FONT")
        self.assertGreater(result["polys"], 0)
        self.assertEqual(bpy.data.objects.get("Title").type, "MESH")
        with self.assertRaises(CommandError) as caught:
            call("Title", "text_object", "set_body", {"body": "x"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_invalid_alignment(self):
        with self.assertRaises(CommandError) as caught:
            call("Title", "text_object", "create", {"align_x": "MIDDLE"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Title", "text_object", "create", {"align_y": "MIDDLE"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class MetaballDomainTest(CurveTestCase):
    def test_create_and_add_elements(self):
        result = call("Blob", "metaball", "create",
                      {"resolution": 0.2, "location": [0.0, 0.0, 1.0]})
        self.assertEqual(result["type"], "META")
        self.assertAlmostEqual(result["resolution"], 0.2)
        added = call("Blob", "metaball", "add_element", {
            "co": [1.0, 0.0, 0.0], "radius": 1.5, "stiffness": 3.0,
            "type": "ELLIPSOID", "size": [1.0, 2.0, 3.0],
        })
        self.assertEqual(added["element"], 0)
        self.assertEqual(added["type"], "ELLIPSOID")
        element = bpy.data.objects.get("Blob").data.elements[0]
        self.assertEqual(list(element.co), [1.0, 0.0, 0.0])
        self.assertAlmostEqual(element.radius, 1.5)
        self.assertAlmostEqual(element.size_y, 2.0)
        with self.assertRaises(CommandError) as caught:
            call("Blob", "metaball", "add_element", {"type": "TORUS"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_set_element_and_list(self):
        call("Blob", "metaball", "create", {})
        call("Blob", "metaball", "add_element", {"radius": 1.0})
        result = call("Blob", "metaball", "set_element", {
            "index": 0, "co": [0.0, 0.0, 2.0], "radius": 2.0, "use_negative": True,
        })
        self.assertEqual(result["co"], [0.0, 0.0, 2.0])
        listed = call("", "metaball", "list")
        self.assertEqual(listed["metaballs"][0]["element_count"], 1)
        self.assertTrue(listed["metaballs"][0]["elements"][0]["use_negative"])
        with self.assertRaises(CommandError) as caught:
            call("Blob", "metaball", "set_element", {"index": 5, "radius": 1.0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Blob", "metaball", "set_element", {"index": 0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_convert_to_mesh(self):
        call("Blob", "metaball", "create", {})
        with self.assertRaises(CommandError) as caught:
            call("Blob", "metaball", "convert_to_mesh")
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        self.assertEqual(bpy.data.objects.get("Blob").type, "META")
        call("Blob", "metaball", "add_element", {"radius": 1.0})
        result = call("Blob", "metaball", "convert_to_mesh")
        self.assertEqual(result["from"], "META")
        self.assertGreater(result["polys"], 0)
        self.assertEqual(bpy.data.objects.get("Blob").type, "MESH")

    def test_type_guard(self):
        fake_bpy.link_new_object("Mesh")
        for verb, props in (("add_element", {"co": [0.0, 0.0, 0.0]}),
                            ("convert_to_mesh", {})):
            with self.assertRaises(CommandError) as caught:
                call("Mesh", "metaball", verb, props)
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        # list is a no-target verb: it reports every metaball in the file.
        self.assertEqual(call("Mesh", "metaball", "list")["count"], 0)


class VolumeDomainTest(CurveTestCase):
    def test_create_and_list(self):
        result = call("Fog", "volume", "create", {"location": [1.0, 2.0, 3.0]})
        self.assertEqual(result["type"], "VOLUME")
        obj = bpy.data.objects.get("Fog")
        self.assertEqual(obj.type, "VOLUME")
        self.assertAlmostEqual(obj.location[2], 3.0)
        listed = call("", "volume", "list")
        entry = listed["volumes"][0]
        self.assertEqual(entry["name"], "Fog")
        self.assertEqual(entry["grids"], 0)
        self.assertEqual(entry["filepath"], "")

    def test_load_vdb_missing_file(self):
        call("Fog", "volume", "create", {})
        with self.assertRaises(CommandError) as caught:
            call("Fog", "volume", "load_vdb", {"path": self.path("nope.vdb")})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        with self.assertRaises(CommandError) as caught:
            call("Fog", "volume", "load_vdb", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_load_vdb_replaces_data(self):
        call("Fog", "volume", "create", {})
        call("Fog", "volume", "set", {"density": 1.5})
        path = self.path("cloud.vdb")
        with open(path, "wb") as stream:
            stream.write(b"\x00")
        result = call("Fog", "volume", "load_vdb", {"path": path})
        self.assertEqual(result["loaded"], "Fog")
        self.assertEqual(result["grids"], 2)
        self.assertEqual(result["grid_names"], ["density", "temperature"])
        data = bpy.data.objects.get("Fog").data
        self.assertEqual(os.path.basename(data.filepath), "cloud.vdb")
        self.assertEqual(data.name, "Fog")
        self.assertEqual([material.name for material in data.materials], ["Fog Volume"])
        self.assertNotIn("cloud", [item.name for item in bpy.data.objects])

    def test_set_density_and_data_props(self):
        call("Fog", "volume", "create", {})
        result = call("Fog", "volume", "set", {"density": 2.5, "frame_start": 4})
        self.assertIn("density", result["applied"])
        self.assertIn("frame_start", result["applied"])
        self.assertEqual(bpy.data.objects.get("Fog").data.frame_start, 4)
        material = bpy.data.objects.get("Fog").data.materials[0]
        node = next(item for item in material.node_tree.nodes
                    if item.type == "PRINCIPLED_VOLUME")
        self.assertAlmostEqual(node.inputs["Density"].default_value, 2.5)
        with self.assertRaises(CommandError) as caught:
            call("Fog", "volume", "set", {"bogus": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Fog", "volume", "set", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_type_guard(self):
        fake_bpy.link_new_object("Mesh")
        with self.assertRaises(CommandError) as caught:
            call("Mesh", "volume", "set", {"density": 1.0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class PointCloudDomainTest(CurveTestCase):
    def test_create_bounds_and_list(self):
        result = call("Dust", "pointcloud", "create", {
            "points": [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0], [-1.0, 0.0, 0.0]],
            "radius": 0.05,
        })
        self.assertEqual(result["points"], 3)
        self.assertEqual(result["bounds"]["min"], [-1.0, 0.0, 0.0])
        self.assertEqual(result["bounds"]["max"], [1.0, 2.0, 3.0])
        data = bpy.data.objects.get("Dust").data
        self.assertEqual(len(data.points), 3)
        self.assertAlmostEqual(data.points[1].radius, 0.05)
        listed = call("", "pointcloud", "list")
        entry = listed["pointclouds"][0]
        self.assertEqual(entry["points"], 3)
        self.assertEqual(entry["bounds"]["size"], [2.0, 2.0, 3.0])

    def test_add_points(self):
        call("Dust", "pointcloud", "create", {"points": [[0.0, 0.0, 0.0]]})
        result = call("Dust", "pointcloud", "add_points",
                      {"points": [[1.0, 1.0, 1.0], [2.0, 2.0, 2.0]]})
        self.assertEqual(result["points"], 3)
        self.assertEqual(result["added"], 2)
        data = bpy.data.objects.get("Dust").data
        self.assertEqual(list(data.points[2].co), [2.0, 2.0, 2.0])

    def test_guards_and_limit(self):
        fake_bpy.link_new_object("Mesh")
        with self.assertRaises(CommandError) as caught:
            call("Mesh", "pointcloud", "add_points", {"points": [[0.0, 0.0, 0.0]]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Dust", "pointcloud", "create", {"points": [[0.0, 0.0]]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with mock.patch.object(domains_curves, "MAX_POINTS", 2):
            call("Small", "pointcloud", "create", {"points": [[0, 0, 0], [1, 0, 0]]})
            with self.assertRaises(CommandError) as caught:
                call("Small", "pointcloud", "add_points", {"points": [[2, 0, 0]]})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class HairCurvesDomainTest(CurveTestCase):
    def test_create_and_list(self):
        points = [float(value) for value in range(36)]
        result = call("Fur", "hair_curves", "create", {
            "strands": 3, "points_per_strand": 4, "points": points,
        })
        self.assertEqual(result["strands"], 3)
        self.assertEqual(result["points"], 12)
        data = bpy.data.objects.get("Fur").data
        self.assertEqual(len(data.curves), 3)
        self.assertEqual([data.curves[index].points_length for index in range(3)],
                         [4, 4, 4])
        self.assertEqual(list(data.points[5].position), [15.0, 16.0, 17.0])
        listed = call("", "hair_curves", "list")
        entry = listed["hair_curves"][0]
        self.assertEqual(entry["strands"], 3)
        self.assertTrue(entry["uniform"])
        self.assertEqual(entry["points_per_strand"], 4)

    def test_set_points(self):
        call("Fur", "hair_curves", "create", {"strands": 2, "points_per_strand": 2})
        result = call("Fur", "hair_curves", "set_points", {"data": [9.0] * 12})
        self.assertEqual(result["points"], 4)
        data = bpy.data.objects.get("Fur").data
        self.assertEqual(list(data.points[0].position), [9.0, 9.0, 9.0])
        with self.assertRaises(CommandError) as caught:
            call("Fur", "hair_curves", "set_points", {"data": [1.0, 2.0, 3.0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_create_validation(self):
        with self.assertRaises(CommandError) as caught:
            call("Fur", "hair_curves", "create", {"strands": 0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Fur", "hair_curves", "create", {
                "strands": 2, "points_per_strand": 2, "points": [0.0] * 9,
            })
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Fur", "hair_curves", "create", {
                "strands": 2, "points_per_strand": 2, "points": [0.0] * 11,
            })
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_radius_and_type_guard(self):
        call("Fur", "hair_curves", "create",
             {"strands": 1, "points_per_strand": 2, "radius": 0.2})
        data = bpy.data.objects.get("Fur").data
        self.assertAlmostEqual(data.points[0].radius, 0.2)
        fake_bpy.link_new_object("Mesh")
        with self.assertRaises(CommandError) as caught:
            call("Mesh", "hair_curves", "set_points", {"data": []})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Fur", "hair_curves", "set_points", {"data": [0.0] * 15})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

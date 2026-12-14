"""Tests for the uv_quality query, meshx.lod and meshx.collision_proxy.

Runs against tests/fake_bpy.py + tests/fake_shading.py (UV layers). Real
Blender behaviour is rechecked by tests/blender_uv_lod_proxy_check.py.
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

import fake_shading  # noqa: E402

fake_shading.install()

import bpy  # noqa: E402  (the fake)
from bkit import commands, domains  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402

CUBE_VERTS = [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
              [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]]
CUBE_FACES = [[0, 1, 2, 3], [4, 7, 6, 5], [0, 4, 5, 1],
              [1, 5, 6, 2], [2, 6, 7, 3], [3, 7, 4, 0]]


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


def make_cube(name="Cube"):
    return call(name, "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})


class UVQualityTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        make_cube()
        call("Cube", "uv", "create", {"name": "UVMap"})
        self.layer = bpy.data.objects.get("Cube").data.uv_layers.active

    def set_face_uv(self, face_index, origin):
        x, y = origin
        for corner, uv in enumerate([(x, y), (x + 0.1, y), (x + 0.1, y + 0.1), (x, y + 0.1)]):
            self.layer.data[face_index * 4 + corner].uv = uv

    def query(self, **props):
        return commands.cmd_query({"target": "object", "what": "uv_quality",
                                   "name": "Cube", "props": props})

    def test_separate_uv_squares_report_islands_and_no_overlap(self):
        for face_index in range(6):
            self.set_face_uv(face_index, (0.02 + face_index * 0.15, 0.1))
        result = self.query()
        self.assertEqual(result["what"], "uv_quality")
        self.assertEqual(result["uv_layer"], "UVMap")
        self.assertEqual(result["islands"], 6)
        self.assertAlmostEqual(result["uv_area"], 6 * 0.01, places=6)
        self.assertEqual(result["overlaps"]["face_pairs"], 0)
        self.assertEqual(result["overlaps"]["faces"], 0)
        self.assertIsNotNone(result["texel_density"])
        self.assertGreater(result["texel_density"]["mean"], 0)

    def test_overlapping_faces_are_reported(self):
        for face_index in range(6):
            self.set_face_uv(face_index, (0.1, 0.1))
        result = self.query()
        self.assertGreaterEqual(result["overlaps"]["face_pairs"], 1)
        self.assertEqual(result["overlaps"]["faces"], 6)
        self.assertTrue(result["overlaps"]["samples"])

    def test_resolution_changes_texel_density(self):
        for face_index in range(6):
            self.set_face_uv(face_index, (0.02 + face_index * 0.15, 0.1))
        low = self.query(resolution=512)
        high = self.query(resolution=2048)
        self.assertAlmostEqual(high["texel_density"]["mean"], low["texel_density"]["mean"] * 4, places=4)

    def test_missing_uv_layer_is_rejected(self):
        fake_bpy.reset_scene()
        make_cube("Plain")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_query({"target": "object", "what": "uv_quality", "name": "Plain"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_unknown_layer_and_bad_resolution(self):
        with self.assertRaises(CommandError) as caught:
            self.query(uv_layer="Ghost")
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        for bad in (0, -1, "big", True):
            with self.assertRaises(CommandError) as caught:
                self.query(resolution=bad)
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_in_catalog_schema_verb_list(self):
        schema = commands.cmd_catalog({"domain": "meshx"})
        self.assertIn("lod", schema["verbs"])
        self.assertIn("collision_proxy", schema["verbs"])


class LodTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        make_cube()

    def test_lod_creates_named_copies(self):
        result = call("Cube", "meshx", "lod", {"levels": 2})
        self.assertEqual([lod["name"] for lod in result["lods"]], ["Cube_LOD1", "Cube_LOD2"])
        self.assertAlmostEqual(result["lods"][0]["ratio"], 0.5)
        self.assertAlmostEqual(result["lods"][1]["ratio"], 0.25)
        names = {obj.name for obj in bpy.context.scene.objects}
        self.assertIn("Cube_LOD1", names)
        self.assertIn("Cube_LOD2", names)
        for name in ("Cube_LOD1", "Cube_LOD2"):
            obj = next(o for o in bpy.context.scene.objects if o.name == name)
            self.assertEqual(len(obj.modifiers), 0)
        original = bpy.data.objects.get("Cube")
        self.assertEqual(len(original.modifiers), 0)
        self.assertEqual(len(original.data.polygons), 6)

    def test_custom_ratios(self):
        result = call("Cube", "meshx", "lod", {"levels": 2, "ratios": [0.7, 0.4]})
        self.assertAlmostEqual(result["lods"][0]["ratio"], 0.7)
        self.assertAlmostEqual(result["lods"][1]["ratio"], 0.4)

    def test_duplicate_lod_names_conflict(self):
        call("Cube", "meshx", "lod", {"levels": 1})
        with self.assertRaises(CommandError) as caught:
            call("Cube", "meshx", "lod", {"levels": 1})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_bad_levels_and_ratios(self):
        for props in ({"levels": 0}, {"levels": 7}, {"levels": 2, "ratios": [0.5]},
                      {"levels": 1, "ratios": [1.5]}, {"levels": 1, "ratios": ["x"]}):
            with self.assertRaises(CommandError) as caught:
                call("Cube", "meshx", "lod", props)
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class CollisionProxyTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        make_cube()

    def test_decimate_proxy_lands_in_collection(self):
        result = call("Cube", "meshx", "collision_proxy", {"mode": "DECIMATE", "ratio": 0.5})
        self.assertEqual(result["proxy"], "Cube_COL")
        self.assertEqual(result["mode"], "DECIMATE")
        self.assertEqual(result["collection"], "COL_Collision")
        collection = bpy.data.collections.get("COL_Collision")
        self.assertIsNotNone(collection)
        self.assertTrue(any(obj.name == "Cube_COL" for obj in collection.objects))

    def test_hull_mode_creates_proxy(self):
        result = call("Cube", "meshx", "collision_proxy", {"mode": "HULL"})
        self.assertEqual(result["proxy"], "Cube_COL")
        self.assertEqual(result["mode"], "HULL")
        self.assertGreater(result["verts"], 0)

    def test_conflict_and_bad_args(self):
        call("Cube", "meshx", "collision_proxy", {"mode": "HULL"})
        with self.assertRaises(CommandError) as caught:
            call("Cube", "meshx", "collision_proxy", {"mode": "HULL"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        fake_bpy.reset_scene()
        make_cube()
        for props in ({"mode": "BOX"}, {"ratio": 0}, {"ratio": -1}, {"ratio": 2}):
            with self.assertRaises(CommandError) as caught:
                call("Cube", "meshx", "collision_proxy", props)
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")


if __name__ == "__main__":
    unittest.main(verbosity=2)

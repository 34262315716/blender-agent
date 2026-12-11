"""scene.cursor: move/rotate the 3D cursor and use it as an origin target.

Runs against tests/fake_bpy.py; the Blender-side behaviour is covered by the
real-Blender check, this file pins the contract (argument rules, readback and
the meshx.set_origin type="CURSOR" hand-off).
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
from mathutils import Euler  # noqa: E402  (the fake)


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class CursorTestCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        self.reset_cursor()

    def tearDown(self):
        self.reset_cursor()

    def reset_cursor(self):
        bpy.context.scene.cursor.location = [0.0, 0.0, 0.0]
        bpy.context.scene.cursor.rotation_euler = Euler([0.0, 0.0, 0.0])

    def cursor(self):
        scene = bpy.context.scene
        return ([float(value) for value in scene.cursor.location],
                [float(value) for value in scene.cursor.rotation_euler])

    def quad(self, name, location):
        return call(name, "object", "create", {
            "verts": [[0, 0, 0], [2, 0, 0], [2, 2, 0], [0, 2, 0]],
            "faces": [[0, 1, 2, 3]], "location": location,
        })


class SceneCursorTest(CursorTestCase):
    def test_set_location_and_rotation(self):
        result = call("", "scene", "cursor",
                      {"location": [2, 0, 0], "rotation": [0, 0, 1.5]})
        self.assertEqual(result["scene"], bpy.context.scene.name)
        self.assertEqual(result["location"], [2.0, 0.0, 0.0])
        self.assertEqual(result["rotation"], [0.0, 0.0, 1.5])
        location, rotation = self.cursor()
        self.assertEqual(location, [2.0, 0.0, 0.0])
        self.assertEqual(rotation, [0.0, 0.0, 1.5])

    def test_location_only_keeps_rotation(self):
        call("", "scene", "cursor", {"rotation": [0.1, 0.2, 0.3]})
        result = call("", "scene", "cursor", {"location": [1, 2, 3]})
        self.assertEqual(result["location"], [1.0, 2.0, 3.0])
        location, rotation = self.cursor()
        self.assertEqual(location, [1.0, 2.0, 3.0])
        self.assertAlmostEqual(rotation[2], 0.3, places=6)

    def test_rotation_only_keeps_location(self):
        call("", "scene", "cursor", {"location": [4, 5, 6]})
        result = call("", "scene", "cursor", {"rotation": [0, 0, 0.5]})
        self.assertEqual(result["rotation"], [0.0, 0.0, 0.5])
        location, rotation = self.cursor()
        self.assertEqual(location, [4.0, 5.0, 6.0])
        self.assertAlmostEqual(rotation[2], 0.5, places=6)

    def test_named_scene_target(self):
        name = bpy.context.scene.name
        result = call(name, "scene", "cursor", {"location": [0, 1, 0]})
        self.assertEqual(result["scene"], name)
        self.assertEqual(result["location"], [0.0, 1.0, 0.0])

    def test_cursor_drives_set_origin(self):
        self.quad("Panel", [1, 2, 3])
        call("", "scene", "cursor", {"location": [2, 0, 0]})
        origin = call("Panel", "meshx", "set_origin", {"type": "CURSOR"})
        self.assertEqual(origin["location"], [2.0, 0.0, 0.0])
        vertices = bpy.data.objects.get("Panel").data.vertices
        # World coordinates are unchanged: local verts shift by the origin move.
        self.assertAlmostEqual(vertices[0].co[0], -1.0, places=6)
        self.assertAlmostEqual(vertices[0].co[1], 2.0, places=6)
        self.assertAlmostEqual(vertices[0].co[2], 3.0, places=6)

    def test_needs_location_or_rotation(self):
        with self.assertRaises(CommandError) as caught:
            call("", "scene", "cursor", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(self.cursor(), ([0.0, 0.0, 0.0], [0.0, 0.0, 0.0]))

    def test_bad_vectors_are_rejected(self):
        for bad in ([1, 2], [1, 2, 3, 4], ["x", 0, 0], [float("nan"), 0, 0],
                    [float("inf"), 0, 0], None):
            with self.assertRaises(CommandError) as caught:
                call("", "scene", "cursor", {"location": bad})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(self.cursor(), ([0.0, 0.0, 0.0], [0.0, 0.0, 0.0]))

    def test_unknown_prop_is_rejected(self):
        with self.assertRaises(CommandError) as caught:
            call("", "scene", "cursor", {"rotate": [0, 0, 0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class CatalogTest(CursorTestCase):
    def test_cursor_verb_is_target_optional(self):
        scene = domains.DOMAINS["scene"]
        self.assertIn("cursor", scene["verbs"])
        self.assertIn("cursor", scene["no_target_verbs"])
        self.assertEqual(sorted(domains.catalog("scene", "cursor")["props"]),
                         ["location", "rotation"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""scene.set random_colors: per-object viewport colours (Shading > Color = Object).

Runs against tests/fake_bpy.py. Enabling writes a random obj.color per object
and switches display.shading.color_type to OBJECT; disabling only switches the
shading back to MATERIAL and keeps the stored colours.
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


class RandomColorsTestCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        # reset_scene keeps scene.display, so make each test start clean.
        bpy.context.scene.display.shading.color_type = "MATERIAL"

    def tearDown(self):
        for scene in bpy.data.scenes:
            scene.display.shading.color_type = "MATERIAL"

    def make(self, count=3):
        names = []
        for index in range(count):
            name = f"Obj{index}"
            call(name, "object", "create", {"type": "MESH", "location": [index, 0, 0]})
            names.append(name)
        return names

    def colors(self, scene=None):
        scene = scene or bpy.context.scene
        return [tuple(obj.color) for obj in scene.objects]

    def color_type(self, scene=None):
        scene = scene or bpy.context.scene
        return scene.display.shading.color_type


class EnableTest(RandomColorsTestCase):
    def test_enable_writes_colors_and_color_type(self):
        names = self.make(3)
        result = call("", "scene", "set", {"random_colors": True})
        self.assertEqual(result["scene"], bpy.context.scene.name)
        self.assertTrue(result["random_colors"])
        self.assertEqual(result["objects"], 3)
        self.assertEqual(result["color_type"], "OBJECT")
        self.assertEqual(self.color_type(), "OBJECT")
        self.assertEqual(len(self.colors()), len(names))

    def test_colors_are_distinct_and_in_range(self):
        self.make(4)
        call("", "scene", "set", {"random_colors": True})
        colors = self.colors()
        self.assertEqual(len(set(colors)), len(colors))
        for color in colors:
            self.assertEqual(len(color), 4)
            for channel in color[:3]:
                self.assertGreaterEqual(channel, 0.2)
                self.assertLessEqual(channel, 1.0)
            self.assertEqual(color[3], 1.0)

    def test_enable_twice_keeps_the_contract(self):
        self.make(2)
        call("", "scene", "set", {"random_colors": True})
        first = self.colors()
        result = call("", "scene", "set", {"random_colors": True})
        self.assertEqual(result["color_type"], "OBJECT")
        self.assertEqual(result["objects"], 2)
        self.assertEqual(self.color_type(), "OBJECT")
        # Re-rolling is allowed to change colours; it must stay in range.
        for color in self.colors() + first:
            for channel in color[:3]:
                self.assertGreaterEqual(channel, 0.2)
                self.assertLessEqual(channel, 1.0)

    def test_empty_scene_reports_zero_objects(self):
        result = call("", "scene", "set", {"random_colors": True})
        self.assertEqual(result["objects"], 0)
        self.assertEqual(result["color_type"], "OBJECT")
        self.assertEqual(self.color_type(), "OBJECT")


class DisableTest(RandomColorsTestCase):
    def test_disable_restores_material_and_keeps_colors(self):
        self.make(3)
        call("", "scene", "set", {"random_colors": True})
        picked = self.colors()
        result = call("", "scene", "set", {"random_colors": False})
        self.assertFalse(result["random_colors"])
        self.assertEqual(result["objects"], 3)
        self.assertEqual(result["color_type"], "MATERIAL")
        self.assertEqual(self.color_type(), "MATERIAL")
        self.assertEqual(self.colors(), picked)

    def test_disable_does_not_touch_existing_colors(self):
        name = self.make(1)[0]
        bpy.data.objects.get(name).color = [0.1, 0.2, 0.3, 0.5]
        call("", "scene", "set", {"random_colors": False})
        self.assertEqual(tuple(bpy.data.objects.get(name).color),
                         (0.1, 0.2, 0.3, 0.5))
        self.assertEqual(self.color_type(), "MATERIAL")

    def test_render_before_after_is_unchanged(self):
        self.make(2)
        result = call("", "scene", "set",
                      {"resolution_x": 640, "resolution_y": 480, "samples": 16,
                       "random_colors": True})
        self.assertEqual(result["before"]["resolution"], [1920, 1080])
        self.assertEqual(result["after"]["resolution"], [640, 480])
        self.assertEqual(result["after"]["samples"], 16)
        self.assertEqual(result["random_colors"], True)
        self.assertEqual(result["objects"], 2)


class TargetAndErrorTest(RandomColorsTestCase):
    def test_named_scene_is_the_only_one_changed(self):
        call("Second", "scene", "create", {})
        result = call("Second", "scene", "set", {"random_colors": True})
        self.assertEqual(result["scene"], "Second")
        second = bpy.data.scenes.get("Second")
        self.assertEqual(second.display.shading.color_type, "OBJECT")
        self.assertEqual(bpy.context.scene.display.shading.color_type, "MATERIAL")

    def test_random_colors_must_be_a_bool(self):
        for bad in (1, 0, "yes", None, [True]):
            with self.assertRaises(CommandError) as caught:
                call("", "scene", "set", {"random_colors": bad})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(self.color_type(), "MATERIAL")

    def test_unknown_prop_is_rejected(self):
        with self.assertRaises(CommandError) as caught:
            call("", "scene", "set", {"random_color": True})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(self.color_type(), "MATERIAL")

    def test_missing_scene_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("Ghost", "scene", "set", {"random_colors": True})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")


class CatalogTest(RandomColorsTestCase):
    def test_random_colors_is_in_the_set_schema(self):
        props = domains.catalog("scene", "set")["props"]
        self.assertIn("random_colors", props)
        self.assertEqual(props["random_colors"], "bool")


if __name__ == "__main__":
    unittest.main()

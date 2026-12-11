"""object.set_visible: hide flags on any object type, with argument checks.

Runs against tests/fake_bpy.py like the other domain tests. The same verb is
also driven inside a real Blender by the scene/object smoke check.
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


class VisibilityTestCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def cube(self, name="Box"):
        return call(name, "object", "create", {"type": "MESH"})

    def flags(self, name):
        obj = bpy.data.objects.get(name)
        return (obj.hide_viewport, obj.hide_render, obj.hide_select)


class SetVisibleTest(VisibilityTestCase):
    def test_hide_viewport_only(self):
        self.cube()
        result = call("Box", "object", "set_visible", {"viewport": False})
        self.assertEqual(result["object"], "Box")
        self.assertTrue(result["hide_viewport"])
        self.assertFalse(result["hide_render"])
        self.assertFalse(result["hide_select"])
        self.assertEqual(self.flags("Box"), (True, False, False))
        # Turning it back on clears only that flag.
        call("Box", "object", "set_visible", {"viewport": True})
        self.assertEqual(self.flags("Box"), (False, False, False))

    def test_all_three_flags_then_partial_clear(self):
        self.cube()
        result = call("Box", "object", "set_visible",
                      {"viewport": False, "render": False, "selectable": False})
        self.assertEqual((result["hide_viewport"], result["hide_render"],
                          result["hide_select"]), (True, True, True))
        self.assertEqual(self.flags("Box"), (True, True, True))
        result = call("Box", "object", "set_visible", {"selectable": True})
        self.assertEqual((result["hide_viewport"], result["hide_render"],
                          result["hide_select"]), (True, True, False))
        self.assertEqual(self.flags("Box"), (True, True, False))

    def test_empty_object_can_be_hidden(self):
        call("Pivot", "object", "create", {"type": "EMPTY"})
        self.assertEqual(bpy.data.objects.get("Pivot").type, "EMPTY")
        result = call("Pivot", "object", "set_visible",
                      {"render": False, "selectable": False})
        self.assertTrue(result["hide_render"])
        self.assertTrue(result["hide_select"])
        self.assertFalse(result["hide_viewport"])
        self.assertEqual(self.flags("Pivot"), (False, True, True))

    def test_default_hidden_state_is_visible(self):
        self.cube()
        result = call("Box", "object", "set_visible", {"viewport": True})
        self.assertEqual((result["hide_viewport"], result["hide_render"],
                          result["hide_select"]), (False, False, False))

    def test_needs_at_least_one_flag(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Box", "object", "set_visible", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(self.flags("Box"), (False, False, False))

    def test_non_bool_values_are_rejected(self):
        self.cube()
        for bad in ("no", 1, 0, None, [True]):
            with self.assertRaises(CommandError) as caught:
                call("Box", "object", "set_visible", {"viewport": bad})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(self.flags("Box"), (False, False, False))

    def test_unknown_prop_is_rejected(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Box", "object", "set_visible", {"visible": True})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(self.flags("Box"), (False, False, False))

    def test_missing_object_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("Ghost", "object", "set_visible", {"viewport": True})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")


class CatalogTest(VisibilityTestCase):
    def test_verb_and_props_are_listed(self):
        verbs = domains.catalog("object")["verbs"]
        self.assertIn("set_visible", verbs)
        self.assertEqual(sorted(verbs["set_visible"]),
                         ["render", "selectable", "viewport"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

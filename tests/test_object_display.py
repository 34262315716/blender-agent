"""object.set_display: the empty display type and size on any object.

Runs against tests/fake_bpy.py like the other domain tests. empty_display_type
exists on every object, but only an EMPTY draws with it, so the reply echoes
the object type instead of rejecting non-empties.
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


class DisplayTestCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def empty(self, name="Pivot"):
        return call(name, "object", "create", {"type": "EMPTY"})

    def cube(self, name="Box"):
        return call(name, "object", "create", {"type": "MESH"})

    def state(self, name):
        obj = bpy.data.objects.get(name)
        return (obj.empty_display_type, float(obj.empty_display_size))


class SetDisplayTest(DisplayTestCase):
    def test_sphere_type_with_size(self):
        self.empty()
        result = call("Pivot", "object", "set_display",
                      {"empty_display_type": "SPHERE", "empty_display_size": 2.5})
        self.assertEqual(result["object"], "Pivot")
        self.assertEqual(result["type"], "EMPTY")
        self.assertEqual(result["empty_display_type"], "SPHERE")
        self.assertEqual(result["empty_display_size"], 2.5)
        self.assertEqual(self.state("Pivot"), ("SPHERE", 2.5))

    def test_cube_type_keeps_the_previous_size(self):
        self.empty()
        call("Pivot", "object", "set_display",
             {"empty_display_type": "SPHERE", "empty_display_size": 3.0})
        result = call("Pivot", "object", "set_display",
                      {"empty_display_type": "CUBE"})
        self.assertEqual(result["empty_display_type"], "CUBE")
        self.assertEqual(result["empty_display_size"], 3.0)
        self.assertEqual(self.state("Pivot"), ("CUBE", 3.0))

    def test_all_documented_types_are_accepted(self):
        self.empty()
        for kind in ("PLAIN_AXES", "ARROWS", "SINGLE_ARROW", "CIRCLE",
                     "CUBE", "SPHERE", "CONE", "IMAGE"):
            result = call("Pivot", "object", "set_display",
                          {"empty_display_type": kind})
            self.assertEqual(result["empty_display_type"], kind)
            self.assertEqual(bpy.data.objects.get("Pivot").empty_display_type, kind)

    def test_lowercase_type_is_normalised(self):
        self.empty()
        result = call("Pivot", "object", "set_display",
                      {"empty_display_type": "circle"})
        self.assertEqual(result["empty_display_type"], "CIRCLE")
        self.assertEqual(self.state("Pivot")[0], "CIRCLE")

    def test_mesh_object_reports_its_type(self):
        # Any object carries the property; the caller learns it was a MESH.
        self.cube()
        result = call("Box", "object", "set_display",
                      {"empty_display_type": "ARROWS"})
        self.assertEqual(result["type"], "MESH")
        self.assertEqual(result["empty_display_type"], "ARROWS")
        self.assertEqual(self.state("Box")[0], "ARROWS")

    def test_size_can_be_set_alone(self):
        self.empty()
        result = call("Pivot", "object", "set_display", {"empty_display_size": 0.4})
        self.assertEqual(result["empty_display_type"], "PLAIN_AXES")
        self.assertEqual(result["empty_display_size"], 0.4)
        self.assertEqual(self.state("Pivot"), ("PLAIN_AXES", 0.4))

    def test_invalid_type_is_rejected(self):
        self.empty()
        for bad in ("PYRAMID", "sphere ", "DOT"):
            with self.assertRaises(CommandError) as caught:
                call("Pivot", "object", "set_display", {"empty_display_type": bad})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        # Nothing was written by the rejected calls.
        self.assertEqual(self.state("Pivot"), ("PLAIN_AXES", 1.0))

    def test_non_positive_size_is_rejected(self):
        self.empty()
        for bad in (0, -1, -0.25, float("nan"), float("inf")):
            with self.assertRaises(CommandError) as caught:
                call("Pivot", "object", "set_display",
                     {"empty_display_type": "CONE", "empty_display_size": bad})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(self.state("Pivot"), ("PLAIN_AXES", 1.0))

    def test_needs_at_least_one_prop(self):
        self.empty()
        with self.assertRaises(CommandError) as caught:
            call("Pivot", "object", "set_display", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(self.state("Pivot"), ("PLAIN_AXES", 1.0))

    def test_missing_object_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("Ghost", "object", "set_display", {"empty_display_type": "SPHERE"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_unknown_prop_is_rejected(self):
        self.empty()
        with self.assertRaises(CommandError) as caught:
            call("Pivot", "object", "set_display", {"display": "SPHERE"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(self.state("Pivot"), ("PLAIN_AXES", 1.0))


class DisplayCatalogTest(DisplayTestCase):
    def test_verb_and_props_are_listed(self):
        verbs = domains.catalog("object")["verbs"]
        self.assertIn("set_display", verbs)
        self.assertEqual(sorted(verbs["set_display"]),
                         ["empty_display_size", "empty_display_type"])
        props = domains.catalog("object", "set_display")["props"]
        self.assertEqual(props, {"empty_display_type": "str",
                                 "empty_display_size": "float"})


if __name__ == "__main__":
    unittest.main()

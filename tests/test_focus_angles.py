"""Focus lock and view=angles tests (2026-12-16).

The focus gate keeps the model on one object at a time: object.create locks
the new object, edits on any other object are refused until bkit_focus
finish=true. bkit_see view=angles renders orthographic angle sheets.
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
from bkit import commands, session  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def edit(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb,
                              "props": props or {}})


def code(exc):
    return getattr(exc, "code", None)


class FocusTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        session.focus_clear()

    def tearDown(self):
        session.focus_clear()

    def test_create_locks_the_new_object(self):
        self.assertEqual(commands.cmd_focus({})["focus"], None)
        edit("Chair", "object", "create", {"type": "MESH"})
        self.assertEqual(commands.cmd_focus({})["focus"], "Chair")
        with self.assertRaises(CommandError) as caught:
            edit("Table", "object", "create", {"type": "MESH"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        self.assertIn("bkit_focus", str(caught.exception))
        self.assertIsNone(bpy.data.objects.get("Table"))

    def test_focused_object_can_be_edited_repeatedly(self):
        edit("Chair", "object", "create", {"type": "MESH"})
        edit("Chair", "modifier", "add", {"type": "SUBSURF", "name": "Subd"})
        edit("Chair", "transform", "set", {"location": [1, 0, 0]})
        result = commands.cmd_query({"target": "object", "what": "modifiers", "name": "Chair"})
        self.assertEqual(len(result["modifiers"]), 1)
        self.assertEqual(result["modifiers"][0]["name"], "Subd")

    def test_other_objects_are_refused_until_finish(self):
        edit("Chair", "object", "create", {"type": "MESH"})
        with self.assertRaises(CommandError) as caught:
            edit("Cube", "transform", "set", {"location": [1, 0, 0]})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        self.assertIn("finish=true", str(caught.exception))
        edit("Chair", "transform", "set", {"location": [0, 1, 0]})
        finished = commands.cmd_focus({"finish": True})
        self.assertEqual(finished["finished"], "Chair")
        self.assertIsNone(finished["focus"])
        edit("Cube", "object", "create", {"type": "MESH"})
        self.assertEqual(commands.cmd_focus({})["focus"], "Cube")

    def test_focus_set_validates_the_object(self):
        with self.assertRaises(CommandError) as caught:
            commands.cmd_focus({"object": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_focus({"object": ""})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        edit("Shape", "object", "create", {"type": "MESH"})
        commands.cmd_focus({"finish": True})
        result = commands.cmd_focus({"object": "Shape"})
        self.assertEqual(result["focus"], "Shape")

    def test_material_creation_is_not_blocked_by_the_focus(self):
        edit("Chair", "object", "create", {"type": "MESH"})
        edit("ChairFabric", "material", "create", {"color": [0.6, 0.4, 0.2]})
        edit("Chair", "material", "assign", {"name": "ChairFabric"})
        with self.assertRaises(CommandError) as caught:
            edit("Other", "material", "assign", {"name": "ChairFabric"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_txn_cannot_create_two_objects(self):
        steps = [
            {"target": "A1", "domain": "object", "verb": "create", "props": {"type": "MESH"}},
            {"target": "A2", "domain": "object", "verb": "create", "props": {"type": "MESH"}},
        ]
        with self.assertRaises(CommandError) as caught:
            commands.cmd_txn({"steps": steps, "dry_run": True})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        self.assertIn("one transaction may create at most one object",
                      str(caught.exception))

    def test_focus_is_cleared_when_the_focus_object_is_deleted(self):
        edit("Gone", "object", "create", {"type": "MESH"})
        self.assertEqual(commands.cmd_focus({})["focus"], "Gone")
        edit("Gone", "object", "delete", {})
        self.assertIsNone(commands.cmd_focus({})["focus"])


class SelectBoxTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        session.focus_clear()

    def test_select_box_narrows_vertices_and_faces(self):
        commands.cmd_edit({"target": "Panel", "domain": "object", "verb": "create", "props": {
            "verts": [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [2, 0, 0], [2, 1, 0]],
            "faces": [[0, 1, 2, 3], [1, 4, 5, 2]]}})
        result = commands.cmd_edit({"target": "Panel", "domain": "mesh", "verb": "select",
                                    "props": {"mode": "SET",
                                              "box": {"min": [-0.1, -0.1, -0.1],
                                                      "max": [1.1, 1.1, 0.1]}}})
        self.assertEqual(result["selected"], {"verts": 4, "edges": 4, "faces": 1})
        with self.assertRaises(CommandError) as caught:
            commands.cmd_edit({"target": "Panel", "domain": "mesh", "verb": "select",
                               "props": {"box": {"min": [1, 0, 0], "max": [0, 1, 0]}}})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class LoopRingTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        session.focus_clear()

    def test_loop_cut_returns_the_new_ring_and_axis_transform_moves_it(self):
        edit("Cube", "object", "create", {"type": "MESH"})
        cut = edit("Cube", "meshx", "loop_cut", {"axis": "Z", "at": 0.5})
        self.assertEqual(len(cut["ring_verts"]), 4)
        cube = bpy.data.objects.get("Cube")
        before = [list(vertex.co) for vertex in cube.data.vertices]
        edit("Cube", "mesh", "transform", {"verts": cut["ring_verts"],
                                           "offset": [0, 0, 0.25]})
        after = [list(vertex.co) for vertex in cube.data.vertices]
        for index in cut["ring_verts"]:
            self.assertAlmostEqual(after[index][2] - before[index][2], 0.25, places=5)
        edit("Cube", "mesh", "transform", {"verts": cut["ring_verts"],
                                           "scale": [2.0, 1.0, 1.0]})
        scaled = [list(vertex.co) for vertex in cube.data.vertices]
        for index in cut["ring_verts"]:
            self.assertAlmostEqual(scaled[index][0], after[index][0] * 2.0, places=5)
        with self.assertRaises(CommandError) as caught:
            edit("Cube", "mesh", "transform", {"verts": cut["ring_verts"]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class AnglesValidationTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        session.focus_clear()

    def test_angles_needs_object_and_valid_names(self):
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"view": "angles"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        fake_bpy.link_new_object("Shape")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"view": "angles", "object": "Shape", "angles": ["xyz"]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"view": "angles", "object": "Shape", "shading": "bogus"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"view": "bogus", "object": "Shape"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"shading": "solid", "object": "Shape"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"view": "angles", "object": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        fake_bpy.link_new_object("Other")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"object": "Shape", "objects": ["Other"]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"objects": ["Ghost"]})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"objects": []})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


if __name__ == "__main__":
    unittest.main(verbosity=2)

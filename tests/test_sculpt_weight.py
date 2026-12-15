"""Tests for script-based sculpt brushes and weight painting verbs.

Uses tests/fake_bpy_rig.py, which provides vertex groups and the weight
paint operators on top of fake_bpy.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_bpy  # noqa: E402
import fake_bpy_rig  # noqa: E402

fake_bpy_rig.install()

import bpy  # noqa: E402
from bkit import domains  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402

CUBE_VERTS = [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
              [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]]
CUBE_FACES = [[0, 1, 2, 3], [4, 7, 6, 5], [0, 4, 5, 1],
              [1, 5, 6, 2], [2, 6, 7, 3], [3, 7, 4, 0]]


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class SculptWeightTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        call("Cube", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        call("Cube", "data", "vgroup_add", {"name": "Group"})

    def test_sculpt_brush_named(self):
        result = call("Cube", "sculpt", "brush",
                      {"brush": "Draw", "center": [1, 1, 1], "radius": 0.5,
                       "strength": 0.1})
        self.assertEqual(result["brush"], "Draw")
        self.assertGreater(result["moved"], 0)

    def test_sculpt_stroke_points(self):
        result = call("Cube", "sculpt", "stroke",
                      {"brush": "Crease", "points": [[1, 1, 1], [1, 1, 0.5]],
                       "radius": 0.5, "strength": 0.1})
        self.assertEqual(result["points"], 2)
        self.assertGreater(result["moved"], 0)

    def test_sculpt_brush_rejects_unknown(self):
        with self.assertRaises(CommandError) as caught:
            call("Cube", "sculpt", "brush",
                 {"brush": "Nope", "center": [0, 0, 0], "radius": 0.5})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_weight_brush_sets_weights(self):
        result = call("Cube", "data", "weight_brush",
                      {"name": "Group", "center": [1, 1, 1], "radius": 0.5,
                       "weight": 1.0, "strength": 1.0, "falloff": "constant"})
        self.assertGreater(result["changed"], 0)
        group = bpy.data.objects.get("Cube").vertex_groups.get("Group")
        self.assertGreater(group.weight(6), 0.0)

    def test_weight_operators(self):
        for verb, props in (("weight_normalize", {"lock_active": False}),
                            ("weight_clean", {"limit": 0.01, "keep_single": False}),
                            ("weight_limit_total", {"limit": 4}),
                            ("weight_smooth", {"name": "Group", "factor": 0.5,
                                               "repeat": 1, "expand": 0.0})):
            result = call("Cube", "data", verb, props)
            self.assertEqual(result["object"], "Cube")


if __name__ == "__main__":
    unittest.main(verbosity=2)

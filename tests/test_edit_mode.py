"""Tests for mesh editing and queries while the object stays in EDIT mode."""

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

CUBE_VERTS = [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
              [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]]
CUBE_FACES = [[0, 1, 2, 3], [4, 7, 6, 5], [0, 4, 5, 1],
              [1, 5, 6, 2], [2, 6, 7, 3], [3, 7, 4, 0]]


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


class EditModeTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        call("Cube", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        bpy.context.view_layer.objects.active = bpy.data.objects.get("Cube")
        bpy.ops.object.mode_set(mode="EDIT")

    def test_extrude_in_edit_mode(self):
        result = call("Cube", "mesh", "extrude",
                      {"faces": [0], "offset": [0, 0, 0.5]})
        self.assertGreater(result["after"]["faces"], result["before"]["faces"])
        self.assertTrue(bpy.data.objects.get("Cube").data.is_editmode)

    def test_vertices_query_in_edit_mode(self):
        call("Cube", "mesh", "extrude", {"faces": [0], "offset": [0, 0, 0.5]})
        result = commands.cmd_query({"target": "object", "what": "vertices",
                                     "name": "Cube"})
        self.assertEqual(result["total"], 12)

    def test_delete_in_edit_mode(self):
        result = call("Cube", "mesh", "delete", {"kind": "FACE", "indices": [0]})
        self.assertEqual(result["after"]["faces"], 5)

    def test_mesh_quality_in_edit_mode(self):
        result = commands.cmd_query({"target": "object", "what": "mesh_quality",
                                     "name": "Cube"})
        self.assertEqual(result["counts"]["vertices"], 8)

    def test_faces_query_in_edit_mode(self):
        call("Cube", "mesh", "extrude", {"faces": [0], "offset": [0, 0, 0.5]})
        result = commands.cmd_query({"target": "object", "what": "faces", "name": "Cube"})
        self.assertGreater(result["total"], 6)

    def test_meshx_subdivide_and_shade_in_edit_mode(self):
        result = call("Cube", "meshx", "subdivide", {"cuts": 1})
        self.assertGreater(result["after"]["verts"], result["before"]["verts"])
        result = call("Cube", "meshx", "shade", {"smooth": True})
        self.assertTrue(result["smooth"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

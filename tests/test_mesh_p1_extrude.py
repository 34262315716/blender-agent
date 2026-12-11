"""Extrude variants (P1): REGION vs ALONG_NORMAL vs INDIVIDUAL.

The three modes must differ in the data layer, not only in the schema: REGION
grows one cap for the whole selection, ALONG_NORMAL pushes every face along
its own Newell normal (offset used as a length), INDIVIDUAL gives every face a
private cap translated by the offset vector.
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

import bpy  # noqa: E402  (the fake installed above)
from bkit import domains  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def call(target, verb, props=None):
    return domains.edit(target, "mesh", verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


CUBE_VERTS = [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5),
              (-0.5, 0.5, -0.5), (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5),
              (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)]
# Face 1 is the +Z cap; face 3 is the +X wall. Their normals differ, which is
# what makes the ALONG_NORMAL assertions meaningful.
CUBE_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
              (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


class ExtrudeVariantCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def cube(self, name="Cube"):
        data = bpy.data.meshes.new(name)
        data.from_pydata(CUBE_VERTS, [], CUBE_FACES)
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    def no_faces(self, name="NoFaces"):
        data = bpy.data.meshes.new(name)
        data.from_pydata(CUBE_VERTS, [], [])
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    def coords(self, name):
        obj = bpy.data.objects.get(name)
        return [tuple(float(value) for value in vert.co) for vert in obj.data.vertices]

    def added(self, name, previous):
        return self.coords(name)[previous:]


class ExtrudeRegionTest(ExtrudeVariantCase):
    def test_region_is_the_default_and_reports_its_mode(self):
        self.cube()
        result = call("Cube", "extrude", {"faces": [1], "offset": [0.0, 0.0, 0.5]})
        self.assertEqual("REGION", result["mode"])
        self.assertEqual({"verts": 8, "faces": 6}, result["before"])
        # Real bmesh keeps the extruded source face in place and flips it, so
        # one face yields 4 new verts and 5 new faces (cap + 4 walls) on top of
        # the original 6: 12 verts / 11 faces. The fake mirrors that.
        self.assertEqual({"verts": 12, "faces": 11}, result["after"])
        self.assertEqual({"faces": 1, "edges": 12}, result["selection"])
        # One shared cap, moved as a unit to z = 0.5 + 0.5.
        self.assertEqual(4, len(self.added("Cube", 8)))
        self.assertEqual({1.0}, {round(vert[2], 6) for vert in self.added("Cube", 8)})


class ExtrudeAlongNormalTest(ExtrudeVariantCase):
    def test_each_face_follows_its_own_normal(self):
        self.cube()
        result = call("Cube", "extrude",
                      {"faces": [1, 3], "offset": [0.0, 0.0, 0.25],
                       "mode": "ALONG_NORMAL"})
        self.assertEqual("ALONG_NORMAL", result["mode"])
        added = self.added("Cube", 8)
        self.assertEqual(8, len(added))
        # Face 1 (+Z) grew to z = 0.75, face 3 (+X) grew to x = 0.75: each face
        # used its own normal, and the offset vector was read as a length.
        self.assertEqual(4, sum(1 for vert in added if round(vert[2], 6) == 0.75))
        self.assertEqual(4, sum(1 for vert in added if round(vert[0], 6) == 0.75))

    def test_missing_offset_falls_back_to_a_tenth(self):
        self.cube()
        result = call("Cube", "extrude", {"faces": [1], "mode": "along_normal"})
        self.assertEqual("ALONG_NORMAL", result["mode"])
        added = self.added("Cube", 8)
        self.assertEqual(4, len(added))
        self.assertEqual({0.6}, {round(vert[2], 6) for vert in added})

    def test_needs_at_least_one_face(self):
        self.no_faces()
        with self.assertRaises(CommandError) as caught:
            call("NoFaces", "extrude", {"mode": "ALONG_NORMAL"})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))
        self.assertEqual(0, len(bpy.data.objects.get("NoFaces").data.polygons))


class ExtrudeIndividualTest(ExtrudeVariantCase):
    def test_discrete_caps_follow_the_offset_not_the_normals(self):
        # The fake bmesh implements extrude_discrete_faces on top of the region
        # op, so the per-face vertex split only shows on real Blender (checked
        # by the real-machine smoke run). What the fake can prove is that
        # INDIVIDUAL dispatches to the discrete branch and translates the
        # returned cap vertices by the offset vector, never along per-face
        # normals.
        self.cube("Region")
        self.cube("Individual")
        region = call("Region", "extrude",
                      {"faces": [1, 3], "offset": [0.0, 0.0, 0.5]})
        individual = call("Individual", "extrude",
                          {"faces": [1, 3], "offset": [0.0, 0.0, 0.5],
                           "mode": "INDIVIDUAL"})
        self.assertEqual("INDIVIDUAL", individual["mode"])
        self.assertEqual({"verts": 8, "faces": 6}, individual["before"])
        self.assertGreater(individual["after"]["verts"], 8)
        self.assertGreater(individual["after"]["faces"], 6)
        self.assertEqual(region["selection"], individual["selection"])
        added = self.added("Individual", 8)
        self.assertGreater(len(added), 0)
        # The offset vector moves every new vertex by (0, 0, 0.5); unlike
        # ALONG_NORMAL nothing moves along +X.
        self.assertEqual(0.0, round(min(vert[2] for vert in added), 6))
        self.assertEqual(1.0, round(max(vert[2] for vert in added), 6))
        self.assertEqual(0, sum(1 for vert in added if round(vert[0], 6) == 0.75))


class ExtrudeRejectionTest(ExtrudeVariantCase):
    def test_unknown_mode_is_rejected_without_touching_the_mesh(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "extrude", {"faces": [1], "mode": "SIDEWAYS"})
        self.assertEqual("E_BAD_ARGS", code(caught.exception))
        obj = bpy.data.objects.get("Cube")
        self.assertEqual(8, len(obj.data.vertices))
        self.assertEqual(6, len(obj.data.polygons))

    def test_mode_accepts_a_lowercase_spelling(self):
        self.cube()
        result = call("Cube", "extrude", {"faces": [1], "mode": "individual"})
        self.assertEqual("INDIVIDUAL", result["mode"])


if __name__ == "__main__":
    unittest.main()

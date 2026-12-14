"""Regression for the 2026-12-13 existing-feature review (six findings).

Each class names the finding it pins down:

1. modifier.set left earlier properties applied when a later one was rejected
2. object.geometry paging restarted the edge page at every section boundary
3. scene.list ignored offset and always returned page one
4. SURFACE snap used the local nearest point, wrong under non-uniform scale
5. the axis limit had no declared frame and always used parent space
6. object.create left an orphan mesh behind a rejected shape

Runs against tests/fake_bpy.py; the Blender-side behaviour is rechecked by
tests/blender_review_round2.py.
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_bpy  # noqa: E402

fake_bpy.install()

import bpy  # noqa: E402  (the fake)
from bkit import commands, domains  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


CUBE_VERTS = [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
              [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]]
CUBE_FACES = [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4],
              [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]


class SetPropsAtomicTest(unittest.TestCase):
    """Finding 1: a rejected property must not leave the earlier ones applied."""

    class Target:
        def __init__(self):
            self.width = 0.02
            self.affect = "EDGES"

        def __setattr__(self, key, value):
            if key == "affect" and value not in ("EDGES", "VERTICES"):
                raise ValueError(f"enum {value!r} not found in ('EDGES', 'VERTICES')")
            object.__setattr__(self, key, value)

    def test_rejected_enum_restores_the_original_value(self):
        target = self.Target()
        with self.assertRaises(CommandError) as caught:
            domains._set_props(target, {"width": 0.1, "affect": "SIDES"}, set())
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(target.width, 0.02)
        self.assertEqual(target.affect, "EDGES")

    def test_missing_property_is_rejected_before_any_write(self):
        target = self.Target()
        with self.assertRaises(CommandError) as caught:
            domains._set_props(target, {"width": 0.1, "bogus": 1}, set())
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(target.width, 0.02)

    def test_failed_restore_reports_residue_instead_of_pretending(self):
        class Stubborn(SetPropsAtomicTest.Target):
            def __setattr__(self, key, value):
                if key == "affect" and value == "SIDES":
                    object.__setattr__(self, "locked", True)
                    raise ValueError("enum 'SIDES' not found")
                if getattr(self, "locked", False) and key == "width":
                    raise RuntimeError("property is read-only now")
                super().__setattr__(key, value)

        target = Stubborn()
        with self.assertRaises(CommandError) as caught:
            domains._set_props(target, {"width": 0.1, "affect": "SIDES"}, set())
        self.assertEqual(code(caught.exception), "E_PARTIAL")
        self.assertIn("could not restore", caught.exception.message)
        self.assertIn("width", caught.exception.message)


class GeometryPagingTest(unittest.TestCase):
    """Finding 2: pages must cover every face and edge exactly once."""

    def setUp(self):
        fake_bpy.reset_scene()
        call("Cube", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})

    def page(self, offset, limit=4):
        return commands.cmd_query({"target": "object", "what": "geometry",
                                   "name": "Cube", "limit": limit, "offset": offset})

    def test_pages_cover_every_element_exactly_once(self):
        obj = bpy.data.objects.get("Cube")
        total = len(obj.data.polygons) + len(obj.data.edges)
        self.assertEqual(total, 6 + 12)
        seen = []
        offset = 0
        while True:
            body = self.page(offset)
            chunk = [("faces", item["index"]) for item in body["faces"]]
            chunk += [("edges", item["index"]) for item in body["edges"]]
            if not chunk:
                break
            seen.extend(chunk)
            offset += len(chunk)
            self.assertLessEqual(offset, total, "paging ran past the element count")
        self.assertEqual(len(seen), total)
        self.assertEqual(len(set(seen)), total)

    def test_page_after_the_last_returns_nothing(self):
        body = self.page(18)
        self.assertEqual(body["faces"], [])
        self.assertEqual(body["edges"], [])
        self.assertEqual(body["total"], 18)


class SceneListPagingTest(unittest.TestCase):
    """Finding 3: scene.list must honour offset."""

    def setUp(self):
        fake_bpy.reset_scene()
        for name in ("Alpha", "Beta", "Gamma"):
            call(name, "object", "create", {"type": "EMPTY"})

    def names(self, offset):
        body = commands.cmd_query({"target": "scene", "what": "list",
                                   "limit": 1, "offset": offset})
        return [item["name"] for item in body["objects"]], body

    def test_each_offset_reads_a_different_object(self):
        first, body0 = self.names(0)
        second, _ = self.names(1)
        third, body2 = self.names(2)
        self.assertEqual(first, ["Alpha"])
        self.assertEqual(second, ["Beta"])
        self.assertEqual(third, ["Gamma"])
        self.assertEqual(body0["offset"], 0)
        self.assertEqual(body0["next_offset"], 1)
        self.assertEqual(body2["next_offset"], None)

    def test_offset_past_the_end_is_empty(self):
        names, body = self.names(3)
        self.assertEqual(names, [])
        self.assertEqual(body["count"], 3)
        self.assertIsNone(body["next_offset"])

    def test_negative_offset_is_rejected(self):
        with self.assertRaises(CommandError) as caught:
            self.names(-1)
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class SurfaceSnapScaleTest(unittest.TestCase):
    """Finding 4: the nearest point is a world-space question."""

    def setUp(self):
        fake_bpy.reset_scene()

    def test_non_uniform_scale_uses_the_world_nearest_point(self):
        call("Slab", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        bpy.data.objects.get("Slab").scale = [10.0, 1.0, 1.0]
        call("Mover", "object", "create", {"type": "EMPTY", "location": [8.0, 0.2, 0.0]})
        result = call("Mover", "transform", "snap", {"mode": "SURFACE", "to": "Slab"})
        after = [round(value, 6) for value in result["after"]["location"]]
        # The local nearest point is (1, 0.2, 0) -> world (10, 0.2, 0), a move
        # of 2. The world nearest point is the y=1 face: (8, 1, 0), a move of 0.8.
        self.assertEqual(after, [8.0, 1.0, 0.0])
        self.assertAlmostEqual(result["delta"][1], 0.8, places=6)

    def test_parent_scale_is_absorbed_too(self):
        call("Parent", "object", "create", {"type": "EMPTY"})
        parent = bpy.data.objects.get("Parent")
        parent.scale = [4.0, 1.0, 1.0]
        call("Slab", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        bpy.data.objects.get("Slab").parent = parent
        call("Mover", "object", "create", {"type": "EMPTY", "location": [3.0, 0.2, 0.0]})
        result = call("Mover", "transform", "snap", {"mode": "SURFACE", "to": "Slab"})
        after = [round(value, 6) for value in result["after"]["location"]]
        self.assertEqual(after, [3.0, 1.0, 0.0])


class SnapSpaceTest(unittest.TestCase):
    """Finding 5: the axis limit must say which frame it uses."""

    def setUp(self):
        fake_bpy.reset_scene()
        call("Parent", "object", "create", {"type": "EMPTY", "location": [0.4, 0.0, 0.0]})
        parent = bpy.data.objects.get("Parent")
        parent.rotation_euler = [0.0, 0.0, math.pi / 2.0]
        call("Child", "object", "create", {"type": "EMPTY"})
        bpy.data.objects.get("Child").parent = parent
        bpy.context.scene.cursor.location = [2.0, 3.0, 0.0]

    def child_world(self):
        return [round(float(value), 6)
                for value in bpy.data.objects.get("Child").matrix_world.translation]

    def test_local_is_the_default_and_keeps_the_old_behaviour(self):
        result = call("Child", "transform", "snap", {"mode": "CURSOR", "axis": "X"})
        self.assertEqual(result["space"], "LOCAL")
        self.assertEqual(self.child_world(), [0.4, 3.0, 0.0])

    def test_world_limits_the_world_component(self):
        result = call("Child", "transform", "snap",
                      {"mode": "CURSOR", "axis": "X", "space": "WORLD"})
        self.assertEqual(result["space"], "WORLD")
        self.assertEqual(self.child_world(), [2.0, 0.0, 0.0])

    def test_unknown_space_is_bad_args(self):
        with self.assertRaises(CommandError) as caught:
            call("Child", "transform", "snap", {"mode": "CURSOR", "space": "SCREEN"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_snap_is_in_the_transform_catalog(self):
        props = domains.catalog("transform", "snap")["props"]
        self.assertEqual(sorted(props), ["align_axis", "axis", "grid_size", "mode", "space", "to"])


class ObjectCreateShapeTest(unittest.TestCase):
    """Finding 6: a rejected shape must not allocate a mesh datablock."""

    def setUp(self):
        fake_bpy.reset_scene()

    def test_unknown_shape_leaves_no_orphan_mesh(self):
        before = len(bpy.data.meshes)
        with self.assertRaises(CommandError) as caught:
            call("Bad", "object", "create", {"shape": "typo"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual(len(bpy.data.meshes), before)
        self.assertIsNone(bpy.data.objects.get("Bad"))

    def test_known_shapes_still_build_geometry(self):
        for shape in ("cube", "plane", "sphere", "cylinder", "empty"):
            call(f"Made_{shape}", "object", "create", {"shape": shape})
            self.assertIsNotNone(bpy.data.objects.get(f"Made_{shape}"))


if __name__ == "__main__":
    unittest.main(verbosity=2)

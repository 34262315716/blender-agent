"""object.duplicate linked (Alt+D) and object.empty_image (reference image).

Runs against tests/fake_bpy.py like the other domain tests. The same verbs are
also driven inside real Blender by the object smoke check.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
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

# A 1x1 PNG: enough for bpy.data.images.load to find a real file.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
    "890000000d4944415478da63f8cfc0f01f0005000201a5b1c1bd0000000049454e44ae426082"
)

VERTS = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]
FACES = [[0, 1, 2, 3]]


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class ObjectCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        self.tmpdir = tempfile.mkdtemp(prefix="bkit_object_")

    def tearDown(self):
        # fake_bpy's object.copy() never registers the copy in bpy.data.objects,
        # so reset_scene() cannot unlink it: drop those orphans here or they
        # leak into the scene counted by later test modules.
        registered = set(bpy.data.objects.keys())
        for collection in list(bpy.data.collections):
            for obj in list(collection.objects):
                if obj.name not in registered:
                    collection.objects.unlink(obj)
        # resets do not clear bpy.data.images either; drop the files we loaded.
        root = os.path.abspath(self.tmpdir)
        for image in list(bpy.data.images):
            filepath = getattr(image, "filepath", "") or ""
            if filepath and os.path.abspath(filepath).startswith(root):
                bpy.data.images.remove(image)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def image(self, name="ref.png"):
        path = os.path.join(self.tmpdir, name)
        with open(path, "wb") as handle:
            handle.write(PNG)
        return path

    def plane(self, name="Plane"):
        return call(name, "object", "create", {"verts": VERTS, "faces": FACES})

    def scene_object(self, name):
        # fake_bpy's object.copy() never registers the copy in bpy.data.objects
        # (and reset_scene cannot unlink it), so read the newest match from the
        # collection the copy was linked into.

        for obj in reversed(list(bpy.context.scene.collection.objects)):
            if obj.name == name:
                return obj
        self.fail(f"{name!r} is not linked into the scene collection")


class LinkedDuplicateTest(ObjectCase):
    def test_linked_duplicate_shares_mesh_datablock(self):
        self.plane("LinkedPlane")
        original = bpy.data.objects.get("LinkedPlane")
        result = call("LinkedPlane", "object", "duplicate", {"linked": True})
        clone = self.scene_object(result["duplicated"])
        self.assertEqual(result["linked"], True)
        self.assertEqual(result["data_name"], original.data.name)
        self.assertIs(clone.data, original.data)
        # Alt+D semantics: editing the shared mesh shows up on both objects.
        clone.data.vertices[0].co = [2.0, 3.0, 4.0]
        self.assertEqual(list(original.data.vertices[0].co), [2.0, 3.0, 4.0])
        self.assertNotEqual(original.name, clone.name)
        self.assertIn(clone.name,
                      [item.name for item in bpy.context.scene.collection.objects])

    def test_hard_duplicate_copies_mesh(self):
        self.plane("HardPlane")
        original = bpy.data.objects.get("HardPlane")
        result = call("HardPlane", "object", "duplicate", {})
        clone = self.scene_object(result["duplicated"])
        self.assertEqual(result["linked"], False)
        self.assertIsNot(clone.data, original.data)
        clone.data.vertices[0].co = [9.0, 9.0, 9.0]
        self.assertEqual(list(original.data.vertices[0].co), [0.0, 0.0, 0.0])

    def test_linked_duplicate_into_collection(self):
        self.plane("RackPlane")
        call("Rack", "collection", "create", {})
        result = call("RackPlane", "object", "duplicate",
                      {"linked": True, "collection": "Rack"})
        self.assertEqual(result["collection"], "Rack")
        self.assertIn(result["duplicated"],
                      [item.name for item in bpy.data.collections.get("Rack").objects])
        self.assertEqual(result["linked"], True)

    def test_linked_must_be_a_boolean(self):
        self.plane("BoolPlane")
        for bad in ("yes", 1, None):
            with self.assertRaises(CommandError) as caught:
                call("BoolPlane", "object", "duplicate", {"linked": bad})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertEqual([item.name for item in bpy.data.objects
                          if item.name.startswith("BoolPlane")], ["BoolPlane"])


class EmptyImageTest(ObjectCase):
    def test_defaults_create_image_empty(self):
        path = self.image()
        result = call("Ref", "object", "empty_image", {"path": path})
        obj = bpy.data.objects.get("Ref")
        self.assertEqual(result["created"], "Ref")
        # fake_shading (installed by earlier test modules) names a loaded image
        # by its stem and dedupes by filepath, so only the prefix is stable.
        self.assertTrue(result["image"].startswith("ref"))
        self.assertIsNotNone(bpy.data.images.get(result["image"]))
        self.assertEqual(result["size"], 5.0)
        self.assertEqual(result["depth"], "FRONT")
        self.assertEqual(result["opacity"], 0.25)
        self.assertEqual(result["location"], [0.0, 0.0, 0.0])
        self.assertEqual(obj.type, "EMPTY")
        # The loaded image is attached as object data, or the empty draws nothing.
        self.assertIs(obj.data, bpy.data.images.get(result["image"]))
        self.assertEqual(obj.empty_display_type, "IMAGE")
        self.assertEqual(obj.empty_display_size, 5.0)
        self.assertEqual(list(obj.empty_image_offset), [0.0, 0.0])
        self.assertEqual(list(obj.color), [1.0, 1.0, 1.0, 0.25])
        self.assertTrue(obj.use_empty_image_alpha)
        self.assertTrue(obj.show_in_front)
        self.assertIn("Ref",
                      [item.name for item in bpy.context.scene.collection.objects])

    def test_custom_size_depth_back_and_transform(self):
        path = self.image()
        result = call("Backdrop", "object", "empty_image", {
            "path": path, "size": 2.5, "depth": "BACK", "opacity": 0.75,
            "location": [0, -4, 1.5], "rotation": [1.2, 0, 0.3]})
        obj = bpy.data.objects.get("Backdrop")
        self.assertEqual(result["size"], 2.5)
        self.assertEqual(result["depth"], "BACK")
        self.assertEqual(result["opacity"], 0.75)
        self.assertEqual(result["location"], [0.0, -4.0, 1.5])
        self.assertFalse(obj.show_in_front)
        self.assertEqual(obj.empty_display_size, 2.5)
        self.assertEqual(list(obj.color), [1.0, 1.0, 1.0, 0.75])
        self.assertEqual([round(value, 6) for value in obj.location], [0.0, -4.0, 1.5])
        self.assertEqual([round(value, 6) for value in obj.rotation_euler],
                         [1.2, 0.0, 0.3])

    def test_opacity_bounds_are_accepted(self):
        path = self.image()
        clear = call("Clear", "object", "empty_image", {"path": path, "opacity": 0.0})
        solid = call("Solid", "object", "empty_image", {"path": path, "opacity": 1.0})
        self.assertEqual(clear["opacity"], 0.0)
        self.assertEqual(solid["opacity"], 1.0)
        self.assertEqual(list(bpy.data.objects.get("Clear").color), [1.0, 1.0, 1.0, 0.0])
        self.assertEqual(list(bpy.data.objects.get("Solid").color), [1.0, 1.0, 1.0, 1.0])

    def test_lowercase_depth_is_normalised(self):
        path = self.image()
        result = call("Lower", "object", "empty_image", {"path": path, "depth": "back"})
        self.assertEqual(result["depth"], "BACK")
        self.assertFalse(bpy.data.objects.get("Lower").show_in_front)

    def test_missing_path_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("Ref", "object", "empty_image", {})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        self.assertIsNone(bpy.data.objects.get("Ref"))

    def test_blank_path_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("Ref", "object", "empty_image", {"path": "   "})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        self.assertIsNone(bpy.data.objects.get("Ref"))

    def test_missing_file_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("Ref", "object", "empty_image",
                 {"path": os.path.join(self.tmpdir, "absent.png")})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        self.assertIsNone(bpy.data.objects.get("Ref"))

    def test_existing_object_conflicts(self):
        path = self.image()
        self.plane("Ref")
        with self.assertRaises(CommandError) as caught:
            call("Ref", "object", "empty_image", {"path": path})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        self.assertEqual(bpy.data.objects.get("Ref").type, "MESH")

    def test_opacity_out_of_range_is_rejected(self):
        path = self.image()
        for bad in (-0.01, 1.01, -2.0):
            with self.assertRaises(CommandError) as caught:
                call("Ref", "object", "empty_image", {"path": path, "opacity": bad})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertIsNone(bpy.data.objects.get("Ref"))

    def test_size_must_be_positive(self):
        path = self.image()
        for bad in (0.0, -1.0):
            with self.assertRaises(CommandError) as caught:
                call("Ref", "object", "empty_image", {"path": path, "size": bad})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertIsNone(bpy.data.objects.get("Ref"))

    def test_depth_must_be_front_or_back(self):
        path = self.image()
        for bad in ("SIDE", "MIDDLE"):
            with self.assertRaises(CommandError) as caught:
                call("Ref", "object", "empty_image", {"path": path, "depth": bad})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertIsNone(bpy.data.objects.get("Ref"))


class CatalogTest(ObjectCase):
    def test_new_verbs_and_props_are_listed(self):
        verbs = domains.catalog("object")["verbs"]
        self.assertIn("empty_image", verbs)
        self.assertEqual(verbs["duplicate"], ["collection", "linked"])
        self.assertEqual(verbs["empty_image"],
                         ["depth", "location", "opacity", "path", "rotation", "size"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

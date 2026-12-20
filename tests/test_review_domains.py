"""Regression checks for failed writes and deferred file reloads."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_bpy

bpy = fake_bpy.install()

from bkit import domains, session
from bkit.protocol import CommandError


class DomainWriteTests(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def test_cancelled_save_never_reports_success(self):
        with tempfile.TemporaryDirectory() as directory:
            dest = str(Path(directory) / "cancelled.blend")
            bpy.data.filepath = dest
            for verb in ("save", "save_as"):
                with patch.object(bpy.ops.wm, verb + "_mainfile", return_value={"CANCELLED"}):
                    with self.assertRaises(CommandError) as caught:
                        domains.edit("", "file", verb, {"path": dest})
                    self.assertEqual(caught.exception.code, "E_OPERATOR")

    def test_save_cannot_overwrite_a_different_file(self):
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / "other.blend"
            dest.write_bytes(b"untouched")
            bpy.data.filepath = str(dest.with_name("current.blend"))
            with self.assertRaises(CommandError) as caught:
                domains.edit("", "file", "save", {"path": str(dest)})
            self.assertEqual(caught.exception.code, "E_CONFLICT")
            self.assertEqual(dest.read_bytes(), b"untouched")

    def test_copy_requires_overwrite_and_preserves_current_path(self):
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / "other.blend"
            dest.write_bytes(b"original")
            current = bpy.data.filepath = str(dest.with_name("current.blend"))
            props = {"path": str(dest), "copy": True, "overwrite": False}
            with self.assertRaises(CommandError) as caught:
                domains.edit("", "file", "save_as", props)
            self.assertEqual(caught.exception.code, "E_CONFLICT")
            self.assertEqual(dest.read_bytes(), b"original")
            domains.edit("", "file", "save_as", {**props, "overwrite": True})
            self.assertNotEqual(dest.read_bytes(), b"original")
            self.assertEqual(bpy.data.filepath, current)

    def test_plugin_dirty_blocks_reload_even_when_blender_is_clean(self):
        with patch.object(session, "is_dirty", return_value=True), \
                patch.object(session, "begin_reload") as register:
            with self.assertRaises(CommandError):
                domains.edit("", "file", "new", {})
            register.assert_not_called()

    def test_reload_rechecks_dirty_state_and_file_identity(self):
        with patch.object(session, "is_dirty", return_value=False) as dirty, \
                patch.object(session, "begin_reload", return_value=True) as register, \
                patch.object(domains, "_new_file") as reload_file:
            for change in ("dirty", "path", "scene", "unchanged"):
                with self.subTest(change=change):
                    dirty.return_value = False
                    bpy.data.filepath = "original.blend"
                    result = domains.edit("", "file", "new", {"discard_unsaved": True})
                    self.assertTrue(result["reload_scheduled"])
                    callback = register.call_args.args[0]
                    dirty.return_value = change == "dirty"
                    if change == "path":
                        bpy.data.filepath = "different.blend"
                    scene = object() if change == "scene" else bpy.context.scene
                    with patch.object(bpy.context, "scene", scene):
                        callback()
                    if change == "unchanged":
                        reload_file.assert_called_once_with(True)
                    else:
                        reload_file.assert_not_called()

    def test_object_type_checked_before_allocation(self):
        with self.assertRaisesRegex(CommandError, "camera.create"):
            domains.edit("Cam", "object", "create", {"type": "CAMERA"})
        self.assertIsNone(bpy.data.objects.get("Cam"))
        for kind in ("EMPTY", "MESH"):
            result = domains.edit(kind, "object", "create", {"type": kind})
            self.assertEqual(result["type"], bpy.data.objects.get(kind).type)

    def test_duplicate_missing_collection_does_not_allocate(self):
        obj = bpy.data.objects.new("Source", bpy.data.meshes.new("Source"))
        with patch.object(obj, "copy") as copy:
            with self.assertRaises(CommandError):
                domains.edit("Source", "object", "duplicate", {"collection": "missing"})
            copy.assert_not_called()

    def test_duplicate_link_failure_removes_new_ids(self):
        obj = bpy.data.objects.new("Source", bpy.data.meshes.new("Source"))
        clone = bpy.data.objects.new("Clone", obj.data)
        mesh = bpy.data.meshes.new("Clone")
        with patch.object(obj, "copy", return_value=clone), \
                patch.object(obj.data, "copy", return_value=mesh), \
                patch.object(bpy.context.scene.collection.objects, "link", side_effect=RuntimeError), \
                patch.object(bpy.data, "batch_remove", create=True,
                             side_effect=lambda ids: bpy.data.meshes.remove(ids[0])):
            with self.assertRaises(RuntimeError):
                domains.edit("Source", "object", "duplicate", {})
        self.assertIsNone(bpy.data.objects.get("Clone"))
        self.assertIsNone(bpy.data.meshes.get("Clone"))
        self.assertIs(bpy.data.meshes.get("Source"), obj.data)

    def test_modifier_add_failure_preserves_existing_stack(self):
        obj = bpy.data.objects.new("Source", bpy.data.meshes.new("Source"))
        original = obj.modifiers.new("Original", "BEVEL")
        with patch.object(obj.modifiers, "new", wraps=obj.modifiers.new) as add:
            with self.assertRaises(CommandError):
                domains.edit("Source", "modifier", "add", {"type": "BOOLEAN", "object": "missing"})
            add.assert_not_called()
            with self.assertRaises(CommandError):
                domains.edit("Source", "modifier", "add", {"type": "BEVEL", "unknown_field": 1})
            add.assert_called_once()
        self.assertEqual(list(obj.modifiers), [original])

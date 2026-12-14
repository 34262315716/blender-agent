"""Domain tests against the in-memory bpy in tests/fake_bpy.py.

fake_bpy installs the modules domains.py imports, so the real domain code
(including the bpy-facing branches) runs in a plain unittest process. The
Blender-only topology ops still need the scripts under tests/blender_*.py.
"""

from __future__ import annotations

import base64
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


class DomainTestCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        self.tmpdir = tempfile.mkdtemp(prefix="bkit_test_")

    def tearDown(self):
        for name in os.listdir(self.tmpdir):
            try:
                os.unlink(os.path.join(self.tmpdir, name))
            except OSError:
                pass
        try:
            os.rmdir(self.tmpdir)
        except OSError:
            pass

    def blend(self, name="test.blend"):
        return os.path.join(self.tmpdir, name)


class CatalogTest(DomainTestCase):
    def test_new_domains_are_listed(self):
        names = [entry["name"] for entry in domains.catalog()["domains"]]
        for expected in ("collection", "file", "scene", "object", "modifier", "io"):
            self.assertIn(expected, names)

    def test_object_create_schema_accepts_geometry(self):
        props = domains.catalog("object", "create")["props"]
        for key in ("verts", "faces", "edges", "collection", "rotation", "scale"):
            self.assertIn(key, props)

    def test_mesh_verbs_accept_selections(self):
        self.assertIn("faces", domains.catalog("mesh", "extrude")["props"])
        self.assertIn("edges", domains.catalog("mesh", "bevel")["props"])

    def test_collection_and_file_verbs(self):
        self.assertEqual(sorted(domains.catalog("collection")["verbs"]),
                         ["assign", "create", "delete", "list", "move",
                          "set_visible", "unlink"])
        self.assertEqual(sorted(domains.catalog("file")["verbs"]),
                         ["new", "quit", "save", "save_as"])

    def test_old_schema_is_unchanged(self):
        self.assertEqual(domains.catalog("transform", "set")["props"],
                         {"location": "vec3", "rotation_euler": "vec3", "scale": "vec3"})

    def test_unknown_props_still_rejected(self):
        fake_bpy.link_new_object("Base")
        with self.assertRaises(CommandError) as caught:
            call("Base", "transform", "set", {"bogus": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class ObjectCreateTest(DomainTestCase):
    VERTS = [[0, 0, 0], [0.6, 0, 0], [0.6, 0.02, 0], [0, 0.02, 0]]

    def test_build_from_verts_and_faces(self):
        result = call("Shelf", "object", "create", {
            "verts": self.VERTS, "faces": [[0, 1, 2, 3]],
            "location": [0, 0, 1], "rotation": [0, 0, 0.3], "scale": [1, 1, 1],
        })
        self.assertEqual(result["created"], "Shelf")
        self.assertEqual(result["source"], "verts")
        self.assertEqual(result["verts"], 4)
        self.assertEqual(result["faces"], 1)
        self.assertEqual(result["edges"], 4)
        obj = bpy.data.objects.get("Shelf")
        self.assertEqual(len(obj.data.polygons), 1)
        self.assertAlmostEqual(obj.location[2], 1.0)
        self.assertAlmostEqual(obj.rotation_euler[2], 0.3)
        self.assertIn("Shelf", [item.name for item in bpy.context.scene.collection.objects])

    def test_flat_vertices(self):
        result = call("Flat", "object", "create", {"verts": [0, 0, 0, 1, 0, 0, 1, 1, 0]})
        self.assertEqual(result["verts"], 3)
        self.assertEqual(result["faces"], 0)

    def test_bad_faces_leave_no_datablock(self):
        with self.assertRaises(CommandError) as caught:
            call("Bad", "object", "create", {"verts": self.VERTS, "faces": [[0, 1, 9]]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertIsNone(bpy.data.objects.get("Bad"))
        self.assertIsNone(bpy.data.meshes.get("Bad"))

    def test_primitive_path_still_works(self):
        result = call("Cube1", "object", "create", {})
        self.assertEqual(result["created"], "Cube1")
        self.assertNotIn("verts", result)
        self.assertEqual(len(bpy.data.objects.get("Cube1").data.polygons), 6)

    def test_empty_shape(self):
        result = call("Anchor", "object", "create", {"shape": "empty"})
        self.assertEqual(result["created"], "Anchor")
        self.assertEqual(len(bpy.data.objects.get("Anchor").data.vertices), 0)

    def test_geometry_into_named_collection(self):
        call("Rack", "collection", "create", {})
        result = call("Shelf", "object", "create", {"verts": self.VERTS,
                                                    "collection": "Rack"})
        self.assertEqual(result["collection"], "Rack")
        self.assertIn("Shelf", [item.name for item in bpy.data.collections.get("Rack").objects])

    def test_unknown_collection_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("Shelf", "object", "create", {"verts": self.VERTS,
                                               "collection": "Missing"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        self.assertIsNone(bpy.data.objects.get("Shelf"))

    def test_duplicate_name_conflicts(self):
        call("Shelf", "object", "create", {"verts": self.VERTS})
        with self.assertRaises(CommandError) as caught:
            call("Shelf", "object", "create", {"verts": self.VERTS})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_faces_without_verts(self):
        with self.assertRaises(CommandError):
            call("Bad", "object", "create", {"faces": [[0, 1, 2]]})

    def test_duplicate_into_collection(self):
        call("Shelf", "object", "create", {"verts": self.VERTS})
        call("Rack", "collection", "create", {})
        result = call("Shelf", "object", "duplicate", {"collection": "Rack"})
        self.assertIn(result["duplicated"],
                      [item.name for item in bpy.data.collections.get("Rack").objects])


class ModifierRefTest(DomainTestCase):
    def setUp(self):
        super().setUp()
        self.base = fake_bpy.link_new_object("Base")
        self.cutter = fake_bpy.link_new_object("Cutter")

    def test_boolean_object_is_resolved(self):
        result = call("Base", "modifier", "add", {
            "name": "Bool", "type": "BOOLEAN", "object": "Cutter",
            "operation": "DIFFERENCE"})
        self.assertEqual(result["refs"], [{"prop": "object", "kind": "object",
                                           "name": "Cutter"}])
        stored = list(bpy.data.objects.get("Base").modifiers)[0]
        self.assertIs(stored.object, bpy.data.objects.get("Cutter"))

    def test_boolean_missing_object_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("Base", "modifier", "add", {"type": "BOOLEAN", "object": "Nope"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        self.assertIn("no object named", str(caught.exception))

    def test_boolean_collection_is_resolved(self):
        call("Cutters", "collection", "create", {})
        call("Base", "modifier", "add", {"name": "Bool", "type": "BOOLEAN",
                                          "collection": "Cutters"})
        stored = list(bpy.data.objects.get("Base").modifiers)[0]
        self.assertIs(stored.collection, bpy.data.collections.get("Cutters"))

    def test_mirror_object_is_resolved(self):
        call("Base", "modifier", "add", {"name": "Mirror", "type": "MIRROR",
                                          "mirror_object": "Cutter"})
        stored = list(bpy.data.objects.get("Base").modifiers)[0]
        self.assertIs(stored.mirror_object, bpy.data.objects.get("Cutter"))

    def test_set_on_existing_modifier_resolves(self):
        call("Base", "modifier", "add", {"name": "Bool", "type": "BOOLEAN"})
        result = call("Base", "modifier", "set", {"name": "Bool", "object": "Cutter"})
        self.assertEqual(result["type"], "BOOLEAN")
        stored = list(bpy.data.objects.get("Base").modifiers)[0]
        self.assertIs(stored.object, bpy.data.objects.get("Cutter"))

    def test_constraint_target_is_resolved(self):
        call("Base", "constraint", "add", {"name": "Shrink", "type": "SHRINKWRAP",
                                            "target": "Cutter"})
        stored = list(bpy.data.objects.get("Base").constraints)[0]
        self.assertIs(stored.target, bpy.data.objects.get("Cutter"))

    def test_bevel_segments_are_validated(self):
        with self.assertRaises(CommandError) as caught:
            call("Base", "modifier", "add", {"type": "BEVEL", "segments": 0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertIn("segments", str(caught.exception))

    def test_bevel_negative_width_is_rejected(self):
        with self.assertRaises(CommandError):
            call("Base", "modifier", "add", {"type": "BEVEL", "width": -0.1})

    def test_array_alias_is_normalized(self):
        result = call("Base", "modifier", "add", {"name": "Arr", "type": "ARRAY",
                                                    "count": 3,
                                                    "relative_offset": [2, 0, 0]})
        self.assertIn("relative_offset", result["normalized"][0])
        stored = list(bpy.data.objects.get("Base").modifiers)[0]
        self.assertEqual(stored.count, 3)
        self.assertEqual(list(stored.relative_offset_factor), [2.0, 0.0, 0.0])
        self.assertTrue(stored.use_relative_offset)

    def test_unknown_property_is_an_argument_error(self):
        with self.assertRaises(CommandError) as caught:
            call("Base", "modifier", "add", {"type": "BEVEL", "limit_method": "ANGLE"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_unknown_modifier_type_is_rejected(self):
        with self.assertRaises(CommandError):
            call("Base", "modifier", "add", {"type": "NOPE"})


class CollectionTest(DomainTestCase):
    def setUp(self):
        super().setUp()
        self.a = fake_bpy.link_new_object("A")
        self.b = fake_bpy.link_new_object("B")

    def test_create_list_and_parent(self):
        result = call("Rack", "collection", "create", {})
        self.assertEqual(result["parent"], "Scene Collection")
        call("Parts", "collection", "create", {"parent": "Rack"})
        listing = call("", "collection", "list", {})
        by_name = {entry["name"]: entry for entry in listing["collections"]}
        self.assertEqual(by_name["Rack"]["parent"], "Scene Collection")
        self.assertEqual(by_name["Parts"]["parent"], "Rack")
        self.assertEqual(by_name["Rack"]["children"], ["Parts"])

    def test_create_duplicate_conflicts(self):
        call("Rack", "collection", "create", {})
        with self.assertRaises(CommandError) as caught:
            call("Rack", "collection", "create", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_assign_is_idempotent(self):
        call("Rack", "collection", "create", {})
        first = call("Rack", "collection", "assign", {"objects": ["A", "B"]})
        self.assertEqual(first["linked"], ["A", "B"])
        again = call("Rack", "collection", "assign", {"object": "A"})
        self.assertEqual(again["skipped"], ["A"])
        self.assertEqual(again["objects"], 2)

    def test_assign_unknown_object(self):
        call("Rack", "collection", "create", {})
        with self.assertRaises(CommandError) as caught:
            call("Rack", "collection", "assign", {"object": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_move_unlinks_from_other_collections(self):
        call("Rack", "collection", "create", {})
        call("Parts", "collection", "create", {})
        call("Rack", "collection", "assign", {"objects": ["A", "B"]})
        result = call("Parts", "collection", "move", {"object": "A"})
        self.assertEqual(result["moved"], ["A"])
        self.assertIn("A", [item.name for item in bpy.data.collections.get("Parts").objects])
        self.assertNotIn("A", [item.name for item in bpy.data.collections.get("Rack").objects])
        self.assertEqual([item.name for item in bpy.data.objects.get("A").users_collection],
                         ["Parts"])

    def test_unlink_keeps_the_object(self):
        call("Rack", "collection", "create", {})
        call("Rack", "collection", "assign", {"object": "A"})
        result = call("Rack", "collection", "unlink", {"object": "A"})
        self.assertEqual(result["unlinked"], ["A"])
        self.assertIsNotNone(bpy.data.objects.get("A"))
        self.assertNotIn("A", [item.name for item in bpy.data.collections.get("Rack").objects])

    def test_set_visible_recurses(self):
        call("Rack", "collection", "create", {})
        call("Parts", "collection", "create", {"parent": "Rack"})
        result = call("Rack", "collection", "set_visible",
                      {"viewport": False, "render": False, "children": True})
        self.assertEqual(sorted(result["touched"]), ["Parts", "Rack"])
        self.assertTrue(bpy.data.collections.get("Rack").hide_viewport)
        self.assertTrue(bpy.data.collections.get("Parts").hide_render)
        call("Rack", "collection", "set_visible", {"viewport": True})
        self.assertFalse(bpy.data.collections.get("Rack").hide_viewport)

    def test_set_visible_needs_a_flag(self):
        call("Rack", "collection", "create", {})
        with self.assertRaises(CommandError):
            call("Rack", "collection", "set_visible", {})

    def test_delete_guards_non_empty_collection(self):
        call("Rack", "collection", "create", {})
        call("Rack", "collection", "assign", {"object": "A"})
        with self.assertRaises(CommandError) as caught:
            call("Rack", "collection", "delete", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        result = call("Rack", "collection", "delete", {"force": True})
        self.assertEqual(result["objects_kept"], ["A"])
        self.assertIsNone(bpy.data.collections.get("Rack"))
        self.assertIsNotNone(bpy.data.objects.get("A"))


class FileTest(DomainTestCase):
    def test_save_as_writes_the_file(self):
        target = self.blend()
        result = call("", "file", "save_as", {"path": target})
        self.assertEqual(result["saved"], target)
        self.assertFalse(result["existed"])
        self.assertTrue(os.path.exists(target))
        self.assertGreater(result["bytes"], 0)
        self.assertEqual(bpy.data.filepath, target)

    def test_save_as_requires_overwrite_for_existing_file(self):
        target = self.blend()
        with open(target, "wb") as stream:
            stream.write(b"old")
        with self.assertRaises(CommandError) as caught:
            call("", "file", "save_as", {"path": target})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        result = call("", "file", "save_as", {"path": target, "overwrite": True})
        self.assertTrue(result["existed"])

    def test_save_as_rejects_relative_path(self):
        with self.assertRaises(CommandError) as caught:
            call("", "file", "save_as", {"path": "relative.blend"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_save_without_a_path_is_an_argument_error(self):
        with self.assertRaises(CommandError) as caught:
            call("", "file", "save", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_save_uses_the_current_path(self):
        target = self.blend()
        call("", "file", "save_as", {"path": target})
        result = call("", "file", "save", {})
        self.assertEqual(result["saved"], target)

    def test_new_refuses_to_discard_unsaved_work(self):
        bpy.data.is_dirty = True
        with self.assertRaises(CommandError) as caught:
            call("", "file", "new", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_new_defers_the_reload(self):
        bpy.data.is_dirty = True
        before = len(bpy.app.timers.registered)
        result = call("", "file", "new", {"discard_unsaved": True})
        self.assertTrue(result["reload_scheduled"])
        self.assertEqual(len(bpy.app.timers.registered), before + 1)

    def test_quit_refuses_to_discard_unsaved_work(self):
        with patch("bkit.session.is_dirty", return_value=True):
            with self.assertRaises(CommandError) as caught:
                call("", "file", "quit", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_quit_defers_the_shutdown(self):
        before = len(bpy.app.timers.registered)
        with patch("bkit.session.is_dirty", return_value=False):
            result = call("", "file", "quit", {})
        self.assertTrue(result["quit_scheduled"])
        self.assertEqual(len(bpy.app.timers.registered), before + 1)
        self.assertEqual(bpy.app.timers.registered[-1][1], 0.15)


class MaterialNodeTest(DomainTestCase):
    def test_create_sets_principled_inputs(self):
        result = call("Paint", "material", "create",
                      {"color": [0.8, 0.2, 0.1], "metallic": 0.9, "roughness": 0.25})
        self.assertEqual(result["principled"], "Principled BSDF")
        self.assertEqual(result["color"], [0.8, 0.2, 0.1])
        self.assertEqual(result["color_rgba"], [0.8, 0.2, 0.1, 1.0])
        self.assertEqual(sorted(result["set"]), ["metallic", "roughness"])
        material = bpy.data.materials.get("Paint")
        principled = material.node_tree.nodes.get("Principled BSDF")
        self.assertAlmostEqual(principled.inputs["Metallic"].default_value, 0.9)
        self.assertAlmostEqual(principled.inputs["Roughness"].default_value, 0.25)

    def test_create_rejects_out_of_range_roughness(self):
        with self.assertRaises(CommandError):
            call("Paint", "material", "create", {"roughness": 2.0})

    def test_node_set_by_name(self):
        call("Paint", "material", "create", {})
        result = call("Paint", "node", "set", {"name": "Principled BSDF", "Roughness": 0.1})
        self.assertEqual(result["set"], ["Roughness"])
        material = bpy.data.materials.get("Paint")
        self.assertAlmostEqual(
            material.node_tree.nodes.get("Principled BSDF").inputs["Roughness"].default_value, 0.1)

    def test_node_set_by_node_type(self):
        call("Paint", "material", "create", {})
        call("Paint", "node", "set", {"node_type": "BSDF_PRINCIPLED", "Metallic": 0.5})
        material = bpy.data.materials.get("Paint")
        self.assertAlmostEqual(
            material.node_tree.nodes.get("Principled BSDF").inputs["Metallic"].default_value, 0.5)

    def test_node_set_accepts_localized_default_name(self):
        call("Paint", "material", "create", {})
        material = bpy.data.materials.get("Paint")
        principled = material.node_tree.nodes.get("Principled BSDF")
        principled.name = "Principled BSDF.001"
        call("Paint", "node", "set", {"name": "Principled BSDF", "Roughness": 0.3})
        self.assertAlmostEqual(
            material.node_tree.nodes.get("Principled BSDF.001").inputs["Roughness"].default_value,
            0.3)

    def test_node_set_reports_available_nodes(self):
        call("Paint", "material", "create", {})
        with self.assertRaises(CommandError) as caught:
            call("Paint", "node", "set", {"name": "Ghost", "Roughness": 0.3})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        self.assertIn("Principled BSDF", str(caught.exception))


class SceneTest(DomainTestCase):
    def test_create_and_list(self):
        result = call("Second", "scene", "create", {})
        self.assertEqual(result["created"], "Second")
        listing = call("", "scene", "list", {})
        self.assertEqual([item["name"] for item in listing["scenes"]], ["Scene", "Second"])
        self.assertEqual(listing["active"], "Scene")

    def test_create_duplicate_conflicts(self):
        call("Second", "scene", "create", {})
        with self.assertRaises(CommandError):
            call("Second", "scene", "create", {})

    def test_delete_scene(self):
        call("Second", "scene", "create", {})
        result = call("Second", "scene", "delete", {})
        self.assertEqual(result["removed"], "Second")

    def test_delete_last_scene_is_refused(self):
        with self.assertRaises(CommandError) as caught:
            call("Scene", "scene", "delete", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")


class ImportExportTest(DomainTestCase):
    def obj_file(self):
        path = os.path.join(self.tmpdir, "part.obj")
        with open(path, "w", encoding="utf-8") as stream:
            stream.write("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
        return path

    def test_obj_import_bakes_the_axis_rotation(self):
        result = call("", "io", "import", {"format": "obj", "path": self.obj_file(),
                                          "axis_forward": "-Z", "axis_up": "Y"})
        self.assertEqual(result["objects"], ["imported_obj"])
        self.assertEqual(result["rotation_applied"], ["imported_obj"])
        obj = bpy.data.objects.get("imported_obj")
        self.assertEqual(list(obj.rotation_euler), [0.0, 0.0, 0.0])
        corner = obj.data.vertices[2].co
        self.assertAlmostEqual(corner[0], 0.0)
        self.assertAlmostEqual(corner[1], 0.0)
        self.assertAlmostEqual(corner[2], 1.0)
        self.assertEqual(bpy.ops.wm.obj_import.calls[-1], {
            "filepath": self.obj_file(), "forward_axis": "NEGATIVE_Z", "up_axis": "Y"})

    def test_obj_import_can_keep_the_rotation(self):
        result = call("", "io", "import", {"format": "obj", "path": self.obj_file(),
                                          "apply_rotation": False})
        self.assertEqual(result["rotation_applied"], [])
        obj = bpy.data.objects.get("imported_obj")
        self.assertAlmostEqual(obj.rotation_euler[0], math.pi / 2.0)

    def test_gltf_axis_is_rejected(self):
        path = os.path.join(self.tmpdir, "part.glb")
        open(path, "wb").close()
        with self.assertRaises(CommandError) as caught:
            call("", "io", "import", {"format": "gltf", "path": path,
                                      "axis_forward": "-Z"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_export_writes_a_file(self):
        fake_bpy.link_new_object("Thing")
        path = os.path.join(self.tmpdir, "out.obj")
        result = call("", "io", "export", {"format": "obj", "path": path})
        self.assertTrue(os.path.exists(path))
        self.assertEqual(result["bytes"], 8)


class SeeTest(DomainTestCase):
    def setUp(self):
        super().setUp()
        self.camera = fake_bpy.link_new_object("Cam", type_="CAMERA")
        bpy.context.scene.camera = self.camera

    def test_render_to_path(self):
        target = os.path.join(self.tmpdir, "frame.png")
        result = commands.cmd_see({"width": 320, "height": 240, "camera": "Cam",
                                   "engine": "CYCLES", "samples": 32, "path": target})
        self.assertEqual(result["path"], target)
        self.assertTrue(os.path.exists(target))
        with open(target, "rb") as stream:
            self.assertTrue(stream.read().startswith(b"\x89PNG"))
        self.assertEqual((result["width"], result["height"]), (320, 240))
        self.assertEqual(result["engine"], "CYCLES")
        self.assertEqual(result["samples"], 32)
        self.assertEqual(bpy.context.scene.render.resolution_x, 1920)
        self.assertEqual(bpy.context.scene.render.engine, "BLENDER_EEVEE_NEXT")
        self.assertIs(bpy.context.scene.camera, self.camera)

    def test_render_returns_base64_by_default(self):
        result = commands.cmd_see({"width": 64, "height": 64})
        self.assertTrue(base64.b64decode(result["image"]).startswith(b"\x89PNG"))

    def test_unknown_engine_is_rejected(self):
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"engine": "RENDERMAN"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_non_camera_object_is_rejected(self):
        fake_bpy.link_new_object("Cube9")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"camera": "Cube9"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_missing_camera_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({"camera": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_scene_without_camera_is_not_found(self):
        bpy.context.scene.camera = None
        with self.assertRaises(CommandError) as caught:
            commands.cmd_see({})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")


class QueryTest(DomainTestCase):
    def setUp(self):
        super().setUp()
        call("Panel", "object", "create", {
            "verts": [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [2, 0, 0], [2, 1, 0]],
            "faces": [[0, 1, 2, 3], [1, 4, 5, 2]],
        })

    def test_faces_are_listed_with_indices(self):
        result = commands.cmd_query({"target": "object", "what": "faces",
                                     "name": "Panel", "limit": 1})
        self.assertEqual(result["total"], 2)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["index"], 0)
        self.assertEqual(result["items"][0]["vertices"], [0, 1, 2, 3])
        self.assertIn("material_index", result["items"][0])

    def test_edges_are_listed(self):
        result = commands.cmd_query({"target": "object", "what": "edges",
                                     "name": "Panel", "limit": 100})
        self.assertEqual(result["total"], len(bpy.data.objects.get("Panel").data.edges))
        self.assertGreater(result["total"], 0)
        self.assertEqual(sorted(result["items"][0]), ["index", "vertices"])

    def test_offset_pages(self):
        result = commands.cmd_query({"target": "object", "what": "faces",
                                     "name": "Panel", "offset": 1, "limit": 1})
        self.assertEqual(result["items"][0]["index"], 1)

    def test_bad_limits(self):
        with self.assertRaises(CommandError):
            commands.cmd_query({"target": "object", "what": "faces", "name": "Panel",
                                "limit": 0})
        with self.assertRaises(CommandError):
            commands.cmd_query({"target": "object", "what": "faces", "name": "Panel",
                                "offset": -1})

    def test_non_mesh_is_rejected(self):
        fake_bpy.link_new_object("Empty1", type_="EMPTY")
        with self.assertRaises(CommandError) as caught:
            commands.cmd_query({"target": "object", "what": "faces", "name": "Empty1"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class TransactionCompatibilityTest(DomainTestCase):
    def test_dry_run_validates_a_geometry_step(self):
        result = commands.cmd_txn({"steps": [
            {"target": "Shelf", "domain": "object", "verb": "create",
             "props": {"verts": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "faces": [[0, 1, 2]]}},
        ]})
        self.assertTrue(result["dry_run"])
        self.assertIsNone(bpy.data.objects.get("Shelf"))
        with self.assertRaises(CommandError):
            commands.cmd_txn({"steps": [
                {"target": "Shelf", "domain": "object", "verb": "create",
                 "props": {"verts": [[0, 0, 0]], "faces": [[0, 1, 2]]}},
            ]})


if __name__ == "__main__":
    unittest.main(verbosity=2)

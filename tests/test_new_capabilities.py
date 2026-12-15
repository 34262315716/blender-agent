"""Tests for the 2026-12-15 capability additions.

Covers io options/objects/usd/alembic, world HDRI, scene color management,
render passes/denoising, camera sensor/shift/dof, vertex colors, material
duplicate, object collection instances, meshx normal tools, soft body,
texture bake and geometry node type listing.
"""

from __future__ import annotations

import os
import sys
import tempfile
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


class NewCapabilitiesTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        self.tmpdir = tempfile.mkdtemp(prefix="bkit_new_")
        call("Cube", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})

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

    def path(self, name):
        return os.path.join(self.tmpdir, name)

    # ------------------------------------------------------------------ io
    def test_export_usd_with_options_and_objects(self):
        target = self.path("scene.usda")
        result = call("", "io", "export", {"format": "usd", "path": target,
                                           "options": {"export_animation": False},
                                           "objects": ["Cube"]})
        self.assertEqual(result["format"], "usd")
        self.assertTrue(os.path.exists(target))
        self.assertEqual(result["objects"], ["Cube"])
        self.assertEqual(result["options"], ["export_animation"])

    def test_export_alembic_and_import_usd(self):
        target = self.path("cache.abc")
        result = call("", "io", "export", {"format": "alembic", "path": target})
        self.assertEqual(result["format"], "alembic")
        self.assertTrue(os.path.exists(target))
        imported = call("", "io", "import", {"format": "usd", "path": target})
        self.assertEqual(imported["format"], "usd")
        self.assertTrue(imported["objects"])

    def test_io_rejects_bad_options_and_missing_objects(self):
        with self.assertRaises(CommandError) as caught:
            call("", "io", "export", {"format": "obj", "path": self.path("a.obj"),
                                      "options": "nope"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("", "io", "export", {"format": "obj", "path": self.path("a.obj"),
                                      "objects": ["Ghost"]})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    # --------------------------------------------------------------- world
    def test_world_hdri_links_environment_texture(self):
        call("Studio", "world", "create", {})
        image_path = self.path("sky.hdr")
        with open(image_path, "wb") as stream:
            stream.write(b"#?RADIANCE\n")
        result = call("Studio", "world", "set", {"hdri": image_path})
        self.assertIn("hdri", result["set"])
        world = bpy.data.worlds.get("Studio")
        env = next(node for node in world.node_tree.nodes if node.type == "TEX_ENVIRONMENT")
        self.assertEqual(env.image.filepath, image_path)
        with self.assertRaises(CommandError) as caught:
            call("Studio", "world", "set", {"hdri": self.path("missing.hdr")})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    # --------------------------------------------------------------- scene
    def test_scene_color_management(self):
        call("", "scene", "set", {"view_transform": "Standard", "look": "None",
                                  "exposure": 0.5, "gamma": 1.2,
                                  "file_format": "OPEN_EXR"})
        scene = bpy.context.scene
        self.assertEqual(scene.view_settings.view_transform, "Standard")
        self.assertEqual(scene.view_settings.exposure, 0.5)
        self.assertEqual(scene.view_settings.gamma, 1.2)
        self.assertEqual(scene.render.image_settings.file_format, "OPEN_EXR")

    # -------------------------------------------------------------- render
    def test_render_passes_denoising_and_format(self):
        result = call("", "render", "set",
                      {"passes": ["diffuse", "glossy", "normal", "z", "ao"],
                       "denoising": True, "file_format": "OPEN_EXR"})
        self.assertIn("passes", result["set"])
        view_layer = bpy.context.view_layer
        self.assertTrue(view_layer.use_pass_diffuse_direct)
        self.assertTrue(view_layer.use_pass_diffuse_indirect)
        self.assertTrue(view_layer.use_pass_glossy_direct)
        self.assertTrue(view_layer.use_pass_normal)
        self.assertTrue(view_layer.use_pass_z)
        self.assertTrue(view_layer.use_pass_ambient_occlusion)
        self.assertTrue(bpy.context.scene.cycles.use_denoising)
        self.assertEqual(bpy.context.scene.render.image_settings.file_format, "OPEN_EXR")
        with self.assertRaises(CommandError) as caught:
            call("", "render", "set", {"passes": ["bogus"]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    # -------------------------------------------------------------- camera
    def test_camera_sensor_shift_and_dof(self):
        result = call("Cam", "camera", "create",
                      {"lens": 35, "sensor_width": 36, "sensor_fit": "HORIZONTAL",
                       "shift_x": 0.1, "shift_y": -0.05, "dof": True,
                       "focus_distance": 5.0, "aperture_fstop": 2.0})
        self.assertIn("sensor_width", result["set"])
        cam = bpy.data.objects.get("Cam")
        self.assertEqual(cam.data.sensor_width, 36)
        self.assertEqual(cam.data.sensor_fit, "HORIZONTAL")
        self.assertEqual(cam.data.shift_x, 0.1)
        self.assertTrue(cam.data.dof.use_dof)
        self.assertEqual(cam.data.dof.focus_distance, 5.0)
        self.assertEqual(cam.data.dof.aperture_fstop, 2.0)
        result = call("Cam", "camera", "set", {"sensor_fit": "VERTICAL", "dof": False})
        self.assertIn("dof", result["set"])
        self.assertFalse(cam.data.dof.use_dof)
        with self.assertRaises(CommandError) as caught:
            call("Cam", "camera", "set", {"sensor_fit": "DIAGONAL"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    # ---------------------------------------------------------------- data
    def test_vertex_color_attributes(self):
        result = call("Cube", "data", "color_create",
                      {"name": "Col", "domain": "CORNER", "data_type": "BYTE_COLOR"})
        self.assertEqual(result["name"], "Col")
        listing = call("Cube", "data", "color_list", {})
        self.assertEqual(len(listing["colors"]), 1)
        self.assertEqual(listing["colors"][0]["domain"], "CORNER")
        result = call("Cube", "data", "color_set",
                      {"name": "Col", "color": [1, 0, 0, 1], "indices": [0, 1]})
        self.assertEqual(result["set"], 2)
        attr = bpy.data.objects.get("Cube").data.color_attributes.get("Col")
        self.assertEqual(attr.data[0].color, [1.0, 0.0, 0.0, 1.0])
        call("Cube", "data", "color_remove", {"name": "Col"})
        self.assertEqual(len(call("Cube", "data", "color_list", {})["colors"]), 0)
        with self.assertRaises(CommandError) as caught:
            call("Cube", "data", "color_set", {"name": "Ghost", "color": [1, 0, 0]})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    # ------------------------------------------------------------ material
    def test_material_duplicate(self):
        call("Clay", "material", "create", {"color": [0.8, 0.2, 0.1], "roughness": 0.4})
        result = call("Clay", "material", "duplicate", {"new_name": "Clay_Dark"})
        self.assertEqual(result["new"], "Clay_Dark")
        self.assertIsNotNone(bpy.data.materials.get("Clay_Dark"))
        with self.assertRaises(CommandError) as caught:
            call("Clay", "material", "duplicate", {"new_name": "Clay_Dark"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    # -------------------------------------------------------------- object
    def test_object_collection_instance(self):
        call("Parts", "collection", "create", {})
        call("Inst", "object", "create", {"type": "EMPTY"})
        result = call("Inst", "object", "instance", {"collection": "Parts"})
        self.assertEqual(result["instance_collection"], "Parts")
        inst = bpy.data.objects.get("Inst")
        self.assertEqual(inst.instance_type, "COLLECTION")
        self.assertIs(inst.instance_collection, bpy.data.collections.get("Parts"))
        result = call("Inst", "object", "instance_clear", {})
        self.assertIsNone(result["instance_collection"])
        self.assertEqual(inst.instance_type, "NONE")
        with self.assertRaises(CommandError) as caught:
            call("Inst", "object", "instance", {"collection": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        with self.assertRaises(CommandError) as caught:
            call("Cube", "object", "instance", {"collection": "Parts"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    # --------------------------------------------------------------- meshx
    def test_meshx_normal_tools(self):
        result = call("Cube", "meshx", "auto_smooth", {"angle": 30})
        self.assertEqual(result["angle"], 30.0)
        self.assertIn("Smooth by Angle", result["modifiers"])
        result = call("Cube", "meshx", "clear_custom_normals", {})
        self.assertTrue(result["cleared"])
        result = call("Cube", "meshx", "quad", {"angle": 40})
        self.assertEqual(result["faces_before"], 6)
        with self.assertRaises(CommandError) as caught:
            call("Cube", "meshx", "auto_smooth", {"angle": 200})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    # -------------------------------------------------------------- physics
    def test_physics_soft_body(self):
        result = call("", "physics", "soft_body", {"object": "Cube", "enabled": True})
        self.assertTrue(result["enabled"])
        cube = bpy.data.objects.get("Cube")
        self.assertTrue(any(m.type == "SOFT_BODY" for m in cube.modifiers))
        result = call("", "physics", "soft_body", {"object": "Cube", "enabled": False})
        self.assertFalse(result["enabled"])
        self.assertFalse(any(m.type == "SOFT_BODY" for m in cube.modifiers))

    # -------------------------------------------------------------- texture
    def test_texture_bake(self):
        result = call("", "texture", "bake",
                      {"object": "Cube", "type": "DIFFUSE", "margin": 16})
        self.assertTrue(result["baked"])
        self.assertEqual(result["type"], "DIFFUSE")
        with self.assertRaises(CommandError) as caught:
            call("", "texture", "bake", {"object": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    # ------------------------------------------------------- geometry nodes
    def test_geometry_nodes_node_types(self):
        result = call("", "geometry_nodes", "node_types", {"pattern": "Distribute"})
        self.assertIn("GeometryNodeDistributePointsOnFaces", result["node_types"])
        self.assertEqual(result["count"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

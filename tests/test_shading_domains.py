"""Tests for the uv / texture / shading domains.

The real bpy is replaced by tests/fake_bpy.py plus tests/fake_shading.py,
which adds UV layers, legacy textures, images, the edit-mode switch and the
texture/normal-map nodes. Operator calls, the mode + selection restore and
the localized node names observed on Blender 5.1 are all exercised here.
"""

from __future__ import annotations

import math
import os
import struct
import sys
import tempfile
import unittest
import zlib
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


def write_png(path, width, height):
    raw = b"".join(b"\x00" + b"\x00\x00\x00\xff" * width for _ in range(height))

    def chunk(tag, payload):
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    data = (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))
    with open(path, "wb") as stream:
        stream.write(data)


class ShadingCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        fake_shading.reset()
        self.tmpdir = tempfile.mkdtemp(prefix="bkit_shading_")
        call("Cube", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        self.cube = bpy.data.objects.get("Cube")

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

    def material(self, name="Paint"):
        call(name, "material", "create", {})
        return bpy.data.materials.get(name)

    def other_active(self):
        other = fake_bpy.link_new_object("Other")
        other.select_set(True)
        self.cube.select_set(False)
        bpy.context.view_layer.objects.active = other
        return other


class CatalogTest(ShadingCase):
    def test_new_domains_are_registered(self):
        names = [entry["name"] for entry in domains.catalog()["domains"]]
        for expected in ("uv", "texture", "shading"):
            self.assertIn(expected, names)

    def test_uv_verbs_and_props(self):
        self.assertEqual(sorted(domains.catalog("uv")["verbs"]),
                         ["clear_seam", "create", "list", "mark_seam", "pack",
                          "project_from_view", "set_active", "transform", "unwrap"])
        self.assertIn("margin", domains.catalog("uv", "unwrap")["props"])

    def test_texture_and_shading_verbs(self):
        self.assertEqual(sorted(domains.catalog("texture")["verbs"]),
                         ["bake", "create", "list", "load_image", "pack", "remove", "set",
                          "unpack"])
        self.assertEqual(sorted(domains.catalog("shading")["verbs"]),
                         ["auto_uv", "material_slots", "principled_set",
                          "texture_link"])

    def test_unknown_props_are_still_rejected(self):
        with self.assertRaises(CommandError) as caught:
            call("Cube", "uv", "list", {"bogus": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class UVLayerTest(ShadingCase):
    def test_create_list_and_set_active(self):
        created = call("Cube", "uv", "create", {"name": "UVMap"})
        self.assertEqual(created["created"], "UVMap")
        self.assertEqual(created["active"], "UVMap")
        self.assertEqual(created["loops"], 24)
        second = call("Cube", "uv", "create", {"name": "Second"})
        self.assertEqual(second["active"], "Second")
        call("Cube", "uv", "set_active", {"name": "UVMap"})
        listing = call("Cube", "uv", "list", {})
        self.assertEqual(listing["active"], "UVMap")
        by_name = {entry["name"]: entry for entry in listing["uv_layers"]}
        self.assertTrue(by_name["UVMap"]["active"])
        self.assertFalse(by_name["Second"]["active"])
        self.assertEqual(listing["count"], 2)

    def test_create_duplicate_layer_conflicts(self):
        call("Cube", "uv", "create", {"name": "UVMap"})
        with self.assertRaises(CommandError) as caught:
            call("Cube", "uv", "create", {"name": "UVMap"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_set_active_unknown_layer(self):
        call("Cube", "uv", "create", {"name": "UVMap"})
        with self.assertRaises(CommandError) as caught:
            call("Cube", "uv", "set_active", {"name": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_non_mesh_object_is_rejected(self):
        fake_bpy.link_new_object("Empty1", type_="EMPTY")
        with self.assertRaises(CommandError) as caught:
            call("Empty1", "uv", "list", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class UVUnwrapTest(ShadingCase):
    def test_smart_project_runs_and_restores_selection(self):
        other = self.other_active()
        result = call("Cube", "uv", "unwrap",
                      {"method": "smart_project", "margin": 0.02})
        self.assertEqual(result["method"], "smart_project")
        self.assertEqual(result["created_layer"], True)
        self.assertEqual(result["mode_before"], "OBJECT")
        self.assertEqual(result["mode_after"], "OBJECT")
        self.assertTrue(result["restored"])
        self.assertEqual(bpy.ops.uv.smart_project.calls[-1],
                         {"island_margin": 0.02, "correct_aspect": True})
        self.assertEqual(bpy.context.mode, "OBJECT")
        self.assertIs(bpy.context.view_layer.objects.active, other)
        self.assertTrue(other.select_get())
        self.assertFalse(self.cube.select_get())
        self.assertFalse(any(polygon.select for polygon in self.cube.data.polygons))
        layer = self.cube.data.uv_layers.active
        self.assertIsNotNone(layer)
        self.assertEqual(int(round(layer.data[0].uv[0] * 100)), 0)
        self.assertAlmostEqual(layer.data[0].uv[1], 0.25)

    def test_unwrap_restores_an_open_edit_session(self):
        other = self.other_active()
        bpy.ops.object.mode_set(mode="EDIT")
        self.assertEqual(bpy.context.mode, "EDIT_MESH")
        result = call("Cube", "uv", "unwrap", {"method": "angle_based", "margin": 0.01})
        self.assertEqual(result["mode_before"], "EDIT_MESH")
        self.assertEqual(bpy.context.mode, "EDIT_MESH")
        self.assertIs(bpy.context.view_layer.objects.active, other)
        self.assertTrue(other.select_get())
        self.assertEqual(bpy.ops.uv.unwrap.calls[-1],
                         {"method": "ANGLE_BASED", "margin": 0.01})

    def test_operator_failure_still_restores_the_state(self):
        other = self.other_active()
        original = bpy.ops.uv.smart_project.handler

        def boom(**kwargs):
            raise RuntimeError("no 3D viewport")

        bpy.ops.uv.smart_project.handler = boom
        try:
            with self.assertRaises(CommandError) as caught:
                call("Cube", "uv", "unwrap", {"method": "smart_project"})
        finally:
            bpy.ops.uv.smart_project.handler = original
        self.assertEqual(code(caught.exception), "E_INTERNAL")
        self.assertEqual(bpy.context.mode, "OBJECT")
        self.assertIs(bpy.context.view_layer.objects.active, other)
        self.assertTrue(other.select_get())
        self.assertFalse(any(polygon.select for polygon in self.cube.data.polygons))

    def test_unwrap_rejects_bad_arguments_before_the_operator(self):
        before = len(bpy.ops.uv.smart_project.calls)
        with self.assertRaises(CommandError) as caught:
            call("Cube", "uv", "unwrap", {"method": "magic"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError):
            call("Cube", "uv", "unwrap", {"margin": 2.0})
        self.assertEqual(len(bpy.ops.uv.smart_project.calls), before)

    def test_all_operator_methods_are_dispatched(self):
        for method, operator in (("smart_project", "smart_project"),
                                 ("angle_based", "unwrap"),
                                 ("cube_project", "cube_project"),
                                 ("cylinder_project", "cylinder_project"),
                                 ("sphere_project", "sphere_project"),
                                 ("lightmap_pack", "lightmap_pack")):
            call("Cube", "uv", "unwrap", {"method": method})
            self.assertTrue(getattr(bpy.ops.uv, operator).calls, method)


class UVDataTest(ShadingCase):
    def layer(self):
        return call("Cube", "uv", "create", {"name": "UVMap"}) and self.cube.data.uv_layers.active

    def test_mark_and_clear_seam(self):
        result = call("Cube", "uv", "mark_seam", {"edges": [0, 1]})
        self.assertEqual(result["edges"], 2)
        self.assertTrue(self.cube.data.edges[0].use_seam)
        self.assertTrue(self.cube.data.edges[1].use_seam)
        self.assertFalse(self.cube.data.edges[2].use_seam)
        call("Cube", "uv", "clear_seam", {})
        self.assertFalse(any(edge.use_seam for edge in self.cube.data.edges))
        self.assertEqual(bpy.context.mode, "OBJECT")

    def test_seam_indices_are_validated(self):
        with self.assertRaises(CommandError) as caught:
            call("Cube", "uv", "mark_seam", {"edges": [99]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError):
            call("Cube", "uv", "mark_seam", {"edges": []})

    def test_transform_scales_then_offsets(self):
        layer = self.layer()
        layer.data[0].uv = (0.0, 0.0)
        layer.data[1].uv = (1.0, 1.0)
        result = call("Cube", "uv", "transform",
                      {"uv_scale": [2.0, 2.0], "uv_offset": [0.1, 0.2]})
        self.assertEqual(result["loops"], 24)
        self.assertAlmostEqual(layer.data[0].uv[0], -0.4)
        self.assertAlmostEqual(layer.data[0].uv[1], -0.3)
        self.assertAlmostEqual(layer.data[1].uv[0], 1.6)
        self.assertAlmostEqual(layer.data[1].uv[1], 1.7)

    def test_transform_rotates_around_uv_center(self):
        layer = self.layer()
        layer.data[0].uv = (0.5, 0.1)
        call("Cube", "uv", "transform", {"uv_rotate": math.pi / 2.0})
        self.assertAlmostEqual(layer.data[0].uv[0], 0.9)
        self.assertAlmostEqual(layer.data[0].uv[1], 0.5)

    def test_transform_needs_a_uv_layer(self):
        with self.assertRaises(CommandError) as caught:
            call("Cube", "uv", "transform", {"uv_scale": [2, 2]})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_pack_calls_pack_islands_and_restores(self):
        self.layer()
        result = call("Cube", "uv", "pack", {"rotate": False, "margin": 0.01})
        self.assertEqual(bpy.ops.uv.pack_islands.calls[-1],
                         {"rotate": False, "margin": 0.01})
        self.assertEqual(result["uv_layer"], "UVMap")
        self.assertEqual(bpy.context.mode, "OBJECT")

    def test_planar_projection_normalizes_to_unit_square(self):
        result = call("Cube", "uv", "project_from_view", {"axis": "Z"})
        self.assertEqual(result["axis"], "Z")
        layer = self.cube.data.uv_layers.active
        us = [item.uv[0] for item in layer.data]
        vs = [item.uv[1] for item in layer.data]
        self.assertAlmostEqual(min(us), 0.0)
        self.assertAlmostEqual(max(us), 1.0)
        self.assertAlmostEqual(min(vs), 0.0)
        self.assertAlmostEqual(max(vs), 1.0)

    def test_planar_projection_on_other_axes(self):
        call("Cube", "uv", "project_from_view", {"axis": "X"})
        layer = self.cube.data.uv_layers.active
        self.assertAlmostEqual(min(item.uv[0] for item in layer.data), 0.0)
        with self.assertRaises(CommandError):
            call("Cube", "uv", "project_from_view", {"axis": "Q"})


class TextureTest(ShadingCase):
    def test_create_texture_and_set_arbitrary_props(self):
        result = call("", "texture", "create",
                      {"type": "CLOUDS", "name": "Cloud", "noise_scale": 0.7})
        self.assertEqual(result["created"], "Cloud")
        self.assertEqual(result["type"], "CLOUDS")
        self.assertIn("noise_scale", result["set"])
        texture = bpy.data.textures.get("Cloud")
        self.assertAlmostEqual(texture.noise_scale, 0.7)
        with self.assertRaises(CommandError) as caught:
            call("", "texture", "create", {"type": "NOISE", "name": "Cloud"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_removed_texture_types_are_rejected(self):
        for kind in ("WAVE", "BRICK", "CHECKER"):
            with self.assertRaises(CommandError) as caught:
                call("", "texture", "create", {"type": kind, "name": "X" + kind})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_unknown_texture_type_is_an_argument_error(self):
        with self.assertRaises(CommandError) as caught:
            call("", "texture", "create", {"type": "BANANA", "name": "Fruit"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertIsNone(bpy.data.textures.get("Fruit"))

    def test_load_image_reports_size_channels_and_color_space(self):
        path = os.path.join(self.tmpdir, "albedo.png")
        write_png(path, 8, 4)
        result = call("", "texture", "load_image", {"path": path, "name": "Albedo"})
        self.assertEqual(result["loaded"], "Albedo")
        self.assertEqual(result["size"], [8, 4])
        self.assertEqual(result["channels"], 4)
        self.assertEqual(result["colorspace"], "sRGB")
        self.assertFalse(result["packed"])
        self.assertEqual(bpy.data.images.get("Albedo").source, "FILE")

    def test_load_missing_image_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("", "texture", "load_image",
                 {"path": os.path.join(self.tmpdir, "nope.png")})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_load_image_requires_an_absolute_path(self):
        with self.assertRaises(CommandError) as caught:
            call("", "texture", "load_image", {"path": "relative.png"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_set_color_space_and_pack_unpack(self):
        bpy.data.images.new("Mask", width=4, height=4)
        result = call("", "texture", "set",
                      {"name": "Mask", "color_space": "Non-Color"})
        self.assertEqual(result["kind"], "image")
        self.assertEqual(bpy.data.images.get("Mask").colorspace_settings.name, "Non-Color")
        packed = call("", "texture", "pack", {"name": "Mask"})
        self.assertTrue(packed["packed"])
        self.assertEqual(packed["note"], "packed")
        again = call("", "texture", "pack", {"name": "Mask"})
        self.assertEqual(again["note"], "already packed")
        unpacked = call("", "texture", "unpack", {"name": "Mask"})
        self.assertFalse(unpacked["packed"])
        self.assertEqual(unpacked["note"], "unpacked")

    def test_set_texture_property_and_unknown_target(self):
        call("", "texture", "create", {"type": "NOISE", "name": "Grain"})
        result = call("", "texture", "set", {"name": "Grain", "noise_scale": 0.3})
        self.assertEqual(result["kind"], "texture")
        self.assertAlmostEqual(bpy.data.textures.get("Grain").noise_scale, 0.3)
        with self.assertRaises(CommandError) as caught:
            call("", "texture", "set", {"name": "Ghost", "noise_scale": 0.3})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        with self.assertRaises(CommandError) as caught:
            call("", "texture", "set", {"name": "Grain", "bogus": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_list_and_remove(self):
        call("", "texture", "create", {"type": "CLOUDS", "name": "Cloud"})
        bpy.data.images.new("Canvas", width=16, height=8)
        listing = call("", "texture", "list", {})
        self.assertEqual([entry["name"] for entry in listing["textures"]], ["Cloud"])
        self.assertEqual([entry["name"] for entry in listing["images"]], ["Canvas"])
        image_entry = listing["images"][0]
        self.assertEqual(image_entry["size"], [16, 8])
        self.assertFalse(image_entry["packed"])
        self.assertEqual(image_entry["colorspace"], "sRGB")
        removed = call("", "texture", "remove", {"name": "Cloud"})
        self.assertEqual(removed["kind"], "texture")
        self.assertIsNone(bpy.data.textures.get("Cloud"))
        removed = call("", "texture", "remove", {"name": "Canvas"})
        self.assertEqual(removed["kind"], "image")
        self.assertIsNone(bpy.data.images.get("Canvas"))
        with self.assertRaises(CommandError):
            call("", "texture", "remove", {"name": "Ghost"})


class ShadingTest(ShadingCase):
    def test_principled_set_by_english_node_name(self):
        self.material()
        result = call("Paint", "shading", "principled_set",
                      {"roughness": 0.2, "base_color": [0.8, 0.1, 0.1]})
        self.assertEqual(result["found_by"], "name")
        node = bpy.data.materials.get("Paint").node_tree.nodes.get("Principled BSDF")
        self.assertAlmostEqual(node.inputs["Roughness"].default_value, 0.2)
        self.assertEqual(list(node.inputs["Base Color"].default_value),
                         [0.8, 0.1, 0.1, 1.0])

    def test_principled_set_finds_the_localized_node_name(self):
        material = self.material()
        node = material.node_tree.nodes.get("Principled BSDF")
        node.name = "原理化 BSDF"
        result = call("Paint", "shading", "principled_set", {"metallic": 0.7})
        self.assertIn(result["found_by"], ("name", "alias"))
        self.assertAlmostEqual(node.inputs["Metallic"].default_value, 0.7)

    def test_principled_set_finds_the_node_by_type(self):
        material = self.material()
        material.node_tree.nodes.get("Principled BSDF").name = "MyShader"
        result = call("Paint", "shading", "principled_set", {"ior": 1.4})
        self.assertEqual(result["found_by"], "type")
        node = material.node_tree.nodes.get("MyShader")
        self.assertAlmostEqual(node.inputs["IOR"].default_value, 1.4)

    def test_principled_set_accepts_material_prop(self):
        self.material()
        result = call("", "shading", "principled_set",
                      {"material": "Paint", "roughness": 0.4})
        self.assertEqual(result["material"], "Paint")
        self.assertEqual(result["set"], ["Roughness"])

    def test_principled_set_rejects_unknown_inputs_and_materials(self):
        self.material()
        with self.assertRaises(CommandError) as caught:
            call("Paint", "shading", "principled_set", {"bogus": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Ghost", "shading", "principled_set", {"roughness": 0.5})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_texture_link_connects_base_color(self):
        self.material()
        image = bpy.data.images.new("Albedo", width=8, height=8)
        result = call("Paint", "shading", "texture_link",
                      {"image": "Albedo", "socket": "Base Color"})
        material = bpy.data.materials.get("Paint")
        node = material.node_tree.nodes.get(result["texture_node"])
        self.assertEqual(node.type, "TEX_IMAGE")
        self.assertIs(node.image, image)
        socket = material.node_tree.nodes.get("Principled BSDF").inputs["Base Color"]
        self.assertTrue(any(link.to_socket is socket for link in material.node_tree.links))

    def test_texture_link_replaces_an_existing_link(self):
        self.material()
        bpy.data.images.new("Albedo", width=8, height=8)
        call("Paint", "shading", "texture_link", {"image": "Albedo"})
        call("Paint", "shading", "texture_link", {"image": "Albedo"})
        material = bpy.data.materials.get("Paint")
        socket = material.node_tree.nodes.get("Principled BSDF").inputs["Base Color"]
        self.assertEqual(sum(1 for link in material.node_tree.links
                             if link.to_socket is socket), 1)

    def test_texture_link_normal_goes_through_a_normal_map(self):
        self.material()
        bpy.data.images.new("Bump", width=8, height=8)
        result = call("Paint", "shading", "texture_link",
                      {"image": "Bump", "socket": "Normal"})
        self.assertIsNotNone(result["normal_map"])
        material = bpy.data.materials.get("Paint")
        normal = material.node_tree.nodes.get(result["normal_map"])
        self.assertEqual(normal.type, "NORMAL_MAP")
        target = material.node_tree.nodes.get("Principled BSDF").inputs["Normal"]
        self.assertTrue(any(link.to_socket is target for link in material.node_tree.links))

    def test_texture_link_missing_image(self):
        self.material()
        with self.assertRaises(CommandError) as caught:
            call("Paint", "shading", "texture_link", {"image": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_auto_uv_creates_a_layer_and_runs_smart_project(self):
        material = self.material()
        image = bpy.data.images.new("Albedo", width=4, height=4)
        texture_node = material.node_tree.nodes.new("ShaderNodeTexImage")
        texture_node.image = image
        self.cube.data.materials.append(material)
        result = call("Cube", "shading", "auto_uv", {})
        self.assertTrue(result["created_layer"])
        self.assertEqual(result["uv_layer"], "UVMap")
        self.assertIn("Paint", result["materials_with_image"])
        self.assertEqual(bpy.ops.uv.smart_project.calls[-1],
                         {"island_margin": 0.001, "correct_aspect": True})
        self.assertEqual(bpy.context.mode, "OBJECT")

    def test_material_slots_assign_by_slot_number(self):
        self.material("Red")
        self.material("Blue")
        self.cube.data.materials.extend([None, None])
        result = call("Cube", "shading", "material_slots",
                      {"slots": [{"slot": 1, "material": "Blue"},
                                 {"slot": 0, "material": "Red"}]})
        self.assertEqual(result["slots"], ["Red", "Blue"])

    def test_material_slots_accepts_ordered_names(self):
        self.material("Red")
        self.material("Blue")
        self.cube.data.materials.extend([None, None])
        result = call("Cube", "shading", "material_slots",
                      {"slots": ["Red", "Blue"]})
        self.assertEqual(result["slots"], ["Red", "Blue"])

    def test_material_slots_grows_the_stack(self):
        self.material("Red")
        result = call("Cube", "shading", "material_slots",
                      {"slots": [{"slot": 2, "material": "Red"}]})
        self.assertEqual(result["slots"], [None, None, "Red"])

    def test_material_slots_errors(self):
        self.material("Red")
        self.cube.data.materials.extend([None])
        with self.assertRaises(CommandError) as caught:
            call("Cube", "shading", "material_slots",
                 {"slots": [{"slot": 0, "material": "Ghost"}]})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        with self.assertRaises(CommandError) as caught:
            call("Cube", "shading", "material_slots",
                 {"slots": [{"slot": "0", "material": "Red"}]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError):
            call("Cube", "shading", "material_slots", {"slots": []})


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Tests for modifier datablock references and the SKIN / SIMPLE_DEFORM gaps.

Covers three gaps from docs/history/09-todo-gaps.md P1:
* G12  - DISPLACE.texture is a Texture datablock, not an object name.
* G10? - SIMPLE_DEFORM is whitelisted and its origin is a datablock ref.
* SKIN  - whitelisted, plus mesh.set_skin_vertex writes the skin radii.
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
from bkit import domains, plan  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


CUBE_VERTS = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
              (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
CUBE_FACES = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
              (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class ModifierRefCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        self.cube = fake_bpy.link_new_object("Cube")
        self.cube.data.from_pydata(CUBE_VERTS, [], CUBE_FACES)

    def empty(self, name="Empty"):
        return fake_bpy.link_new_object(name, type_="EMPTY")

    def modifier(self, name):
        for item in self.cube.modifiers:
            if item.name == name:
                return item
        raise AssertionError(f"modifier {name!r} is missing")

    def texture(self, name="Clouds", kind="CLOUDS"):
        return bpy.data.textures.new(name, type=kind)


class TextureRefTest(ModifierRefCase):
    def test_displace_texture_resolves_on_add(self):
        texture = self.texture()
        result = call("Cube", "modifier", "add", {
            "name": "Disp", "type": "DISPLACE", "texture": "Clouds",
            "strength": 0.3})
        self.assertEqual(result["refs"], [
            {"prop": "texture", "kind": "texture", "name": "Clouds"}])
        stored = self.modifier("Disp")
        self.assertIs(stored.texture, texture)
        self.assertAlmostEqual(stored.strength, 0.3)

    def test_displace_texture_resolves_on_set(self):
        self.texture()
        call("Cube", "modifier", "add", {"name": "Disp", "type": "DISPLACE"})
        result = call("Cube", "modifier", "set",
                      {"name": "Disp", "texture": "Clouds"})
        self.assertEqual(result["refs"], [
            {"prop": "texture", "kind": "texture", "name": "Clouds"}])
        self.assertIs(self.modifier("Disp").texture,
                      bpy.data.textures.get("Clouds"))

    def test_missing_texture_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("Cube", "modifier", "add", {
                "name": "Disp", "type": "DISPLACE", "texture": "Nope"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        self.assertIn("no texture named 'Nope'", str(caught.exception))

    def test_texture_coords_object_still_resolves(self):
        self.texture()
        self.empty("Coords")
        result = call("Cube", "modifier", "add", {
            "name": "Disp", "type": "DISPLACE", "texture": "Clouds",
            "texture_coords_object": "Coords"})
        self.assertEqual([entry["prop"] for entry in result["refs"]],
                         ["texture", "texture_coords_object"])
        stored = self.modifier("Disp")
        self.assertIs(stored.texture, bpy.data.textures.get("Clouds"))
        self.assertIs(stored.texture_coords_object,
                      bpy.data.objects.get("Coords"))

    def test_texture_coords_object_missing_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("Cube", "modifier", "add", {
                "name": "Disp", "type": "DISPLACE",
                "texture_coords_object": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        self.assertIn("no object named 'Ghost'", str(caught.exception))

    def test_plan_registers_texture_ref(self):
        self.assertEqual(plan.REF_TEXTURE, "texture")
        self.assertEqual(plan.MODIFIER_REFS["DISPLACE"]["texture"],
                         plan.REF_TEXTURE)


class SimpleDeformTest(ModifierRefCase):
    def test_simple_deform_is_whitelisted_with_origin(self):
        origin = self.empty("BendEmpty")
        result = call("Cube", "modifier", "add", {
            "name": "Bend", "type": "SIMPLE_DEFORM", "origin": "BendEmpty",
            "angle": 0.5, "deform_method": "BEND"})
        self.assertEqual(result["refs"], [
            {"prop": "origin", "kind": "object", "name": "BendEmpty"}])
        stored = self.modifier("Bend")
        self.assertIs(stored.origin, origin)
        self.assertAlmostEqual(stored.angle, 0.5)
        self.assertEqual(stored.deform_method, "BEND")

    def test_simple_deform_without_origin_is_allowed(self):
        call("Cube", "modifier", "add", {"name": "Twist", "type": "SIMPLE_DEFORM",
                                         "angle": 0.2})
        stored = self.modifier("Twist")
        self.assertIsNone(stored.origin)
        self.assertAlmostEqual(stored.angle, 0.2)

    def test_simple_deform_origin_must_exist(self):
        with self.assertRaises(CommandError) as caught:
            call("Cube", "modifier", "add", {
                "name": "Bend", "type": "SIMPLE_DEFORM", "origin": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        self.assertIn("no object named 'Ghost'", str(caught.exception))

    def test_simple_deform_origin_can_be_set_later(self):
        self.empty("BendEmpty")
        call("Cube", "modifier", "add", {"name": "Bend", "type": "SIMPLE_DEFORM"})
        call("Cube", "modifier", "set",
             {"name": "Bend", "origin": "BendEmpty"})
        self.assertIs(self.modifier("Bend").origin,
                      bpy.data.objects.get("BendEmpty"))


class SkinTest(ModifierRefCase):
    def test_skin_modifier_creates_the_skin_layer(self):
        call("Cube", "modifier", "add", {"name": "Skin", "type": "SKIN"})
        layers = self.cube.data.skin_vertices
        self.assertEqual(len(layers), 1)
        self.assertEqual(len(layers[0].data), len(self.cube.data.vertices))
        self.assertEqual(layers[0].name, "Skin")

    def test_set_skin_vertex_writes_selected_radii(self):
        call("Cube", "modifier", "add", {"name": "Skin", "type": "SKIN"})
        result = call("Cube", "mesh", "set_skin_vertex",
                      {"verts": [0, 1], "radius": [0.1, 0.2]})
        self.assertEqual(result["skin_layer"], "Skin")
        self.assertEqual(result["vertices"], 2)
        self.assertEqual(result["radius"], [0.1, 0.2])
        data = self.cube.data.skin_vertices[0].data
        self.assertEqual(data[0].radius, [0.1, 0.2])
        self.assertEqual(data[1].radius, [0.1, 0.2])
        self.assertEqual(data[2].radius, [0.25, 0.25])

    def test_set_skin_vertex_defaults_to_all_vertices(self):
        call("Cube", "modifier", "add", {"name": "Skin", "type": "SKIN"})
        result = call("Cube", "mesh", "set_skin_vertex",
                      {"radius": [0.3, 0.4]})
        self.assertEqual(result["vertices"], len(self.cube.data.vertices))
        data = self.cube.data.skin_vertices[0].data
        self.assertTrue(all(vertex.radius == [0.3, 0.4] for vertex in data))

    def test_skin_not_enabled_is_a_conflict(self):
        with self.assertRaises(CommandError) as caught:
            call("Cube", "mesh", "set_skin_vertex", {"radius": [0.1, 0.1]})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        self.assertIn("add a SKIN modifier first", str(caught.exception))

    def test_radius_must_be_two_positive_numbers(self):
        call("Cube", "modifier", "add", {"name": "Skin", "type": "SKIN"})
        for radius, message in (([0.0, 0.2], "must be > 0"),
                                ([-0.1, 0.2], "must be > 0"),
                                ([2000.0, 0.2], "must be <="),
                                ([1.0, 2.0, 3.0], "two numbers"),
                                (["a", 1.0], "must be a number")):
            with self.assertRaises(CommandError) as caught:
                call("Cube", "mesh", "set_skin_vertex", {"radius": radius})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS", radius)
            self.assertIn(message, str(caught.exception))

    def test_radius_is_required(self):
        call("Cube", "modifier", "add", {"name": "Skin", "type": "SKIN"})
        with self.assertRaises(CommandError) as caught:
            call("Cube", "mesh", "set_skin_vertex", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_vertex_indices_are_validated(self):
        call("Cube", "modifier", "add", {"name": "Skin", "type": "SKIN"})
        with self.assertRaises(CommandError) as caught:
            call("Cube", "mesh", "set_skin_vertex",
                 {"verts": [99], "radius": [0.1, 0.1]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cube", "mesh", "set_skin_vertex",
                 {"verts": [], "radius": [0.1, 0.1]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_non_mesh_target_is_rejected(self):
        empty = self.empty("NotMesh")
        call("NotMesh", "modifier", "add", {"name": "Skin", "type": "SKIN"})
        with self.assertRaises(CommandError) as caught:
            call("NotMesh", "mesh", "set_skin_vertex", {"radius": [0.1, 0.1]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class CatalogTest(ModifierRefCase):
    def test_modifier_types_expose_the_new_gaps(self):
        types = domains.catalog("modifier")["types"]
        self.assertIn("SIMPLE_DEFORM", types)
        self.assertIn("SKIN", types)
        self.assertIn("SIMPLE_DEFORM", domains.catalog("modifier", "add")["types"])

    def test_catalog_exposes_texture_references(self):
        refs = domains.catalog("modifier")["references"]
        self.assertEqual(refs["DISPLACE"], ["texture", "texture_coords_object"])
        self.assertEqual(domains.catalog("modifier", "set")["references"],
                         refs)

    def test_mesh_skin_verb_is_in_catalog(self):
        verbs = domains.catalog("mesh")["verbs"]
        self.assertIn("set_skin_vertex", verbs)
        schema = domains.catalog("mesh", "set_skin_vertex")["props"]
        self.assertEqual(sorted(schema), ["radius", "verts"])

    def test_catalog_domains_still_include_mesh_and_modifier(self):
        names = [entry["name"] for entry in domains.catalog()["domains"]]
        self.assertIn("mesh", names)
        self.assertIn("modifier", names)


if __name__ == "__main__":
    unittest.main(verbosity=2)

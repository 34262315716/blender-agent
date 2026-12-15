"""Armature, physics and particles domain tests.

They run the real domain code against tests/fake_bpy_rig.py, which models the
editor mode gate (edit_bones live only in EDIT_ARMATURE) and the operator-only
data (rigid bodies, force fields, particle systems, point caches).
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_bpy
import fake_bpy_rig

fake_bpy_rig.install()

import bpy  # the fake installed above
from bkit import domains
from bkit.protocol import CommandError


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class RigTestCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def make_armature(self, name="Rig"):
        call(name, "armature", "create", {})
        return bpy.data.objects.get(name)

    def make_bones(self):
        self.make_armature()
        call("Rig", "armature", "add_bone",
             {"name": "Root", "head": [0, 0, 0], "tail": [0, 0, 1]})
        call("Rig", "armature", "add_bone",
             {"name": "Tip", "head": [0, 0, 1], "tail": [0, 0, 2],
              "parent": "Root", "connected": True})
        return bpy.data.objects.get("Rig")

    def make_mesh(self, name="Body"):
        return fake_bpy.link_new_object(name)


class CatalogTest(RigTestCase):
    def test_domains_are_registered(self):
        names = [entry["name"] for entry in domains.catalog()["domains"]]
        for expected in ("armature", "physics", "particles"):
            self.assertIn(expected, names)

    def test_armature_verbs(self):
        self.assertEqual(sorted(domains.catalog("armature")["verbs"]),
                         ["add_bone", "bind", "create", "list_bones", "parent_to_bone",
                          "pose_bone", "remove_bone", "set_bone"])

    def test_physics_and_particle_verbs(self):
        self.assertEqual(sorted(domains.catalog("physics")["verbs"]),
                         ["bake", "bake_clear", "collision", "fluid", "force_field", "list",
                          "rigidbody", "rigidbody_remove", "rigidbody_world", "soft_body"])
        self.assertEqual(sorted(domains.catalog("particles")["verbs"]),
                         ["bake", "bake_clear", "create", "list", "remove", "set"])

    def test_property_types_are_declared(self):
        props = domains.catalog("armature", "add_bone")["props"]
        self.assertEqual(props["head"], "vec3")
        self.assertEqual(props["connected"], "bool")
        self.assertEqual(domains.catalog("physics", "rigidbody")["props"]["mass"], "float")
        self.assertEqual(domains.catalog("particles", "create")["props"]["count"], "int")

    def test_unknown_props_are_rejected(self):
        self.make_armature()
        with self.assertRaises(CommandError) as caught:
            call("Rig", "armature", "add_bone", {"name": "A", "head": [0, 0, 0],
                                                 "tail": [0, 0, 1], "bogus": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class ArmatureCreateTest(RigTestCase):
    def test_create_links_an_armature_object(self):
        result = call("Rig", "armature", "create", {"location": [1, 2, 3]})
        self.assertEqual(result["created"], "Rig")
        obj = bpy.data.objects.get("Rig")
        self.assertEqual(obj.type, "ARMATURE")
        self.assertAlmostEqual(obj.location[2], 3.0)
        self.assertIn("Rig", [item.name for item in bpy.context.scene.collection.objects])

    def test_create_conflict_and_missing_name(self):
        self.make_armature()
        with self.assertRaises(CommandError) as caught:
            call("Rig", "armature", "create", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        with self.assertRaises(CommandError) as caught:
            call("", "armature", "create", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_wrong_type_is_named(self):
        self.make_mesh("Body")
        with self.assertRaises(CommandError) as caught:
            call("Body", "armature", "list_bones", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Ghost", "armature", "list_bones", {})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")


class BoneEditTest(RigTestCase):
    def test_add_bone_enters_and_leaves_edit_mode(self):
        self.make_mesh("Kept")
        mesh = bpy.data.objects.get("Kept")
        bpy.context.view_layer.objects.active = mesh
        self.make_armature()
        result = call("Rig", "armature", "add_bone",
                      {"name": "Root", "head": [0, 0, 0], "tail": [0, 0, 1]})
        self.assertTrue(result["mode_restored"])
        self.assertEqual(bpy.context.mode, "OBJECT")
        self.assertIs(bpy.context.view_layer.objects.active, mesh)
        rig = bpy.data.objects.get("Rig")
        self.assertEqual([bone.name for bone in rig.data.bones], ["Root"])
        self.assertEqual(len(rig.data.edit_bones), 0)

    def test_add_bone_is_refused_in_another_edit_session(self):
        rig = self.make_bones()
        mesh = self.make_mesh("Body")
        bpy.context.view_layer.objects.active = mesh
        bpy.ops.object.mode_set(mode="EDIT")
        self.assertEqual(bpy.context.mode, "EDIT_MESH")
        try:
            with self.assertRaises(CommandError) as caught:
                call("Rig", "armature", "add_bone",
                     {"name": "Third", "head": [0, 0, 2], "tail": [0, 0, 3]})
            self.assertEqual(code(caught.exception), "E_FORBIDDEN")
            self.assertIn("EDIT_MESH", caught.exception.message)
        finally:
            bpy.ops.object.mode_set(mode="OBJECT")
        self.assertEqual([bone.name for bone in rig.data.bones], ["Root", "Tip"])

    def test_add_bone_refuses_unlinked_armature(self):
        rig = self.make_armature()
        bpy.context.scene.collection.objects.unlink(rig)
        with self.assertRaises(CommandError) as caught:
            call("Rig", "armature", "add_bone",
                 {"name": "Lost", "head": [0, 0, 0], "tail": [0, 0, 1]})
        self.assertEqual(code(caught.exception), "E_FORBIDDEN")

    def test_add_bone_argument_errors_are_prechecked(self):
        self.make_armature()
        cases = [
            ({"name": "A", "head": [0, 0, 0], "tail": [0, 0, 0]}, "E_BAD_ARGS"),
            ({"name": "A", "head": [0, 0, 0]}, "E_BAD_ARGS"),
            ({"name": "A", "head": [0, 0, 0], "tail": [0, 0, 1], "connected": True},
             "E_BAD_ARGS"),
        ]
        for props, expected in cases:
            with self.assertRaises(CommandError) as caught:
                call("Rig", "armature", "add_bone", props)
            self.assertEqual(code(caught.exception), expected, props)
        self.assertEqual(len(bpy.data.objects.get("Rig").data.bones), 0)

    def test_duplicate_and_unknown_parent(self):
        self.make_bones()
        with self.assertRaises(CommandError) as caught:
            call("Rig", "armature", "add_bone",
                 {"name": "Root", "head": [0, 1, 0], "tail": [0, 1, 1]})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        with self.assertRaises(CommandError) as caught:
            call("Rig", "armature", "add_bone",
                 {"name": "Kid", "head": [0, 0, 2], "tail": [0, 0, 3], "parent": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_parent_and_connected_are_recorded(self):
        rig = self.make_bones()
        bones = [bone.name for bone in rig.data.bones]
        self.assertEqual(bones, ["Root", "Tip"])
        tip = rig.data.bones["Tip"]
        self.assertEqual(tip.parent.name, "Root")
        self.assertTrue(tip.use_connect)

    def test_set_bone_changes_fields(self):
        self.make_bones()
        result = call("Rig", "armature", "set_bone",
                      {"armature": "Rig", "name": "Tip", "tail": [0, 0, 2.5],
                       "roll": 0.25, "connected": False})
        self.assertEqual(result["before"]["tail"], [0.0, 0.0, 2.0])
        self.assertEqual(result["after"]["tail"], [0.0, 0.0, 2.5])
        self.assertAlmostEqual(result["after"]["roll"], 0.25)
        self.assertFalse(bpy.data.objects.get("Rig").data.bones["Tip"].use_connect)

    def test_set_bone_clear_parent(self):
        self.make_bones()
        call("Rig", "armature", "set_bone",
             {"armature": "Rig", "name": "Tip", "clear_parent": True})
        tip = bpy.data.objects.get("Rig").data.bones["Tip"]
        self.assertIsNone(tip.parent)
        self.assertFalse(tip.use_connect)

    def test_set_bone_needs_a_change(self):
        self.make_bones()
        with self.assertRaises(CommandError) as caught:
            call("Rig", "armature", "set_bone", {"name": "Tip"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_remove_bone_orphans_children(self):
        self.make_bones()
        result = call("Rig", "armature", "remove_bone", {"name": "Root"})
        self.assertEqual(result["removed"], "Root")
        self.assertEqual(result["orphaned_children"], ["Tip"])
        self.assertEqual(result["remaining"], 1)
        self.assertIsNone(bpy.data.objects.get("Rig").data.bones["Tip"].parent)

    def test_list_bones_returns_the_tree(self):
        self.make_bones()
        result = call("Rig", "armature", "list_bones", {})
        self.assertEqual(result["count"], 2)
        self.assertEqual([entry["name"] for entry in result["bones"]], ["Root", "Tip"])
        self.assertEqual(result["tree"][0]["name"], "Root")
        self.assertEqual(result["tree"][0]["children"][0]["name"], "Tip")
        self.assertEqual(result["bones"][1]["head"], [0.0, 0.0, 1.0])

    def test_pose_bone_sets_euler_and_transform(self):
        self.make_bones()
        result = call("Rig", "armature", "pose_bone",
                      {"armature": "Rig", "name": "Tip",
                       "rotation_euler": [0.5, 0, 0], "location": [0, 0, 0.1],
                       "scale": [2, 2, 2]})
        self.assertEqual(result["after"]["rotation_mode"], "XYZ")
        self.assertEqual(result["after"]["rotation_euler"], [0.5, 0.0, 0.0])
        self.assertEqual(result["after"]["location"], [0.0, 0.0, 0.1])
        self.assertEqual(result["after"]["scale"], [2.0, 2.0, 2.0])

    def test_pose_bone_errors(self):
        self.make_bones()
        with self.assertRaises(CommandError) as caught:
            call("Rig", "armature", "pose_bone", {"name": "Ghost", "scale": [1, 1, 1]})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        with self.assertRaises(CommandError) as caught:
            call("Rig", "armature", "pose_bone", {"name": "Tip"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_edit_session_in_another_armature_is_refused(self):
        self.make_bones()
        other = self.make_armature("OtherRig")
        bpy.context.view_layer.objects.active = other
        bpy.ops.object.mode_set(mode="EDIT")
        try:
            with self.assertRaises(CommandError) as caught:
                call("Rig", "armature", "add_bone",
                     {"name": "Nope", "head": [0, 0, 0], "tail": [0, 0, 1]})
            self.assertEqual(code(caught.exception), "E_FORBIDDEN")
        finally:
            bpy.ops.object.mode_set(mode="OBJECT")

    def test_an_open_edit_session_on_the_same_armature_survives(self):
        rig = self.make_bones()
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode="EDIT")
        self.assertEqual(bpy.context.mode, "EDIT_ARMATURE")
        result = call("Rig", "armature", "add_bone",
                      {"name": "Extra", "head": [0, 1, 0], "tail": [0, 1, 1]})
        self.assertEqual(result["bone"], "Extra")
        self.assertEqual(bpy.context.mode, "EDIT_ARMATURE")
        bpy.ops.object.mode_set(mode="OBJECT")
        self.assertEqual([bone.name for bone in rig.data.bones],
                         ["Root", "Tip", "Extra"])


class BindTest(RigTestCase):
    def test_auto_bind_creates_groups_and_modifier(self):
        self.make_bones()
        body = self.make_mesh()
        result = call("", "armature", "bind", {"mesh": "Body", "armature": "Rig"})
        self.assertEqual(result["bind"], "AUTO")
        self.assertEqual(result["parent_set"], "ARMATURE_AUTO")
        self.assertEqual(result["vertex_groups"], 2)
        self.assertTrue(result["armature_modifier"])
        self.assertIs(body.parent, bpy.data.objects.get("Rig"))
        self.assertEqual([group.name for group in body.vertex_groups], ["Root", "Tip"])

    def test_bind_restores_the_selection(self):
        self.make_bones()
        self.make_mesh("Body")
        bystander = self.make_mesh("Bystander")
        bystander.select_set(True)
        bpy.context.view_layer.objects.active = bystander
        call("", "armature", "bind", {"mesh": "Body", "armature": "Rig"})
        self.assertTrue(bystander.select_get())
        self.assertIs(bpy.context.view_layer.objects.active, bystander)
        self.assertFalse(bpy.data.objects.get("Body").select_get())

    def test_bind_rejects_bad_type_and_empty_armature(self):
        self.make_bones()
        self.make_mesh()
        with self.assertRaises(CommandError) as caught:
            call("", "armature", "bind", {"mesh": "Body", "armature": "Rig", "type": "GLUE"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        call("EmptyRig", "armature", "create", {})
        with self.assertRaises(CommandError) as caught:
            call("", "armature", "bind", {"mesh": "Body", "armature": "EmptyRig"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_envelope_and_empty_bind_types(self):
        self.make_bones()
        self.make_mesh("Body")
        result = call("", "armature", "bind",
                      {"mesh": "Body", "armature": "Rig", "type": "EMPTY"})
        self.assertEqual(result["parent_set"], "ARMATURE_NAME")
        self.assertEqual(result["vertex_groups"], 2)

    def test_bind_requires_the_mesh_in_the_view_layer(self):
        self.make_bones()
        body = self.make_mesh()
        bpy.context.scene.collection.objects.unlink(body)
        with self.assertRaises(CommandError) as caught:
            call("", "armature", "bind", {"mesh": "Body", "armature": "Rig"})
        self.assertEqual(code(caught.exception), "E_FORBIDDEN")

    def test_parent_to_bone(self):
        self.make_bones()
        body = self.make_mesh()
        result = call("", "armature", "parent_to_bone",
                      {"object": "Body", "armature": "Rig", "bone": "Tip"})
        self.assertEqual(result["parent_type"], "BONE")
        self.assertIs(body.parent, bpy.data.objects.get("Rig"))
        self.assertEqual(body.parent_bone, "Tip")
        self.assertTrue(result["transform_kept"])

    def test_parent_to_bone_unknown_bone(self):
        self.make_bones()
        self.make_mesh()
        with self.assertRaises(CommandError) as caught:
            call("", "armature", "parent_to_bone",
                 {"object": "Body", "armature": "Rig", "bone": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")


class RigidBodyTest(RigTestCase):
    def test_rigidbody_world_creates_and_configures(self):
        result = call("", "physics", "rigidbody_world",
                      {"enabled": True, "gravity": [0, 0, -4.0], "substeps": 5})
        self.assertTrue(result["created"])
        self.assertEqual(result["gravity"], [0.0, 0.0, -4.0])
        self.assertEqual(result["substeps"], 5)
        self.assertIsNotNone(bpy.context.scene.rigidbody_world)
        again = call("", "physics", "rigidbody_world", {"enabled": True})
        self.assertFalse(again["created"])

    def test_rigidbody_world_can_be_removed(self):
        call("", "physics", "rigidbody_world", {"enabled": True})
        result = call("", "physics", "rigidbody_world", {"enabled": False})
        self.assertTrue(result["removed"])
        self.assertIsNone(bpy.context.scene.rigidbody_world)
        idle = call("", "physics", "rigidbody_world", {"enabled": False})
        self.assertFalse(idle["removed"])

    def test_rigidbody_creates_world_and_body(self):
        self.make_mesh()
        result = call("", "physics", "rigidbody",
                      {"object": "Body", "mass": 2.5, "friction": 0.2,
                       "restitution": 0.7, "collision_shape": "SPHERE"})
        self.assertTrue(result["created"])
        self.assertTrue(result["created_world"])
        self.assertEqual(result["type"], "ACTIVE")
        self.assertAlmostEqual(result["mass"], 2.5)
        self.assertAlmostEqual(result["restitution"], 0.7)
        self.assertEqual(result["collision_shape"], "SPHERE")
        self.assertIsNotNone(bpy.context.scene.rigidbody_world)

    def test_rigidbody_switches_to_passive(self):
        self.make_mesh()
        call("", "physics", "rigidbody", {"object": "Body"})
        result = call("", "physics", "rigidbody",
                      {"object": "Body", "type": "PASSIVE", "kinematic": True})
        self.assertFalse(result["created"])
        self.assertEqual(result["type"], "PASSIVE")
        self.assertTrue(result["kinematic"])

    def test_rigidbody_argument_errors(self):
        self.make_mesh()
        with self.assertRaises(CommandError) as caught:
            call("", "physics", "rigidbody", {"object": "Body", "type": "FLOATING"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("", "physics", "rigidbody", {"object": "Body", "collision_shape": "TORUS"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("", "physics", "rigidbody", {"object": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        self.assertIsNone(bpy.context.scene.rigidbody_world)

    def test_rigidbody_remove(self):
        self.make_mesh()
        call("", "physics", "rigidbody", {"object": "Body"})
        result = call("", "physics", "rigidbody_remove", {"object": "Body"})
        self.assertTrue(result["removed"])
        self.assertIsNone(bpy.data.objects.get("Body").rigid_body)
        with self.assertRaises(CommandError) as caught:
            call("", "physics", "rigidbody_remove", {"object": "Body"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")


class CollisionAndFieldTest(RigTestCase):
    def test_collision_create_and_settings(self):
        body = self.make_mesh()
        result = call("", "physics", "collision",
                      {"object": "Body", "damping": 0.25, "thickness": 0.05})
        self.assertTrue(result["created"])
        self.assertEqual(result["set"], ["damping", "thickness_outer"])
        modifier = body.modifiers[0]
        self.assertEqual(modifier.type, "COLLISION")
        self.assertAlmostEqual(modifier.settings.damping, 0.25)
        self.assertAlmostEqual(modifier.settings.thickness_outer, 0.05)
        again = call("", "physics", "collision", {"object": "Body", "friction": 0.0})
        self.assertFalse(again["created"])

    def test_collision_disable(self):
        body = self.make_mesh()
        call("", "physics", "collision", {"object": "Body"})
        result = call("", "physics", "collision", {"object": "Body", "enabled": False})
        self.assertTrue(result["removed"])
        self.assertEqual(len(body.modifiers), 0)
        idle = call("", "physics", "collision", {"object": "Body", "enabled": False})
        self.assertFalse(idle["removed"])

    def test_force_field_can_be_created_and_configured(self):
        self.make_mesh()
        result = call("", "physics", "force_field",
                      {"object": "Body", "type": "WIND", "strength": 7.5,
                       "falloff": "SPHERE", "shape": "PLANE"})
        self.assertTrue(result["created"])
        self.assertEqual(result["type"], "WIND")
        self.assertAlmostEqual(result["strength"], 7.5)
        self.assertEqual(result["falloff"], "SPHERE")
        body = bpy.data.objects.get("Body")
        self.assertIsNotNone(body.field)
        again = call("", "physics", "force_field",
                     {"object": "Body", "type": "VORTEX"})
        self.assertFalse(again["created"])

    def test_force_field_rejects_unknown_type(self):
        self.make_mesh()
        with self.assertRaises(CommandError) as caught:
            call("", "physics", "force_field", {"object": "Body", "type": "GRAVITY_WELL"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertIsNone(bpy.data.objects.get("Body").field)


class FluidTest(RigTestCase):
    def test_domain_settings_are_applied(self):
        body = self.make_mesh()
        result = call("", "physics", "fluid",
                      {"object": "Body", "type": "DOMAIN",
                       "settings": {"resolution_max": 96}})
        self.assertTrue(result["created"])
        self.assertEqual(result["type"], "DOMAIN")
        self.assertEqual(result["settings"], ["resolution_max"])
        modifier = body.modifiers[0]
        self.assertEqual(modifier.fluid_type, "DOMAIN")
        self.assertEqual(modifier.domain_settings.resolution_max, 96)

    def test_unknown_fluid_setting_is_rejected(self):
        self.make_mesh()
        with self.assertRaises(CommandError) as caught:
            call("", "physics", "fluid",
                 {"object": "Body", "settings": {"wobble": 1}})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_missing_fluid_api_is_unsupported(self):
        body = self.make_mesh()
        modifier = body.modifiers.new("Fluid", "FLUID")
        del modifier._props["fluid_type"]
        with self.assertRaises(CommandError) as caught:
            call("", "physics", "fluid", {"object": "Body"})
        self.assertEqual(code(caught.exception), "E_UNSUPPORTED")
        self.assertIn("FluidModifier.fluid_type", caught.exception.message)


class BakeTest(RigTestCase):
    def test_rigidbody_bake_reports_blocking_and_frames(self):
        self.make_mesh()
        call("", "physics", "rigidbody", {"object": "Body"})
        result = call("", "physics", "bake",
                      {"scope": "rigidbody", "frame_start": 1, "frame_end": 10})
        self.assertTrue(result["baked"])
        self.assertEqual(result["frames"], 10)
        self.assertTrue(result["blocking"])
        self.assertFalse(result["undoable"])
        world = bpy.context.scene.rigidbody_world
        self.assertTrue(world.point_cache.is_baked)
        cleared = call("", "physics", "bake_clear", {"scope": "rigidbody"})
        self.assertTrue(cleared["cleared"])
        self.assertFalse(world.point_cache.is_baked)

    def test_bake_rejects_a_huge_range(self):
        self.make_mesh()
        call("", "physics", "rigidbody", {"object": "Body"})
        with self.assertRaises(CommandError) as caught:
            call("", "physics", "bake",
                 {"scope": "rigidbody", "frame_start": 1, "frame_end": 5000})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertIn("limit", caught.exception.message)

    def test_bake_rejects_unknown_scope_and_missing_world(self):
        with self.assertRaises(CommandError) as caught:
            call("", "physics", "bake", {"scope": "smoke"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("", "physics", "bake", {"scope": "rigidbody"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_bake_needs_an_object_for_cloth_and_fluid(self):
        with self.assertRaises(CommandError) as caught:
            call("", "physics", "bake", {"scope": "fluid"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class PhysicsListTest(RigTestCase):
    def test_list_summarises_physics(self):
        self.make_mesh("Body")
        call("", "physics", "rigidbody_world", {"enabled": True, "gravity": [0, 0, -9.0]})
        call("", "physics", "rigidbody", {"object": "Body", "mass": 3.0})
        call("", "physics", "collision", {"object": "Body"})
        call("", "particles", "create", {"object": "Body", "count": 10})
        payload = call("", "physics", "list", {})
        self.assertEqual(payload["gravity"], [0.0, 0.0, -9.0])
        self.assertIsNotNone(payload["rigidbody_world"])
        self.assertEqual(payload["count"], 1)
        entry = payload["objects"][0]
        self.assertEqual(entry["name"], "Body")
        self.assertEqual(entry["rigid_body"]["type"], "ACTIVE")
        self.assertTrue(entry["collision"])
        self.assertEqual(entry["particle_systems"], 1)

    def test_list_is_empty_without_physics(self):
        self.make_mesh("Plain")
        payload = call("", "physics", "list", {})
        self.assertIsNone(payload["rigidbody_world"])
        self.assertEqual(payload["objects"], [])
        self.assertFalse(payload["truncated"])

    def test_list_respects_limit(self):
        for index in range(3):
            name = "Body" + str(index)
            self.make_mesh(name)
            call("", "physics", "rigidbody", {"object": name})
        payload = call("", "physics", "list", {"limit": 2})
        self.assertEqual(payload["count"], 2)
        self.assertTrue(payload["truncated"])


class ParticlesTest(RigTestCase):
    def test_create_emitter(self):
        body = self.make_mesh()
        result = call("", "particles", "create",
                      {"object": "Body", "name": "Dust", "count": 250})
        self.assertEqual(result["system"], "Dust")
        self.assertEqual(result["type"], "EMITTER")
        self.assertEqual(result["count"], 250)
        self.assertEqual(len(body.particle_systems), 1)
        self.assertEqual(body.particle_systems[0].settings.name, "Dust")

    def test_create_hair_with_seed(self):
        self.make_mesh()
        result = call("", "particles", "create",
                      {"object": "Body", "type": "hair", "count": 20, "seed": 7})
        self.assertEqual(result["type"], "HAIR")
        self.assertEqual(bpy.data.objects.get("Body").particle_systems[0].seed, 7)

    def test_create_requires_a_mesh(self):
        fake_bpy.link_new_object("Empty", type_="EMPTY")
        with self.assertRaises(CommandError) as caught:
            call("", "particles", "create", {"object": "Empty"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.make_mesh()
        with self.assertRaises(CommandError) as caught:
            call("", "particles", "create", {"object": "Body", "type": "FUR"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_set_changes_settings_and_system_fields(self):
        self.make_mesh()
        call("", "particles", "create", {"object": "Body", "name": "Dust"})
        result = call("", "particles", "set",
                      {"object": "Body", "lifetime": 12, "velocity": 2.5,
                       "seed": 3, "render_type": "PATH"})
        self.assertEqual(sorted(result["set"]),
                         ["lifetime", "render_type", "seed", "velocity"])
        settings = bpy.data.objects.get("Body").particle_systems[0].settings
        self.assertEqual(settings.lifetime, 12)
        self.assertEqual(settings.velocity, 2.5)
        self.assertEqual(settings.render_type, "PATH")

    def test_size_is_an_alias_for_particle_size(self):
        self.make_mesh()
        call("", "particles", "create", {"object": "Body"})
        result = call("", "particles", "set", {"object": "Body", "size": 0.2})
        self.assertEqual(result["set"], ["particle_size"])
        settings = bpy.data.objects.get("Body").particle_systems[0].settings
        self.assertEqual(settings.particle_size, 0.2)

    def test_set_rejects_unknown_property_and_empty_change(self):
        self.make_mesh()
        call("", "particles", "create", {"object": "Body"})
        with self.assertRaises(CommandError) as caught:
            call("", "particles", "set", {"object": "Body", "wobble": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("", "particles", "set", {"object": "Body"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_list_reports_systems(self):
        self.make_mesh()
        call("", "particles", "create", {"object": "Body", "name": "Dust", "count": 12})
        payload = call("", "particles", "list", {"object": "Body"})
        self.assertEqual(payload["count"], 1)
        entry = payload["systems"][0]
        self.assertEqual(entry["name"], "Dust")
        self.assertEqual(entry["count"], 12)
        self.assertFalse(entry["baked"])

    def test_remove_deletes_the_system_and_modifier(self):
        body = self.make_mesh()
        call("", "particles", "create", {"object": "Body", "name": "Dust"})
        result = call("", "particles", "remove", {"object": "Body"})
        self.assertEqual(result["removed"], "Dust")
        self.assertEqual(result["remaining"], 0)
        self.assertEqual(len(body.particle_systems), 0)
        self.assertEqual(len(body.modifiers), 0)
        with self.assertRaises(CommandError) as caught:
            call("", "particles", "remove", {"object": "Body"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_bake_and_clear(self):
        self.make_mesh()
        call("", "particles", "create", {"object": "Body", "name": "Dust"})
        result = call("", "particles", "bake",
                      {"object": "Body", "frame_start": 1, "frame_end": 20})
        self.assertTrue(result["baked"])
        self.assertEqual(result["frames"], 20)
        system = bpy.data.objects.get("Body").particle_systems[0]
        self.assertTrue(system.point_cache.is_baked)
        cleared = call("", "particles", "bake_clear", {"object": "Body"})
        self.assertTrue(cleared["cleared"])
        self.assertFalse(system.point_cache.is_baked)

    def test_several_systems_require_a_name(self):
        self.make_mesh()
        call("", "particles", "create", {"object": "Body", "name": "First"})
        call("", "particles", "create", {"object": "Body", "name": "Second"})
        with self.assertRaises(CommandError) as caught:
            call("", "particles", "set", {"object": "Body", "lifetime": 5})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        result = call("", "particles", "set",
                      {"object": "Body", "system": "Second", "lifetime": 5})
        self.assertEqual(result["system"], "Second")
        with self.assertRaises(CommandError) as caught:
            call("", "particles", "list", {"object": "Body", "system": "Ghost"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
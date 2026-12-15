"""P0 modeling gaps: modifier.apply, transform.apply, object.parent/parent_clear.

Run against tests/fake_bpy.py like the other domain tests; the fake models the
selection/active-object requirements of the two operators and a crude geometry
growth for modifiers, so the control flow is exercised without Blender.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_bpy  # noqa: E402

fake_bpy.install()

import bpy  # noqa: E402  (the fake)
from bkit import commands, domains, plan, session  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class P0TestCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def cube(self, name="Cube", location=None, scale=None):
        props = {"shape": "cube", "size": 1.0}
        if location is not None:
            props["location"] = location
        if scale is not None:
            props["scale"] = scale
        return call(name, "object", "create", props)

    def obj(self, name):
        return bpy.data.objects.get(name)

    def world(self, name):
        return list(self.obj(name).matrix_world.translation)


class ModifierApplyTest(P0TestCase):
    def test_apply_grows_vertices_and_removes_the_modifier(self):
        self.cube()
        call("Cube", "modifier", "add", {"type": "SUBSURF", "name": "Subd"})
        session.modifier_seen(self.obj("Cube"))
        result = call("Cube", "modifier", "apply", {"name": "Subd"})
        self.assertTrue(result["applied"])
        self.assertEqual(result["name"], "Subd")
        self.assertEqual(result["type"], "SUBSURF")
        self.assertEqual(result["method"], "operator")
        self.assertEqual(result["verts_before"], 8)
        self.assertGreater(result["verts_after"], result["verts_before"])
        self.assertEqual(len(self.obj("Cube").modifiers), 0)

    def test_apply_array(self):
        self.cube()
        call("Cube", "modifier", "add", {"type": "ARRAY", "name": "Arr", "count": 3})
        session.modifier_seen(self.obj("Cube"))
        result = call("Cube", "modifier", "apply", {"name": "Arr"})
        self.assertEqual(result["verts_after"], result["verts_before"] * 3)
        self.assertEqual(len(self.obj("Cube").modifiers), 0)

    def test_missing_modifier_is_not_found(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "modifier", "apply", {"name": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_disabled_modifier_is_forbidden(self):
        self.cube()
        call("Cube", "modifier", "add", {"type": "SUBSURF", "name": "Subd"})
        modifier = self.obj("Cube").modifiers[0]
        modifier.show_viewport = False
        modifier.show_render = False
        session.modifier_seen(self.obj("Cube"))
        with self.assertRaises(CommandError) as caught:
            call("Cube", "modifier", "apply", {"name": "Subd"})
        self.assertEqual(code(caught.exception), "E_FORBIDDEN")
        self.assertIn("disabled", str(caught.exception))
        self.assertEqual(len(self.obj("Cube").modifiers), 1)

    def test_shared_mesh_is_a_conflict(self):
        self.cube()
        call("Cube", "modifier", "add", {"type": "SUBSURF", "name": "Subd"})
        self.obj("Cube").data.users = 2
        session.modifier_seen(self.obj("Cube"))
        with self.assertRaises(CommandError) as caught:
            call("Cube", "modifier", "apply", {"name": "Subd"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_operator_failure_falls_back_to_data(self):
        self.cube()
        call("Cube", "modifier", "add", {"type": "SUBSURF", "name": "Subd"})
        session.modifier_seen(self.obj("Cube"))
        original = bpy.ops.object.modifier_apply.handler
        bpy.ops.object.modifier_apply.handler = (
            lambda **kwargs: (_ for _ in ()).throw(RuntimeError("poll failed")))
        try:
            result = call("Cube", "modifier", "apply", {"name": "Subd"})
        finally:
            bpy.ops.object.modifier_apply.handler = original
        self.assertEqual(result["method"], "data")
        self.assertGreater(result["verts_after"], result["verts_before"])
        self.assertEqual(len(self.obj("Cube").modifiers), 0)

    def test_apply_ignores_other_objects(self):
        self.cube()
        self.cube("Other", location=[3, 0, 0])
        call("Cube", "modifier", "add", {"type": "SUBSURF", "name": "Subd"})
        self.obj("Cube").select_set(False)
        self.obj("Other").select_set(True)
        session.modifier_seen(self.obj("Cube"))
        result = call("Cube", "modifier", "apply", {"name": "Subd"})
        self.assertTrue(result["applied"])
        self.assertEqual(len(self.obj("Cube").modifiers), 0)
        self.assertTrue(self.obj("Other").select_get())

    def _bounds(self):
        return {"min": [-0.5, -0.5, -0.5], "max": [0.5, 0.5, 0.5],
                "size": [1.0, 1.0, 1.0], "center": [0.0, 0.0, 0.0]}

    def _view(self, name="Cube"):
        with patch.object(commands, "Assembly") as factory:
            factory.return_value.bounds.return_value = self._bounds()
            return commands.cmd_see({"object": name, "width": 64, "height": 64})

    def test_apply_is_refused_until_the_result_is_viewed(self):
        self.cube()
        call("Cube", "modifier", "add", {"type": "SUBSURF", "name": "Subd"})
        with self.assertRaises(CommandError) as caught:
            call("Cube", "modifier", "apply", {"name": "Subd"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        self.assertIn("bkit_see", str(caught.exception))
        self._view()
        result = call("Cube", "modifier", "apply", {"name": "Subd"})
        self.assertTrue(result["applied"])
        self.assertEqual(len(self.obj("Cube").modifiers), 0)

    def test_a_later_stack_change_requires_a_new_view(self):
        self.cube()
        call("Cube", "modifier", "add", {"type": "SUBSURF", "name": "Subd"})
        self._view()
        call("Cube", "modifier", "set", {"name": "Subd", "levels": 2})
        with self.assertRaises(CommandError) as caught:
            call("Cube", "modifier", "apply", {"name": "Subd"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        self._view()
        self.assertTrue(call("Cube", "modifier", "apply", {"name": "Subd"})["applied"])

    def test_see_object_removes_the_temporary_camera_and_reports_it(self):
        self.cube()
        call("Cube", "modifier", "add", {"type": "SUBSURF", "name": "Subd"})
        result = self._view()
        self.assertEqual(result["object"], "Cube")
        self.assertEqual(result["camera"], "__bkit_see_camera")
        self.assertIsNone(bpy.data.objects.get("__bkit_see_camera"))
        self.assertNotIn("__bkit_see_camera", [item.name for item in bpy.data.cameras])

    def test_see_object_validates_the_name_and_camera_exclusion(self):
        self.cube()
        with patch.object(commands, "Assembly") as factory:
            factory.return_value.bounds.return_value = self._bounds()
            with self.assertRaises(CommandError) as caught:
                commands.cmd_see({"object": "Ghost"})
            self.assertEqual(code(caught.exception), "E_NOT_FOUND")
            with self.assertRaises(CommandError) as caught:
                commands.cmd_see({"object": "Cube", "camera": "Cam"})
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class TransformApplyTest(P0TestCase):
    def test_scale_is_baked_and_dimensions_stay(self):
        self.cube()
        call("Cube", "transform", "set", {"scale": [2.0, 1.0, 0.5]})
        before = list(self.obj("Cube").dimensions)
        result = call("Cube", "transform", "apply", {})
        self.assertEqual(result["applied"]["scale"], True)
        self.assertEqual(result["method"], "operator")
        self.assertEqual(list(self.obj("Cube").scale), [1.0, 1.0, 1.0])
        after = list(self.obj("Cube").dimensions)
        for axis in range(3):
            self.assertAlmostEqual(after[axis], before[axis], places=4)
        xs = [float(vertex.co[0]) for vertex in self.obj("Cube").data.vertices]
        self.assertAlmostEqual(max(xs), 1.0, places=4)
        self.assertAlmostEqual(result["before"]["scale"][0], 2.0)
        self.assertAlmostEqual(result["after"]["scale"][0], 1.0)

    def test_rotation_and_location_flags(self):
        self.cube(location=[5.0, 0.0, 0.0])
        call("Cube", "transform", "set",
             {"rotation_euler": [0.0, 0.0, 1.5707963267948966]})
        result = call("Cube", "transform", "apply", {"rotation": True, "location": True})
        self.assertTrue(result["applied"]["rotation"])
        self.assertTrue(result["applied"]["location"])
        self.assertEqual(list(self.obj("Cube").location), [0.0, 0.0, 0.0])
        self.assertEqual(list(self.obj("Cube").rotation_euler), [0.0, 0.0, 0.0])
        ys = [float(vertex.co[1]) for vertex in self.obj("Cube").data.vertices]
        xs = [float(vertex.co[0]) for vertex in self.obj("Cube").data.vertices]
        self.assertAlmostEqual(max(ys), 0.5, places=4)
        # The translation is baked into the vertices: the cube now spans 4.5..5.5.
        self.assertAlmostEqual(max(xs), 5.5, places=4)

    def test_needs_a_flag(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "transform", "apply",
                 {"scale": False, "rotation": False, "location": False})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_only_the_target_is_touched(self):
        self.cube()
        self.cube("Other", location=[3, 0, 0], scale=[2.0, 2.0, 2.0])
        self.obj("Other").select_set(True)
        bpy.context.view_layer.objects.active = self.obj("Other")
        result = call("Cube", "transform", "apply", {})
        self.assertTrue(result["applied"]["scale"])
        self.assertEqual(list(self.obj("Cube").scale), [1.0, 1.0, 1.0])
        self.assertEqual(list(self.obj("Other").scale), [2.0, 2.0, 2.0])
        self.assertTrue(self.obj("Other").select_get())
        self.assertIs(bpy.context.view_layer.objects.active, self.obj("Other"))

    def test_shared_mesh_is_a_conflict(self):
        self.cube()
        self.obj("Cube").data.users = 2
        with self.assertRaises(CommandError) as caught:
            call("Cube", "transform", "apply", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_parented_object_gets_a_warning(self):
        self.cube()
        self.cube("Parent", location=[1, 0, 0])
        call("Cube", "object", "parent", {"parent": "Parent"})
        result = call("Cube", "transform", "apply", {})
        self.assertIn("warning", result)
        self.assertIn("parented", result["warning"])

    def test_non_mesh_is_bad_args(self):
        call("Ink", "grease_pencil", "create", {})
        with self.assertRaises(CommandError) as caught:
            call("Ink", "transform", "apply", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_operator_failure_falls_back_to_data(self):
        self.cube()
        call("Cube", "transform", "set", {"scale": [2.0, 2.0, 2.0]})
        original = bpy.ops.object.transform_apply.handler
        bpy.ops.object.transform_apply.handler = (
            lambda **kwargs: (_ for _ in ()).throw(RuntimeError("context is incorrect")))
        try:
            result = call("Cube", "transform", "apply", {})
        finally:
            bpy.ops.object.transform_apply.handler = original
        self.assertEqual(result["method"], "data")
        self.assertEqual(list(self.obj("Cube").scale), [1.0, 1.0, 1.0])
        xs = [float(vertex.co[0]) for vertex in self.obj("Cube").data.vertices]
        self.assertAlmostEqual(max(xs), 1.0, places=4)


class ParentTest(P0TestCase):
    def test_parent_keeps_the_world_transform(self):
        self.cube("Parent", location=[1.0, 0.0, 0.0])
        self.cube("Child", location=[2.0, 0.0, 0.0])
        before = self.world("Child")
        result = call("Child", "object", "parent", {"parent": "Parent"})
        self.assertEqual(result["parent_type"], "OBJECT")
        self.assertTrue(result["keep_transform"])
        self.assertEqual(result["parented"], ["Child", "Parent"])
        after = self.world("Child")
        for axis in range(3):
            self.assertAlmostEqual(after[axis], before[axis], places=4)
        self.assertIs(self.obj("Child").parent, self.obj("Parent"))
        self.obj("Parent").location = [5.0, 0.0, 0.0]
        followed = self.world("Child")
        self.assertAlmostEqual(followed[0], 6.0, places=4)

    def test_parent_without_keep_transform_moves_the_child(self):
        self.cube("Parent", location=[1.0, 0.0, 0.0])
        self.cube("Child", location=[2.0, 0.0, 0.0])
        result = call("Child", "object", "parent",
                      {"parent": "Parent", "keep_transform": False})
        self.assertFalse(result["keep_transform"])
        self.assertIn("note", result)
        self.assertAlmostEqual(self.world("Child")[0], 3.0, places=4)

    def test_parent_errors(self):
        self.cube("Parent")
        self.cube("Child")
        with self.assertRaises(CommandError) as caught:
            call("Child", "object", "parent", {"parent": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        with self.assertRaises(CommandError) as caught:
            call("Child", "object", "parent", {"parent": "Child"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        call("Child", "object", "parent", {"parent": "Parent"})
        with self.assertRaises(CommandError) as caught:
            call("Parent", "object", "parent", {"parent": "Child"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertIn("cycle", str(caught.exception))

    def test_unsupported_parent_type_lists_choices(self):
        self.cube("Parent")
        self.cube("Child")
        with self.assertRaises(CommandError) as caught:
            call("Child", "object", "parent",
                 {"parent": "Parent", "parent_type": "SURFACE"})
        self.assertEqual(code(caught.exception), "E_UNSUPPORTED")
        for kind in plan.PARENT_TYPES:
            self.assertIn(kind, str(caught.exception))

    def test_bone_and_vertex_parents_validate_their_extras(self):
        self.cube("Parent")
        self.cube("Child")
        with self.assertRaises(CommandError) as caught:
            call("Child", "object", "parent",
                 {"parent": "Parent", "parent_type": "BONE"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Child", "object", "parent", {"parent": "Parent", "parent_type": "BONE",
                                               "parent_bone": "Spine"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Child", "object", "parent", {"parent": "Parent", "parent_type": "VERTEX"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Child", "object", "parent",
                 {"parent": "Parent", "parent_type": "VERTEX", "parent_vertices": [0, 1]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_vertex_parent_records_three_indices(self):
        self.cube("Parent")
        self.cube("Child")
        result = call("Child", "object", "parent",
                      {"parent": "Parent", "parent_type": "VERTEX",
                       "parent_vertices": [0, 1, 2]})
        self.assertEqual(result["parent_type"], "VERTEX")
        self.assertEqual(result["parent_vertices"], [0, 1, 2])
        self.assertEqual(list(self.obj("Child").parent_vertices), [0, 1, 2])

    def test_parent_clear_keeps_world_position(self):
        self.cube("Parent", location=[1.0, 0.0, 0.0])
        self.cube("Child", location=[2.0, 0.0, 0.0])
        call("Child", "object", "parent", {"parent": "Parent"})
        before = self.world("Child")
        result = call("Child", "object", "parent_clear", {})
        self.assertTrue(result["cleared"])
        self.assertEqual(result["parent"], "Parent")
        after = self.world("Child")
        for axis in range(3):
            self.assertAlmostEqual(after[axis], before[axis], places=4)
        self.assertIsNone(self.obj("Child").parent)
        self.assertEqual(list(self.obj("Child").matrix_parent_inverse[0]),
                         [1.0, 0.0, 0.0, 0.0])

    def test_parent_clear_without_keep_transform(self):
        self.cube("Parent", location=[1.0, 0.0, 0.0])
        self.cube("Child", location=[2.0, 0.0, 0.0])
        call("Child", "object", "parent", {"parent": "Parent", "keep_transform": False})
        result = call("Child", "object", "parent_clear", {"keep_transform": False})
        self.assertFalse(result["cleared"] is False)
        self.assertAlmostEqual(self.world("Child")[0], 2.0, places=4)

    def test_clear_without_a_parent_is_a_no_op(self):
        self.cube("Lone")
        result = call("Lone", "object", "parent_clear", {})
        self.assertFalse(result["cleared"])


class CatalogTest(P0TestCase):
    def test_new_verbs_are_listed(self):
        transform = domains.catalog("transform")["verbs"]
        self.assertIn("apply", transform)
        self.assertIn("scale", transform["apply"])
        modifier = domains.catalog("modifier")["verbs"]
        self.assertIn("apply", modifier)
        self.assertEqual(modifier["apply"], ["name"])
        obj = domains.catalog("object")["verbs"]
        self.assertIn("parent", obj)
        self.assertIn("parent_clear", obj)
        self.assertIn("parent_type", obj["parent"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

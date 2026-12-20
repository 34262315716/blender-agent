"""Workflow gates, ui.view, selection query and MCP image content."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "client"))

import fake_bpy  # noqa: E402

fake_bpy.install()

import bpy  # noqa: E402
from bkit import commands, domains, session  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402
import bkit_mcp  # noqa: E402


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def run_edit(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb,
                              "props": props or {}})


def code(exc):
    return getattr(exc, "code", None)


CUBE_VERTS = [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
              [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]]
CUBE_FACES = [[0, 1, 2, 3], [4, 7, 6, 5], [0, 4, 5, 1],
              [1, 5, 6, 2], [2, 6, 7, 3], [3, 7, 4, 0]]


class ViewTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        fake_bpy.enable_window()

    def test_direction_sets_rotation(self):
        result = call("", "ui", "view", {"direction": "front", "location": [1, 2, 3],
                                         "distance": 7.5})
        self.assertEqual(result["direction"], "front")
        self.assertEqual(result["view_location"], [1.0, 2.0, 3.0])
        self.assertAlmostEqual(result["view_distance"], 7.5)
        self.assertAlmostEqual(result["view_rotation"][0], 0.7071, places=3)
        self.assertAlmostEqual(result["view_rotation"][1], 0.7071, places=3)

    def test_yaw_pitch_orbit(self):
        result = call("", "ui", "view", {"yaw": 90, "pitch": 0})
        self.assertAlmostEqual(result["view_rotation"][0], 0.5, places=3)
        self.assertAlmostEqual(result["view_rotation"][1], 0.5, places=3)
        self.assertAlmostEqual(result["view_rotation"][2], 0.5, places=3)
        self.assertAlmostEqual(result["view_rotation"][3], 0.5, places=3)

    def test_object_framing_and_perspective(self):
        call("Box", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        dims = bpy.data.objects.get("Box").dimensions
        result = call("", "ui", "view", {"object": "Box", "direction": "iso",
                                         "perspective": "ORTHO"})
        self.assertEqual(result["view_perspective"], "ORTHO")
        self.assertEqual(result["view_location"], [0.0, 0.0, 0.0])
        expected = max(max(dims), 0.1) * 2.5 + 1.0
        self.assertAlmostEqual(result["view_distance"], expected)

    def test_invalid_direction_and_headless(self):
        with self.assertRaises(CommandError) as caught:
            call("", "ui", "view", {"direction": "sideways"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        fake_bpy.disable_window()
        with self.assertRaises(CommandError) as caught:
            call("", "ui", "view", {"direction": "front"})
        self.assertEqual(code(caught.exception), "E_FORBIDDEN")


class SelectionTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        call("Box", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        call("Box", "mesh", "select", {"verts": [0, 1], "mode": "SET"})

    def test_selection_query_object_mode(self):
        result = commands.cmd_query({"target": "object", "what": "selection", "name": "Box"})
        self.assertEqual(result["mode"], "OBJECT")
        self.assertEqual(result["selected"]["verts"], [0, 1])
        self.assertEqual(result["counts"]["verts"], 2)
        self.assertEqual(result["total"]["verts"], 8)

    def test_selection_query_needs_name(self):
        with self.assertRaises(CommandError) as caught:
            commands.cmd_query({"target": "object", "what": "selection"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_transform_defaults_to_selection(self):
        result = call("Box", "mesh", "transform", {"offset": [0, 0, 1]})
        self.assertEqual(result["moved"], 2)
        mesh = bpy.data.objects.get("Box").data
        self.assertAlmostEqual(mesh.vertices[0].co[2], 0.0)
        self.assertAlmostEqual(mesh.vertices[2].co[2], -1.0)

    def test_transform_without_selection_moves_all(self):
        call("Box", "mesh", "select", {"mode": "NONE"})
        result = call("Box", "mesh", "transform", {"offset": [0, 0, 1]})
        self.assertEqual(result["moved"], 8)


class EditSelectionDefaultTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        call("Box", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        bpy.context.view_layer.objects.active = bpy.data.objects.get("Box")
        bpy.ops.object.mode_set(mode="EDIT")

    def test_selection_query_in_edit_mode(self):
        call("Box", "mesh", "select", {"verts": [0, 1], "mode": "SET"})
        result = commands.cmd_query({"target": "object", "what": "selection", "name": "Box"})
        self.assertIn(result["mode"], ("EDIT", "EDIT_MESH"))
        self.assertEqual(result["selected"]["verts"], [0, 1])

    def test_delete_defaults_to_selected_verts(self):
        call("Box", "mesh", "select", {"verts": [0, 1], "mode": "SET"})
        result = call("Box", "mesh", "delete", {"kind": "VERT"})
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(result["after"]["verts"], 6)

    def test_transform_defaults_to_selected_in_edit_mode(self):
        call("Box", "mesh", "select", {"verts": [0, 1], "mode": "SET"})
        result = call("Box", "mesh", "transform", {"offset": [0, 0, 1]})
        self.assertEqual(result["moved"], 2)

    def test_rip_defaults_to_selected_edges(self):
        call("Box", "mesh", "select", {"edges": [0, 1], "mode": "SET"})
        result = call("Box", "mesh", "rip", {})
        self.assertEqual(result["edges"], 2)

    def test_spin_defaults_to_selected_faces(self):
        call("Box", "mesh", "select", {"faces": [0], "mode": "SET"})
        result = call("Box", "mesh", "spin", {"angle": 90, "steps": 2, "axis": "Z",
                                              "center": [0, 0, 0]})
        self.assertEqual(result["faces"], 1)


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def _box(self):
        call("Box", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})

    def _start_plan(self, review_every=5):
        call("", "workflow", "start", {"reference": "ref.png"})
        call("", "workflow", "measure", {"data": {"Box": [2, 2, 2]}})
        call("", "workflow", "plan", {"parts": [{"name": "Box", "approach": "cube"}],
                                      "review_every": review_every})

    def test_edit_blocked_before_plan(self):
        self._box()
        call("", "workflow", "start", {"reference": "ref.png"})
        with self.assertRaises(CommandError) as caught:
            run_edit("Box", "transform", "set", {"location": [1, 0, 0]})
        self.assertEqual(code(caught.exception), "E_GATE")
        call("", "workflow", "measure", {"data": {}})
        with self.assertRaises(CommandError) as caught:
            run_edit("Box", "transform", "set", {"location": [1, 0, 0]})
        self.assertEqual(code(caught.exception), "E_GATE")
        call("", "workflow", "plan", {"parts": [{"name": "Box"}], "review_every": 5})
        result = run_edit("Box", "transform", "set", {"location": [1, 0, 0]})
        self.assertEqual(result["after"]["location"], [1.0, 0.0, 0.0])

    def test_review_gate_resets_after_review(self):
        self._box()
        self._start_plan(review_every=2)
        run_edit("Box", "transform", "set", {"location": [1, 0, 0]})
        run_edit("Box", "transform", "set", {"location": [2, 0, 0]})
        with self.assertRaises(CommandError) as caught:
            run_edit("Box", "transform", "set", {"location": [3, 0, 0]})
        self.assertEqual(code(caught.exception), "E_GATE")
        result = call("", "workflow", "review", {"gaps": []})
        self.assertEqual(result["gaps"], 0)
        run_edit("Box", "transform", "set", {"location": [3, 0, 0]})
        state = call("", "workflow", "state", {})
        self.assertEqual(len(state["workflow"]["reviews"]), 1)

    def test_plan_validation(self):
        call("", "workflow", "start", {})
        call("", "workflow", "measure", {"data": {}})
        with self.assertRaises(CommandError) as caught:
            call("", "workflow", "plan", {"parts": []})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("", "workflow", "plan", {"parts": [{"name": "A"}, {"name": "A"}]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("", "workflow", "plan", {"parts": [{"name": "A"}], "review_every": 0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_check_required_before_finishing_focus(self):
        self._start_plan(review_every=10)
        run_edit("Box", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        with self.assertRaises(CommandError) as caught:
            commands.cmd_focus({"finish": True})
        self.assertEqual(code(caught.exception), "E_GATE")
        call("", "workflow", "check", {"passed": False})
        with self.assertRaises(CommandError) as caught:
            commands.cmd_focus({"finish": True})
        self.assertEqual(code(caught.exception), "E_GATE")
        with self.assertRaises(CommandError):
            call("", "workflow", "check", {"passed": True})
        criteria = {"checks": [{"kind": "location", "expected": [0, 0, 0]}]}
        self.assertTrue(call("", "workflow", "check", criteria)["passed"])
        run_edit("Box", "transform", "set", {"location": [1, 0, 0]})
        with self.assertRaises(CommandError):
            commands.cmd_focus({"finish": True})
        self.assertFalse(call("", "workflow", "check", criteria)["passed"])
        criteria["checks"][0]["expected"] = [1, 0, 0]
        self.assertTrue(call("", "workflow", "check", criteria)["passed"])
        result = commands.cmd_focus({"finish": True})
        self.assertEqual(result["finished"], "Box")

    def test_check_rejects_other_object_while_focused(self):
        self._start_plan(review_every=10)
        run_edit("Box", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        with self.assertRaises(CommandError) as caught:
            call("", "workflow", "check", {"object": "Other", "passed": True})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_state_and_reset(self):
        call("", "workflow", "start", {})
        state = call("", "workflow", "state", {})
        self.assertTrue(state["active"])
        self.assertEqual(state["workflow"]["phase"], "measure")
        call("", "workflow", "reset", {})
        state = call("", "workflow", "state", {})
        self.assertFalse(state["active"])
        self._box()
        run_edit("Box", "transform", "set", {"location": [1, 0, 0]})

    def test_exec_blocked_while_active(self):
        call("", "workflow", "start", {})
        bpy.context.preferences.addons["bkit"] = fake_bpy.FakeAddon("bkit")
        bpy.context.preferences.addons["bkit"].preferences.allow_exec = True
        with self.assertRaises(CommandError) as caught:
            commands.cmd_exec({"code": "result = 1"})
        self.assertEqual(code(caught.exception), "E_GATE")

    def test_txn_gate(self):
        self._box()
        self._start_plan(review_every=1)
        steps = [{"target": "Box", "domain": "transform", "verb": "set",
                  "props": {"location": [1, 0, 0]}}]
        commands.cmd_txn({"steps": steps})
        run_edit("Box", "transform", "set", {"location": [1, 0, 0]})
        with self.assertRaises(CommandError) as caught:
            commands.cmd_txn({"steps": steps})
        self.assertEqual(code(caught.exception), "E_GATE")


class EditStateSummaryTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def test_edit_returns_state_summary(self):
        result = run_edit("Box", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        state = result["state"]
        self.assertEqual(state["focus"], "Box")
        self.assertEqual(state["object"]["name"], "Box")
        self.assertEqual(state["object"]["verts"], 8)
        self.assertEqual(state["object"]["edges"], 12)
        self.assertEqual(state["object"]["faces"], 6)
        self.assertIsNone(state["workflow"])

    def test_state_reports_workflow_progress(self):
        run_edit("Box", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        call("", "workflow", "start", {})
        call("", "workflow", "measure", {"data": {}})
        call("", "workflow", "plan", {"parts": [{"name": "Box"}], "review_every": 5})
        result = run_edit("Box", "transform", "set", {"location": [1, 0, 0]})
        self.assertEqual(result["state"]["workflow"]["phase"], "model")
        self.assertEqual(result["state"]["workflow"]["edit_count"], 1)
        self.assertEqual(result["state"]["workflow"]["review_every"], 5)

    def test_state_reports_edit_selection_counts(self):
        run_edit("Box", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        bpy.context.view_layer.objects.active = bpy.data.objects.get("Box")
        bpy.ops.object.mode_set(mode="EDIT")
        call("Box", "mesh", "select", {"verts": [0, 1], "mode": "SET"})
        result = run_edit("Box", "mesh", "transform", {"offset": [0, 0, 1]})
        state = result["state"]
        self.assertIn(state["mode"], ("EDIT", "EDIT_MESH"))
        self.assertEqual(state["object"]["selected"]["verts"], 2)

    def test_txn_returns_state_summary(self):
        run_edit("Box", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})
        steps = [{"target": "Box", "domain": "transform", "verb": "set",
                  "props": {"location": [1, 0, 0]}}]
        result = commands.cmd_txn({"steps": steps, "dry_run": True})
        self.assertNotIn("state", result)


class ScalePolicyTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        call("Box", "object", "create", {"verts": CUBE_VERTS, "faces": CUBE_FACES})

    def test_transform_set_scale_warns_about_edit_mode_rule(self):
        result = call("Box", "transform", "set", {"scale": [2, 2, 2]})
        self.assertIn("warning", result)
        self.assertIn("mesh.scale", result["warning"])

    def test_mesh_scale_scales_vertices_and_keeps_object_scale(self):
        result = call("Box", "mesh", "scale", {"verts": [0, 1], "scale": [2, 2, 2]})
        self.assertEqual(result["moved"], 2)
        self.assertEqual(list(bpy.data.objects.get("Box").scale), [1.0, 1.0, 1.0])


class McpImageTest(unittest.TestCase):
    def test_structured_reply_keeps_transport_jobs_and_checks_separate(self):
        pending = {"id": "poll", "ok": False, "error": {"code": "E_PENDING", "state": "running", "request_id": "work"}}
        parsed = bkit_mcp._structured_result("bkit_result", pending, {})
        self.assertEqual(parsed["request"], {"id": "work", "state": "running"})
        self.assertEqual(parsed["next_call"]["arguments"], {"request_id": "work"})
        job = {"id": "render", "ok": True, "result": {"job_id": "job", "state": "running"}}
        parsed = bkit_mcp._structured_result("bkit_edit", job, {})
        self.assertEqual(parsed["request"]["state"], "completed")
        self.assertEqual(parsed["job"]["state"], "running")
        verify = {"id": "verify", "ok": True, "result": {"passed": False, "checks": []}}
        self.assertFalse(bkit_mcp._structured_result("bkit_verify", verify, {})["acceptance"]["passed"])

    def test_content_for_image_returns_native_block(self):
        response = {"ok": True, "result": {"viewport": True, "image": "AAAA", "bytes": 4}}
        content = bkit_mcp._content_for(response)
        self.assertEqual(len(content), 2)
        self.assertEqual(content[0]["type"], "text")
        text = json.loads(content[0]["text"])
        self.assertNotIn("image", text["result"])
        self.assertEqual(content[1], {"type": "image", "data": "AAAA",
                                     "mimeType": "image/png"})

    def test_content_without_image_is_text_only(self):
        response = {"ok": True, "result": {"objects": []}}
        content = bkit_mcp._content_for(response)
        self.assertEqual(len(content), 1)
        self.assertEqual(content[0]["type"], "text")


if __name__ == "__main__":
    unittest.main()









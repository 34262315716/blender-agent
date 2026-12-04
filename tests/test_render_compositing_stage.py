"""Tests for the render, compositing and stage domains.

These run against tests/fake_bpy.py.  The fake render operator writes a small
PNG-ish file so the domain plumbing (path handling, restore, file accounting)
is exercised without Blender.  Real GPU/engine behaviour is verified in Blender
itself by the scripts under tests/blender_*.py.
"""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_bpy

fake_bpy.install()

import bpy  # the fake
from bkit import domains
from bkit.protocol import CommandError


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class DomainCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        bpy.context.window = None
        self.tmpdir = tempfile.mkdtemp(prefix="bkit_render_test_")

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


class RenderDomainTest(DomainCase):
    def test_catalog_exposes_render_verbs(self):
        verbs = domains.catalog("render")["verbs"]
        self.assertEqual(sorted(verbs),
                         ["animation", "cancel", "set", "status", "still"])
        for key in ("engine", "resolution_x", "resolution_y", "samples",
                    "filepath", "film_transparent", "fps", "frame_start", "frame_end"):
            self.assertIn(key, verbs["set"])

    def test_set_applies_resolution_fps_and_format(self):
        result = call("", "render", "set", {
            "resolution_x": 256, "resolution_y": 128, "resolution_percentage": 50,
            "fps": 12, "film_transparent": True, "filepath": "//render/out",
        })
        render = bpy.context.scene.render
        self.assertEqual(render.resolution_x, 256)
        self.assertEqual(render.resolution_y, 128)
        self.assertEqual(render.resolution_percentage, 50)
        self.assertEqual(render.fps, 12)
        self.assertTrue(render.film_transparent)
        self.assertEqual(render.filepath, "//render/out")
        self.assertEqual(result["resolution"], [256, 128])
        self.assertEqual(result["fps"], 12)

    def test_set_engine_switches_samples_to_cycles(self):
        result = call("", "render", "set", {"engine": "CYCLES", "samples": 8})
        self.assertEqual(result["engine"], "CYCLES")
        self.assertEqual(bpy.context.scene.cycles.samples, 8)
        self.assertIn("samples:cycles", result["set"])

    def test_set_engine_accepts_eevee_alias(self):
        result = call("", "render", "set", {"engine": "EEVEE", "samples": 16})
        self.assertEqual(result["engine"], "BLENDER_EEVEE")
        self.assertEqual(bpy.context.scene.eevee.taa_render_samples, 16)
        self.assertIn("samples:eevee", result["set"])

    def test_set_rejects_unknown_engine(self):
        with self.assertRaises(CommandError) as caught:
            call("", "render", "set", {"engine": "RENDERMAN"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_set_frame_range_is_validated_before_writing(self):
        scene = bpy.context.scene
        self.assertEqual(scene.frame_end, 250)
        with self.assertRaises(CommandError) as caught:
            call("", "render", "set", {"frame_end": 0})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        self.assertEqual(scene.frame_end, 250)

    def test_set_frame_range_updates_scene(self):
        result = call("", "render", "set", {"frame_start": 2, "frame_end": 24})
        self.assertEqual(bpy.context.scene.frame_start, 2)
        self.assertEqual(bpy.context.scene.frame_end, 24)
        self.assertEqual(result["frame_range"], [2, 24])

    def test_still_renders_to_path_and_restores_filepath(self):
        scene = bpy.context.scene
        original = scene.render.filepath
        path = self.path("still.png")
        result = call("", "render", "still", {"path": path})
        self.assertEqual(result["rendered"], os.path.abspath(path))
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(result["bytes"], os.path.getsize(path))
        self.assertEqual(result["frame"], 1)
        self.assertGreaterEqual(result["seconds"], 0.0)
        self.assertEqual(scene.render.filepath, original)

    def test_still_with_frame_restores_current_frame(self):
        scene = bpy.context.scene
        path = self.path("frame.png")
        result = call("", "render", "still", {"path": path, "frame": 5})
        self.assertEqual(result["frame"], 5)
        self.assertEqual(scene.frame_current, 1)
        self.assertIn((5, 0.0), scene.frame_set_calls)

    def test_still_requires_an_absolute_path(self):
        with self.assertRaises(CommandError) as caught:
            call("", "render", "still", {"path": "relative.png"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError):
            call("", "render", "still", {})

    def test_animation_writes_every_frame(self):
        scene = bpy.context.scene
        path = self.path("anim.png")
        result = call("", "render", "animation",
                      {"path": path, "frame_start": 1, "frame_end": 3})
        self.assertEqual(result["frames"], 3)
        self.assertEqual(result["files"], 3)
        self.assertEqual(result["missing"], 0)
        for frame in (1, 2, 3):
            self.assertTrue(os.path.isfile(self.path(f"anim.png{frame:04d}.png")))
        self.assertEqual(result["pattern"], os.path.abspath(path) + "####.png")
        self.assertEqual((scene.frame_start, scene.frame_end), (1, 250))
        self.assertEqual(scene.render.filepath, "/tmp/untitled.png")

    def test_animation_rejects_inverted_range(self):
        with self.assertRaises(CommandError) as caught:
            call("", "render", "animation",
                 {"path": self.path("anim.png"), "frame_start": 9, "frame_end": 2})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_status_reports_render_state(self):
        call("", "render", "set", {"engine": "CYCLES", "samples": 4,
                                   "resolution_x": 64, "frame_start": 3, "frame_end": 9})
        status = call("", "render", "status")
        self.assertEqual(status["engine"], "CYCLES")
        self.assertEqual(status["resolution"], [64, 1080])
        self.assertEqual(status["samples"]["cycles"], 4)
        self.assertEqual(status["frame_range"], [3, 9])
        self.assertIn("file_format", status)
        self.assertFalse(status["rendering"])

    def test_cancel_invokes_the_operator(self):
        calls = bpy.ops.render.cancel.calls
        before = len(calls)
        result = call("", "render", "cancel")
        self.assertEqual(len(calls), before + 1)
        self.assertTrue(result["cancelled"])

    def test_cancel_degrades_when_the_operator_is_missing(self):
        operator = bpy.ops.render.cancel
        del bpy.ops.render.cancel
        try:
            result = call("", "render", "cancel")
        finally:
            bpy.ops.render.cancel = operator
        self.assertFalse(result["cancelled"])
        self.assertTrue(result["detail"])

    def test_render_verbs_can_target_a_named_scene(self):
        other = bpy.data.scenes.new("Scene2")
        other.render.resolution_x = 111
        result = call("Scene2", "render", "status")
        self.assertEqual(result["scene"], "Scene2")
        self.assertEqual(result["resolution"][0], 111)
        self.assertEqual(bpy.context.scene.render.resolution_x, 1920)

    def test_render_unknown_target_is_rejected(self):
        with self.assertRaises(CommandError) as caught:
            call("Nope", "render", "status")
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")


class StageDomainTest(DomainCase):
    def test_catalog_exposes_stage_verbs(self):
        verbs = domains.catalog("stage")["verbs"]
        self.assertEqual(sorted(verbs), ["activate", "frame", "gravity", "list", "units"])

    def test_units_apply_system_scale_and_length_unit(self):
        result = call("", "stage", "units",
                      {"system": "IMPERIAL", "scale_length": 0.0254,
                       "length_unit": "INCHES"})
        unit = bpy.context.scene.unit_settings
        self.assertEqual(unit.system, "IMPERIAL")
        self.assertAlmostEqual(unit.scale_length, 0.0254)
        self.assertEqual(unit.length_unit, "INCHES")
        self.assertEqual(result["unit_settings"]["system"], "IMPERIAL")
        self.assertEqual(result["set"], ["system", "scale_length", "length_unit"])

    def test_units_reject_bad_system(self):
        with self.assertRaises(CommandError) as caught:
            call("", "stage", "units", {"system": "SI"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_units_reject_length_unit_for_other_system(self):
        with self.assertRaises(CommandError) as caught:
            call("", "stage", "units", {"system": "METRIC", "length_unit": "FEET"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_units_reject_non_positive_scale(self):
        with self.assertRaises(CommandError):
            call("", "stage", "units", {"scale_length": 0})
        with self.assertRaises(CommandError):
            call("", "stage", "units", {"scale_length": -1.0})

    def test_gravity_is_stored_as_a_downward_vector(self):
        result = call("", "stage", "gravity", {"value": 9.81})
        gravity = bpy.context.scene.gravity
        self.assertEqual([float(item) for item in gravity], [0.0, 0.0, -9.81])
        self.assertAlmostEqual(result["magnitude"], 9.81)
        call("", "stage", "gravity", {"value": -1.62})
        self.assertEqual([float(item) for item in bpy.context.scene.gravity],
                         [0.0, 0.0, -1.62])

    def test_activate_switches_the_window_scene(self):
        bpy.data.scenes.new("Scene2")
        window = types.SimpleNamespace(scene=None)
        bpy.context.window = window
        result = call("", "stage", "activate", {"name": "Scene2"})
        self.assertIs(window.scene, bpy.data.scenes.get("Scene2"))
        self.assertEqual(result["activated"], "Scene2")
        self.assertEqual(result["previous"], "Scene")

    def test_activate_requires_a_window(self):
        bpy.data.scenes.new("Scene2")
        with self.assertRaises(CommandError) as caught:
            call("", "stage", "activate", {"name": "Scene2"})
        self.assertEqual(code(caught.exception), "E_FORBIDDEN")

    def test_activate_unknown_scene(self):
        with self.assertRaises(CommandError) as caught:
            call("", "stage", "activate", {"name": "Missing"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_list_counts_scenes_and_objects(self):
        fake_bpy.link_new_object("Cube")
        bpy.data.scenes.new("Scene2")
        result = call("", "stage", "list")
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["active"], "Scene")
        by_name = {item["name"]: item for item in result["scenes"]}
        self.assertEqual(by_name["Scene"]["objects"], 1)
        self.assertTrue(by_name["Scene"]["active"])
        self.assertFalse(by_name["Scene2"]["active"])
        self.assertEqual(by_name["Scene2"]["objects"], 0)

    def test_frame_sets_current_and_range(self):
        result = call("", "stage", "frame", {"current": 7, "start": 2, "end": 20})
        scene = bpy.context.scene
        self.assertEqual(scene.frame_current, 7)
        self.assertEqual(scene.frame_start, 2)
        self.assertEqual(scene.frame_end, 20)
        self.assertIn((7, 0.0), scene.frame_set_calls)
        self.assertEqual(result["frame_range"], [2, 20])
        self.assertEqual(result["set"], ["start", "end", "current"])

    def test_frame_rejects_inverted_range(self):
        with self.assertRaises(CommandError) as caught:
            call("", "stage", "frame", {"start": 10, "end": 5})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_units_can_target_another_scene(self):
        bpy.data.scenes.new("Scene2")
        call("Scene2", "stage", "units", {"system": "NONE"})
        self.assertEqual(bpy.data.scenes.get("Scene2").unit_settings.system, "NONE")
        self.assertEqual(bpy.context.scene.unit_settings.system, "METRIC")


class CompositingDomainTest(DomainCase):
    def test_catalog_exposes_compositing_verbs(self):
        verbs = domains.catalog("compositing")["verbs"]
        self.assertEqual(sorted(verbs),
                         ["create", "enable", "node_add", "node_link", "node_list",
                          "node_remove", "node_set", "preview"])

    def test_enable_toggles_use_nodes(self):
        result = call("", "compositing", "enable", {"enabled": True})
        self.assertTrue(bpy.context.scene.use_nodes)
        self.assertTrue(result["enabled"])
        self.assertFalse(result["has_group"])
        result = call("", "compositing", "enable", {"enabled": False})
        self.assertFalse(bpy.context.scene.use_nodes)

    def test_create_builds_a_minimal_graph(self):
        result = call("", "compositing", "create", {})
        scene = bpy.context.scene
        group = scene.compositing_node_group
        self.assertIsNotNone(group)
        self.assertEqual(group.name, "Compositing")
        self.assertEqual(group.type, "CompositorNodeTree")
        self.assertTrue(scene.use_nodes)
        self.assertEqual(sorted(node["name"] for node in result["nodes"]),
                         ["Group Output", "Render Layers"])
        self.assertEqual(result["links"], [{
            "from_node": "Render Layers", "from_socket": "Image",
            "to_node": "Group Output", "to_socket": "Image",
        }])
        self.assertEqual(group.interface.items_tree[0].name, "Image")
        self.assertEqual(group.interface.items_tree[0].in_out, "OUTPUT")

    def test_create_reuses_the_scene_group(self):
        first = call("", "compositing", "create", {})
        group = bpy.context.scene.compositing_node_group
        second = call("", "compositing", "create", {})
        self.assertTrue(second.get("reused"))
        self.assertIs(bpy.context.scene.compositing_node_group, group)
        self.assertEqual(first["created"], second["created"])

    def test_create_conflicts_with_an_unrelated_group_of_the_same_name(self):
        call("", "compositing", "create", {})
        bpy.data.node_groups.new("Other", "CompositorNodeTree")
        with self.assertRaises(CommandError) as caught:
            call("", "compositing", "create", {"name": "Other"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_create_replace_rebuilds_the_group(self):
        call("", "compositing", "create", {})
        old = bpy.context.scene.compositing_node_group
        result = call("", "compositing", "create", {"replace": True})
        new = bpy.context.scene.compositing_node_group
        self.assertIsNot(new, old)
        self.assertEqual(len(result["nodes"]), 2)

    def test_node_add_and_list(self):
        call("", "compositing", "create", {})
        added = call("", "compositing", "node_add",
                     {"type": "CompositorNodeViewer", "name": "Viewer",
                      "location": [1, 2, 3]})
        self.assertEqual(added["name"], "Viewer")
        self.assertEqual(added["location"], [1.0, 2.0])
        listed = call("", "compositing", "node_list")
        self.assertIn("Viewer", [node["name"] for node in listed["nodes"]])
        self.assertTrue(listed["enabled"])

    def test_node_link_can_locate_nodes_by_type(self):
        call("", "compositing", "create", {})
        result = call("", "compositing", "node_link", {
            "from_node_type": "CompositorNodeRLayers", "from_socket": "Image",
            "to_node": "Group Output", "to_socket": "Image",
        })
        self.assertEqual(result["linked"], ["Render Layers", "Image",
                                            "Group Output", "Image"])
        self.assertEqual(len(call("", "compositing", "node_list")["links"]), 2)

    def test_node_link_rejects_unknown_socket(self):
        call("", "compositing", "create", {})
        with self.assertRaises(CommandError) as caught:
            call("", "compositing", "node_link", {
                "from_node": "Render Layers", "from_socket": "Nope",
                "to_node": "Group Output", "to_socket": "Image",
            })
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_node_set_writes_socket_default_values(self):
        call("", "compositing", "create", {})
        result = call("", "compositing", "node_set",
                      {"name": "Group Output", "Image": [1.0, 0.0, 0.0, 1.0]})
        self.assertEqual(result["set"], ["Image"])
        socket = bpy.context.scene.compositing_node_group.nodes.get(
            "Group Output").inputs["Image"]
        self.assertEqual(socket.default_value, [1.0, 0.0, 0.0, 1.0])

    def test_node_set_rejects_unknown_property(self):
        call("", "compositing", "create", {})
        with self.assertRaises(CommandError) as caught:
            call("", "compositing", "node_set", {"name": "Group Output", "bogus": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_node_remove_drops_attached_links(self):
        call("", "compositing", "create", {})
        result = call("", "compositing", "node_remove", {"name": "Group Output"})
        self.assertEqual(result["removed"], "Group Output")
        self.assertEqual(result["links"], [])
        self.assertEqual([node["name"] for node in result["nodes"]], ["Render Layers"])

    def test_node_list_without_a_group_is_empty(self):
        result = call("", "compositing", "node_list")
        self.assertIsNone(result["group"])
        self.assertEqual(result["nodes"], [])
        self.assertEqual(result["links"], [])

    def test_verbs_require_a_group(self):
        for verb, props in (("node_add", {"type": "CompositorNodeViewer"}),
                            ("node_remove", {"name": "X"}),
                            ("preview", {"path": self.path("x.png")})):
            with self.assertRaises(CommandError) as caught:
                call("", "compositing", verb, props)
            self.assertEqual(code(caught.exception), "E_NOT_FOUND", verb)

    def test_preview_renders_and_restores_use_nodes(self):
        call("", "compositing", "create", {})
        call("", "compositing", "enable", {"enabled": False})
        path = self.path("preview.png")
        result = call("", "compositing", "preview", {"path": path})
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(result["group"], "Compositing")
        self.assertEqual(result["bytes"], os.path.getsize(path))
        self.assertFalse(bpy.context.scene.use_nodes)

    def test_compositing_works_on_a_named_scene(self):
        bpy.data.scenes.new("Scene2")
        call("Scene2", "compositing", "create", {})
        self.assertIsNotNone(bpy.data.scenes.get("Scene2").compositing_node_group)
        self.assertIsNone(bpy.context.scene.compositing_node_group)


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""VSE / grease pencil / UI / preferences tests against tests/fake_bpy."""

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
        self.tmpdir = tempfile.mkdtemp(prefix="bkit_vse_test_")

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

    def media(self, name="clip.mp4"):
        path = os.path.join(self.tmpdir, name)
        with open(path, "wb") as stream:
            stream.write(b"fake")
        return path


class VseTest(DomainTestCase):
    def setUp(self):
        super().setUp()
        call("", "vse", "create_editor")

    def test_editor_and_movie_strip(self):
        created = call("", "vse", "create_editor")
        self.assertEqual(created["api"], "strips")
        result = call("", "vse", "add_movie",
                      {"path": self.media(), "channel": 2, "frame_start": 5, "name": "Clip"})
        self.assertEqual(result["created"], "Clip")
        strip = result["strip"]
        self.assertEqual(strip["type"], "MOVIE")
        self.assertEqual(strip["channel"], 2)
        self.assertEqual(strip["frame_start"], 5)
        self.assertEqual(strip["frame_final_end"], 29)
        listing = call("", "vse", "list")
        self.assertEqual([item["name"] for item in listing["strips"]], ["Clip"])

    def test_effect_uses_length(self):
        result = call("", "vse", "add_effect",
                      {"type": "COLOR", "channel": 3, "frame_start": 1, "length": 10,
                       "name": "Backdrop"})
        self.assertEqual(result["strip"]["type"], "COLOR")
        self.assertEqual(result["strip"]["frame_final_end"], 11)
        self.assertIn("note", result)

    def test_set_maps_opacity_and_rejects_unknown(self):
        call("", "vse", "add_movie", {"path": self.media(), "name": "Clip"})
        result = call("Clip", "vse", "set", {"name": "Clip", "channel": 4, "opacity": 0.5})
        self.assertEqual(result["set"], ["channel", "blend_alpha"])
        self.assertIn("opacity -> blend_alpha", result["normalized"])
        strip = bpy.context.scene.sequence_editor.strips[0]
        self.assertAlmostEqual(strip.blend_alpha, 0.5)
        with self.assertRaises(CommandError) as caught:
            call("Clip", "vse", "set", {"name": "Clip", "nonsense": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_trim_reports_clamping(self):
        call("", "vse", "add_movie", {"path": self.media(), "name": "Clip"})
        exact = call("Clip", "vse", "trim",
                     {"name": "Clip", "frame_start": 2, "frame_end": 10})
        self.assertFalse(exact["clamped"])
        self.assertEqual(exact["after"]["frame_final_start"], 2)
        self.assertEqual(exact["after"]["frame_final_end"], 11)
        clamped = call("Clip", "vse", "trim", {"name": "Clip", "frame_end": 500})
        self.assertTrue(clamped["clamped"])
        self.assertLess(clamped["after"]["frame_final_end"], 500)

    def test_split_needs_a_window(self):
        call("", "vse", "add_movie", {"path": self.media(), "name": "Clip"})
        with self.assertRaises(CommandError) as caught:
            call("Clip", "vse", "split", {"name": "Clip", "frame": 5})
        self.assertEqual(code(caught.exception), "E_FORBIDDEN")
        self.assertIn("no window", str(caught.exception))

    def test_split_in_gui_calls_the_operator(self):
        call("", "vse", "add_movie", {"path": self.media(), "name": "Clip"})
        fake_bpy.enable_window()
        result = call("Clip", "vse", "split", {"name": "Clip", "frame": 5})
        self.assertEqual(result["frame"], 5)
        self.assertEqual(bpy.ops.sequencer.split.calls[-1],
                         {"frame": 5, "type": "SOFT"})

    def test_remove(self):
        call("", "vse", "add_movie", {"path": self.media(), "name": "Clip"})
        self.assertEqual(call("Clip", "vse", "remove", {"name": "Clip"})["removed"], "Clip")
        self.assertEqual(len(bpy.context.scene.sequence_editor.strips), 0)
        with self.assertRaises(CommandError) as caught:
            call("Clip", "vse", "remove", {"name": "Clip"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_set_render(self):
        result = call("", "vse", "set_render",
                      {"resolution_x": 320, "fps": 12, "frame_end": 48})
        self.assertEqual(sorted(result["set"]), ["fps", "frame_end", "resolution_x"])
        self.assertEqual(bpy.context.scene.render.resolution_x, 320)
        self.assertEqual(bpy.context.scene.render.fps, 12)
        self.assertEqual(bpy.context.scene.frame_end, 48)
        with self.assertRaises(CommandError):
            call("", "vse", "set_render", {"filepath": "relative/out.mp4"})

    def test_missing_media_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("", "vse", "add_movie", {"path": os.path.join(self.tmpdir, "nope.mp4")})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_legacy_sequences_attribute_still_works(self):
        bpy.context.scene.sequence_editor = fake_bpy.FakeSequenceEditorLegacy()
        listing = call("", "vse", "list")
        self.assertEqual(listing["api"], "sequences")
        result = call("", "vse", "add_sound", {"path": self.media("a.wav"), "name": "Snd"})
        self.assertEqual(result["strip"]["type"], "SOUND")


class GreasePencilTest(DomainTestCase):
    def test_create_datablock_and_object(self):
        result = call("Ink", "grease_pencil", "create", {"location": [0, 0, 1]})
        self.assertEqual(result["type"], "GREASEPENCIL")
        self.assertEqual(result["collection"], "grease_pencils")
        obj = bpy.data.objects.get("Ink")
        self.assertEqual(obj.type, "GREASEPENCIL")
        self.assertEqual(list(obj.location), [0.0, 0.0, 1.0])
        self.assertIn("Ink", [item.name for item in bpy.context.scene.collection.objects])
        with self.assertRaises(CommandError) as caught:
            call("Ink", "grease_pencil", "create", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_add_layer_and_frame(self):
        call("Ink", "grease_pencil", "create", {})
        layer = call("Ink", "grease_pencil", "add_layer", {"name": "Lines", "opacity": 0.4})
        self.assertEqual(layer["layer"], "Lines")
        self.assertAlmostEqual(layer["opacity"], 0.4)
        with self.assertRaises(CommandError) as caught:
            call("Ink", "grease_pencil", "add_layer", {"name": "Lines"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        frame = call("Ink", "grease_pencil", "add_frame", {"layer": "Lines", "frame": 3})
        self.assertEqual(frame["frame"], 3)
        self.assertTrue(frame["has_drawing"])
        with self.assertRaises(CommandError) as caught:
            call("Ink", "grease_pencil", "add_frame", {"layer": "Ghost", "frame": 1})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_set_stroke_writes_points(self):
        call("Ink", "grease_pencil", "create", {})
        call("Ink", "grease_pencil", "add_layer", {"name": "Lines"})
        call("Ink", "grease_pencil", "add_frame", {"layer": "Lines", "frame": 1})
        result = call("Ink", "grease_pencil", "set_stroke",
                      {"layer": "Lines", "frame": 1,
                       "points": [[0, 0, 0], [1, 0, 0]], "radius": 0.05,
                       "color": [1, 0, 0, 1]})
        self.assertEqual(result["points"], 2)
        self.assertEqual(result["stroke"], 0)
        self.assertFalse(result["frame_created"])
        drawing = bpy.data.objects.get("Ink").data.layers[0].frames[0].drawing
        self.assertEqual(len(drawing.strokes), 1)
        stroke = drawing.strokes[0]
        self.assertEqual(list(stroke.points[0].position), [0.0, 0.0, 0.0])
        self.assertEqual(list(stroke.points[1].position), [1.0, 0.0, 0.0])
        self.assertAlmostEqual(stroke.points[0].radius, 0.05)
        self.assertEqual(list(stroke.points[0].vertex_color), [1.0, 0.0, 0.0, 1.0])

    def test_set_stroke_creates_a_missing_frame(self):
        call("Ink", "grease_pencil", "create", {})
        call("Ink", "grease_pencil", "add_layer", {"name": "Lines"})
        result = call("Ink", "grease_pencil", "set_stroke",
                      {"layer": "Lines", "frame": 7, "points": [0, 0, 0, 1, 1, 1],
                       "radius": 0.02})
        self.assertTrue(result["frame_created"])
        self.assertEqual(bpy.data.objects.get("Ink").data.layers[0].frames[0].frame_number, 7)

    def test_set_stroke_validation(self):
        call("Ink", "grease_pencil", "create", {})
        call("Ink", "grease_pencil", "add_layer", {"name": "Lines"})
        with self.assertRaises(CommandError) as caught:
            call("Ink", "grease_pencil", "set_stroke",
                 {"layer": "Lines", "frame": 1, "points": []})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError):
            call("Ink", "grease_pencil", "set_stroke",
                 {"layer": "Lines", "frame": 1, "points": [[0, 0, 0]], "color": [1, 0]})

    def test_list_counts_strokes(self):
        call("Ink", "grease_pencil", "create", {})
        call("Ink", "grease_pencil", "add_layer", {"name": "Lines"})
        for index in range(2):
            call("Ink", "grease_pencil", "set_stroke",
                 {"layer": "Lines", "frame": 1, "points": [[index, 0, 0], [index, 1, 0]]})
        listing = call("Ink", "grease_pencil", "list", {})
        self.assertEqual(listing["layers"][0]["name"], "Lines")
        self.assertEqual(listing["layers"][0]["frames"][0]["strokes"], 2)

    def test_to_mesh_through_data_api(self):
        call("Ink", "grease_pencil", "create", {})
        call("Ink", "grease_pencil", "add_layer", {"name": "Lines"})
        call("Ink", "grease_pencil", "set_stroke",
             {"layer": "Lines", "frame": 1, "points": [[0, 0, 0], [1, 0, 0], [2, 0, 0]]})
        result = call("Ink", "grease_pencil", "to_mesh", {})
        self.assertEqual(result["method"], "data.new_from_object")
        self.assertEqual(result["verts"], 3)
        self.assertIsNotNone(bpy.data.objects.get(result["created"]))

    def test_grease_pencils_v3_is_preferred_when_present(self):
        collection = fake_bpy.FakeNamedList(fake_bpy.FakeGreasePencil)
        bpy.data.grease_pencils_v3 = collection
        try:
            result = call("Old", "grease_pencil", "create", {})
            self.assertEqual(result["collection"], "grease_pencils_v3")
            self.assertIsNotNone(collection.get("Old"))
        finally:
            del bpy.data.grease_pencils_v3


class UiTest(DomainTestCase):
    def test_no_window_is_forbidden(self):
        for verb, props in (("list_areas", {}),
                            ("screenshot", {"path": os.path.join(self.tmpdir, "s.png")}),
                            ("shading", {"type": "SOLID"}),
                            ("workspace", {"name": "Layout"}),
                            ("jump_to_object", {"object": "Cube"})):
            with self.assertRaises(CommandError) as caught:
                call("", "ui", verb, props)
            self.assertEqual(code(caught.exception), "E_FORBIDDEN", verb)
            self.assertIn("no window", str(caught.exception), verb)

    def test_window_without_areas_is_forbidden(self):
        fake_bpy.enable_window(screen=fake_bpy.FakeScreen())
        bpy.context.window.screen.areas = []
        with self.assertRaises(CommandError) as caught:
            call("", "ui", "list_areas")
        self.assertEqual(code(caught.exception), "E_FORBIDDEN")
        self.assertIn("no areas", str(caught.exception))

    def test_list_areas(self):
        fake_bpy.enable_window()
        result = call("", "ui", "list_areas")
        types = [area["type"] for area in result["areas"]]
        self.assertEqual(types, ["VIEW_3D", "OUTLINER", "SEQUENCE_EDITOR"])
        self.assertEqual(result["areas"][0]["width"], 400)

    def test_area_type_and_shading(self):
        fake_bpy.enable_window()
        switched = call("", "ui", "area_type", {"area": "OUTLINER", "type": "CONSOLE"})
        self.assertEqual(switched["applied_via"], "type")
        self.assertEqual(switched["area"], "CONSOLE")
        shading = call("", "ui", "shading", {"type": "material"})
        self.assertEqual(shading["type"], "MATERIAL")
        self.assertEqual(shading["previous"], "SOLID")
        with self.assertRaises(CommandError) as caught:
            call("", "ui", "shading", {"type": "TOON"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_workspace_switching(self):
        fake_bpy.enable_window()
        bpy.data.workspaces.new("Modeling")
        result = call("", "ui", "workspace", {"name": "Modeling"})
        self.assertEqual(result["workspace"], "Modeling")
        self.assertEqual(bpy.context.window.workspace.name, "Modeling")
        with self.assertRaises(CommandError) as caught:
            call("", "ui", "workspace", {"name": "Missing"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_jump_to_object(self):
        fake_bpy.enable_window()
        item = fake_bpy.link_new_object("Cube")
        item.location = [1.0, 2.0, 3.0]
        result = call("", "ui", "jump_to_object", {"object": "Cube"})
        self.assertEqual(result["view_location"], [1.0, 2.0, 3.0])
        self.assertAlmostEqual(result["view_distance"], 3.5)
        self.assertTrue(result["selected"])
        self.assertIs(bpy.context.view_layer.objects.active, item)
        with self.assertRaises(CommandError) as caught:
            call("", "ui", "jump_to_object", {"object": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_screenshot_writes_a_file(self):
        fake_bpy.enable_window()
        target = os.path.join(self.tmpdir, "view.png")
        result = call("", "ui", "screenshot", {"area": "VIEW_3D", "path": target})
        self.assertTrue(os.path.exists(target))
        self.assertGreater(result["bytes"], 0)
        self.assertEqual(result["area"], "VIEW_3D")
        with self.assertRaises(CommandError) as caught:
            call("", "ui", "screenshot", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class PreferencesTest(DomainTestCase):
    def add_addon(self, module, version=(2, 1, 0)):
        bpy.context.preferences.addons[module] = fake_bpy.FakeAddon(module, version=version)
        return bpy.context.preferences.addons[module]

    def test_list_addons(self):
        self.add_addon("mod_b")
        self.add_addon("mod_a", version=(1, 2, 3))
        result = call("", "preferences", "list_addons")
        modules = [item["module"] for item in result["addons"]]
        self.assertEqual(modules, ["mod_a", "mod_b"])
        self.assertEqual(result["addons"][0]["version"], "1.2.3")
        self.assertEqual(result["count"], 2)

    def test_addon_enable_does_not_save_by_default(self):
        result = call("", "preferences", "addon_enable", {"module": "new_addon"})
        self.assertTrue(result["enabled"])
        self.assertFalse(result["saved"])
        self.assertTrue(result["needs_save"])
        self.assertEqual(bpy.ops.save_userpref_calls, 0)
        self.assertIn("new_addon", bpy.context.preferences.addons)

    def test_addon_enable_with_save_writes_preferences(self):
        result = call("", "preferences", "addon_enable",
                      {"module": "new_addon", "save": True})
        self.assertTrue(result["saved"])
        self.assertEqual(bpy.ops.save_userpref_calls, 1)

    def test_addon_disable(self):
        self.add_addon("other")
        result = call("", "preferences", "addon_disable", {"module": "other"})
        self.assertFalse(result["enabled"])
        self.assertNotIn("other", bpy.context.preferences.addons)

    def test_disable_bridge_is_forbidden(self):
        with self.assertRaises(CommandError) as caught:
            call("", "preferences", "addon_disable", {"module": "bkit"})
        self.assertEqual(code(caught.exception), "E_FORBIDDEN")
        self.assertIn("bridge", str(caught.exception))

    def test_get_and_set_typed_values(self):
        self.assertEqual(call("", "preferences", "get", {"path": "view.ui_scale"})["value"], 1.0)
        result = call("", "preferences", "set",
                      {"path": "view.ui_scale", "value": 1.25})
        self.assertEqual(result["after"], 1.25)
        self.assertAlmostEqual(bpy.context.preferences.view.ui_scale, 1.25)
        with self.assertRaises(CommandError) as caught:
            call("", "preferences", "set", {"path": "view.ui_scale", "value": "big"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("", "preferences", "get", {"path": "view.ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_addon_preferences_path(self):
        self.add_addon("bkit")
        result = call("", "preferences", "set",
                      {"path": "addons.bkit.exec_allowed", "value": True})
        self.assertIs(result["after"], True)
        self.assertIs(bpy.context.preferences.addons["bkit"].preferences.exec_allowed, True)
        with self.assertRaises(CommandError) as caught:
            call("", "preferences", "get", {"path": "addons.ghost.exec_allowed"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_theme_list_and_apply(self):
        listing = call("", "preferences", "theme", {})
        self.assertEqual(listing["themes"], ["Default", "Dark"])
        result = call("", "preferences", "theme", {"preset": "Dark"})
        self.assertEqual(result["applied"], "Dark")
        self.assertGreaterEqual(result["properties"], 1)
        active = bpy.context.preferences.themes[0]
        self.assertEqual(active.name, "Default")
        self.assertEqual(active.selection, [0.2, 0.2, 0.4, 1.0])
        with self.assertRaises(CommandError) as caught:
            call("", "preferences", "theme", {"preset": "Ghost"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")


class CatalogTest(DomainTestCase):
    def test_domains_are_listed(self):
        names = [entry["name"] for entry in domains.catalog()["domains"]]
        for expected in ("vse", "grease_pencil", "ui", "preferences"):
            self.assertIn(expected, names)

    def test_verb_schemas(self):
        self.assertIn("add_effect", domains.catalog("vse")["verbs"])
        self.assertIn("set_stroke", domains.catalog("grease_pencil")["verbs"])
        self.assertIn("screenshot", domains.catalog("ui")["verbs"])
        self.assertIn("addon_enable", domains.catalog("preferences")["verbs"])

    def test_dry_run_validates_vse_and_gp(self):
        result = commands.cmd_txn({"steps": [
            {"target": "", "domain": "vse", "verb": "add_effect",
             "props": {"type": "COLOR", "length": 10}},
            {"target": "Ink", "domain": "grease_pencil", "verb": "create",
             "props": {}},
        ]})
        self.assertTrue(result["dry_run"])
        with self.assertRaises(CommandError):
            commands.cmd_txn({"steps": [
                {"target": "Ink", "domain": "grease_pencil", "verb": "set_stroke",
                 "props": {"layer": "L", "frame": 1, "points": []}},
            ]})


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Unit tests for addon/bkit/plan.py; no Blender needed."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tests"))

# bkit/__init__.py imports bpy at module level; plan.py itself never touches
# Blender, so the fake is only needed to make the package importable.
import fake_bpy  # noqa: E402

fake_bpy.install()

from bkit import plan  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def code(exc):
    return getattr(exc, "code", None)


class MeshPayloadTest(unittest.TestCase):
    def test_nested_verts_and_faces(self):
        verts, edges, faces = plan.parse_mesh({
            "verts": [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]],
            "faces": [[0, 1, 2, 3]],
        })
        self.assertEqual(len(verts), 4)
        self.assertEqual(verts[2], [1.0, 1.0, 0.0])
        self.assertEqual(faces, [[0, 1, 2, 3]])
        self.assertEqual(edges, [])

    def test_flat_verts(self):
        verts, _edges, _faces = plan.parse_mesh({"verts": [0, 0, 0, 1, 0, 0, 0, 1, 0]})
        self.assertEqual(verts, [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])

    def test_no_verts_returns_none(self):
        self.assertIsNone(plan.parse_mesh({"shape": "cube"}))

    def test_faces_need_verts(self):
        with self.assertRaises(CommandError) as caught:
            plan.parse_mesh({"faces": [[0, 1, 2]]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_explicit_edges(self):
        _verts, edges, faces = plan.parse_mesh({
            "verts": [[0, 0, 0], [1, 0, 0]],
            "edges": [[0, 1]],
        })
        self.assertEqual(edges, [[0, 1]])
        self.assertEqual(faces, [])

    def test_rejects_out_of_range_face(self):
        with self.assertRaises(CommandError) as caught:
            plan.parse_mesh({"verts": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "faces": [[0, 1, 9]]})
        self.assertIn("outside", str(caught.exception))

    def test_rejects_short_face(self):
        with self.assertRaises(CommandError):
            plan.parse_mesh({"verts": [[0, 0, 0], [1, 0, 0]], "faces": [[0, 1]]})

    def test_rejects_repeated_vertex(self):
        with self.assertRaises(CommandError):
            plan.parse_mesh({"verts": [[0, 0, 0], [1, 0, 0]], "faces": [[0, 1, 1]]})

    def test_rejects_non_finite(self):
        with self.assertRaises(CommandError) as caught:
            plan.parse_mesh({"verts": [[0, 0, float("nan")]]})
        self.assertIn("finite", str(caught.exception))

    def test_rejects_short_flat(self):
        with self.assertRaises(CommandError):
            plan.parse_mesh({"verts": [0, 0, 0, 1]})

    def test_rejects_too_many_verts(self):
        with self.assertRaises(CommandError) as caught:
            plan.parse_mesh({"verts": [[0, 0, 0]] * (plan.MAX_MESH_VERTS + 1)})
        self.assertIn("at most", str(caught.exception))

    def test_rejects_self_edge(self):
        with self.assertRaises(CommandError):
            plan.parse_mesh({"verts": [[0, 0, 0], [1, 0, 0]], "edges": [[1, 1]]})


class SelectionTest(unittest.TestCase):
    def test_none_means_everything(self):
        self.assertIsNone(plan.index_selection(None, 5, "faces"))

    def test_dedupes_and_keeps_order(self):
        self.assertEqual(plan.index_selection([2, 0, 2], 4, "faces"), [2, 0])

    def test_out_of_range(self):
        with self.assertRaises(CommandError) as caught:
            plan.index_selection([4], 4, "faces")
        self.assertIn("outside", str(caught.exception))

    def test_empty_selection_is_an_error(self):
        with self.assertRaises(CommandError):
            plan.index_selection([], 4, "faces")

    def test_bool_is_not_an_index(self):
        with self.assertRaises(CommandError):
            plan.index_selection([True], 4, "faces")


class RefResolutionTest(unittest.TestCase):
    def test_resolves_names(self):
        store = {"Cutter": object()}
        props, report = plan.resolve_refs({"object": "Cutter", "operation": "DIFFERENCE"},
                                          {"object": plan.REF_OBJECT},
                                          lambda kind, name, where: store[name],
                                          owner="modifier")
        self.assertIs(props["object"], store["Cutter"])
        self.assertEqual(props["operation"], "DIFFERENCE")
        self.assertEqual(report, [{"prop": "object", "kind": "object", "name": "Cutter"}])

    def test_missing_name_raises_not_found(self):
        def lookup(kind, name, where):
            raise CommandError("E_NOT_FOUND", where + ": no object named " + repr(name))
        with self.assertRaises(CommandError) as caught:
            plan.resolve_refs({"object": "Nope"}, {"object": plan.REF_OBJECT}, lookup,
                              owner="modifier X")
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")
        self.assertIn("modifier X.object", str(caught.exception))

    def test_datablock_passes_through(self):
        sentinel = object()
        props, report = plan.resolve_refs({"object": sentinel}, {"object": plan.REF_OBJECT},
                                          lambda *args: self.fail("lookup called"),
                                          owner="modifier")
        self.assertIs(props["object"], sentinel)
        self.assertEqual(report, [])

    def test_blank_name_is_bad_args(self):
        with self.assertRaises(CommandError) as caught:
            plan.resolve_refs({"object": "  "}, {"object": plan.REF_OBJECT},
                              lambda *args: None, owner="modifier")
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class ModifierPropsTest(unittest.TestCase):
    def test_bevel_rejects_string_width(self):
        with self.assertRaises(CommandError) as caught:
            plan.modifier_props("BEVEL", {"width": "0.01"})
        self.assertIn("width", str(caught.exception))

    def test_bevel_accepts_numbers(self):
        props, _notes = plan.modifier_props("BEVEL", {"width": 0.002, "segments": 3.0})
        self.assertEqual(props["width"], 0.002)
        self.assertEqual(props["segments"], 3)
        self.assertIsInstance(props["segments"], int)

    def test_bevel_rejects_zero_segments(self):
        with self.assertRaises(CommandError) as caught:
            plan.modifier_props("BEVEL", {"segments": 0})
        self.assertIn("segments", str(caught.exception))

    def test_bevel_rejects_negative_width(self):
        with self.assertRaises(CommandError):
            plan.modifier_props("BEVEL", {"width": -1.0})

    def test_bevel_rejects_text(self):
        with self.assertRaises(CommandError):
            plan.modifier_props("BEVEL", {"width": "wide"})

    def test_array_count(self):
        props, _notes = plan.modifier_props("ARRAY", {"count": 5})
        self.assertEqual(props["count"], 5)
        with self.assertRaises(CommandError):
            plan.modifier_props("ARRAY", {"count": 0})

    def test_array_alias_relative_offset(self):
        props, notes = plan.modifier_props("ARRAY", {"relative_offset": [2, 0, 0]})
        self.assertEqual(props["relative_offset_factor"], [2.0, 0.0, 0.0])
        self.assertTrue(props["use_relative_offset"])
        self.assertIn("relative_offset", notes[0])

    def test_array_alias_constant_offset_enables_flag(self):
        props, _notes = plan.modifier_props("ARRAY", {"constant_offset": [0, 0, 1]})
        self.assertEqual(props["constant_offset_displace"], [0.0, 0.0, 1.0])
        self.assertTrue(props["use_constant_offset"])

    def test_array_rejects_both_spellings(self):
        with self.assertRaises(CommandError):
            plan.modifier_props("ARRAY", {"relative_offset": [1, 0, 0],
                                          "relative_offset_factor": [1, 0, 0]})

    def test_unknown_modifier_is_untouched(self):
        props, notes = plan.modifier_props("SUBSURF", {"quality": 3})
        self.assertEqual(props["quality"], 3)
        self.assertEqual(notes, [])


class MaterialPropsTest(unittest.TestCase):
    def test_ranges(self):
        self.assertEqual(plan.material_params({"metallic": 1, "roughness": 0.25}),
                         {"metallic": 1.0, "roughness": 0.25})
        with self.assertRaises(CommandError):
            plan.material_params({"roughness": 2.0})
        with self.assertRaises(CommandError):
            plan.material_params({"alpha": -0.5})

    def test_ignores_other_props(self):
        self.assertEqual(plan.material_params({"color": [1, 0, 0]}), {})


class ObjectNamesTest(unittest.TestCase):
    def test_single(self):
        self.assertEqual(plan.object_names({"object": "A"}), ["A"])

    def test_plural_and_dedupe(self):
        self.assertEqual(plan.object_names({"objects": ["A", "B", "A"]}), ["A", "B"])

    def test_both_sources_merge(self):
        self.assertEqual(plan.object_names({"object": "A", "objects": ["B"]}), ["A", "B"])

    def test_empty_is_an_error(self):
        with self.assertRaises(CommandError):
            plan.object_names({})

    def test_non_string_entry(self):
        with self.assertRaises(CommandError):
            plan.object_names({"objects": ["A", 3]})


class ImportAxisTest(unittest.TestCase):
    def test_obj_negative_axis_spelling(self):
        kwargs = plan.import_axis_kwargs("obj", {"axis_forward": "-Z", "axis_up": "Y"})
        self.assertEqual(kwargs, {"forward_axis": "NEGATIVE_Z", "up_axis": "Y"})

    def test_obj_accepts_importer_spelling(self):
        kwargs = plan.import_axis_kwargs("obj", {"axis_forward": "NEGATIVE_Y", "axis_up": "Z"})
        self.assertEqual(kwargs, {"forward_axis": "NEGATIVE_Y", "up_axis": "Z"})

    def test_fbx_spelling(self):
        kwargs = plan.import_axis_kwargs("fbx", {"axis_forward": "-Z", "axis_up": "Y"})
        self.assertEqual(kwargs, {"axis_forward": "-Z", "axis_up": "Y"})

    def test_no_axis_no_kwargs(self):
        self.assertEqual(plan.import_axis_kwargs("obj", {"path": "x.obj"}), {})

    def test_gltf_rejects_axis(self):
        with self.assertRaises(CommandError) as caught:
            plan.import_axis_kwargs("gltf", {"axis_forward": "-Z"})
        self.assertIn("gltf", str(caught.exception))

    def test_same_axis_is_rejected(self):
        with self.assertRaises(CommandError) as caught:
            plan.import_axis_kwargs("obj", {"axis_forward": "Z", "axis_up": "Z"})
        self.assertIn("different", str(caught.exception))

    def test_garbage_axis(self):
        with self.assertRaises(CommandError):
            plan.import_axis_kwargs("obj", {"axis_forward": "diagonal"})


class FileRulesTest(unittest.TestCase):
    def test_absolute_path_accepts_absolute(self):
        target = os.path.join(tempfile.gettempdir(), "a.blend")
        self.assertEqual(plan.absolute_path(target), os.path.abspath(target))

    def test_absolute_path_rejects_relative(self):
        with self.assertRaises(CommandError):
            plan.absolute_path("relative/a.blend")

    def test_absolute_path_rejects_empty(self):
        with self.assertRaises(CommandError):
            plan.absolute_path("  ")

    def test_dirty_file_needs_discard_flag(self):
        with self.assertRaises(CommandError) as caught:
            plan.require_discard_unsaved(True, None)
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        plan.require_discard_unsaved(True, True)
        plan.require_discard_unsaved(False, None)


class VseRulesTest(unittest.TestCase):
    def test_channel_range(self):
        self.assertEqual(plan.vse_channel(1), 1)
        self.assertEqual(plan.vse_channel(128), 128)
        for bad in (0, 129, True, "1", 1.5):
            with self.assertRaises(CommandError):
                plan.vse_channel(bad)

    def test_frames_may_be_negative(self):
        self.assertEqual(plan.vse_frame(-5), -5)
        with self.assertRaises(CommandError):
            plan.vse_frame("ten")

    def test_length_is_positive(self):
        self.assertEqual(plan.vse_length(1), 1)
        with self.assertRaises(CommandError):
            plan.vse_length(0)

    def test_trim_needs_a_bound(self):
        with self.assertRaises(CommandError):
            plan.vse_trim({})
        self.assertEqual(plan.vse_trim({"frame_start": 2}), (2, None))
        self.assertEqual(plan.vse_trim({"frame_end": 9}), (None, 9))

    def test_trim_rejects_empty_range(self):
        with self.assertRaises(CommandError) as caught:
            plan.vse_trim({"frame_start": 10, "frame_end": 10})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class GreasePencilRulesTest(unittest.TestCase):
    def test_nested_points(self):
        self.assertEqual(plan.gp_points([[0, 0, 0], [1, 2, 3]]),
                         [[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]])

    def test_flat_points(self):
        self.assertEqual(plan.gp_points([0, 0, 0, 1, 1, 1]),
                         [[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]])

    def test_flat_points_need_multiples_of_three(self):
        with self.assertRaises(CommandError):
            plan.gp_points([0, 0, 0, 1])

    def test_point_shape(self):
        with self.assertRaises(CommandError):
            plan.gp_points([[0, 0, 0], [1, 1]])

    def test_point_count_cap(self):
        too_many = [[0.0, 0.0, 0.0]] * (plan.MAX_GP_POINTS + 1)
        with self.assertRaises(CommandError) as caught:
            plan.gp_points(too_many)
        self.assertIn("at most", str(caught.exception))

    def test_non_finite_points(self):
        with self.assertRaises(CommandError):
            plan.gp_points([[0, 0, float("nan")]])

    def test_radius_and_opacity_ranges(self):
        self.assertEqual(plan.gp_radius(0.02), 0.02)
        with self.assertRaises(CommandError):
            plan.gp_radius(-1)
        self.assertEqual(plan.gp_opacity(0.5), 0.5)
        with self.assertRaises(CommandError):
            plan.gp_opacity(1.5)

    def test_color(self):
        self.assertEqual(plan.gp_color([1, 0.5, 0, 1]), [1.0, 0.5, 0.0, 1.0])
        with self.assertRaises(CommandError):
            plan.gp_color([1, 0, 0])
        with self.assertRaises(CommandError):
            plan.gp_color([2, 0, 0, 1])


class PreferencesRulesTest(unittest.TestCase):
    def test_dotted_path(self):
        self.assertEqual(plan.dotted_path("view.ui_scale"), ["view", "ui_scale"])
        self.assertEqual(plan.dotted_path(" addons.bkit.exec_allowed "),
                         ["addons", "bkit", "exec_allowed"])

    def test_bad_paths(self):
        for bad in ("", "view..ui_scale", ".view", "a.b.c.d.e.f.g.h.i"):
            with self.assertRaises(CommandError):
                plan.dotted_path(bad)

    def test_coerce_scalars(self):
        self.assertIs(plan.coerce_like(True, False), False)
        self.assertEqual(plan.coerce_like(1, 4), 4)
        self.assertEqual(plan.coerce_like(1.0, 2), 2.0)
        self.assertEqual(plan.coerce_like("a", "b"), "b")

    def test_coerce_rejects_wrong_types(self):
        for current, value in ((True, "yes"), (1, 1.5), (1.0, "1.0"), ("a", 1)):
            with self.assertRaises(CommandError):
                plan.coerce_like(current, value)

    def test_coerce_sequences(self):
        self.assertEqual(plan.coerce_like([0.0, 0.0, 0.0], [1, 2, 3]),
                         [1.0, 2.0, 3.0])
        self.assertEqual(plan.coerce_like([0, 0, 0], [1, 2, 3]), [1, 2, 3])
        with self.assertRaises(CommandError):
            plan.coerce_like([0.0, 0.0, 0.0], [1, 2])


if __name__ == "__main__":
    unittest.main(verbosity=2)

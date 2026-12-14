"""Mesh editing layer tests: selection, deletion, face generation, transform,
topology queries, normals and merge semantics."""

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

import bpy  # noqa: E402  (the fake installed above)
from bkit import commands, domains  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def call(target, verb, props=None):
    return domains.edit(target, "mesh", verb, props or {})


def meshx(target, verb, props=None):
    return domains.edit(target, "meshx", verb, props or {})


def query(name, what, props=None, **extra):
    args = {"target": "object", "what": what, "name": name,
            "props": props or {}}
    args.update(extra)
    return commands.cmd_query(args)


def code(exc):
    return getattr(exc, "code", None)


CUBE_VERTS = [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5),
              (-0.5, 0.5, -0.5), (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5),
              (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)]
CUBE_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
              (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


class MeshEditingCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()

    def make(self, name, verts, faces=None, edges=None):
        data = bpy.data.meshes.new(name)
        data.from_pydata(verts, edges or [], faces or [])
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    def cube(self, name="Cube"):
        return self.make(name, CUBE_VERTS, CUBE_FACES)

    def grid(self, name="Grid", segments=3):
        size = 2.0
        verts = []
        for row in range(segments + 1):
            for column in range(segments + 1):
                verts.append((-size / 2 + size * column / segments,
                              -size / 2 + size * row / segments, 0.0))
        faces = []
        stride = segments + 1
        for row in range(segments):
            for column in range(segments):
                a = row * stride + column
                faces.append((a, a + 1, a + stride + 1, a + stride))
        return self.make(name, verts, faces)

    def loop(self, name="Loop", count=6):
        import math
        verts = [(math.cos(2 * math.pi * index / count),
                  math.sin(2 * math.pi * index / count), 0.0)
                 for index in range(count)]
        edges = [(index, (index + 1) % count) for index in range(count)]
        return self.make(name, verts, edges=edges)


# ------------------------------------------------------------------ selection


class SelectionTest(MeshEditingCase):
    def test_set_faces(self):
        self.cube()
        result = call("Cube", "select", {"faces": [1]})
        self.assertEqual(result["selected_faces"], 1)
        self.assertEqual(result["total_faces"], 6)
        cube = bpy.data.objects.get("Cube")
        self.assertFalse(cube.data.polygons[0].select)
        self.assertTrue(cube.data.polygons[1].select)

    def test_add_and_sub(self):
        self.cube()
        call("Cube", "select", {"faces": [0]})
        call("Cube", "select", {"mode": "ADD", "faces": [1]})
        self.assertEqual(query("Cube", "faces")["total"], 6)
        selected = sum(1 for face in bpy.data.objects.get("Cube").data.polygons if face.select)
        self.assertEqual(selected, 2)
        call("Cube", "select", {"mode": "SUB", "faces": [0]})
        self.assertFalse(bpy.data.objects.get("Cube").data.polygons[0].select)
        self.assertEqual(call("Cube", "select", {"mode": "NONE"})["selected_faces"], 0)

    def test_all_none_invert(self):
        self.cube()
        call("Cube", "select", {"mode": "ALL"})
        result = call("Cube", "select", {"mode": "INVERT"})
        self.assertEqual((result["selected_verts"], result["selected_edges"],
                          result["selected_faces"]), (0, 0, 0))
        call("Cube", "select", {"mode": "ALL"})
        result = call("Cube", "select", {"mode": "NONE"})
        self.assertEqual(result["selected_faces"], 0)
        self.assertEqual(result["total_verts"], 8)

    def test_verts_and_edges(self):
        self.cube()
        result = call("Cube", "select", {"verts": [0, 3], "edges": [0]})
        self.assertEqual(result["selected_verts"], 2)
        self.assertEqual(result["selected_edges"], 1)
        self.assertEqual(result["selected_faces"], 0)

    def test_bad_mode_and_index(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "select", {"mode": "MAGIC"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cube", "select", {"faces": [99]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError):
            call("Cube", "select", {"verts": ["x"]})

    def test_empty_set_clears(self):
        self.cube()
        call("Cube", "select", {"mode": "ALL"})
        result = call("Cube", "select", {})
        self.assertEqual(result["selected_faces"], 0)
        self.assertEqual(result["selected_verts"], 0)


# ------------------------------------------------------------------- topology


class TopologyQueryTest(MeshEditingCase):
    def test_neighbors_vertex(self):
        self.cube()
        result = query("Cube", "neighbors", {"element": "vert", "index": 0})
        self.assertEqual(result["element"], "vert")
        self.assertEqual(result["verts"], [1, 3, 4])
        self.assertEqual(len(result["edges"]), 3)
        self.assertEqual(len(result["faces"]), 3)

    def test_neighbors_edge_and_face(self):
        self.cube()
        edge = query("Cube", "neighbors", {"element": "edge", "index": 0})
        self.assertEqual(len(edge["verts"]), 2)
        self.assertEqual(len(edge["faces"]), 2)
        face = query("Cube", "neighbors", {"element": "face", "index": 1})
        self.assertEqual(sorted(face["verts"]), [4, 5, 6, 7])
        self.assertEqual(len(face["edges"]), 4)
        self.assertEqual(len(face["faces"]), 4)

    def test_edge_loop_on_grid(self):
        self.grid(segments=3)
        face = query("Grid", "neighbors", {"element": "face", "index": 4})
        lengths = [query("Grid", "loops", {"edge": index})["length"]
                   for index in face["edges"]]
        self.assertIn(3, lengths)
        loop = query("Grid", "loops", {"edge": face["edges"][0]})
        self.assertEqual(loop["edges"], loop["loop"])
        self.assertEqual(len(loop["verts"]), loop["length"] + 1)

    def test_connected_components(self):
        verts = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
                 (5, 0, 0), (6, 0, 0), (6, 1, 0), (5, 1, 0)]
        self.make("Islands", verts, [(0, 1, 2, 3), (4, 5, 6, 7)])
        result = query("Islands", "connected")
        self.assertEqual(result["count"], 2)
        self.assertEqual([component["verts"] for component in result["components"]],
                         [[0, 1, 2, 3], [4, 5, 6, 7]])
        self.assertEqual(result["components"][0]["faces"], [0])

    def test_shortest_path(self):
        self.grid(segments=3)
        result = query("Grid", "path", {"from": 0, "to": 15})
        self.assertEqual(result["verts"][0], 0)
        self.assertEqual(result["verts"][-1], 15)
        self.assertEqual(result["length"], len(result["edges"]))
        self.assertGreaterEqual(result["length"], 6)
        for index in range(len(result["verts"]) - 1):
            a, b = result["verts"][index], result["verts"][index + 1]
            self.assertIsNotNone(query("Grid", "neighbors",
                                       {"element": "vert", "index": a})
                                 and True)
            self.assertIn(a, query("Grid", "neighbors",
                                   {"element": "vert", "index": b})["verts"])

    def test_path_disconnected(self):
        verts = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (5, 0, 0), (6, 0, 0), (6, 1, 0)]
        self.make("Split", verts, [(0, 1, 2), (3, 4, 5)])
        with self.assertRaises(CommandError) as caught:
            query("Split", "path", {"from": 0, "to": 5})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_bad_query_arguments(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            query("Cube", "neighbors", {"element": "vert", "index": 99})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError):
            query("Cube", "neighbors", {"element": "magic", "index": 0})
        with self.assertRaises(CommandError):
            query("Cube", "loops", {"edge": 99})
        with self.assertRaises(CommandError):
            query("Cube", "path", {"from": -1, "to": 0})


# ------------------------------------------------------------------- deletion


class DeleteTest(MeshEditingCase):
    def test_delete_face_only_keeps_boundary(self):
        self.cube()
        result = call("Cube", "delete",
                      {"kind": "FACE", "indices": [1], "context": "ONLY"})
        self.assertEqual(result["before"]["faces"], 6)
        self.assertEqual(result["after"]["faces"], 5)
        self.assertEqual(result["after"]["verts"], 8)
        self.assertEqual(result["blender_context"], "FACES_ONLY")

    def test_delete_face_with_verts(self):
        self.cube()
        result = call("Cube", "delete", {"kind": "FACE", "indices": [1]})
        self.assertEqual(result["after"]["faces"], 5)
        self.assertEqual(result["blender_context"], "FACES_ONLY")

    def test_delete_vertex(self):
        self.cube()
        result = call("Cube", "delete",
                      {"kind": "VERT", "indices": [0], "context": "EDGES_VERTS"})
        self.assertEqual(result["after"]["verts"], 7)
        self.assertLess(result["after"]["faces"], 6)

    def test_delete_edge(self):
        self.cube()
        result = call("Cube", "delete", {"kind": "EDGE", "indices": [0]})
        self.assertEqual(result["blender_context"], "EDGES")
        self.assertLessEqual(result["after"]["faces"], 6)

    def test_bad_kind_context_and_index(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "delete", {"kind": "MAGIC", "indices": [0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Cube", "delete", {"context": "MAGIC", "indices": [0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError):
            call("Cube", "delete", {"indices": [99]})


# ------------------------------------------------------------ face generation


class FaceGenerationTest(MeshEditingCase):
    def top_edges(self):
        return query("Cube", "neighbors", {"element": "face", "index": 1})["edges"]

    def test_fill_closes_a_deleted_cube_face(self):
        self.cube()
        call("Cube", "delete", {"kind": "FACE", "indices": [1], "context": "ONLY"})
        self.assertEqual(len(bpy.data.objects.get("Cube").data.polygons), 5)
        # Element indices are re-derived after the deletion, so re-read them.
        top = {(4, 5), (5, 6), (6, 7), (4, 7)}
        listing = query("Cube", "edges")["items"]
        edges = [item["index"] for item in listing
                 if tuple(sorted(item["vertices"])) in top]
        self.assertEqual(len(edges), 4)
        result = call("Cube", "fill", {"edges": edges})
        self.assertEqual(result["filled"], 1)
        self.assertEqual(len(bpy.data.objects.get("Cube").data.polygons), 6)

    def test_fill_rejects_open_edges(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "fill", {"edges": [0, 1]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_grid_fill_even_hole(self):
        self.loop("Hex", 6)
        result = call("Hex", "grid_fill", {"edges": [0, 1, 2, 3, 4, 5]})
        self.assertEqual(result["created"], 2)
        self.assertEqual(result["after"]["faces"], 2)
        self.assertEqual(result["after"]["verts"], 6)

    def test_grid_fill_span_and_offset(self):
        self.loop("Hex", 6)
        result = call("Hex", "grid_fill",
                      {"edges": list(range(6)), "span": 2, "offset": 1})
        self.assertEqual(result["created"], 4)
        self.assertEqual(result["span"], 2)
        self.assertEqual(result["offset"], 1)
        self.assertEqual(result["after"]["verts"], 9)

    def test_grid_fill_rejects_odd_edges(self):
        self.loop("Tri", 3)
        with self.assertRaises(CommandError) as caught:
            call("Tri", "grid_fill", {"edges": [0, 1, 2]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        self.assertIn("even", str(caught.exception))

    def test_bridge_two_loops(self):
        verts = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
                 (0, 0, 2), (1, 0, 2), (1, 1, 2), (0, 1, 2)]
        edges = [(0, 1), (1, 2), (2, 3), (3, 0),
                 (4, 5), (5, 6), (6, 7), (7, 4)]
        self.make("Bridge", verts, edges=edges)
        result = call("Bridge", "bridge",
                      {"edges_a": [0, 1, 2, 3], "edges_b": [4, 5, 6, 7]})
        self.assertEqual(result["created"], 4)
        self.assertEqual(result["after"]["faces"], 4)
        self.assertEqual(result["after"]["verts"], 8)

    def test_bridge_segments(self):
        verts = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
                 (0, 0, 2), (1, 0, 2), (1, 1, 2), (0, 1, 2)]
        edges = [(0, 1), (1, 2), (2, 3), (3, 0),
                 (4, 5), (5, 6), (6, 7), (7, 4)]
        self.make("Bridge", verts, edges=edges)
        result = call("Bridge", "bridge",
                      {"edges_a": [0, 1, 2, 3], "edges_b": [4, 5, 6, 7],
                       "segments": 2})
        self.assertEqual(result["created"], 8)
        self.assertEqual(result["after"]["faces"], 8)

    def test_bridge_rejects_open_or_shared_loops(self):
        verts = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
                 (0, 0, 2), (1, 0, 2), (1, 1, 2), (0, 1, 2)]
        edges = [(0, 1), (1, 2), (2, 3), (3, 0),
                 (4, 5), (5, 6), (6, 7), (7, 4)]
        self.make("Bridge", verts, edges=edges)
        with self.assertRaises(CommandError) as caught:
            call("Bridge", "bridge", {"edges_a": [0, 1, 2], "edges_b": [4, 5, 6]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Bridge", "bridge", {"edges_a": [0, 1, 2, 3],
                                       "edges_b": [0, 4, 5, 6]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


# ------------------------------------------------------------------ transform


class TransformTest(MeshEditingCase):
    def test_translate_one_vertex(self):
        self.cube()
        result = call("Cube", "transform", {"verts": [0], "matrix": [
            [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 3], [0, 0, 0, 1]]})
        self.assertEqual(result["moved"], 1)
        co = bpy.data.objects.get("Cube").data.vertices[0].co
        self.assertAlmostEqual(co[2], 2.5)

    def test_scale_all_vertices_flat_matrix(self):
        self.cube()
        result = call("Cube", "transform", {"matrix": [
            2, 0, 0, 0, 0, 2, 0, 0, 0, 0, 2, 0, 0, 0, 0, 1]})
        self.assertEqual(result["moved"], 8)
        for vertex in bpy.data.objects.get("Cube").data.vertices:
            self.assertTrue(all(abs(axis) <= 1.0 for axis in vertex.co))

    def test_bad_matrix_and_indices(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "transform", {"matrix": [[1, 0, 0], [0, 1, 0]]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError):
            call("Cube", "transform", {"verts": [99], "matrix": [
                [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]})
        with self.assertRaises(CommandError):
            call("Cube", "transform", {"matrix": [
                [1, "x", 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]})

    def test_non_mesh_target(self):
        empty = bpy.data.objects.new("Empty1", None)
        bpy.context.scene.collection.objects.link(empty)
        with self.assertRaises(CommandError) as caught:
            call("Empty1", "transform", {"matrix": [
                [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


# -------------------------------------------------------- normals / geometry


class GeometryQueryTest(MeshEditingCase):
    def face_normal(self, index=1):
        return query("Cube", "faces", {"geometry": True})["faces"][index]["normal"]

    def test_recalc_normals_flip(self):
        self.cube()
        before = self.face_normal(1)
        self.assertGreater(before[2], 0.9)
        result = meshx("Cube", "recalc_normals", {"flip": True})
        self.assertTrue(result["flipped"])
        after = self.face_normal(1)
        self.assertLess(after[2], -0.9)

    def test_faces_geometry(self):
        self.cube()
        result = query("Cube", "faces", {"geometry": True})
        self.assertEqual(result["total"], 6)
        face = result["faces"][1]
        self.assertEqual(face["vertices"], [4, 5, 6, 7])
        self.assertAlmostEqual(face["area"], 1.0)
        self.assertAlmostEqual(face["center"][2], 0.5)
        self.assertEqual(len(face["normal"]), 3)

    def test_edges_geometry(self):
        self.cube()
        result = query("Cube", "edges", {"geometry": True})
        self.assertEqual(result["total"], 12)
        self.assertAlmostEqual(result["edges"][0]["length"], 1.0)

    def test_geometry_query_limit(self):
        self.cube()
        result = query("Cube", "faces", {"geometry": True}, limit=2, offset=1)
        self.assertEqual(len(result["faces"]), 2)
        self.assertEqual(result["faces"][0]["index"], 1)

    def test_bad_geometry_flip(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            meshx("Cube", "recalc_normals", {"flip": "yes"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


class MeshQualityQueryTest(MeshEditingCase):
    def test_closed_cube_has_no_reported_defects(self):
        self.cube()
        result = query("Cube", "mesh_quality")
        self.assertEqual(result["counts"], {"vertices": 8, "edges": 12, "faces": 6})
        for name in ("boundary_edges", "non_manifold_edges", "loose_edges",
                     "isolated_vertices", "zero_area_faces"):
            self.assertEqual(result[name]["count"], 0, name)

    def test_open_cube_reports_boundary_edges(self):
        self.make("Open", CUBE_VERTS, CUBE_FACES[:-1])
        result = query("Open", "mesh_quality")
        self.assertEqual(result["boundary_edges"]["count"], 4)
        self.assertEqual(len(result["boundary_edges"]["samples"]), 4)
        self.assertEqual(result["non_manifold_edges"]["count"], 0)

    def test_non_manifold_and_loose_edges(self):
        self.make("Bad", [(0,0,0), (1,0,0), (0,1,0), (0,-1,0), (0,0,1)],
                  [(0,1,2), (1,0,3), (0,1,4)])
        result = query("Bad", "mesh_quality")
        self.assertEqual(result["non_manifold_edges"]["count"], 1)
        self.make("Loose", [(0,0,0), (1,0,0), (3,3,3)], edges=[(0,1)])
        result = query("Loose", "mesh_quality")
        self.assertEqual(result["loose_edges"]["count"], 1)
        self.assertEqual(result["isolated_vertices"]["count"], 1)

    def test_zero_area_face_and_isolated_vertex(self):
        self.make("Degenerate", [(0,0,0), (1,0,0), (2,0,0), (4,4,4)], [(0,1,2)])
        result = query("Degenerate", "mesh_quality")
        self.assertEqual(result["zero_area_faces"]["count"], 1)
        self.assertEqual(result["zero_area_faces"]["samples"], [0])
        self.assertEqual(result["isolated_vertices"]["count"], 1)
        self.assertEqual(result["isolated_vertices"]["samples"], [3])

    def test_quality_query_validates_options(self):
        self.cube()
        for props in ({"source": "MODIFIER"}, {"area_epsilon": -1},
                      {"sample_limit": 101}, {"sample_limit": True}):
            with self.subTest(props=props), self.assertRaises(CommandError):
                query("Cube", "mesh_quality", props)

    def test_quality_verify_checks_declared_limits(self):
        self.make("Open", CUBE_VERTS, CUBE_FACES[:-1])
        result = commands.cmd_verify({"checks": [
            {"kind": "mesh_quality", "target": "Open"},
            {"kind": "mesh_quality", "target": "Open", "max_boundary_edges": 4},
        ]})
        self.assertFalse(result["passed"])
        self.assertEqual([entry["status"] for entry in result["results"]], ["fail", "pass"])
        self.assertEqual(result["results"][0]["failures"], {"boundary_edges": 4})


class VertexQueryTest(MeshEditingCase):
    def setUp(self):
        super().setUp()
        self.make("Panel", [(0,0,0), (1,0,0), (1,1,0), (0,1,0),
                            (2,0,0), (2,1,0)], [(0,1,2,3), (1,4,5,2)])

    def test_axis_filter_paging_is_complete(self):
        pages = []
        for offset in (0, 2, 4):
            result = query("Panel", "vertices", {"axis": "X", "min": 0, "max": 1},
                           limit=2, offset=offset)
            self.assertEqual(result["total"], 4)
            pages.extend(item["index"] for item in result["items"])
        self.assertEqual(pages, [0, 1, 2, 3])

    def test_world_coordinates_and_source_are_explicit(self):
        obj = bpy.data.objects.get("Panel")
        obj.location = (10, 0, 0)
        result = query("Panel", "vertices", {"axis": "X", "min": 10, "max": 11,
                                               "space": "WORLD"})
        self.assertEqual(result["source"], "ORIGINAL")
        self.assertEqual(result["index_source"], "ORIGINAL")
        self.assertTrue(result["editable"])
        self.assertEqual(result["space"], "WORLD")
        self.assertEqual([item["index"] for item in result["items"]], [0, 1, 2, 3])
        self.assertEqual(result["items"][0]["co"], [10, 0, 0])

    def test_evaluated_indices_are_not_marked_editable(self):
        obj = bpy.data.objects.get("Panel")
        evaluated = self.make("Evaluated", [(0,0,0), (3,0,0)], [])
        with patch.object(obj, "evaluated_get", return_value=evaluated, create=True):
            result = query("Panel", "vertices", {"source": "EVALUATED"})
        self.assertEqual(result["index_source"], "EVALUATED")
        self.assertFalse(result["editable"])
        self.assertEqual(result["total"], 2)

    def test_vertex_query_rejects_invalid_filter(self):
        for props in ({"axis": "Q"}, {"min": 0}, {"axis": "X", "min": 2, "max": 1},
                      {"axis": "X", "max": float("inf")}, {"source": "BAD"}):
            with self.subTest(props=props), self.assertRaises(CommandError):
                query("Panel", "vertices", props)


# ---------------------------------------------------------------------- merge


class MergeTest(MeshEditingCase):
    def test_center_welds_the_top_ring(self):
        self.cube()
        result = call("Cube", "merge", {"mode": "CENTER", "verts": [4, 5, 6, 7]})
        self.assertEqual(result["mode"], "CENTER")
        self.assertEqual(result["after"]["verts"], 5)
        self.assertEqual(result["after"]["faces"], 5)
        self.assertAlmostEqual(result["merge_target"][2], 0.5)

    def test_cursor_welds_to_the_3d_cursor(self):
        self.cube()
        bpy.context.scene.cursor.location = [0.0, 0.0, 5.0]
        call("Cube", "merge", {"mode": "CURSOR", "verts": [4, 5, 6, 7]})
        verts = bpy.data.objects.get("Cube").data.vertices
        self.assertEqual(len(verts), 5)
        self.assertAlmostEqual(verts[-1].co[2], 5.0)

    def test_collapse_vertex_pair(self):
        self.cube()
        result = call("Cube", "merge", {"mode": "COLLAPSE", "verts": [0, 1]})
        self.assertEqual(result["after"]["verts"], 7)
        self.assertLessEqual(result["after"]["faces"], 6)

    def test_distance_merge(self):
        verts = [(0, 0, 0), (1, 0, 0), (1, 1, 0),
                 (0, 0, 0.00001), (0, 1, 0), (-1, 1, 0)]
        self.make("Doubles", verts, [(0, 1, 2), (3, 4, 5)])
        result = call("Doubles", "merge", {"mode": "DISTANCE", "distance": 0.001})
        self.assertEqual(result["after"]["verts"], 5)

    def test_merge_needs_selection_and_known_mode(self):
        self.cube()
        with self.assertRaises(CommandError) as caught:
            call("Cube", "merge", {"mode": "CENTER"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError):
            call("Cube", "merge", {"mode": "MAGIC", "verts": [0, 1]})
        with self.assertRaises(CommandError):
            call("Cube", "merge", {"mode": "COLLAPSE", "verts": [0, 6]})

    def test_merge_uses_mesh_selection(self):
        self.cube()
        call("Cube", "select", {"verts": [4, 5, 6, 7]})
        call("Cube", "merge", {"mode": "CENTER"})
        self.assertEqual(len(bpy.data.objects.get("Cube").data.vertices), 5)


# --------------------------------------------------------------------- catalog


class CatalogTest(unittest.TestCase):
    def test_mesh_verbs_are_registered(self):
        verbs = domains.catalog("mesh")["verbs"]
        for verb in ("select", "delete", "fill", "grid_fill", "bridge",
                     "transform", "merge"):
            self.assertIn(verb, verbs)

    def test_meshx_flip_is_declared(self):
        props = domains.catalog("meshx", "recalc_normals")["props"]
        self.assertEqual(props["flip"], "bool")

    def test_query_whats_are_dispatched(self):
        data = bpy.data.meshes.new("Q")
        data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        obj = bpy.data.objects.new("Q", data)
        bpy.context.scene.collection.objects.link(obj)
        self.assertEqual(commands.cmd_query({"target": "object",
                                             "what": "connected",
                                             "name": "Q"})["count"], 1)


if __name__ == "__main__":
    unittest.main()

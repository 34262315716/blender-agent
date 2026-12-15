"""Tests for the geometry_nodes, sculpt and meshx domains.

Run against tests/fake_bpy.py, like test_domains.py. The parts the fake cannot
model (real bmesh topology counts, geometry-node evaluation) are covered by
tests/blender_geometry_domains_check.py inside a real Blender.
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
from bkit import domains, domains_sculpt  # noqa: E402
from bkit.protocol import CommandError  # noqa: E402


def call(target, domain, verb, props=None):
    return domains.edit(target, domain, verb, props or {})


def code(exc):
    return getattr(exc, "code", None)


class GeometryTestCase(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        bpy.context.scene.cursor.location = [0.0, 0.0, 0.0]

    def make_mesh(self, name, verts, faces, location=None):
        props = {"verts": verts, "faces": faces}
        if location is not None:
            props["location"] = location
        return call(name, "object", "create", props)

    def cube(self, name, location=None):
        props = {"shape": "cube", "size": 1.0}
        if location is not None:
            props["location"] = location
        return call(name, "object", "create", props)

    def quad(self, name, location=None):
        return self.make_mesh(name, [[0, 0, 0], [2, 0, 0], [2, 2, 0], [0, 2, 0]],
                              [[0, 1, 2, 3]], location)


class CatalogRegistrationTest(GeometryTestCase):
    def test_new_domains_are_listed(self):
        names = [entry["name"] for entry in domains.catalog()["domains"]]
        for expected in ("geometry_nodes", "sculpt", "meshx"):
            self.assertIn(expected, names)

    def test_geometry_nodes_verbs(self):
        verbs = domains.catalog("geometry_nodes")["verbs"]
        for expected in ("create_group", "add_interface", "add_node", "link",
                         "set_node", "remove_node", "list", "assign", "apply",
                         "delete_group"):
            self.assertIn(expected, verbs)

    def test_sculpt_and_meshx_verbs(self):
        self.assertEqual(sorted(domains.catalog("sculpt")["verbs"]),
                         ["brush", "displace", "flatten", "grab", "inflate",
                          "list_brushes", "smooth", "stroke"])
        meshx = domains.catalog("meshx")["verbs"]
        for expected in ("mode", "subdivide", "weld", "merge_by_distance",
                         "recalc_normals", "shade", "set_origin", "join",
                         "separate", "primitives"):
            self.assertIn(expected, meshx)


class GeometryNodesTest(GeometryTestCase):
    def test_create_group_and_list(self):
        result = call("", "geometry_nodes", "create_group",
                      {"name": "Scatter", "description": "points on a surface"})
        self.assertEqual(result["created"], "Scatter")
        self.assertEqual(sorted(result["nodes"]), ["Group Input", "Group Output"])
        listed = call("", "geometry_nodes", "list", {})
        self.assertEqual([item["name"] for item in listed["groups"]], ["Scatter"])
        detail = call("Scatter", "geometry_nodes", "list", {})
        self.assertEqual(detail["group"], "Scatter")
        self.assertEqual(len(detail["nodes"]), 2)
        self.assertEqual(detail["links"], [])
        # target doubles as the group name when props.name is absent
        call("Scatter2", "geometry_nodes", "create_group", {})
        self.assertIsNotNone(bpy.data.node_groups.get("Scatter2"))

    def test_create_group_conflict(self):
        call("Scatter", "geometry_nodes", "create_group", {})
        with self.assertRaises(CommandError) as caught:
            call("Scatter", "geometry_nodes", "create_group", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_interface_sockets_defaults_and_identifiers(self):
        call("Scatter", "geometry_nodes", "create_group", {})
        added = call("Scatter", "geometry_nodes", "add_interface",
                     {"name": "Density", "socket_type": "NodeSocketFloat",
                      "in_out": "INPUT", "default": 12.5})
        self.assertEqual(added["in_out"], "INPUT")
        self.assertTrue(added["identifier"])
        output = call("Scatter", "geometry_nodes", "add_interface",
                      {"name": "Points", "socket_type": "NodeSocketGeometry",
                       "in_out": "OUTPUT"})
        self.assertEqual(output["socket_type"], "NodeSocketGeometry")
        detail = call("Scatter", "geometry_nodes", "list", {})
        interface = {item["name"]: item for item in detail["interface"]}
        self.assertEqual(interface["Density"]["default"], 12.5)
        self.assertEqual(interface["Density"]["identifier"], added["identifier"])
        self.assertEqual(interface["Points"]["in_out"], "OUTPUT")
        with self.assertRaises(CommandError) as caught:
            call("Scatter", "geometry_nodes", "add_interface",
                 {"name": "Bad", "socket_type": "NodeSocketNope"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_nodes_links_and_socket_addressing(self):
        call("Scatter", "geometry_nodes", "create_group", {})
        call("Scatter", "geometry_nodes", "add_node",
             {"type": "GeometryNodeDistributePointsOnFaces", "name": "Scatter"})
        call("Scatter", "geometry_nodes", "add_node",
             {"type": "GeometryNodeSetPosition", "name": "Shift"})
        linked = call("Scatter", "geometry_nodes", "link",
                      {"from_node": "Scatter", "from_socket": "Socket_1",
                       "to_node": "Shift", "to_socket": "Geometry"})
        self.assertEqual(linked["linked"], ["Scatter", "Points", "Shift", "Geometry"])
        call("Scatter", "geometry_nodes", "set_node",
             {"name": "Scatter", "Density": 42.0})
        call("Scatter", "geometry_nodes", "set_node",
             {"name": "Scatter", "Socket_3": 7})
        node = bpy.data.node_groups.get("Scatter").nodes.get("Scatter")
        self.assertAlmostEqual(node.inputs.get("Density").default_value, 42.0)
        self.assertEqual(node.inputs.get("Seed").default_value, 7)
        detail = call("Scatter", "geometry_nodes", "list", {})
        self.assertEqual(detail["links"], [{
            "from_node": "Scatter", "from_socket": "Points",
            "to_node": "Shift", "to_socket": "Geometry"}])
        with self.assertRaises(CommandError) as caught:
            call("Scatter", "geometry_nodes", "link",
                 {"from_node": "Scatter", "from_socket": "Nope",
                  "to_node": "Shift", "to_socket": "Geometry"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Scatter", "geometry_nodes", "set_node",
                 {"name": "Shift", "Bogus": 1})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_group_can_come_from_props_without_a_target(self):
        call("Scatter", "geometry_nodes", "create_group", {})
        call("", "geometry_nodes", "add_node",
             {"group": "Scatter", "type": "GeometryNodeSetPosition", "name": "Shift"})
        detail = call("", "geometry_nodes", "list", {"group": "Scatter"})
        self.assertEqual([node["name"] for node in detail["nodes"]],
                         ["Group Input", "Group Output", "Shift"])
        self.make_mesh("Panel", [[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]])
        assigned = call("", "geometry_nodes", "assign",
                        {"object": "Panel", "group": "Scatter"})
        self.assertEqual(assigned["object"], "Panel")
        self.assertEqual(bpy.data.objects.get("Panel").modifiers[0].node_group.name,
                         "Scatter")

    def test_remove_node(self):
        call("Scatter", "geometry_nodes", "create_group", {})
        call("Scatter", "geometry_nodes", "add_node",
             {"type": "GeometryNodeSetPosition", "name": "Shift"})
        removed = call("Scatter", "geometry_nodes", "remove_node", {"name": "Shift"})
        self.assertEqual(removed["removed"], "Shift")
        self.assertIsNone(bpy.data.node_groups.get("Scatter").nodes.get("Shift"))

    def test_assign_apply_and_delete_guard(self):
        call("Scatter", "geometry_nodes", "create_group", {})
        self.make_mesh("Panel", [[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]])
        assigned = call("Panel", "geometry_nodes", "assign", {"group": "Scatter"})
        self.assertEqual(assigned["modifier"], "Scatter")
        self.assertFalse(assigned["existing"])
        again = call("Panel", "geometry_nodes", "assign", {"group": "Scatter"})
        self.assertTrue(again["existing"])
        applied = call("Panel", "geometry_nodes", "apply", {})
        self.assertTrue(applied["applied"])
        self.assertEqual(applied["verts"], 3)
        self.assertEqual(len(bpy.data.objects.get("Panel").modifiers), 0)
        call("Panel", "geometry_nodes", "assign", {"group": "Scatter"})
        with self.assertRaises(CommandError) as caught:
            call("Scatter", "geometry_nodes", "delete_group", {})
        self.assertEqual(code(caught.exception), "E_CONFLICT")
        forced = call("Scatter", "geometry_nodes", "delete_group", {"force": True})
        self.assertEqual(forced["deleted"], "Scatter")
        self.assertEqual(len(forced["unlinked"]), 1)
        self.assertIsNone(bpy.data.node_groups.get("Scatter"))
        self.assertEqual(len(bpy.data.objects.get("Panel").modifiers), 0)

    def test_apply_needs_an_unambiguous_modifier(self):
        call("First", "geometry_nodes", "create_group", {})
        call("Second", "geometry_nodes", "create_group", {})
        self.make_mesh("Panel", [[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]])
        call("Panel", "geometry_nodes", "assign", {"group": "First"})
        call("Panel", "geometry_nodes", "assign", {"group": "Second"})
        with self.assertRaises(CommandError) as caught:
            call("Panel", "geometry_nodes", "apply", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        named = call("Panel", "geometry_nodes", "apply", {"modifier": "Second"})
        self.assertEqual(named["modifier"], "Second")

    def test_unknown_group_is_not_found(self):
        with self.assertRaises(CommandError) as caught:
            call("Missing", "geometry_nodes", "list", {})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")


class SculptTest(GeometryTestCase):
    def test_inflate_follows_the_falloff(self):
        self.make_mesh("Strip",
                       [[0, 0, 0], [1, 0, 0], [0, 1, 0],
                        [3, 0, 0], [4, 0, 0], [3, 1, 0]],
                       [[0, 1, 2], [3, 4, 5]])
        result = call("Strip", "sculpt", "inflate",
                      {"center": [0, 0, 0], "radius": 2.0, "strength": 0.5})
        # vertices 0 (distance 0), 1 (1.0) and 2 (1.0) are inside radius 2.0
        self.assertEqual(result["moved"], 3)
        vertices = bpy.data.objects.get("Strip").data.vertices
        self.assertAlmostEqual(vertices[0].co[2], 0.5, places=6)
        self.assertAlmostEqual(vertices[1].co[2], 0.25, places=6)
        self.assertAlmostEqual(vertices[2].co[2], 0.25, places=6)
        self.assertAlmostEqual(vertices[3].co[2], 0.0, places=6)

    def test_smooth_lowers_a_peak(self):
        self.make_mesh("Peak",
                       [[0, 0, 1], [1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0]],
                       [[0, 1, 3], [0, 3, 2], [0, 2, 4], [0, 4, 1]])
        call("Peak", "sculpt", "smooth",
             {"center": [0, 0, 1], "radius": 2.0, "iterations": 1,
              "strength": 0.5})
        self.assertAlmostEqual(bpy.data.objects.get("Peak").data.vertices[0].co[2],
                               0.5, places=6)

    def test_flatten_projects_onto_the_plane(self):
        self.make_mesh("Peak",
                       [[0, 0, 1], [1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0]],
                       [[0, 1, 3], [0, 3, 2], [0, 2, 4], [0, 4, 1]])
        call("Peak", "sculpt", "flatten",
             {"center": [0, 0, 0], "normal": [0, 0, 1], "radius": 3.0,
              "strength": 1.0, "falloff": "constant"})
        vertices = bpy.data.objects.get("Peak").data.vertices
        self.assertAlmostEqual(vertices[0].co[2], 0.0, places=6)
        self.assertAlmostEqual(vertices[1].co[2], 0.0, places=6)

    def test_grab_uses_weighted_delta(self):
        self.make_mesh("Strip",
                       [[0, 0, 0], [1, 0, 0], [0, 1, 0],
                        [3, 0, 0], [4, 0, 0], [3, 1, 0]],
                       [[0, 1, 2], [3, 4, 5]])
        call("Strip", "sculpt", "grab",
             {"center": [0, 0, 0], "delta": [1, 0, 0], "radius": 2.0})
        vertices = bpy.data.objects.get("Strip").data.vertices
        self.assertAlmostEqual(vertices[0].co[0], 1.0, places=6)
        self.assertAlmostEqual(vertices[1].co[0], 1.0 + 0.5, places=6)
        self.assertAlmostEqual(vertices[3].co[0], 3.0, places=6)

    def test_bad_arguments_are_rejected(self):
        self.make_mesh("Strip", [[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]])
        for props in ({"center": [0, 0, 0], "radius": 0.0},
                      {"center": [0, 0, 0], "radius": 1.0, "falloff": "bogus"},
                      {"radius": 1.0},
                      {"center": [0, 0], "radius": 1.0}):
            with self.assertRaises(CommandError) as caught:
                call("Strip", "sculpt", "inflate", props)
            self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Strip", "sculpt", "smooth",
                 {"center": [0, 0, 0], "radius": 1.0, "iterations": 0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_vertex_cap(self):
        self.cube("Box")
        bpy.data.textures.new("Clouds")
        original = domains_sculpt.MAX_VERTICES
        domains_sculpt.MAX_VERTICES = 1
        try:
            with self.assertRaises(CommandError) as caught:
                call("Box", "sculpt", "inflate",
                     {"center": [0, 0, 0], "radius": 2.0})
            self.assertEqual(code(caught.exception), "E_FORBIDDEN")
            # displace only adds a modifier, so it is not vertex-capped
            displaced = call("Box", "sculpt", "displace", {"texture": "Clouds"})
        finally:
            domains_sculpt.MAX_VERTICES = original
        self.assertEqual(displaced["texture"], "Clouds")

    def test_texture_displace_adds_a_modifier(self):
        self.cube("Box")
        bpy.data.textures.new("Clouds")
        result = call("Box", "sculpt", "displace",
                      {"texture": "Clouds", "strength": 2.0, "mid_level": 0.25})
        self.assertEqual(result["modifier"], "Clouds")
        modifier = bpy.data.objects.get("Box").modifiers[0]
        self.assertEqual(modifier.type, "DISPLACE")
        self.assertEqual(modifier.texture.name, "Clouds")
        self.assertEqual(modifier.strength, 2.0)
        self.assertEqual(modifier.mid_level, 0.25)
        with self.assertRaises(CommandError) as caught:
            call("Box", "sculpt", "displace", {"texture": "Missing"})
        self.assertEqual(code(caught.exception), "E_NOT_FOUND")

    def test_list_brushes(self):
        listed = call("", "sculpt", "list_brushes", {})
        names = [item["name"] for item in listed["brushes"]]
        self.assertEqual(names, ["inflate", "smooth", "flatten", "grab", "displace"])
        self.assertIn("smooth", listed["falloffs"])
        self.assertEqual(listed["space"], "object-local")


class MeshxTest(GeometryTestCase):
    def test_mode_switch_reports_previous(self):
        self.cube("Box")
        bpy.context.view_layer.objects.active = bpy.data.objects.get("Box")
        entered = call("", "meshx", "mode", {"mode": "EDIT"})
        self.assertEqual(entered["previous"], "OBJECT")
        self.assertEqual(entered["mode"], "EDIT_MESH")
        left = call("", "meshx", "mode", {"mode": "OBJECT"})
        self.assertEqual(left["previous"], "EDIT_MESH")
        self.assertEqual(left["mode"], "OBJECT")
        with self.assertRaises(CommandError) as caught:
            call("", "meshx", "mode", {"mode": "FLY"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        bpy.context.view_layer.objects.active = None
        with self.assertRaises(CommandError) as caught:
            call("", "meshx", "mode", {"mode": "SCULPT"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_subdivide_grows_the_mesh(self):
        self.cube("Box")
        result = call("Box", "meshx", "subdivide", {"cuts": 1})
        self.assertEqual(result["cuts"], 1)
        self.assertGreater(result["after"]["verts"], result["before"]["verts"])
        self.assertGreaterEqual(result["after"]["faces"], result["before"]["faces"])
        self.assertEqual(len(bpy.data.objects.get("Box").data.vertices),
                         result["after"]["verts"])
        with self.assertRaises(CommandError) as caught:
            call("Box", "meshx", "subdivide", {"cuts": 11})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_weld_merges_duplicate_vertices(self):
        self.make_mesh("TwoQuads",
                       [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                        [1, 0, 0], [2, 0, 0], [2, 1, 0], [1, 1, 0]],
                       [[0, 1, 2, 3], [4, 5, 6, 7]])
        result = call("TwoQuads", "meshx", "weld", {"distance": 1e-6})
        self.assertEqual(result["before"]["verts"], 8)
        self.assertEqual(result["after"]["verts"], 6)
        self.assertEqual(result["after"]["faces"], 2)
        aliased = call("TwoQuads", "meshx", "merge_by_distance", {"distance": 1e-6})
        self.assertEqual(aliased["after"]["verts"], 6)

    def test_recalc_normals_and_shade(self):
        self.cube("Box")
        normals = call("Box", "meshx", "recalc_normals", {})
        self.assertEqual(normals["faces"], 6)
        self.assertTrue(normals["recalculated"])
        call("Box", "meshx", "shade", {"smooth": True})
        self.assertTrue(all(polygon.use_smooth
                            for polygon in bpy.data.objects.get("Box").data.polygons))
        call("Box", "meshx", "shade", {"smooth": False})
        self.assertFalse(any(polygon.use_smooth
                             for polygon in bpy.data.objects.get("Box").data.polygons))

    def test_set_origin_to_geometry(self):
        self.quad("Panel", location=[1, 2, 3])
        result = call("Panel", "meshx", "set_origin", {"type": "GEOMETRY"})
        self.assertEqual(result["previous_location"], [1.0, 2.0, 3.0])
        self.assertEqual(result["location"], [2.0, 3.0, 3.0])
        vertices = bpy.data.objects.get("Panel").data.vertices
        self.assertAlmostEqual(vertices[0].co[0], -1.0, places=6)
        self.assertAlmostEqual(vertices[0].co[1], -1.0, places=6)

    def test_set_origin_to_cursor_and_world_origin(self):
        self.quad("Panel", location=[1, 2, 3])
        bpy.context.scene.cursor.location = [5, 5, 5]
        cursor = call("Panel", "meshx", "set_origin", {"type": "CURSOR"})
        self.assertEqual(cursor["location"], [5.0, 5.0, 5.0])
        vertices = bpy.data.objects.get("Panel").data.vertices
        self.assertAlmostEqual(vertices[0].co[0], -4.0, places=6)
        self.quad("Panel2", location=[1, 2, 3])
        origin = call("Panel2", "meshx", "set_origin", {"type": "ORIGIN"})
        self.assertEqual(origin["location"], [0.0, 0.0, 0.0])
        vertices = bpy.data.objects.get("Panel2").data.vertices
        self.assertAlmostEqual(vertices[0].co[0], 1.0, places=6)
        self.assertAlmostEqual(vertices[0].co[2], 3.0, places=6)
        with self.assertRaises(CommandError) as caught:
            call("Panel2", "meshx", "set_origin", {"type": "NOPE"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_join_merges_and_removes_the_sources(self):
        self.cube("Left")
        self.cube("Right", location=[2, 0, 0])
        result = call("", "meshx", "join", {"objects": ["Left", "Right"],
                                            "name": "Merged"})
        self.assertEqual(result["object"], "Merged")
        self.assertEqual(result["verts"], 16)
        self.assertEqual(result["removed"], 1)
        self.assertIsNone(bpy.data.objects.get("Right"))
        self.assertEqual(sorted(bpy.data.objects.keys()), ["Merged"])
        with self.assertRaises(CommandError) as caught:
            call("", "meshx", "join", {"objects": ["Merged"]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_separate_loose_parts(self):
        self.make_mesh("Islands",
                       [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                        [5, 0, 0], [6, 0, 0], [6, 1, 0], [5, 1, 0]],
                       [[0, 1, 2, 3], [4, 5, 6, 7]])
        result = call("Islands", "meshx", "separate", {"type": "LOOSE"})
        self.assertEqual(len(result["parts"]), 1)
        self.assertEqual(result["remaining"]["verts"], 4)
        self.assertEqual(result["remaining"]["faces"], 1)
        part = bpy.data.objects.get(result["parts"][0])
        self.assertIsNotNone(part)
        self.assertEqual(len(part.data.vertices), 4)
        self.assertEqual(len(part.data.polygons), 1)

    def test_separate_selected_faces(self):
        self.make_mesh("Islands",
                       [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                        [5, 0, 0], [6, 0, 0], [6, 1, 0], [5, 1, 0]],
                       [[0, 1, 2, 3], [4, 5, 6, 7]])
        # faces=[...] is the deterministic path (fresh meshes have every
        # polygon selected, like Blender's from_pydata).
        result = call("Islands", "meshx", "separate",
                      {"type": "SELECTED", "faces": [1]})
        self.assertEqual(len(result["parts"]), 1)
        self.assertEqual(result["remaining"]["faces"], 1)
        with self.assertRaises(CommandError) as caught:
            call("Islands", "meshx", "separate", {"type": "LOOSE", "faces": [0]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Islands", "meshx", "separate",
                 {"type": "SELECTED", "faces": [9]})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")

    def test_separate_selected_by_flags(self):
        self.make_mesh("Islands",
                       [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                        [5, 0, 0], [6, 0, 0], [6, 1, 0], [5, 1, 0]],
                       [[0, 1, 2, 3], [4, 5, 6, 7]])
        for polygon in bpy.data.objects.get("Islands").data.polygons:
            polygon.select = False
        bpy.data.objects.get("Islands").data.polygons[1].select = True
        result = call("Islands", "meshx", "separate", {"type": "SELECTED"})
        self.assertEqual(len(result["parts"]), 1)
        self.assertEqual(result["remaining"]["faces"], 1)

    def test_primitives_create_the_missing_shapes(self):
        torus = call("Donut", "meshx", "primitives",
                     {"shape": "torus", "segments": 8, "rings": 6, "name": "Donut"})
        self.assertEqual((torus["verts"], torus["faces"]), (48, 48))
        # size is the outer diameter: major + minor
        outer = max(abs(axis) for vertex in bpy.data.objects.get("Donut").data.vertices
                    for axis in vertex.co)
        self.assertAlmostEqual(outer, 0.5, places=6)
        with self.assertRaises(CommandError) as caught:
            call("", "meshx", "primitives",
                 {"shape": "torus", "name": "Fat", "minor_radius": 2.0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        sphere = call("", "meshx", "primitives", {"shape": "uv_sphere"})
        self.assertGreater(sphere["verts"], 0)
        ico = call("", "meshx", "primitives", {"shape": "ico_sphere"})
        self.assertEqual((ico["verts"], ico["faces"]), (6, 8))
        circle = call("", "meshx", "primitives",
                      {"shape": "circle", "segments": 12})
        self.assertEqual((circle["verts"], circle["faces"]), (12, 0))
        plane = call("", "meshx", "primitives", {"shape": "plane"})
        self.assertEqual((plane["verts"], plane["faces"]), (4, 1))
        cone = call("", "meshx", "primitives", {"shape": "cone"})
        self.assertGreater(cone["verts"], 0)
        grid = call("", "meshx", "primitives", {"shape": "grid"})
        self.assertEqual((grid["verts"], grid["faces"]), (4, 1))
        with self.assertRaises(CommandError) as caught:
            call("", "meshx", "primitives", {"shape": "teapot"})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("", "meshx", "primitives", {"shape": "plane", "size": 0})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")
        with self.assertRaises(CommandError) as caught:
            call("Donut", "meshx", "primitives", {"shape": "plane"})
        self.assertEqual(code(caught.exception), "E_CONFLICT")

    def test_primitives_go_into_a_collection(self):
        call("Rack", "collection", "create", {})
        result = call("", "meshx", "primitives",
                      {"shape": "plane", "name": "Floor", "collection": "Rack"})
        self.assertEqual(result["collection"], "Rack")
        self.assertIn("Floor",
                      [item.name for item in bpy.data.collections.get("Rack").objects])

    def test_non_mesh_objects_are_rejected(self):
        call("Anchor", "object", "create", {"type": "EMPTY"})
        with self.assertRaises(CommandError) as caught:
            call("Anchor", "meshx", "subdivide", {})
        self.assertEqual(code(caught.exception), "E_BAD_ARGS")


if __name__ == "__main__":
    unittest.main()

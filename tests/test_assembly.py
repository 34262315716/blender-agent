"""Check assembly acceptance semantics and the MCP contract without Blender."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / part) for part in ("tests", "addon", "client")]
import fake_bpy

fake_bpy.install()
import bkit_mcp
from bkit import assembly, commands
from bkit.protocol import CommandError


class AssemblyTest(unittest.TestCase):
    def setUp(self):
        stub = patch.object(commands, "Assembly")
        self.factory = stub.start()
        self.addCleanup(stub.stop)
        self.measure = self.factory.return_value
        self.measure.bounds.return_value = {"min": [1, 2, 3.0005]}
        self.gap = {"kind": "ground_gap", "target": "Foot", "plane_z": 3}

    def test_per_check_tolerance_and_physical_gap(self):
        tests = [self.gap, dict(self.gap, tolerance=0.0001),
                 dict(self.gap, plane_z=3.1, expected=-0.0995)]
        result = commands.cmd_verify({"checks": tests})
        self.assertFalse(result["passed"])
        self.assertEqual([r["status"] for r in result["results"]], ["pass", "fail", "pass"])
        self.assertAlmostEqual(result["results"][1]["actual"], 0.0005)
        self.assertAlmostEqual(result["results"][2]["delta"], 0)
        self.factory.assert_called_once()

    def test_measurements_expire_between_requests(self):
        commands.cmd_query({"target": "object", "what": "bounds", "name": "Foot"})
        commands.cmd_verify({"checks": [self.gap]})
        self.assertEqual(self.factory.call_count, 2)

    def test_invalid_data_and_limits_cannot_pass(self):
        self.measure.surface_overlap.side_effect = CommandError("E_LIMIT", "large mesh")
        checks = [dict(self.gap, expected=float("nan")), dict(self.gap, tolerance=-1),
                  dict(self.gap, plane_z=True), dict(self.gap, expected=float("inf")),
                  dict(kind="surface_overlap", target="A", other="B", expected=1),
                  dict(kind="surface_overlap", target="A", other="B"), self.gap]
        result = commands.cmd_verify({"checks": checks})
        self.assertEqual([r.get("code") for r in result["results"]],
                         ["E_BAD_ARGS"] * 5 + ["E_LIMIT", None])
        self.assertFalse(result["passed"])
        self.assertEqual(result["results"][-1]["status"], "pass")

    def test_mcp_exposes_all_checks(self):
        schemas = {s["name"]: s["inputSchema"]["properties"] for s in bkit_mcp.TOOLS}
        self.assertIn("bounds", schemas["bkit_query"]["what"]["enum"])
        self.assertIn("vertices", schemas["bkit_query"]["what"]["enum"])
        self.assertIn("mesh_quality", schemas["bkit_query"]["what"]["enum"])
        self.assertIn("surface_relation", schemas["bkit_query"]["what"]["enum"])
        self.assertIn("object", schemas["bkit_see"])
        fields = schemas["bkit_verify"]["checks"]["items"]["properties"]
        self.assertEqual(set(fields["kind"]["enum"]), set(commands.CHECKS))
        self.assertTrue({"other", "plane_z", "expected", "tolerance",
                         "max_boundary_edges", "max_non_manifold_edges"} <= fields.keys())

    def test_surface_relation_verifies_distance_containment_and_support(self):
        relation = {"surface_distance": 0.0005, "intersects": False,
                    "containment": {"target_contains_other": False,
                                    "other_contains_target": True},
                    "support": {"supported": True}}
        self.measure.surface_relation.return_value = relation
        expected = {"surface_distance": 0.0005, "target_contains_other": False,
                    "other_contains_target": True, "supported": True}
        result = commands.cmd_verify({"checks": [{
            "kind": "surface_relation", "target": "Foot", "other": "Table",
            "expected": expected, "tolerance": 0.00001,
        }]})
        self.assertTrue(result["passed"])
        self.measure.surface_relation.assert_called_once_with(
            "Foot", "Table", {"kind": "surface_relation", "target": "Foot",
                              "other": "Table", "expected": expected,
                              "tolerance": 0.00001})

    def test_open_mesh_containment_is_inconclusive_not_a_pass(self):
        self.measure.surface_relation.return_value = {
            "surface_distance": 0.1, "intersects": False,
            "containment": {"target_contains_other": None, "other_contains_target": False},
            "support": {"supported": False},
        }
        result = commands.cmd_verify({"checks": [{
            "kind": "surface_relation", "target": "Open", "other": "Box",
            "expected": {"target_contains_other": False},
        }]})
        self.assertFalse(result["passed"])
        self.assertIsNone(result["results"][0]["failures"]["target_contains_other"]["actual"])

    def test_point_on_surface_makes_containment_inconclusive(self):
        measure = assembly.Assembly.__new__(assembly.Assembly)
        measure._components = {}
        measure._closed_representatives = lambda name: [0]
        measure._triangle_points = lambda name: (None, [(0.0, 0.0, 0.0)], [], [])
        measure._point_inside = lambda name, point: None
        self.assertIsNone(measure._contains("Outer", "Inner"))

    def test_triangle_piercing_interior(self):
        a = [(0, 0, 0), (4, 0, 0), (0, 4, 0)]
        b = [(1, 1, -1), (1, 1, 1), (2, 1, 1)]
        distance, left, right = assembly._triangle_distance(a, b)
        self.assertEqual(distance, 0)
        self.assertEqual(left, right)

    def test_triangle_piercing_at_world_origin(self):
        a = [(-2, -2, 0), (2, -2, 0), (0, 2, 0)]
        b = [(0, 0, -1), (0, 0, 1), (0, 1, 2)]
        distance, left, right = assembly._triangle_distance(a, b)
        self.assertEqual(distance, 0)
        self.assertEqual(left, (0, 0, 0))
        self.assertEqual(right, (0, 0, 0))

    def test_surface_distance_geometry_math(self):
        triangle_a = [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 2.0, 0.0)]
        triangle_b = [(0.0, 0.0, 0.75), (2.0, 0.0, 0.75), (0.0, 2.0, 0.75)]
        tree_a = assembly._build_triangle_tree([triangle_a])
        tree_b = assembly._build_triangle_tree([triangle_b])
        distance, witnesses = assembly._tree_distance(tree_a, [triangle_a], tree_b, [triangle_b])
        self.assertAlmostEqual(distance, 0.75)
        self.assertAlmostEqual(witnesses[0][2], 0.0)
        self.assertAlmostEqual(witnesses[1][2], 0.75)

        overlapping = [(0.25, 0.25, 0.0), (0.5, 0.25, 0.0), (0.25, 0.5, 0.0)]
        tree_overlap = assembly._build_triangle_tree([overlapping])
        distance, _ = assembly._tree_distance(tree_a, [triangle_a],
                                              tree_overlap, [overlapping])
        self.assertEqual(distance, 0.0)

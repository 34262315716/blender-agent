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
from bkit import commands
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
        fields = schemas["bkit_verify"]["checks"]["items"]["properties"]
        self.assertEqual(set(fields["kind"]["enum"]), set(commands.CHECKS))
        self.assertTrue({"other", "plane_z", "expected", "tolerance"} <= fields.keys())

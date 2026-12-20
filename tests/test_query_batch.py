"""Catalog contracts, request lifetime, limits and failure reporting."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / part) for part in ("tests", "addon", "client")]
import fake_bpy

fake_bpy.install()
import bkit_mcp
from bkit import assembly, catalog_help, commands, domains, domains_mesh_editing as mesh
from bkit.protocol import CommandError


class CatalogTest(unittest.TestCase):
    def test_task_search_prefers_render_set_to_scene_set(self):
        for query in ("render resolution samples", "\u8bbe\u7f6e\u6e32\u67d3\u5206\u8fa8\u7387"):
            result = commands.cmd_catalog({"search": query, "limit": 2})
            self.assertEqual(result["matches"][0]["operation"], "render.set")
            self.assertEqual(result["matches"][0]["example"]["verb"], "set")

    def test_all_examples_are_valid_edit_arguments(self):
        fake_bpy.reset_scene()
        covered = set()
        for domain, data in domains.DOMAINS.items():
            for verb, schema in data["verbs"].items():
                with self.subTest(domain=domain, verb=verb):
                    entry = json.loads(json.dumps(domains.catalog(domain, verb)))
                    self.assertEqual(entry["props"], schema)
                    self.assertEqual(entry["parameters"].keys(), schema.keys())
                    if "example" in entry:
                        covered.add(domain)
                        domains.validate(**entry["example"], allow_missing=True)
                    for name, spec in entry["parameters"].items():
                        if "default" in spec and "enum" in spec:
                            self.assertIn(spec["default"], spec["enum"])
                        if spec.get("required") and "example" in entry:
                            self.assertIn(name, entry["example"]["props"])
        self.assertEqual(covered, set(domains.DOMAINS))

    def test_every_verb_has_an_example_and_parameter_descriptions(self):
        for domain, data in domains.DOMAINS.items():
            for verb in data["verbs"]:
                key = f"{domain}.{verb}"
                with self.subTest(key=key):
                    entry = domains.catalog(domain, verb)
                    self.assertIn("example", entry, key)
                    for name, spec in entry["parameters"].items():
                        self.assertIn("description", spec, f"{key}.{name}")

    def test_hints_match_registered_parameters(self):
        for table in (catalog_help._OPTIONS, catalog_help._DEFAULTS, catalog_help._REQUIRED):
            for key, fields in table.items():
                domain, verb = key.split(".")
                schema = domains.DOMAINS[domain]["verbs"][verb]
                self.assertFalse(set(fields.split() if isinstance(fields, str) else fields) - schema.keys(), key)
        snap = domains.catalog("transform", "snap")["parameters"]
        self.assertEqual(snap["space"]["default"], "LOCAL")
        self.assertIn("WORLD", snap["space"]["enum"])
        self.assertIn("SURFACE", snap["to"]["description"])


class BatchTest(unittest.TestCase):
    def setUp(self):
        fake_bpy.reset_scene()
        domains.edit("Box", "object", "create", dict(
            verts=[[0, 0, 0], [0, 1, 0], [1, 0, 0]], faces=[[0, 1, 2]]))
        self.item = dict(target="object", name="Box", what="neighbors", props={"index": 0})

    def test_mixed_results_and_graph_lifetime(self):
        items = [self.item, dict(self.item, what="faces"), dict(self.item, what="connected")]
        expected = [commands.cmd_query(item) for item in items]
        with patch.object(mesh, "Topology", wraps=mesh.Topology) as build:
            self.assertEqual(commands.cmd_query({"queries": items})["results"], expected)
            self.assertEqual(build.call_count, 1)
            commands.cmd_query({"queries": [self.item]})
            self.assertEqual(build.call_count, 2)

    def test_no_stale_graph_for_different_mesh(self):
        domains.edit("Small", "object", "create", dict(verts=[[0, 0, 0]], edges=[]))
        items = [self.item, dict(self.item, name="Small"), self.item]
        result = commands.cmd_query({"queries": items})["results"]
        self.assertEqual(result[0], result[2])
        self.assertEqual(result[1]["verts"], [])
        self.assertTrue(result[0]["verts"])

    def test_batch_shape_and_indexed_errors(self):
        for args in ({"queries": []}, {"queries": [self.item] * 33},
                     {"queries": [{"queries": [self.item]}]}, dict(self.item, queries=[self.item])):
            with self.assertRaises(CommandError):
                commands.cmd_query(args)
        with self.assertRaisesRegex(CommandError, r"queries\[1\]") as error:
            commands.cmd_query({"queries": [self.item, dict(self.item, name="Missing")]})
        self.assertEqual(error.exception.code, "E_NOT_FOUND")
        with patch.object(commands, "MAX_FRAME", 4100), self.assertRaises(CommandError) as error:
            commands.cmd_query({"queries": [self.item]})
        self.assertEqual(error.exception.code, "E_LIMIT")

    def test_client_exposes_single_and_batch(self):
        schema = next(t["inputSchema"] for t in bkit_mcp.TOOLS if t["name"] == "bkit_query")
        queries = schema["properties"]["queries"]
        self.assertEqual(queries["maxItems"], 32)
        self.assertNotIn("queries", queries["items"]["properties"])
        self.assertIn("path", queries["items"]["properties"]["what"]["enum"])

    def test_overlap_budget_before_exact_checks_and_result_reuse(self):
        with patch.object(assembly, "bpy"):
            request = assembly.Assembly()
        request._get = Mock(return_value=(Mock(), [], [0]*3, [3]*3))
        tree = Mock()
        tree.overlap.return_value = [(0, 0)]
        blocks = [(tree, [0], [0]*3, [1]*3), (tree, [1], [2]*3, [3]*3)]
        request._blocks = Mock(return_value=blocks)
        with patch.object(assembly, "_MAX_COMBINATIONS", 1), self.assertRaises(CommandError) as error:
            request.surface_overlap("A", "B")
        self.assertEqual(error.exception.code, "E_LIMIT")
        tree.overlap.assert_not_called()
        with patch.object(assembly, "_MAX_COMBINATIONS", 2):
            result = request.surface_overlap("A", "B")
            self.assertEqual(result["samples"], [[0, 0], [1, 1]])
            self.assertEqual(result, request.surface_overlap("A", "B"))
        self.assertEqual(tree.overlap.call_count, 2)

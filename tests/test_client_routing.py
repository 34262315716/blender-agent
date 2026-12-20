"""Exercise the stdio dispatcher on isolated loopback bridges."""

import json
import os
import socketserver
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "client"))
import bkit_client as client
import bkit_launch as launcher
import bkit_mcp as mcp


class Bridge(socketserver.BaseRequestHandler):
    def handle(self):
        while True:
            try:
                request = client.recv(self.request)
            except ConnectionError:
                return
            if self.server.token and request.get("token") != self.server.token:
                client.send(self.request, {"id": request["id"], "ok": False, "error": {"code": "E_AUTH"}})
                continue
            if request["cmd"] == "sys.ping":
                result = self.server.pong
            else:
                self.server.calls.append(request)
                result = {"response": {"ok": True}} if request["cmd"] == "sys.result" else {}
            client.send(self.request, {"id": request["id"], "ok": True, "result": result})


class RoutingTest(unittest.TestCase):
    def bridge(self, pid, path):
        server = socketserver.TCPServer(("127.0.0.1", 0), Bridge)
        server.pong = {"pid": pid, "file": path, "pong": True,
                       "identity": {"pid": pid, "file": path, "epoch": 0, "instance": str(pid)}}
        server.token = ""
        server.calls = []
        server.port = server.server_address[1]
        server.entry = {"port": server.port, "pid": pid, "started": 1, "blend": path}
        thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def setUp(self):
        self.other = self.bridge(12, "other123.blend")
        self.rows = [self.other.entry]
        for override in (patch.object(client._instances, "load_rows", return_value=self.rows),
                         patch.multiple(mcp, TARGET="", _selection=None, PORT=self.other.port)):
            override.start()
            self.addCleanup(override.stop)

    def tool(self, name, /, **args):
        with patch.object(mcp, "_reply") as reply:
            mcp.handle({"method": "tools/call", "id": 1,
                        "params": {"name": name, "arguments": args}})
            return reply.call_args.args[0]["result"]

    def test_failed_selection_never_defaults_or_retargets(self):
        for target in ("missing.blend", "123"):
            result = self.tool("bkit_use", target=target)
            self.assertTrue(result["isError"])
            self.assertIsNone(json.loads(result["content"][0]["text"])["port"])
            self.assertTrue(self.tool("bkit_edit")["isError"])
        self.assertEqual(self.other.calls, [])

    def test_latest_pins_window_and_reset_follows_newest(self):
        self.assertFalse(self.tool("bkit_use", target="latest")["isError"])
        newer = self.bridge(14, "new.blend")
        self.rows.insert(0, newer.entry)
        self.assertFalse(self.tool("bkit_edit")["isError"])
        self.assertEqual(len(self.other.calls), 1)
        self.rows.pop()
        self.assertTrue(self.tool("bkit_edit")["isError"])
        self.assertEqual(newer.calls, [])
        self.assertFalse(self.tool("bkit_use", target="")["isError"])
        self.assertFalse(self.tool("bkit_edit")["isError"])
        self.assertEqual(len(newer.calls), 1)

    def test_ambiguous_path_and_reused_identity(self):
        second = self.bridge(14, "other.blend")
        self.rows.append(second.entry)
        self.assertTrue(self.tool("bkit_use", target="otheR")["isError"])
        self.assertFalse(self.tool("bkit_use", target="other.blend")["isError"])
        second.entry["started"] += 1
        self.assertTrue(self.tool("bkit_edit")["isError"])
        self.assertEqual(second.calls, [])
        self.assertEqual(self.other.calls, [])

    def test_stale_registry_and_unsaved_file(self):
        self.other.pong["file"] = ""
        self.assertIsNone(client.resolve_port("other"))
        self.other.pong["pid"] = 999
        self.assertIsNone(client.resolve_port("12"))
        self.assertFalse(client.list_instances(include_dead=True)[0]["pid_matches"])
        self.assertTrue(self.tool("bkit_use", target="12")["isError"])
        self.assertTrue(self.tool("bkit_edit")["isError"])
        self.assertEqual(self.other.calls, [])

    def test_socket_revalidated_after_discovery(self):
        rows = client.list_instances()
        self.assertFalse(self.tool("bkit_use", target="12")["isError"])
        self.other.pong["pid"] = 999
        with patch.object(mcp, "list_instances", return_value=rows):
            self.assertTrue(self.tool("bkit_edit")["isError"])
        self.assertEqual(self.other.calls, [])

    def test_unresponsive_registration_does_not_redirect_write(self):
        other = self.bridge(13, "second.blend")
        other.pong = {}
        self.rows.append(other.entry)
        self.assertTrue(self.tool("bkit_edit")["isError"])
        self.assertEqual(self.other.calls, [])
        self.assertFalse(self.tool("bkit_use", target="12")["isError"])
        self.assertFalse(self.tool("bkit_edit")["isError"])
        self.assertEqual(self.other.calls[0]["guard"], self.other.pong["identity"])

    def test_single_instance_pins_on_first_write(self):
        self.assertFalse(self.tool("bkit_edit")["isError"])
        newer = self.bridge(15, "newer.blend")
        self.rows.insert(0, newer.entry)
        self.assertFalse(self.tool("bkit_edit")["isError"])
        self.assertEqual(len(self.other.calls), 2)
        self.assertEqual(newer.calls, [])
        self.other.pong["identity"]["epoch"] += 1
        self.assertTrue(self.tool("bkit_edit")["isError"])

    def test_token_used_for_discovery_forwarding_and_result_lookup(self):
        self.other.token = "test-token"
        with patch.dict(os.environ, BKIT_TOKEN=self.other.token):
            self.assertFalse(self.tool("bkit_use", target="12")["isError"])
            self.assertFalse(self.tool("bkit_edit")["isError"])
            self.assertEqual(self.other.calls[0]["token"], self.other.token)
            with patch.object(mcp, "_RESULT_TARGETS", {"job": {"port": self.other.port, "pid": 12}}):
                self.assertFalse(self.tool("bkit_result", request_id="job")["isError"])
            self.assertEqual(self.other.calls[1]["token"], self.other.token)

    def test_query_schema_and_forwarding(self):
        schema = next(t["inputSchema"] for t in mcp.TOOLS if t["name"] == "bkit_query")
        self.assertEqual(schema["properties"]["props"]["type"], "object")
        for what in ("geometry", "neighbors", "loops", "connected", "path"):
            self.assertIn(what, schema["properties"]["what"]["enum"])
        result_schema = next(t["inputSchema"] for t in mcp.TOOLS if t["name"] == "bkit_result")
        self.assertEqual(result_schema["required"], ["request_id"])
        args = {"target": "object", "name": "Cube", "what": "path", "props": {"start": 1}}
        self.assertFalse(self.tool("bkit_query", **args)["isError"])
        self.assertEqual(self.other.calls[0]["args"], args)

    def test_launch_follows_child_pid_on_offset_port(self):
        self.other.pong = {"unrelated": True}
        child = self.bridge(22, "child.blend")
        self.rows.append(child.entry)
        process = Mock(pid=22)
        process.poll.return_value = None
        with patch.object(launcher.subprocess, "Popen", return_value=process) as spawn:
            result, detail = launcher.launch("fake", self.other.port, wait=1)
        self.assertIs(result, process)
        self.assertIn(str(child.port), detail)
        self.assertEqual(spawn.call_args.kwargs["env"]["BKIT_LAUNCH_PORT"], str(self.other.port))

    def test_launcher_reuses_existing_bridge(self):
        with patch.object(launcher.subprocess, "Popen") as spawn:
            self.assertIsNone(launcher.launch("fake", self.other.port)[0])
            spawn.assert_not_called()

    def test_launch_tool_starts_blender_and_reports_pid(self):
        process = Mock(pid=42)
        with patch.object(launcher, "find_blender", return_value="C:/blender.exe") as find, \
             patch.object(launcher, "launch",
                          return_value=(process, "listen on 9878 after 1.0s")) as launch:
            result = self.tool("bkit_launch", factory_startup=True, wait_seconds=30)
        self.assertFalse(result["isError"])
        payload = json.loads(result["content"][0]["text"])
        self.assertEqual(payload["pid"], 42)
        find.assert_called_once_with("")
        launch.assert_called_once_with("C:/blender.exe", port=self.other.port, wait=30.0,
                                       extra=["--factory-startup"], dry_run=False)

    def test_launch_tool_reports_missing_executable(self):
        with patch.object(launcher, "find_blender", side_effect=FileNotFoundError("no blender")):
            result = self.tool("bkit_launch")
        self.assertTrue(result["isError"])
        self.assertIn("no blender", result["content"][0]["text"])

    def test_factory_startup_precedes_python_expr(self):
        with patch.object(launcher.subprocess, "Popen") as spawn:
            _process, detail = launcher.launch("fake", self.other.port, wait=0.2,
                                               extra=["--factory-startup"], dry_run=True)
        spawn.assert_not_called()
        self.assertIn("--factory-startup", detail)
        self.assertLess(detail.index("--factory-startup"), detail.index("--python-expr"))

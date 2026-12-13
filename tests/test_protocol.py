"""Protocol and server tests; no Blender needed."""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "client"))
sys.path.insert(0, str(ROOT / "addon"))

# The add-on package imports bpy at module level; tests only need the transport.
import types
_bpy = types.ModuleType("bpy")
_bpy.app = types.SimpleNamespace(version_string="test")
sys.modules.setdefault("bpy", _bpy)

import bkit
from bkit import protocol
from bkit.executor import Executor
from bkit.server import Server


class ProtocolTest(unittest.TestCase):
    def test_roundtrip(self):
        message = {"id": "a", "cmd": "sys.ping", "args": {}}
        self.assertEqual(list(protocol.frames(protocol.encode(message))), [message])

    def test_frames_ignores_partial_tail(self):
        data = protocol.encode({"id": "a"}) + b"\x00\x00"
        self.assertEqual(len(list(protocol.frames(data))), 1)

    def test_rejects_bad_json(self):
        import struct
        body = b"not json"
        with self.assertRaises(protocol.ProtocolError):
            protocol.decode(body)


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.executor = Executor()
        self.executor.register("test.echo", lambda args: {"echo": args})
        self.executor.register("test.slow", lambda args: (time.sleep(0.3), {"done": True})[1])
        self.server = Server(self.executor, port=0, exec_timeout=5.0)
        self.server.start()

    def tearDown(self):
        self.server.stop()

    def _pump_forever(self):
        stop = threading.Event()

        def loop():
            while not stop.is_set():
                self.executor.pump()
                time.sleep(0.002)

        thread = threading.Thread(target=loop, daemon=True)
        thread.start()
        return stop, thread

    def test_echo(self):
        from bkit_client import Client

        stop, thread = self._pump_forever()
        try:
            with Client(port=self.server.port) as client:
                response = client.call("test.echo", {"x": 1})
        finally:
            stop.set(); thread.join(timeout=2)
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["result"], {"echo": {"x": 1}})

    def test_unknown_command(self):
        from bkit_client import Client

        stop, thread = self._pump_forever()
        try:
            with Client(port=self.server.port) as client:
                response = client.call("nope")
        finally:
            stop.set(); thread.join(timeout=2)
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "E_UNKNOWN_CMD")

    def test_timeout(self):
        release = threading.Event()
        self.executor.register("test.hang", lambda args: release.wait(3))
        stop, thread = self._pump_forever()
        self.server.exec_timeout = 0.2
        try:
            from bkit_client import Client
            with Client(port=self.server.port) as client:
                response = client.call("test.hang")
        finally:
            release.set()
            stop.set(); thread.join(timeout=2)
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "E_TIMEOUT")
        self.assertEqual(response["error"]["state"], "running")
        self.assertIn("Do not retry", response["error"]["message"])

    def test_queued_timeout_never_executes(self):
        from bkit_client import Client

        writes = []
        self.executor.register("test.write", writes.append)
        self.server.exec_timeout = 0.05
        with Client(port=self.server.port) as client:
            response = client.call("test.write")
        self.assertEqual(response["error"]["code"], "E_TIMEOUT")
        self.assertEqual(response["error"]["state"], "cancelled")
        self.executor.pump()
        self.assertEqual(writes, [])

    def test_stop_cancels_queue_and_rejects_late_requests(self):
        pending = self.executor.submit("test.echo", {})
        self.server.stop()
        self.assertTrue(pending.cancelled())
        response = self.server._dispatch({"id": "late", "cmd": "test.echo"})
        self.assertEqual(response["error"]["code"], "E_CANCELLED")
        self.assertEqual(self.executor.pending(), 0)

    def test_completion_at_timeout_returns_result(self):
        from concurrent.futures import Future, TimeoutError

        future = Future()
        future.set_result(42)
        with patch.object(self.executor, "submit", return_value=future), \
             patch.object(future, "result", side_effect=[TimeoutError(), 42]):
            response = self.server._dispatch({"id": "race", "cmd": "test.echo"})
        self.assertEqual(response, protocol.ok("race", 42))

    def test_token_required(self):
        self.server.token = "secret"
        stop, thread = self._pump_forever()
        try:
            from bkit_client import Client
            with Client(port=self.server.port) as client:
                denied = client.call("test.echo")
            with Client(port=self.server.port, token="secret") as client:
                allowed = client.call("test.echo")
        finally:
            stop.set(); thread.join(timeout=2)
        self.assertEqual(denied["error"]["code"], "E_AUTH")
        self.assertTrue(allowed["ok"])


class LifecycleTest(unittest.TestCase):
    def test_launch_port_and_timer_lifetime(self):
        registered = set()
        fake_bpy = Mock()
        timers = fake_bpy.app.timers
        timers.is_registered.side_effect = registered.__contains__
        timers.register.side_effect = lambda callback, **kwargs: registered.add(callback)
        timers.unregister.side_effect = registered.remove
        fake_bpy.context.preferences.addons.get.return_value.preferences.port = 12345
        modules = dict(commands=Mock(), instances=Mock(), prefs=Mock(CLASSES=()),
                       txn=Mock(CLASSES=()), session=Mock())
        with patch.multiple(bkit, create=True, bpy=fake_bpy, _server=None,
                            _last_blend="", **modules), \
             patch.object(bkit, "Server") as server, \
             patch.dict(os.environ, {"BKIT_LAUNCH_PORT": "54321"}):
            bkit.register()
            bkit.register()
            self.assertEqual(server.call_count, 1)
            self.assertEqual(server.call_args.kwargs["port"], 54321)
            self.assertNotIn("BKIT_LAUNCH_PORT", os.environ)
            self.assertEqual(registered, {bkit._pump})
            bkit.unregister()
            self.assertFalse(registered)
            modules["session"].unregister.assert_called_once()
            bkit.register()
            self.assertEqual(server.call_args.kwargs["port"], 12345)
            bkit.unregister()
            self.assertFalse(registered)
            for invalid in ["oops", "1023", "65536"]:
                os.environ["BKIT_LAUNCH_PORT"] = invalid
                with self.assertRaisesRegex(ValueError, "BKIT_LAUNCH_PORT"):
                    bkit.register()
                self.assertNotIn("BKIT_LAUNCH_PORT", os.environ)


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Protocol and server tests; no Blender needed."""

from __future__ import annotations

import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "client"))
sys.path.insert(0, str(ROOT / "addon"))

# The add-on package imports bpy at module level; tests only need the transport.
import types
_bpy = types.ModuleType("bpy")
_bpy.app = types.SimpleNamespace(version_string="test")
sys.modules.setdefault("bpy", _bpy)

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
        from bkit import commands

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
        self.executor.register("test.hang", lambda args: time.sleep(2.0))
        stop, thread = self._pump_forever()
        self.server.exec_timeout = 0.2
        try:
            from bkit_client import Client
            with Client(port=self.server.port) as client:
                response = client.call("test.hang")
        finally:
            stop.set(); thread.join(timeout=2)
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "E_TIMEOUT")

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


if __name__ == "__main__":
    unittest.main(verbosity=2)

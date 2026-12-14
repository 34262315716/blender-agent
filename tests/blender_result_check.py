"""Check result retrieval and request deduplication in standalone Blender."""

import socket
import sys
import threading
import time
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "client"))

from bkit.executor import Executor
from bkit.protocol import recv, send
from bkit.server import Server

executor = Executor()
calls = []


def slow(_args):
    calls.append("ran")
    time.sleep(0.25)
    return {"value": 53}


executor.register("test.slow", slow)
server = Server(executor, port=0, exec_timeout=0.03)
server.start()
done = threading.Event()
errors = []


def client_check():
    try:
        with socket.create_connection(("127.0.0.1", server.port), timeout=5) as sock:
            sock.settimeout(5)
            request = {"id": "stable-53", "cmd": "test.slow", "args": {}}
            send(sock, request)
            first = recv(sock)
            assert first["error"]["state"] == "running", first
            assert first["error"]["request_id"] == request["id"], first
            deadline = time.monotonic() + 5
            final = None
            while time.monotonic() < deadline:
                send(sock, {"id": "poll-53", "cmd": "sys.result",
                            "args": {"request_id": request["id"]}})
                final = recv(sock)
                if final.get("ok"):
                    break
                assert final["error"]["code"] == "E_PENDING", final
                time.sleep(0.02)
            assert final and final["ok"], final
            assert final["result"]["response"]["result"] == {"value": 53}, final
            send(sock, request)
            duplicate = recv(sock)
            assert duplicate["ok"] and duplicate["result"] == {"value": 53}, duplicate
            assert calls == ["ran"], calls
            print("BLENDER_53_RESULT_OK", bpy.app.version_string, flush=True)
    except BaseException as exc:  # reported to the main thread before Blender exits
        errors.append(repr(exc))
    finally:
        done.set()


thread = threading.Thread(target=client_check, daemon=True)
thread.start()
deadline = time.monotonic() + 10
while not done.is_set() and time.monotonic() < deadline:
    executor.pump(budget=0.01)
    time.sleep(0.005)
server.stop()
thread.join(timeout=1)
if not done.is_set():
    raise AssertionError("client did not finish before the deadline")
if errors:
    raise AssertionError(errors[0])

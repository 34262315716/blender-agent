"""Exercise the documented Agent path against a private Blender bridge."""

import os
from pathlib import Path
import sys
import threading
import time
from unittest.mock import patch
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "addon"), str(ROOT / "client")]
from bkit import commands, txn
from bkit.executor import Executor
from bkit.server import Server
import bkit_client
import bkit_mcp as mcp

executor = Executor()
bpy.utils.register_class(txn.BKIT_OT_txn_apply)
commands.register(executor)
server = Server(executor, port=0)
server.start()
failures = []


def scenario():
    try:
        with patch.object(bkit_client._instances, "load_rows", return_value=[
            {"pid": os.getpid(), "port": server.port, "started": 1, "blend": ""}
        ]), patch.multiple(mcp, TARGET="", _selection=None, PORT=server.port), patch.object(mcp, "_reply") as reply:
            def call(tool, **arguments):
                mcp.handle({"jsonrpc": "2.0", "method": "tools/call", "id": 1,
                            "params": {"name": tool, "arguments": arguments}})
                return reply.call_args.args[0]["result"]

            def run(tool, **arguments):
                result = call(tool, **arguments)
                assert not result["isError"], result
                return result["structuredContent"]

            hit = run("bkit_catalog", search="create cube", limit=1)["data"]["matches"][0]
            assert hit["operation"] == "object.create", hit
            run("bkit_focus", mode="assembly")
            steps = [{**hit["example"], "target": name,
                      "props": {"shape": "cube", "size": 1, "location": [x, 0, 0.5]}}
                     for name, x in (("PartA", 0), ("PartB", 1.05))]
            preflight = run("bkit_txn", steps=steps)["data"]["preflight"]
            assert preflight["status"] == "static_pass" and not preflight["execution_guaranteed"]
            assert run("bkit_txn", steps=steps, dry_run=False)["data"]["applied"] == 2
            result = run("bkit_verify", checks=[
                {"kind": "surface_relation", "target": "PartA", "other": "PartB",
                 "expected": {"surface_distance": 0.05, "intersects": False}},
            ])
            assert result["acceptance"]["passed"], result
            image = call("bkit_see", objects=["PartA", "PartB"], width=64, height=64)
            assert not image["isError"], image
            assert any(item["type"] == "image" for item in image["content"])
            assert "image" not in image["structuredContent"]["data"]
    except BaseException as exc:
        failures.append(exc)


worker = threading.Thread(target=scenario, daemon=True)
worker.start()
try:
    deadline = time.monotonic() + 25
    while worker.is_alive() and time.monotonic() < deadline:
        executor.pump()
        time.sleep(0.002)
    assert not worker.is_alive(), "Agent contract scenario timed out"
    if failures:
        raise failures[0]
finally:
    server.stop()
print("AGENT_CONTRACT_OK", flush=True)

"""Validate remote rendering and cancellation in a fresh headless process."""

import os
from pathlib import Path
from queue import Queue
import sys
from tempfile import TemporaryDirectory
import threading
import time

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "addon"), str(ROOT / "client")]
from bkit import commands, render_jobs
from bkit.executor import Executor
from bkit.server import Server
from bkit_client import Client, probe


def run(directory):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = scene.render.resolution_y = 64
    source = directory / "source.blend"
    still = directory / "preview.png"
    bpy.ops.wm.save_as_mainfile(filepath=str(source))
    original_output = scene.render.filepath
    executor = Executor()
    commands.register(executor)
    os.environ["BKIT_TOKEN"] = "test-only"
    server = Server(executor, port=0, token=os.environ["BKIT_TOKEN"])
    server.start()
    outcome = Queue()

    def calls():
        try:
            pong = probe(port=server.port, timeout=3)
            assert pong and pong["file"] == str(source), pong
            with Client(port=server.port, token="") as unauthenticated:
                assert unauthenticated.call("sys.ping")["error"]["code"] == "E_AUTH"
            with Client(port=server.port) as client:
                guard = pong["identity"]

                def edit(verb, **props):
                    reply = client.call("bkit_edit", {"domain": "render", "verb": verb, "props": props}, guard=guard)
                    assert reply["ok"], reply
                    return reply["result"]

                def wait_for_end(job_id):
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline:
                        job = edit("status")["job"]
                        assert job["job_id"] == job_id
                        if job["state"] not in ("running", "cancelling"):
                            return job
                        time.sleep(0.02)
                    raise AssertionError("render did not reach a terminal state")

                job = edit("still", path=str(still))
                finished = wait_for_end(job["job_id"])
                assert finished["state"] == "finished" and still.stat().st_size > 0, finished
                job = edit("animation", path=str(directory / "anim_"), frame_start=1, frame_end=250)
                assert edit("status")["job"]["state"] == "running"
                assert edit("cancel")["cancel_requested"]
                cancelled = wait_for_end(job["job_id"])
                assert cancelled["state"] == "cancelled", cancelled
        except BaseException as exc:
            outcome.put(exc)
        else:
            outcome.put(None)

    thread = threading.Thread(target=calls, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 55
        while thread.is_alive() and time.monotonic() < deadline:
            executor.pump()
            time.sleep(0.002)
        assert not thread.is_alive(), "test client did not finish"
        if error := outcome.get_nowait():
            raise error
        assert bpy.data.filepath == str(source)
        assert scene.render.filepath == original_output
    finally:
        server.stop()
        render_jobs.stop()


with TemporaryDirectory(prefix="bkit_isolated_render_test_") as tmp:
    run(Path(tmp))
print("RENDER_JOBS_OK", flush=True)

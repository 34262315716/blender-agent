"""Run remote still/animation renders against an isolated scene snapshot."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

import bpy

from bkit.protocol import CommandError


class RenderJob:
    def __init__(self, scene, verb, props):
        self.id = uuid4().hex
        self.scene = scene.name
        self.verb = verb
        self.cancel_requested = False
        self.outcome = None
        self.directory = tempfile.TemporaryDirectory(prefix="bkit_render_")
        root = Path(self.directory.name)
        snapshot = root / "snapshot.blend"
        self.result = root / "result.json"
        payload = root / "request.json"
        try:
            flags = bpy.ops.wm.save_as_mainfile(filepath=str(snapshot), copy=True, relative_remap=True)
            if "FINISHED" not in flags:
                raise CommandError("E_OPERATOR", "could not save the render snapshot")
            payload.write_text(json.dumps([self.scene, verb, props]), encoding="utf-8")
            entry = Path(__file__).resolve().with_name("render_worker.py")
            command = [bpy.app.binary_path, "-b", "--factory-startup", "--disable-autoexec",
                       str(snapshot), "--python-exit-code", "7", "--python", str(entry),
                       "--", str(payload), str(self.result)]
            self.process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
        except Exception:
            self.directory.cleanup()
            raise

    def status(self):
        if self.outcome is None:
            code = self.process.poll()
            if code is None:
                return {"job_id": self.id, "state": "cancelling" if self.cancel_requested else "running"}
            try:
                completed = json.loads(self.result.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                completed = None
            if code == 0 and completed is not None:
                self.outcome = completed
            elif self.cancel_requested:
                self.outcome = {"state": "cancelled"}
            else:
                self.outcome = completed or {"state": "failed", "error": f"worker exited with code {code}"}
            self.directory.cleanup()
        return {"job_id": self.id, **self.outcome}

    def cancel(self):
        if self.process.poll() is None and not self.cancel_requested:
            try:
                self.process.terminate()
            except ProcessLookupError:
                pass
            else:
                self.cancel_requested = True
        return self.status()


_job: RenderJob | None = None


def command(target, verb, props):
    from bkit.domains_render import _render_status, _scene

    global _job
    if verb == "status":
        job = _job.status() if _job is not None else None
        return _render_status(_scene(target)) | {"job": job}
    if verb == "cancel":
        if _job is None or (target and target != _job.scene):
            return {"cancelled": False, "job": None}
        job = _job.cancel()
        return {"cancelled": job["state"] == "cancelled",
                "cancel_requested": job["state"] in ("cancelling", "cancelled"), "job": job}
    if _job is not None and _job.status()["state"] in ("running", "cancelling"):
        raise CommandError("E_CONFLICT", "a bkit render is already running")
    if bpy.context.mode != "OBJECT":
        raise CommandError("E_CONFLICT", "switch to Object Mode before taking a render snapshot")
    scene = _scene(target)
    if verb == "animation" and props.get("frame_start", scene.frame_start) > props.get("frame_end", scene.frame_end):
        raise CommandError("E_BAD_ARGS", "frame_start must not exceed frame_end")
    try:
        _job = RenderJob(scene, verb, props)
    except OSError as exc:
        raise CommandError("E_OPERATOR", f"could not start render worker: {exc}") from exc
    return _job.status()


def stop():
    if _job is not None and _job.process.poll() is None:
        _job.cancel()
        try:
            _job.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            _job.process.kill()
            _job.process.wait()
        _job.status()
    elif _job is not None:
        _job.status()

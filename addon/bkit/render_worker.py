"""Headless entry point for a single render job; this process has no bridge."""

import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bkit.domains_render import _render_animation, _render_still, _scene


def main():
    payload, output = map(Path, sys.argv[sys.argv.index("--") + 1:])
    try:
        target, verb, props = json.loads(payload.read_text(encoding="utf-8"))
        scene = _scene(target)
        if bpy.context.window is not None:
            bpy.context.window.scene = scene
        run = {"still": _render_still, "animation": _render_animation}[verb]
        result = {"state": "finished", "result": run(scene, props)}
    except Exception as exc:
        result = {"state": "failed", "error": f"{type(exc).__name__}: {exc}"}
    output.write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main()

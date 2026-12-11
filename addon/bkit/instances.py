"""Instance registry: one JSON file per running Blender window.

The bridge port is per process now, so a second Blender gets 9879, 9880…
instead of silently sharing 9878. Clients read this directory to find the
window they actually mean, instead of assuming one fixed port.

Only stdlib imports here: the MCP client loads this module by path without
bpy available.
"""

from __future__ import annotations

import atexit
import json
import os
import time
from pathlib import Path
from typing import Any


def home() -> Path:
    """Root of the registry; override with BKIT_HOME."""
    override = os.environ.get("BKIT_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    local = os.environ.get("LOCALAPPDATA", "").strip()
    if local:
        return Path(local) / "bkit"
    return Path.home() / ".bkit"


def instances_dir() -> Path:
    return home() / "instances"


def _pid_path(pid: int | None = None) -> Path:
    return instances_dir() / f"{os.getpid() if pid is None else pid}.json"


def register(port: int, extra: dict[str, Any] | None = None) -> Path:
    """Publish this process as a bridge instance and clean up on exit."""
    folder = instances_dir()
    folder.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "pid": os.getpid(),
        "port": int(port),
        "started": time.time(),
        "version": 1,
    }
    if extra:
        payload.update(extra)
    path = _pid_path()
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    atexit.register(unregister)
    return path


def update(port: int, extra: dict[str, Any] | None = None) -> None:
    """Refresh the entry (port or blend file changed while running)."""
    path = _pid_path()
    payload: dict[str, Any] = {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        payload = {"pid": os.getpid(), "started": time.time(), "version": 1}
    payload["port"] = int(port)
    if extra:
        payload.update(extra)
    folder = instances_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def unregister() -> None:
    try:
        _pid_path().unlink()
    except OSError:
        pass


def load_rows() -> list[dict[str, Any]]:
    """Every published entry, newest first; malformed files are skipped."""
    folder = instances_dir()
    rows: list[dict[str, Any]] = []
    if not folder.is_dir():
        return rows
    for path in folder.glob("*.json"):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict) or not isinstance(row.get("port"), int):
            continue
        try:
            row["pid"] = int(row.get("pid", path.stem))
        except (TypeError, ValueError):
            continue
        rows.append(row)
    rows.sort(key=lambda row: float(row.get("started", 0.0)), reverse=True)
    return rows

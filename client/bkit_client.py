"""Minimal client for the bkit bridge.

    python -m bkit_client ping
    python -m bkit_client scene.list
    python -m bkit_client object.set Base01 --location 0,0,1
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import uuid
from typing import Any

import importlib.util
from pathlib import Path

# Load protocol.py by path: the bkit package itself imports bpy, which the
# client does not have.
def _load(name: str, filename: str):
    path = Path(__file__).resolve().parent.parent / "addon" / "bkit" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_protocol = _load("bkit_protocol_client", "protocol.py")
recv, send = _protocol.recv, _protocol.send

# instances.py is stdlib-only on purpose, so the client can share it.
_instances = _load("bkit_instances_client", "instances.py")

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9878
PROBE_TIMEOUT = 0.6


def probe(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, timeout: float = PROBE_TIMEOUT) -> dict | None:
    """Ping one port; returns the pong payload, or None when nothing answers."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            send(sock, {"id": "probe", "cmd": "sys.ping", "args": {}})
            response = recv(sock)
    except (OSError, ValueError):
        return None
    if not isinstance(response, dict) or not response.get("ok"):
        return None
    result = response.get("result")
    return result if isinstance(result, dict) else None


def list_instances(include_dead: bool = False) -> list[dict]:
    """Live Blender bridges, newest first.

    Each row carries pid, port, started, blend path and the ping payload, so a
    caller can tell two windows apart before sending work to one.
    """
    rows: list[dict] = []
    for row in _instances.load_rows():
        host = str(row.get("host") or DEFAULT_HOST)
        port = int(row["port"])
        pong = probe(host, port)
        entry = dict(row)
        entry["host"] = host
        entry["alive"] = pong is not None
        if pong is None:
            if include_dead:
                rows.append(entry)
            continue
        entry["blender"] = pong.get("blender")
        entry["file"] = pong.get("file") or row.get("blend") or ""
        entry["pid_matches"] = pong.get("pid") == entry.get("pid")
        rows.append(entry)
    return rows


def resolve_port(target: str = "") -> int | None:
    """Pick the bridge port a client should use.

    target:
        "" or "latest"  newest live instance
        digits          that process id
        other text      case-insensitive substring of the open .blend path

    Returns None when this deployment has no live registry entry, so callers
    can fall back to the legacy fixed port.
    """
    rows = list_instances()
    if not rows:
        return None
    text = (target or "").strip()
    if text and text.lower() != "latest":
        if text.isdigit():
            for row in rows:
                if str(row.get("pid")) == text:
                    return int(row["port"])
            return None
        needle = text.lower()
        for row in rows:
            haystack = str(row.get("file") or row.get("blend") or "").lower()
            if needle in haystack:
                return int(row["port"])
        return None
    return int(rows[0]["port"])


class Client:
    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, token: str = "") -> None:
        self.host = host
        self.port = port
        self.token = token
        self._sock: socket.socket | None = None

    def __enter__(self) -> "Client":
        sock = socket.create_connection((self.host, self.port), timeout=10.0)
        sock.settimeout(300.0)
        self._sock = sock
        return self

    def __exit__(self, *exc: Any) -> bool:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        return False

    def call(self, cmd: str, args: dict | None = None) -> dict:
        if self._sock is None:
            raise RuntimeError("client is not connected; use it as a context manager")
        request = {"id": uuid.uuid4().hex, "cmd": cmd, "args": args or {}}
        if self.token:
            request["token"] = self.token
        send(self._sock, request)
        while True:
            response = recv(self._sock)
            if response.get("id") == request["id"]:
                return response


def _triplet(text: str) -> list[float]:
    parts = [float(part) for part in text.replace(" ", "").split(",") if part]
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("expected three comma-separated numbers")
    return parts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="talk to a running bkit bridge")
    parser.add_argument("cmd", help="command name, e.g. sys.ping or scene.list")
    parser.add_argument("value", nargs="?", default="", help="object name for object.* commands")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--token", default="")
    parser.add_argument("--location", type=_triplet)
    parser.add_argument("--scale", type=_triplet)
    parser.add_argument("--rotation", type=_triplet)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args(argv)

    payload: dict = {}
    if args.cmd.startswith("object."):
        payload["name"] = args.value
    if args.location is not None:
        payload["location"] = args.location
    if args.scale is not None:
        payload["scale"] = args.scale
    if args.rotation is not None:
        payload["rotation_euler"] = args.rotation
    if args.limit is not None:
        payload["limit"] = args.limit

    with Client(args.host, args.port, args.token) as client:
        response = client.call(args.cmd, payload)
    print(json.dumps(response, ensure_ascii=False, indent=2))
    return 0 if response.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())

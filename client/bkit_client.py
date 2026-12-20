"""Minimal client for the bkit bridge.

    python -m bkit_client ping
    python -m bkit_client scene.list
    python -m bkit_client object.set Base01 --location 0,0,1
"""

from __future__ import annotations

import argparse
import json
import os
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
ProtocolError = _protocol.ProtocolError

# instances.py is stdlib-only on purpose, so the client can share it.
_instances = _load("bkit_instances_client", "instances.py")

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = _protocol.DEFAULT_PORT
VERSION = _protocol.VERSION
PROBE_TIMEOUT = 0.6


def ping_result(response: dict) -> dict | None:
    result = response.get("result")
    if response.get("ok") is not True or not isinstance(result, dict):
        return None
    pid = result.get("pid")
    if result.get("pong") is not True or type(pid) is not int or pid <= 0:
        return None
    return result


def probe(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, timeout: float = PROBE_TIMEOUT) -> dict | None:
    """Ping one port; returns the pong payload, or None when nothing answers."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            request = {"id": "probe", "cmd": "sys.ping", "args": {}}
            if token := os.environ.get("BKIT_TOKEN"):
                request["token"] = token
            send(sock, request)
            response = recv(sock)
    except (OSError, ValueError, ProtocolError, OverflowError):
        return None
    return ping_result(response) if response.get("id") == "probe" else None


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
        entry["pid_matches"] = pong is not None and pong.get("pid") == entry.get("pid")
        entry["alive"] = entry["pid_matches"]
        if not entry["alive"]:
            if include_dead:
                rows.append(entry)
            continue
        entry["blender"] = pong.get("blender")
        # An empty ping path means an unsaved file, even if the registry lags.
        entry["file"] = pong.get("file") or ""
        entry["identity"] = pong.get("identity")
        rows.append(entry)
    return rows


def select_instance(rows: list[dict], target: str) -> dict | None:
    live = [row for row in rows if row.get("pid_matches") and row.get("alive")]
    text = target.strip().casefold()
    if not text or text == "latest":
        return live[0] if live else None
    if text.isdigit():
        matches = [row for row in live if str(row["pid"]) == text]
    else:
        matches = [row for row in live if text in row["file"].casefold()]
    return matches[0] if len(matches) == 1 else None


def resolve_port(target: str = "") -> int | None:
    """Pick the bridge port a client should use.

    target:
        "" or "latest"  newest live instance
        digits          that process id
        other text      case-insensitive substring of the open .blend path

    None means no unique live match. Only an empty target permits fallback.
    """
    row = select_instance(list_instances(), target)
    return int(row["port"]) if row else None


class Client:
    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, token: str | None = None) -> None:
        self.host = host
        self.port = port
        self.token = os.environ.get("BKIT_TOKEN", "") if token is None else token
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

    def call(self, cmd: str, args: dict | None = None, *, guard: dict | None = None) -> dict:
        if self._sock is None:
            raise RuntimeError("client is not connected; use it as a context manager")
        request = {"id": uuid.uuid4().hex, "cmd": cmd, "args": args or {}}
        if self.token:
            request["token"] = self.token
        if guard is not None:
            request["guard"] = guard
        try:
            send(self._sock, request)
            while True:
                response = recv(self._sock)
                if response.get("id") == request["id"]:
                    return response
        except TimeoutError:
            # A partial frame leaves this connection unusable. The command may
            # already have been accepted, so return its id for a new connection.
            self._sock.close()
            self._sock = None
            response = _protocol.error(request["id"], "E_TIMEOUT",
                                       "Socket timed out. Check sys.result before retrying.")
            response["error"].update(state="unknown", request_id=request["id"])
            return response


def _triplet(text: str) -> list[float]:
    parts = [float(part) for part in text.replace(" ", "").split(",") if part]
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("expected three comma-separated numbers")
    return parts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="talk to a running bkit bridge")
    parser.add_argument("cmd", help="command name, e.g. sys.ping or scene.list")
    parser.add_argument("value", nargs="?", default="", help="object name or original request id for sys.result")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--token")
    parser.add_argument("--location", type=_triplet)
    parser.add_argument("--scale", type=_triplet)
    parser.add_argument("--rotation", type=_triplet)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args(argv)

    payload: dict = {}
    if args.cmd == "sys.result":
        payload["request_id"] = args.value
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

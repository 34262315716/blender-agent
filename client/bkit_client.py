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
_PROTOCOL_PATH = Path(__file__).resolve().parent.parent / "addon" / "bkit" / "protocol.py"
_spec = importlib.util.spec_from_file_location("bkit_protocol_client", _PROTOCOL_PATH)
_protocol = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_protocol)
recv, send = _protocol.recv, _protocol.send

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9878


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

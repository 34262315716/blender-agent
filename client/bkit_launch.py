"""Start Blender with the bkit add-on enabled, then wait for the bridge.

    python client/bkit_launch.py                 # launch and ping
    python client/bkit_launch.py --dry-run       # print the command only
    python client/bkit_launch.py --port 9877 --wait 90

The launcher never starts a second copy when the port already answers.
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_PORT = 9878

CANDIDATES = (
    r"E:\program\BLENDER\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe",
)

ENABLE_SNIPPET = (
    "import bpy; "
    "bpy.ops.preferences.addon_enable(module=\"bkit\")"
)


def find_blender(explicit: str = "") -> str:
    if explicit:
        if not Path(explicit).is_file():
            raise FileNotFoundError(f"no blender executable at {explicit}")
        return explicit
    env = os.environ.get("BKIT_BLENDER", "")
    if env and Path(env).is_file():
        return env
    for candidate in CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    raise FileNotFoundError("no blender.exe found; pass --blender or set BKIT_BLENDER")


def port_open(host: str = "127.0.0.1", port: int = DEFAULT_PORT, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def launch(
    blender: str,
    port: int = DEFAULT_PORT,
    wait: float = 120.0,
    extra: list[str] | None = None,
    dry_run: bool = False,
) -> tuple[subprocess.Popen | None, str]:
    """Start Blender and wait for the bridge; returns (process, detail)."""
    if port_open(port=port):
        return None, f"already running on {port}"
    command = [blender, "--python-expr", ENABLE_SNIPPET] + (extra or [])
    if dry_run:
        return None, "would run: " + " ".join(command)
    process = subprocess.Popen(command)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if port_open(port=port):
            return process, f"listen on {port} after {wait - (deadline - time.monotonic()):.1f}s"
        time.sleep(0.5)
    return process, f"no answer on {port} within {wait:.0f}s"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="start Blender with bkit and wait for the bridge")
    parser.add_argument("--blender", default="")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--wait", type=float, default=120.0)
    parser.add_argument("--arg", action="append", default=[], help="extra Blender argument")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        blender = find_blender(args.blender)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"blender: {blender}")
    process, detail = launch(blender, args.port, args.wait, args.arg, args.dry_run)
    print(detail)
    if args.dry_run:
        return 0
    if process is None and "already running" in detail:
        return 0
    if not port_open(port=args.port):
        return 1
    # Confirm the bridge answers, not just the port.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from bkit_client import Client

    with Client(port=args.port) as client:
        response = client.call("sys.ping")
    print("ping:", response.get("ok"), response.get("result") or response.get("error"))
    return 0 if response.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())

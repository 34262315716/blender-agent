"""Start Blender with the bkit add-on enabled, then wait for the bridge.

    python client/bkit_launch.py                 # launch and ping
    python client/bkit_launch.py --dry-run       # print the command only
    python client/bkit_launch.py --port 9877 --wait 90

An existing bkit bridge is reused only after a successful sys.ping.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bkit_client import DEFAULT_PORT, _instances, probe  # noqa: E402

# Prefer the official launcher: it starts the application with the user's
# preferences (including the UI language) instead of a bare blender.exe.
LAUNCHER_CANDIDATES = (
    r"E:\program\BLENDER\blender-launcher.exe",
    r"C:\Program Files\Blender Foundation\Blender 5.3\blender-launcher.exe",
    r"C:\Program Files\Blender Foundation\Blender 5.1\blender-launcher.exe",
    r"C:\Program Files\Blender Foundation\Blender 4.5\blender-launcher.exe",
)

CANDIDATES = (
    r"E:\program\BLENDER\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe",
)

ADDON_DIR = Path(__file__).resolve().parents[1] / "addon"
ENABLE_SNIPPET = f"import sys; sys.path.insert(0, {ascii(str(ADDON_DIR))}); import bkit; bkit.register()"


def find_blender(explicit: str = "") -> str:
    if explicit:
        if not Path(explicit).is_file():
            raise FileNotFoundError(f"no blender executable at {explicit}")
        return explicit
    env = os.environ.get("BKIT_BLENDER", "")
    if env and Path(env).is_file():
        return env
    for candidate in LAUNCHER_CANDIDATES + CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    raise FileNotFoundError("no blender-launcher.exe or blender.exe found; "
                            "pass --blender or set BKIT_BLENDER")


def port_open(host: str = "127.0.0.1", port: int = DEFAULT_PORT, timeout: float = 0.4) -> bool:
    return probe(host, port, timeout) is not None


def launch(
    blender: str,
    port: int = DEFAULT_PORT,
    wait: float = 120.0,
    extra: list[str] | None = None,
    dry_run: bool = False,
) -> tuple[subprocess.Popen | None, str]:
    """Start Blender and wait for the bridge; returns (process, detail)."""
    if not 1024 <= port <= 65535:
        raise ValueError("port must be between 1024 and 65535")
    # Options such as --factory-startup must precede --python-expr so the
    # snippet runs after startup settings are applied.
    args = list(extra or [])
    if "--factory-startup" not in args:
        args.insert(0, "--factory-startup")
    command = [blender] + args + ["--python-expr", ENABLE_SNIPPET]
    if dry_run:
        return None, f"would run: BKIT_LAUNCH_PORT={port} " + " ".join(command)
    pong = probe(port=port, timeout=0.4)
    if pong and pong.get("identity"):
        return None, f"already running on {port}"
    before = {row.get("pid") for row in _instances.load_rows()}
    process = subprocess.Popen(command, env={**os.environ, "BKIT_LAUNCH_PORT": str(port)})
    deadline = time.monotonic() + wait
    exited_at = None
    while time.monotonic() < deadline:
        rows = _instances.load_rows()
        # With blender-launcher.exe the bridge belongs to the child blender.exe
        # process, so accept either our own pid or a newly registered instance.
        candidate = next((row for row in rows
                          if row.get("pid") == process.pid
                          or row.get("pid") not in before), None)
        if candidate is not None:
            actual = int(candidate["port"])
            pong = probe(port=actual)
            if pong and pong.get("identity") and pong.get("pid") == candidate.get("pid"):
                return process, (f"listen on {actual} after "
                                 f"{wait - (deadline - time.monotonic()):.1f}s")
        # blender-launcher.exe may hand off to blender.exe and exit at once;
        # keep watching for the child bridge for a short grace period.
        if process.poll() is not None:
            if exited_at is None:
                exited_at = time.monotonic()
            elif time.monotonic() - exited_at > 5.0:
                return process, f"Blender exited before answering (code {process.returncode})"
        time.sleep(0.5)
    return process, f"no answer from pid {process.pid} within {wait:.0f}s"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="start Blender with bkit and wait for the bridge")
    parser.add_argument("--blender", default="")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--wait", type=float, default=120.0)
    parser.add_argument("--arg", action="append", default=[], help="extra Blender argument")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if not 1024 <= args.port <= 65535:
        parser.error("--port must be between 1024 and 65535")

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
    return 0 if process is None or detail.startswith("listen on ") else 1


if __name__ == "__main__":
    sys.exit(main())

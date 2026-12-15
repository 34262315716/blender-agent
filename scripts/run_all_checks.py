"""Run the unit tests and every Blender integration script in one command.

    python scripts/run_all_checks.py
    python scripts/run_all_checks.py --only-unittest
    python scripts/run_all_checks.py --only-blender --blender E:/program/BLENDER/blender.exe

Exit code 0 only when every check passes.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BLENDER = r"E:\program\BLENDER\blender.exe"


def find_blender(explicit: str) -> str:
    if explicit:
        if not Path(explicit).is_file():
            raise FileNotFoundError(f"no blender executable at {explicit}")
        return explicit
    env = os.environ.get("BKIT_BLENDER", "")
    if env and Path(env).is_file():
        return env
    if Path(DEFAULT_BLENDER).is_file():
        return DEFAULT_BLENDER
    raise FileNotFoundError("no blender.exe found; pass --blender or set BKIT_BLENDER")


def run(command: list[str], timeout: float | None = None) -> tuple[int, str, float]:
    started = time.perf_counter()
    try:
        completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                                   timeout=timeout, encoding="utf-8", errors="replace",
                                   check=False)
        return completed.returncode, completed.stdout + completed.stderr, time.perf_counter() - started
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or "") + (exc.stderr or "")
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        return 124, output + f"\nTIMEOUT after {timeout}s", time.perf_counter() - started


def tail(text: str, lines: int = 12) -> str:
    return "\n".join(text.splitlines()[-lines:])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="run bkit unit tests and Blender checks")
    parser.add_argument("--blender", default="", help="path to blender.exe")
    parser.add_argument("--only-unittest", action="store_true")
    parser.add_argument("--only-blender", action="store_true")
    parser.add_argument("--pattern", default="blender_*.py", help="glob for Blender scripts")
    parser.add_argument("--timeout", type=float, default=600.0, help="per-script timeout in seconds")
    parser.add_argument("--log-dir", default="", help="directory for failure logs")
    args = parser.parse_args(argv)

    results: list[tuple[str, bool, float, str]] = []
    if not args.only_blender:
        code, output, elapsed = run([sys.executable, "-m", "unittest", "discover",
                                     "-s", "tests", "-p", "test_*.py", "-q"])
        ok = code == 0
        results.append(("unittest", ok, elapsed, output))
        print(f"{'PASS' if ok else 'FAIL'}  unittest  {elapsed:.1f}s")
        if not ok:
            print(tail(output))

    if not args.only_unittest:
        try:
            blender = find_blender(args.blender)
        except FileNotFoundError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        scripts = sorted((ROOT / "tests").glob(args.pattern))
        if not scripts:
            print(f"error: no scripts match tests/{args.pattern}", file=sys.stderr)
            return 2
        print(f"blender: {blender} ({len(scripts)} scripts)")
        log_dir = Path(args.log_dir) if args.log_dir else Path(tempfile.mkdtemp(prefix="bkit_checks_"))
        log_dir.mkdir(parents=True, exist_ok=True)
        for script in scripts:
            name = script.stem
            code, output, elapsed = run([blender, "-b", "--factory-startup",
                                         "--python-exit-code", "7", "--python", str(script)],
                                        timeout=args.timeout)
            ok = code == 0
            results.append((name, ok, elapsed, output))
            print(f"{'PASS' if ok else 'FAIL'}  {name}  {elapsed:.1f}s  (exit {code})")
            if not ok:
                (log_dir / f"{name}.log").write_text(output, encoding="utf-8")
                print(tail(output))

    passed = sum(1 for _, ok, _, _ in results if ok)
    failed = len(results) - passed
    total = sum(elapsed for _, _, elapsed, _ in results)
    print(f"--- total {len(results)} pass={passed} fail={failed} elapsed={total:.1f}s ---")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

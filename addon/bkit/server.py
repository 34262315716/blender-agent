"""Loopback socket server; parsing happens off the main thread.

One connection per client. Requests are submitted to the main-thread
executor and answered by their future. The server never touches bpy.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import threading
import time
from collections import OrderedDict
from concurrent.futures import CancelledError
from concurrent.futures import TimeoutError as FutureTimeout

from bkit.executor import Executor
from bkit.protocol import DEFAULT_PORT, CommandError, ProtocolError, error, ok, recv, send

DEFAULT_EXEC_TIMEOUT = 30.0
RESULT_RETENTION = 600.0
RESULT_CAPACITY = 256
RESULT_CACHE_BYTES = 16 * 1024 * 1024
RESULT_MAX_ENTRY_BYTES = 2 * 1024 * 1024


class Server:
    def __init__(
        self,
        executor: Executor,
        host: str = "127.0.0.1",
        port: int = DEFAULT_PORT,
        token: str = "",
        exec_timeout: float = DEFAULT_EXEC_TIMEOUT,
    ) -> None:
        self.executor = executor
        self.host = host
        self.port = port
        self.token = token
        self.exec_timeout = exec_timeout
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._running = threading.Event()
        self._submit_lock = threading.Lock()
        self._pending = {}
        self._results = OrderedDict()
        self._result_bytes = 0
        self.request_count = 0
        self.last_request_at: float | None = None

    @property
    def running(self) -> bool:
        return self._running.is_set()

    def start(self) -> None:
        if self._running.is_set():
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # Windows SO_REUSEADDR lets a second process bind a port already in
        # LISTEN, so two Blender windows silently share one bridge and clients
        # land on a random instance. SO_EXCLUSIVEADDRUSE makes the second bind
        # fail so the offset loop walks to the next free port instead.
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if os.name == "nt" and exclusive is not None:
            sock.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        last_error: OSError | None = None
        for offset in range(min(10, 65536 - self.port)):
            try:
                sock.bind((self.host, self.port + offset))
                break
            except OSError as exc:
                last_error = exc
        else:
            sock.close()
            raise last_error or OSError("no free port")
        sock.listen(8)
        sock.settimeout(0.5)
        self._sock = sock
        self.port = sock.getsockname()[1]
        self._running.set()
        self._thread = threading.Thread(target=self._accept_loop, name="bkit-server", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        # A client may still be blocked in recv() when the timer is removed.
        with self._submit_lock:
            self._running.clear()
            self._pending.clear()
            self._results.clear()
            self._result_bytes = 0
        self.executor.cancel_pending()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _accept_loop(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while self._running.is_set():
            try:
                conn, _addr = sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            threading.Thread(target=self._serve_client, args=(conn,), name="bkit-client", daemon=True).start()

    def _serve_client(self, conn: socket.socket) -> None:
        with conn:
            conn.settimeout(300.0)
            while self._running.is_set():
                try:
                    request = recv(conn)
                except (ConnectionError, OSError):
                    return
                except ProtocolError as exc:
                    try:
                        send(conn, error("", "E_BAD_FRAME", str(exc)))
                    except OSError:
                        return
                    continue
                response = self._dispatch(request)
                try:
                    send(conn, response)
                except OSError:
                    return

    def _dispatch(self, request: dict) -> dict:
        request_id = request.get("id")
        if not isinstance(request_id, str) or not request_id:
            return error("", "E_BAD_REQUEST", "request id must be a non-empty string")
        if self.token and request.get("token") != self.token:
            return error(request_id, "E_AUTH", "bad or missing token")
        cmd = request.get("cmd")
        args = request.get("args", {})
        guard = request.get("guard")
        if not isinstance(cmd, str) or not cmd:
            return error(request_id, "E_BAD_REQUEST", "cmd must be a non-empty string")
        if not isinstance(args, dict):
            return error(request_id, "E_BAD_REQUEST", "args must be an object")
        if guard is not None and not isinstance(guard, dict):
            return error(request_id, "E_BAD_REQUEST", "guard must be an object")
        self.request_count += 1
        self.last_request_at = time.time()
        if cmd == "sys.result":
            return self._result_response(request_id, args)
        if cmd not in self.executor.handlers():
            return error(request_id, "E_UNKNOWN_CMD", f"unknown command: {cmd}")
        # Discovery probes reuse a fixed id and must always report the live file.
        track = cmd != "sys.ping"
        cached_response = None
        if track:
            try:
                fingerprint = hashlib.sha256(
                    json.dumps([cmd, args, guard], sort_keys=True).encode()).digest()
            except (TypeError, ValueError):
                return error(request_id, "E_BAD_ARGS", "command arguments must be JSON serializable")
        with self._submit_lock:
            if not self.running:
                return error(request_id, "E_CANCELLED", "server stopped before execution")
            if track:
                self._prune_results()
                previous = self._pending.get(request_id) or self._results.get(request_id)
                if previous is not None:
                    if previous[0] != fingerprint:
                        return error(request_id, "E_CONFLICT", "request id already used for different arguments")
                    if request_id in self._pending:
                        return self._pending_response(request_id, request_id)
                    cached_response = json.loads(previous[2])
            if cached_response is None:
                if track and len(self._pending) >= RESULT_CAPACITY:
                    return error(request_id, "E_LIMIT", "too many unfinished requests")
                future = self.executor.submit(cmd, args, guard)
                if track:
                    self._pending[request_id] = (fingerprint, future)
        if cached_response is not None:
            return cached_response
        response = self._wait(request_id, cmd, future, self.exec_timeout)
        if track:
            if (response.get("error") or {}).get("state") == "running":
                # A Blender handler may still be running. Collect its reply off the
                # main thread, even if the client disconnects or never polls.
                threading.Thread(target=self._collect, args=(request_id, cmd, future),
                                 name="bkit-result", daemon=True).start()
            else:
                self._save_response(request_id, future, response)
        return response

    @staticmethod
    def _wait(request_id, cmd, future, timeout):
        try:
            try:
                result = future.result(timeout=timeout)
            except FutureTimeout:
                if future.cancel():
                    response = error(request_id, "E_TIMEOUT", f"{cmd} cancelled before execution")
                    response["error"].update(state="cancelled", request_id=request_id)
                    return response
                if not future.done():
                    response = error(request_id, "E_TIMEOUT",
                                     f"{cmd} still running after {timeout:g}s. "
                                     "Do not retry the operation. Check bkit_result or sys.result.")
                    response["error"].update(state="running", request_id=request_id)
                    return response
                # Completion raced the timeout, or the handler raised TimeoutError.
                result = future.result()
        except CancelledError:
            return error(request_id, "E_CANCELLED", "server stopped before execution")
        except CommandError as exc:
            response = error(request_id, exc.code, exc.message)
            response["error"].update(exc.details)
            return response
        except KeyError:
            return error(request_id, "E_UNKNOWN_CMD", f"unknown command: {cmd}")
        except BaseException as exc:  # noqa: BLE001 - reported to the caller
            return error(request_id, "E_INTERNAL", f"{type(exc).__name__}: {exc}")
        return ok(request_id, result)

    def _collect(self, request_id, cmd, future):
        self._save_response(request_id, future, self._wait(request_id, cmd, future, None))

    def _save_response(self, request_id, future, response):
        # Store immutable JSON, never Future tracebacks or live Blender data.
        try:
            data = json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode()
            if len(data) > RESULT_MAX_ENTRY_BYTES:
                raise ValueError("result too large")
        except (TypeError, ValueError, RecursionError, OverflowError):
            data = json.dumps(error(request_id, "E_RESULT_LIMIT",
                                    "request finished, output exceeds retention limits")).encode()
        with self._submit_lock:
            entry = self._pending.get(request_id)
            if not entry or entry[1] is not future:
                return  # server stopped
            del self._pending[request_id]
            self._results[request_id] = (entry[0], time.monotonic(), data)
            self._results.move_to_end(request_id)
            self._result_bytes += len(data)
            self._prune_results()

    def _prune_results(self):
        cutoff = time.monotonic() - RESULT_RETENTION
        while self._results:
            oldest = next(iter(self._results.values()))
            if (len(self._results) <= RESULT_CAPACITY and self._result_bytes <= RESULT_CACHE_BYTES
                    and oldest[1] >= cutoff):
                break
            self._results.popitem(last=False)
            self._result_bytes -= len(oldest[2])

    def _pending_response(self, request_id, original_id):
        future = self._pending[original_id][1]
        state = "queued" if not future.running() and not future.done() else "running"
        response = error(request_id, "E_PENDING", "request has not returned a result yet")
        response["error"].update(state=state, request_id=original_id)
        return response

    def _result_response(self, request_id: str, args: dict) -> dict:
        original_id = args.get("request_id")
        if not isinstance(original_id, str) or not original_id:
            return error(request_id, "E_BAD_ARGS", "request_id must be a non-empty string")
        if "pid" in args and args["pid"] != os.getpid():
            return error(request_id, "E_CONFLICT", "the original Blender instance is no longer available")
        with self._submit_lock:
            self._prune_results()
            if original_id in self._pending:
                return self._pending_response(request_id, original_id)
            entry = self._results.get(original_id)
            if entry is None:
                return error(request_id, "E_NOT_FOUND", "request result is unknown or has expired")
        with self._submit_lock:
            if self._results.get(original_id) is not entry:
                return error(request_id, "E_NOT_FOUND", "request result is unknown or has expired")
            self._results.move_to_end(original_id)
            return ok(request_id, {"request_id": original_id, "response": json.loads(entry[2])})

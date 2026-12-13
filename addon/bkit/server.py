"""Loopback socket server; parsing happens off the main thread.

One connection per client. Requests are submitted to the main-thread
executor and answered by their future. The server never touches bpy.
"""

from __future__ import annotations

import os
import socket
import threading
from concurrent.futures import CancelledError, TimeoutError as FutureTimeout

from bkit.executor import Executor
from bkit.protocol import CommandError, ProtocolError, error, ok, recv, send

DEFAULT_PORT = 9878
DEFAULT_EXEC_TIMEOUT = 30.0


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
            except socket.timeout:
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
        if not isinstance(cmd, str) or not cmd:
            return error(request_id, "E_BAD_REQUEST", "cmd must be a non-empty string")
        if not isinstance(args, dict):
            return error(request_id, "E_BAD_REQUEST", "args must be an object")
        if cmd not in self.executor.handlers():
            return error(request_id, "E_UNKNOWN_CMD", f"unknown command: {cmd}")
        with self._submit_lock:
            if not self.running:
                return error(request_id, "E_CANCELLED", "server stopped before execution")
            future = self.executor.submit(cmd, args)
        try:
            try:
                result = future.result(timeout=self.exec_timeout)
            except FutureTimeout:
                if future.cancel():
                    response = error(request_id, "E_TIMEOUT", f"{cmd} cancelled before execution")
                    response["error"]["state"] = "cancelled"
                    return response
                if not future.done():
                    response = error(request_id, "E_TIMEOUT",
                                     f"{cmd} still running after {self.exec_timeout:g}s. "
                                     "Do not retry without checking the scene.")
                    response["error"]["state"] = "running"
                    return response
                # Completion raced the timeout, or the handler raised TimeoutError.
                result = future.result()
        except CancelledError:
            return error(request_id, "E_CANCELLED", "server stopped before execution")
        except CommandError as exc:
            return error(request_id, exc.code, exc.message)
        except KeyError:
            return error(request_id, "E_UNKNOWN_CMD", f"unknown command: {cmd}")
        except BaseException as exc:  # noqa: BLE001 - reported to the caller
            return error(request_id, "E_INTERNAL", f"{type(exc).__name__}: {exc}")
        return ok(request_id, result)

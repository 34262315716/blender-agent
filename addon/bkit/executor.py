"""Main-thread execution queue.

Blender data is only safe to touch from the main thread. A socket thread
parses requests and hands them here; the add-on timer drains the queue on
the main thread with a small time budget so the UI keeps breathing.
"""

from __future__ import annotations

import queue
import threading
import time
from concurrent.futures import Future
from typing import Any, Callable

from bkit.protocol import CommandError

Handler = Callable[[dict], Any]


class Executor:
    def __init__(self) -> None:
        self._queue: "queue.Queue[tuple[str, dict, Future, dict | None]]" = queue.Queue()
        self._handlers: dict[str, Handler] = {}
        self._lock = threading.Lock()
        self.identity: Callable[[], dict] | None = None

    def register(self, name: str, handler: Handler) -> None:
        with self._lock:
            self._handlers[name] = handler

    def handlers(self) -> dict[str, Handler]:
        with self._lock:
            return dict(self._handlers)

    def submit(self, cmd: str, args: dict, guard: dict | None = None) -> Future:
        future: Future = Future()
        self._queue.put((cmd, args, future, guard))
        return future

    def run_one(self) -> bool:
        try:
            cmd, args, future, guard = self._queue.get_nowait()
        except queue.Empty:
            return False
        if future.set_running_or_notify_cancel() is False:
            return True
        try:
            with self._lock:
                handler = self._handlers.get(cmd)
            if handler is None:
                raise KeyError(cmd)
            if guard is not None and (self.identity is None or guard != self.identity()):
                raise CommandError("E_CONFLICT", "Blender instance or file changed before execution; select it again")
            future.set_result(handler(args))
        except BaseException as exc:  # noqa: BLE001 - reported to the caller
            future.set_exception(exc)
        return True

    def pump(self, budget: float = 0.004, max_items: int = 10) -> int:
        """Drain up to max_items or budget seconds; returns items handled."""
        started = time.monotonic()
        handled = 0
        while handled < max_items:
            if not self.run_one():
                break
            handled += 1
            if time.monotonic() - started >= budget:
                break
        return handled

    def pending(self) -> int:
        return self._queue.qsize()

    def cancel_pending(self) -> None:
        """Drain unstarted work once the server stops accepting submissions."""
        while True:
            try:
                _, _, future, _ = self._queue.get_nowait()
            except queue.Empty:
                return
            future.cancel()

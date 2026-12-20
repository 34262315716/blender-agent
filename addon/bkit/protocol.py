"""bkit wire protocol.

Frame: 4-byte big-endian length, then UTF-8 JSON.
A request is {"id": str, "cmd": str, "args": object}.
A response is {"id": str, "ok": bool, "result": any, "error": {...}}.

The transport is deliberately small: no streaming, no chunking, one
request per frame. Long work is a job, not a wider pipe.
"""

from __future__ import annotations

import json
import socket
import struct
from typing import Any, Iterator

HEADER = struct.Struct("!I")
MAX_FRAME = 8 * 1024 * 1024
VERSION = "0.3.0"
DEFAULT_PORT = 9878


class ProtocolError(Exception):
    """A frame that cannot be decoded or exceeds the size limit."""


class CommandError(Exception):
    """A handled command failure; code is part of the public contract."""

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


def encode(message: dict) -> bytes:
    body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_FRAME:
        raise ProtocolError(f"frame of {len(body)} bytes exceeds {MAX_FRAME}")
    return HEADER.pack(len(body)) + body


def decode(frame_body: bytes) -> dict:
    try:
        message = json.loads(frame_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError(f"invalid JSON frame: {exc}") from exc
    if not isinstance(message, dict):
        raise ProtocolError("frame must be a JSON object")
    return message


def send(sock: socket.socket, message: dict) -> None:
    sock.sendall(encode(message))


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionError("peer closed the connection")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def recv(sock: socket.socket) -> dict:
    header = _recv_exact(sock, HEADER.size)
    (length,) = HEADER.unpack(header)
    if length > MAX_FRAME:
        raise ProtocolError(f"frame of {length} bytes exceeds {MAX_FRAME}")
    return decode(_recv_exact(sock, length))


def frames(data: bytes) -> Iterator[dict]:
    """Decode every complete frame in data; trailing bytes are ignored."""
    offset = 0
    while offset + HEADER.size <= len(data):
        (length,) = HEADER.unpack(data[offset:offset + HEADER.size])
        start = offset + HEADER.size
        end = start + length
        if end > len(data):
            return
        yield decode(data[start:end])
        offset = end


def ok(request_id: str, result: Any) -> dict:
    return {"id": request_id, "ok": True, "result": result, "error": None}


def error(request_id: str, code: str, message: str) -> dict:
    return {"id": request_id, "ok": False, "result": None, "error": {"code": code, "message": message}}

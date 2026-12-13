"""Minimal MCP server (stdio) that forwards to a running bkit bridge.

    python client/bkit_mcp.py

Configure it as a stdio MCP server; every tool maps 1:1 to a bridge command.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bkit_client import Client, ProtocolError, list_instances, ping_result, select_instance  # noqa: E402

PORT = int(os.environ.get("BKIT_PORT", "9878"))
# Which Blender window to drive when several are open: a pid, a substring of
# the .blend path, or "latest". Empty means the newest live instance.
TARGET = os.environ.get("BKIT_TARGET", "").strip()
# A failed explicit choice stays failed until the next bkit_use.
_selection: tuple[str, dict | None] | None = None


def _current_instance() -> dict | None:
    global _selection
    rows = list_instances()
    if not TARGET:
        return select_instance(rows, "")
    if _selection is None or _selection[0] != TARGET:
        _selection = (TARGET, select_instance(rows, TARGET))
    chosen = _selection[1]
    if chosen:
        for row in rows:
            if all(row.get(key) == chosen.get(key) for key in ("pid", "started", "host", "port", "file")):
                return row
    raise ConnectionError(f"target {TARGET!r} unavailable, changed or ambiguous. Select a window with bkit_use")


def current_port() -> int:
    row = _current_instance()
    return row["port"] if row else PORT


def instance_summary() -> str:
    rows = list_instances()
    if not rows:
        return "no live registered bkit instance"
    lines = []
    for row in rows:
        lines.append(
            "{pid} port={port} {blend}".format(
                pid=row.get("pid"),
                port=row.get("port"),
                blend=row.get("file") or "(unsaved)",
            )
        )
    return "; ".join(lines)
SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"
CONTENT_DIRS = {
    "command_set": Path(__file__).resolve().parent.parent / "command_sets",
    "role": Path(__file__).resolve().parent.parent / "roles",
    "workflow": Path(__file__).resolve().parent.parent / "workflows",
}

_QUERY_FIELDS = {
    "target": {"type": "string", "enum": ["scene", "object"]},
    "what": {"type": "string", "enum": ["list", "get", "modifiers", "bounds", "faces", "edges",
                                        "geometry", "neighbors", "loops", "connected", "path"]},
    "props": {"type": "object", "description": "neighbors uses element + index, loops uses edge, path uses from + to vertex indices."},
    "name": {"type": "string", "description": "Required for object queries."},
    "limit": {"type": "integer", "minimum": 1},
    "offset": {"type": "integer", "minimum": 0},
}

TOOLS = [
    {
        "name": "bkit_catalog",
        "description": "Call with no arguments for domains, with domain for verbs, or domain+verb for the props table, target kind, per-parameter help with enums and defaults, and a bkit_edit example.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain": {"type": "string"},
                "verb": {"type": "string"},
            },
        },
    },
    {
        "name": "bkit_query",
        "description": "Read scene.list or object details, geometry and topology. Bounds uses evaluated world coordinates. faces, edges and geometry page with limit and offset. Pass target + what for one query, or queries alone for 1..32 ordered read-only results. Group topology queries by mesh to reuse the graph. A failed item aborts the batch.",
        "inputSchema": {
            "type": "object",
            "properties": {
                **_QUERY_FIELDS,
                "queries": {
                    "type": "array", "minItems": 1, "maxItems": 32,
                    "items": {"type": "object", "properties": _QUERY_FIELDS,
                              "required": ["target", "what"], "additionalProperties": False},
                },
            },
            "oneOf": [{"required": ["target", "what"], "not": {"required": ["queries"]}},
                      {"required": ["queries"], "maxProperties": 1}],
            "additionalProperties": False,
        },
    },
    {
        "name": "bkit_edit",
        "description": "One object, one verb. target is a single name, never a list. Domains and props come from bkit_catalog.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string"},
                "domain": {"type": "string"},
                "verb": {"type": "string"},
                "props": {"type": "object"},
            },
            "required": ["target", "domain", "verb"],
        },
    },
    {
        "name": "bkit_txn",
        "description": "Preflight up to 32 steps. Dry-run by default. Applied batches roll back on runtime failure. Exclude external effects such as file, io, render, preferences, ui and text.run.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "steps": {"type": "array", "items": {"type": "object"}},
                "dry_run": {"type": "boolean"},
            },
            "required": ["steps"],
        },
    },
    {
        "name": "bkit_verify",
        "description": "Check scene and mesh properties. ground_gap measures world minimum Z minus plane_z in Blender units. surface_overlap checks two evaluated mesh surfaces and defaults to expecting no intersection. Enclosed volumes may have disjoint surfaces. Inspect result.passed.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "checks": {"type": "array", "minItems": 1, "items": {
                    "type": "object",
                    "required": ["kind"],
                    "properties": {
                        "kind": {"type": "string", "enum": ["exists", "modifier", "dimension", "location",
                                                           "count", "material", "ground_gap", "surface_overlap"]},
                        "target": {"type": "string", "description": "Object name, except for count."},
                        "name": {"type": "string", "description": "Modifier name."},
                        "other": {"type": "string", "description": "Second mesh for surface_overlap."},
                        "expected": {"description": "Count, XYZ vector, signed ground gap (default 0), or surface overlap boolean (default false)."},
                        "plane_z": {"type": "number", "default": 0},
                        "tolerance": {"type": "number", "minimum": 0, "description": "Override for ground_gap."},
                    },
                }},
                "tolerance": {"type": "number", "minimum": 0, "default": 0.001},
            },
            "required": ["checks"],
        },
    },
    {
        "name": "bkit_see",
        "description": "Render a camera to a PNG. Returns base64, or writes to path when given. A temporary engine, sample count or camera is restored after the render.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "width": {"type": "integer"},
                "height": {"type": "integer"},
                "camera": {"type": "string"},
                "engine": {"type": "string"},
                "samples": {"type": "integer"},
                "path": {"type": "string"},
            },
        },
    },
    {
        "name": "bkit_content",
        "description": "List or read command sets, roles and workflows (JSON). Call with no arguments to list every kind.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["command_set", "role", "workflow"]},
                "id": {"type": "string"},
            },
        },
    },
    {
        "name": "bkit_skill",
        "description": "List modeling skill guides, or read one by name (blockout, precision, assembly).",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
        },
    },
    {
        "name": "bkit_exec",
        "description": "Escape hatch: run Python inside Blender. Disabled unless enabled in the add-on preferences.",
        "inputSchema": {
            "type": "object",
            "properties": {"code": {"type": "string"}},
            "required": ["code"],
        },
    },
    {
        "name": "bkit_instances",
        "description": "List every Blender window running a bkit bridge (pid, port, open .blend, blender version). Each window binds its own port now, so call this before work when several are open.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "bkit_use",
        "description": "Pin a window by PID, unique .blend path fragment or 'latest'. Reselect after changing files. Empty target restores automatic routing.",
        "inputSchema": {
            "type": "object",
            "properties": {"target": {"type": "string"}},
        },
    },
]


def _reply(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _error(request_id, code: int, message: str) -> None:
    _reply({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}})


def handle(request: dict) -> None:
    method = request.get("method")
    request_id = request.get("id")
    if method == "initialize":
        _reply({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "bkit", "version": "0.1.0"},
            },
        })
        return
    if method == "tools/list":
        _reply({"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOLS}})
        return
    if method == "tools/call":
        params = request.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name == "bkit_content":
            kind = str(arguments.get("kind", "")).strip()
            wanted = str(arguments.get("id", "")).strip()
            if not kind:
                listing = {name: sorted(p.stem for p in folder.glob("*.json"))
                           for name, folder in CONTENT_DIRS.items()}
                body = json.dumps(listing, ensure_ascii=False)
                failed = False
            else:
                folder = CONTENT_DIRS.get(kind)
                if folder is None:
                    body = f"unknown kind {kind!r}; use command_set, role or workflow"
                    failed = True
                elif not wanted:
                    body = json.dumps(sorted(p.stem for p in folder.glob("*.json")), ensure_ascii=False)
                    failed = False
                else:
                    path = folder / f"{wanted}.json"
                    if path.is_file():
                        body = path.read_text(encoding="utf-8")
                        failed = False
                    else:
                        body = f"no {kind} named {wanted!r}; available: " + ", ".join(sorted(p.stem for p in folder.glob("*.json")))
                        failed = True
            _reply({"jsonrpc": "2.0", "id": request_id,
                    "result": {"content": [{"type": "text", "text": body}], "isError": failed}})
            return
        if name == "bkit_skill":
            skill_name = str(arguments.get("name", "")).strip()
            if not skill_name:
                listing = sorted(path.stem for path in SKILLS_DIR.glob("*.md"))
                body = "skills: " + ", ".join(listing) if listing else "no skills found"
                failed = False
            else:
                path = SKILLS_DIR / f"{skill_name}.md"
                if path.is_file():
                    body = path.read_text(encoding="utf-8")
                    failed = False
                else:
                    listing = ", ".join(sorted(p.stem for p in SKILLS_DIR.glob("*.md")))
                    body = f"no skill named {skill_name!r}; available: {listing}"
                    failed = True
            _reply({"jsonrpc": "2.0", "id": request_id,
                    "result": {"content": [{"type": "text", "text": body}], "isError": failed}})
            return
        if name == "bkit_instances":
            rows = list_instances()
            body = json.dumps(rows, ensure_ascii=False, indent=1) if rows else instance_summary()
            _reply({"jsonrpc": "2.0", "id": request_id,
                    "result": {"content": [{"type": "text", "text": body}], "isError": False}})
            return
        if name == "bkit_use":
            global TARGET, _selection
            TARGET = str(arguments.get("target", "")).strip()
            rows = list_instances()
            selected = select_instance(rows, TARGET)
            _selection = (TARGET, selected) if TARGET else None
            payload = {
                "target": TARGET or "latest",
                "selected": selected,
                "live": len(rows),
                "port": selected["port"] if selected else None,
            }
            _reply({"jsonrpc": "2.0", "id": request_id,
                    "result": {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                               "isError": selected is None}})
            return
        if name not in {tool["name"] for tool in TOOLS}:
            _error(request_id, -32602, f"unknown tool {name!r}")
            return
        try:
            row = _current_instance()
            port = row["port"] if row else PORT
            with Client(port=port) as client:
                # The listener can change between discovery and connect.
                pong = ping_result(client.call("sys.ping"))
                if not pong or (row and (pong["pid"] != row["pid"] or pong.get("file") != row["file"])):
                    raise ConnectionError(f"could not confirm window identity on {port}")
                response = client.call(name, arguments)
        except (OSError, ProtocolError) as exc:
            _reply({
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": f"bridge error: {exc}. Targets: {instance_summary()}"}],
                    "isError": True,
                },
            })
            return
        text = json.dumps(response, ensure_ascii=False)
        _reply({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "content": [{"type": "text", "text": text}],
                "isError": not response.get("ok", False),
            },
        })
        return
    if method in ("notifications/initialized", "notifications/cancelled"):
        return
    _error(request_id, -32601, f"method not found: {method}")


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            _error(None, -32700, "parse error")
            continue
        handle(request)
    return 0


if __name__ == "__main__":
    sys.exit(main())

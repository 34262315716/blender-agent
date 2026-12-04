"""Minimal MCP server (stdio) that forwards to a running bkit bridge.

    python client/bkit_mcp.py

Configure it as a stdio MCP server; every tool maps 1:1 to a bridge command.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bkit_client import Client  # noqa: E402

PORT = int(__import__("os").environ.get("BKIT_PORT", "9878"))
SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"
CONTENT_DIRS = {
    "command_set": Path(__file__).resolve().parent.parent / "command_sets",
    "role": Path(__file__).resolve().parent.parent / "roles",
    "workflow": Path(__file__).resolve().parent.parent / "workflows",
}

TOOLS = [
    {
        "name": "bkit_catalog",
        "description": "Query the domain table: call with no arguments for domains, with domain for its verbs, with domain+verb for the property schema.",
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
        "description": "Read-only lookups: scene.list, object.get, object.modifiers, object.faces, object.edges.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "enum": ["scene", "object"]},
                "what": {
                    "type": "string",
                    "enum": [
                        "list", "get", "modifiers", "faces", "edges",
                        # topology adjacency (mesh editing layer)
                        "neighbors", "loops", "connected", "path",
                        # per-element geometry: center / normal / area / length
                        "geometry",
                    ],
                },
                "name": {"type": "string"},
                "props": {"type": "object"},
                "limit": {"type": "integer"},
                "offset": {"type": "integer"},
            },
            "required": ["target", "what"],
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
        "description": "Batch up to 32 steps. Dry-run by default; one undo step when applied.",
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
        "description": "Deterministic acceptance checks: exists, modifier, dimension, location, count, material.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "checks": {"type": "array", "items": {"type": "object"}},
                "tolerance": {"type": "number"},
            },
            "required": ["checks"],
        },
    },
    {
        "name": "bkit_see",
        "description": "Render a camera to a PNG. Returns base64, or writes to path when given.",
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
        if name not in {tool["name"] for tool in TOOLS}:
            _error(request_id, -32602, f"unknown tool {name!r}")
            return
        try:
            with Client(port=PORT) as client:
                response = client.call(name, arguments)
        except OSError as exc:
            _reply({
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": f"bridge unreachable on {PORT}: {exc}"}],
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
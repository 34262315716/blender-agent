"""Minimal MCP server (stdio) that forwards to a running bkit bridge.

    python client/bkit_mcp.py

Configure it as a stdio MCP server; every tool maps 1:1 to a bridge command.
"""

from __future__ import annotations

import json
import os
import sys
from collections import OrderedDict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bkit_client import (
    Client,
    DEFAULT_PORT,
    VERSION,
    ProtocolError,
    list_instances,
    ping_result,
    select_instance,
)

PORT = int(os.environ.get("BKIT_PORT", str(DEFAULT_PORT)))
# Which Blender window to drive when several are open: a pid, a substring of
# the .blend path, or "latest". Empty means the newest live instance.
TARGET = os.environ.get("BKIT_TARGET", "").strip()
# A failed explicit choice stays failed until the next bkit_use.
_selection: tuple[str, dict | None] | None = None
_RESULT_TARGETS: OrderedDict[str, dict] = OrderedDict()
_RESULT_TARGET_CAPACITY = 256


def _current_instance(*, writing: bool = False) -> dict | None:
    global _selection
    rows = list_instances(include_dead=True) if writing and not TARGET else list_instances()
    if not TARGET:
        if writing and len(rows) > 1:
            raise ConnectionError("multiple registered Blender instances; select one with bkit_use before writing")
        if writing and (not rows or not rows[0]["alive"]):
            raise ConnectionError("no available registered Blender instance; refusing to route the write")
        return select_instance(rows, "")
    if _selection is None or _selection[0] != TARGET:
        _selection = (TARGET, select_instance(rows, TARGET))
    chosen = _selection[1]
    if chosen:
        for row in rows:
            if all(row.get(key) == chosen.get(key) for key in ("pid", "started", "host", "port", "file", "identity")):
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
                                        "vertices", "geometry", "mesh_quality", "uv_quality",
                                        "surface_relation", "neighbors", "loops", "connected", "path",
                                        "selection"]},
    "props": {"type": "object", "description": "Topology options go here. vertices supports source ORIGINAL/EVALUATED, space LOCAL/WORLD, and axis + min/max filtering. surface_relation requires other and accepts direction/support_tolerance/support_fraction/support_normal_dot."},
    "name": {"type": "string", "description": "Required for object queries."},
    "limit": {"type": "integer", "minimum": 1},
    "offset": {"type": "integer", "minimum": 0},
}

TOOLS = [
    {
        "name": "bkit_catalog",
        "description": "Find an operation with search (e.g. 'render resolution'), list domains with no arguments, or describe a known domain and verb. Search returns ranked operations and call examples.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain": {"type": "string"},
                "verb": {"type": "string"},
                "search": {"type": "string", "minLength": 1, "maxLength": 200},
                "limit": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
            },
        },
    },
    {
        "name": "bkit_query",
        "description": "Read scene, object, vertex coordinates, mesh quality, geometry and topology. Bounds uses evaluated world coordinates. faces, edges, vertices and geometry page with limit and offset. what=selection returns the current mode plus selected verts/edges/faces indices and counts (works in OBJECT and EDIT mode). Vertex source and index space are explicit. Pass target + what for one query, or queries alone for 1..32 ordered read-only results. Group topology queries by mesh to reuse the graph. A failed item aborts the batch. Companion skill: bkit-kit (load it with the skill tool first; read its cards with bkit_skill).",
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
        "description": "One object, one verb. target is a single name, never a list. Domains and props come from bkit_catalog. Applied results carry a state tail: current mode, focus/active object, the edited mesh counts and selected counts, and workflow progress (phase/edit_count/review_every). Companion skill: bkit-kit (load it with the skill tool first; read its cards with bkit_skill).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string"},
                "domain": {"type": "string"},
                "verb": {"type": "string"},
                "props": {"type": "object"},
            },
            "required": ["domain", "verb"],
            "additionalProperties": False,
        },
    },
    {
        "name": "bkit_txn",
        "description": "Run up to 32 undoable edit steps. Default dry_run is static validation, not an execution guarantee. Set dry_run=false to apply. Use bkit_focus mode=assembly for multiple object creates.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "steps": {"type": "array", "minItems": 1, "maxItems": 32, "items": {
                    "type": "object", "required": ["domain", "verb"], "additionalProperties": False,
                    "properties": {"domain": {"type": "string"}, "verb": {"type": "string"},
                                   "target": {"type": "string"}, "props": {"type": "object"}}}},
                "dry_run": {"type": "boolean", "default": True},
            },
            "required": ["steps"],
        },
    },
    {
        "name": "bkit_verify",
        "description": "Check scene and mesh properties. ground_gap measures world minimum Z minus plane_z in Blender units. surface_overlap checks two evaluated mesh surfaces and defaults to expecting no intersection. Enclosed volumes may have disjoint surfaces. Inspect result.passed. Companion skill: bkit-kit (load it with the skill tool first; read its cards with bkit_skill).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "checks": {"type": "array", "minItems": 1, "items": {
                    "type": "object",
                    "required": ["kind"],
                    "properties": {
                        "kind": {"type": "string", "enum": ["exists", "modifier", "dimension", "location",
                                                           "count", "material", "ground_gap", "surface_overlap",
                                                           "mesh_quality", "surface_relation"]},
                        "target": {"type": "string", "description": "Object name, except for count."},
                        "name": {"type": "string", "description": "Modifier name."},
                        "other": {"type": "string", "description": "Second mesh for surface_overlap."},
                        "expected": {"description": "Count, XYZ vector, signed ground gap (default 0), or surface overlap boolean (default false)."},
                        "plane_z": {"type": "number", "default": 0},
                        "tolerance": {"type": "number", "minimum": 0, "description": "Override for ground_gap."},
                        "source": {"type": "string", "enum": ["ORIGINAL", "EVALUATED"]},
                        "area_epsilon": {"type": "number", "minimum": 0},
                        "sample_limit": {"type": "integer", "minimum": 0, "maximum": 100},
                        "max_boundary_edges": {"type": "integer", "minimum": 0},
                        "max_non_manifold_edges": {"type": "integer", "minimum": 0},
                        "max_loose_edges": {"type": "integer", "minimum": 0},
                        "max_isolated_vertices": {"type": "integer", "minimum": 0},
                        "max_zero_area_faces": {"type": "integer", "minimum": 0},
                    },
                }},
                "tolerance": {"type": "number", "minimum": 0, "default": 0.001},
            },
            "required": ["checks"],
        },
    },
    {
        "name": "bkit_see",
        "description": "Render a camera to a PNG. Returns an MCP image block (or writes to path when given). A temporary engine, sample count or camera is restored after the render. Pass object to auto-frame that mesh with a temporary camera (no scene camera needed); that render also marks the object's modifier stack as viewed, allowing modifier.apply. Pass viewport=true to capture the current 3D viewport instantly instead of rendering; it returns a PNG in every Blender mode (object, edit, sculpt, vertex paint, weight paint, texture paint). Use ui.view to set the view direction first. Companion skill: bkit-kit (load it with the skill tool first; read its cards with bkit_skill).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "width": {"type": "integer"},
                "height": {"type": "integer"},
                "camera": {"type": "string"},
                "object": {"type": "string", "description": "Mesh object to auto-frame. Cannot be combined with camera or objects. A successful render marks its modifier stack as viewed."},
                "objects": {"type": "array", "items": {"type": "string"}, "description": "Mesh object names to frame together (union bounds). Use for multi-part objects. Cannot be combined with object or camera."},
                "viewport": {"type": "boolean", "description": "Capture the current 3D viewport (screenshot_area) instead of rendering a camera."},
                "area": {"type": "string", "description": "Area type to capture with viewport=true; default VIEW_3D."},
                "view": {"type": "string", "enum": ["camera", "angles"], "description": "camera (default) renders through a camera; angles renders orthographic views of object on one sheet (iso/front/right/top by default)."},
                "angles": {"type": "array", "items": {"type": "string", "enum": ["front", "back", "left", "right", "top", "bottom", "iso", "iso_back"]}, "description": "Views for view=angles."},
                "shading": {"type": "string", "enum": ["solid", "clay", "material", "wireframe", "rendered"], "description": "Shading for view=angles; solid (default), clay, material, wireframe use Workbench, rendered uses the scene engine."},
                "engine": {"type": "string"},
                "samples": {"type": "integer"},
                "path": {"type": "string"},
            },
        },
    },
    {
        "name": "bkit_focus",
        "description": "Inspect focus or select precision (single-object lock) or assembly (no automatic lock; supports multi-object transactions). In precision, finish=true releases the current object after any required workflow check.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "object": {"type": "string", "description": "Object to lock onto. Cannot be combined with finish."},
                "finish": {"type": "boolean", "description": "Release the current focus lock."},
                "mode": {"type": "string", "enum": ["precision", "assembly"]},
            },
        },
    },
    {
        "name": "bkit_content",
        "description": "List or read command sets, roles and workflows (JSON). Call with no arguments to list every kind. Companion skill: bkit-kit (load it with the skill tool first; read its cards with bkit_skill).",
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
        "description": "List modeling skill guides, or read one by name (blockout, precision, assembly). Companion skill: bkit-kit (load it with the skill tool first; read its cards with bkit_skill).",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
        },
    },
    {
        "name": "bkit_exec",
        "description": "Escape hatch: run Python inside Blender. Disabled unless enabled in the add-on preferences. Companion skill: bkit-kit (load it with the skill tool first; read its cards with bkit_skill).",
        "inputSchema": {
            "type": "object",
            "properties": {"code": {"type": "string"}},
            "required": ["code"],
        },
    },
    {
        "name": "bkit_instances",
        "description": "List every Blender window running a bkit bridge (pid, port, open .blend, blender version). Each window binds its own port now, so call this before work when several are open. Companion skill: bkit-kit (load it with the skill tool first; read its cards with bkit_skill).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "bkit_result",
        "description": "Retrieve the final response for a bkit request id after it timed out while running. Safe to call repeatedly; it never re-executes the operation. Results are retained for a limited time. Companion skill: bkit-kit (load it with the skill tool first; read its cards with bkit_skill).",
        "inputSchema": {
            "type": "object",
            "properties": {"request_id": {"type": "string", "description": "The id field in the timed-out bkit response."}},
            "required": ["request_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "bkit_launch",
        "description": "Start a separate Blender with factory settings and the repair add-on from this checkout, or reuse a repair bridge at the requested port. BKIT_BLENDER or the blender argument overrides the executable.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "blender": {"type": "string", "description": "Path to blender-launcher.exe or blender.exe; optional."},
                "port": {"type": "integer", "minimum": 1024, "maximum": 65535},
                "wait_seconds": {"type": "number", "minimum": 1, "maximum": 300},
                "args": {"type": "array", "items": {"type": "string"}, "description": "Extra Blender command-line arguments."},
                "factory_startup": {"type": "boolean", "description": "Retained for compatibility. Repair launches always use factory settings."},
                "dry_run": {"type": "boolean", "description": "Print the command without launching."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "bkit_use",
        "description": "Pin a window by PID, unique .blend path fragment or 'latest'. Reselect after changing files. Empty target restores automatic routing. Companion skill: bkit-kit (load it with the skill tool first; read its cards with bkit_skill).",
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


def _content_for(response: dict) -> list[dict]:
    """MCP content for one bkit response: text JSON plus a native image block.

    bkit_see returns base64 in result.image. Returning it only as text forces
    the model to read a megabyte of base64; an MCP image block lets the
    harness attach the picture directly.
    """
    result = response.get("result") if isinstance(response, dict) else None
    nested = result.get("response") if isinstance(result, dict) else None
    source = nested.get("result") if isinstance(nested, dict) else result
    image = source.get("image") if isinstance(source, dict) else None
    if isinstance(image, str) and image:
        clean = {key: value for key, value in source.items() if key != "image"}
        result = {**result, "response": {**nested, "result": clean}} if nested else clean
        response = {**response, "result": result}
    content = [{"type": "text", "text": json.dumps(response, ensure_ascii=False)}]
    if isinstance(image, str) and image:
        content.append({"type": "image", "data": image, "mimeType": "image/png"})
    return content


def _structured_result(name, response, arguments):
    error = response.get("error") or {}
    body = response.get("result") or {}
    body = body if isinstance(body, dict) else {}
    original = body.get("response") if name == "bkit_result" else None
    outcome = original or response
    data = outcome.get("result")
    result = data if isinstance(data, dict) else {}
    job = result.get("job")
    if result.get("job_id"):
        job = result
    acceptance = result.get("acceptance")
    if name == "bkit_verify" and "passed" in result:
        acceptance = result
    details = {"request": {"id": error.get("request_id") or outcome.get("id"),
                           "state": error.get("state") or ("completed" if outcome.get("ok") else "failed")}}
    if job:
        details["job"] = job
        if job.get("state") in ("running", "cancelling"):
            details["next_call"] = {"tool": "bkit_edit", "arguments": {"domain": "render", "verb": "status",
                                    "target": arguments.get("target", "")}}
    if acceptance is not None:
        details["acceptance"] = acceptance
    if "error" in outcome or error:
        details["error"] = outcome.get("error") or error or None
    recovery = (outcome.get("error") or error).get("next_call")
    if recovery:
        details["next_call"] = recovery
    if error.get("code") in ("E_TIMEOUT", "E_PENDING") and error.get("state") != "cancelled":
        details["next_call"] = {"tool": "bkit_result", "arguments": {"request_id": error.get("request_id") or response.get("id")}}
    if isinstance(result.get("image"), str):
        data = {key: value for key, value in result.items() if key != "image"}
    details["data"] = data if outcome.get("ok") else None
    return details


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
                "serverInfo": {"name": "bkit", "version": VERSION},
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
        if name == "bkit_launch":
            from bkit_launch import find_blender, launch
            try:
                blender = find_blender(str(arguments.get("blender", "")).strip())
                port = int(arguments.get("port", PORT))
                wait = float(arguments.get("wait_seconds", 60))
                if not 1024 <= port <= 65535 or not 1 <= wait <= 300:
                    raise ValueError("port must be 1024..65535 and wait_seconds 1..300")
                raw_args = arguments.get("args", [])
                if not isinstance(raw_args, list):
                    raise TypeError("args must be a list of strings")
                extra = [str(item) for item in raw_args]
                if arguments.get("factory_startup"):
                    extra.insert(0, "--factory-startup")
                process, detail = launch(blender, port=port, wait=wait, extra=extra,
                                         dry_run=bool(arguments.get("dry_run", False)))
                ok = detail.startswith(("listen on ", "already running", "would run:"))
                payload = {"blender": blender, "detail": detail,
                           "pid": getattr(process, "pid", None)}
            except (OSError, ValueError, TypeError) as exc:
                ok = False
                payload = {"error": str(exc)}
            _reply({"jsonrpc": "2.0", "id": request_id,
                    "result": {"content": [{"type": "text",
                                            "text": json.dumps(payload, ensure_ascii=False)}],
                               "isError": not ok}})
            return
        if name not in {tool["name"] for tool in TOOLS}:
            _error(request_id, -32602, f"unknown tool {name!r}")
            return
        lookup = name == "bkit_result"
        original_id = arguments.get("request_id") if lookup else None
        if lookup and (not isinstance(original_id, str) or not original_id):
            _error(request_id, -32602, "request_id must be a non-empty string")
            return
        try:
            writing = name in {"bkit_edit", "bkit_exec", "bkit_focus", "bkit_see", "bkit_txn"}
            pinned = _RESULT_TARGETS.get(original_id)
            row = pinned or _current_instance(writing=writing)
            port = row["port"] if row else PORT
            with Client(port=port) as client:
                # Results are read by the socket server while the main thread
                # is busy. Do not queue a ping behind the operation itself.
                if pinned:
                    pid = pinned["pid"]
                else:
                    pong = ping_result(client.call("sys.ping"))
                    if not pong or (row and (pong["pid"] != row["pid"] or pong.get("file") != row["file"]
                                              or pong.get("identity") != row.get("identity"))):
                        raise ConnectionError(f"could not confirm window identity on {port}")
                    pid = pong["pid"]
                if lookup:
                    response = client.call("sys.result", {"request_id": original_id, "pid": pid})
                else:
                    guard = pong.get("identity")
                    if writing and not isinstance(guard, dict):
                        raise ConnectionError("bridge does not support guarded writes; use the repair addon")
                    response = client.call(name, arguments, guard=guard if writing else None)
                    if writing and not TARGET and row is not None:
                        TARGET = str(pid)
                        _selection = (TARGET, row)
                    if (response.get("error") or {}).get("code") == "E_TIMEOUT":
                        _RESULT_TARGETS[response["id"]] = {"port": port, "pid": pid}
                        while len(_RESULT_TARGETS) > _RESULT_TARGET_CAPACITY:
                            _RESULT_TARGETS.popitem(last=False)
        except (OSError, ProtocolError) as exc:
            _reply({
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": f"bridge error: {exc}. Targets: {instance_summary()}"}],
                    "structuredContent": {
                        "request": {"id": None, "state": "failed"},
                        "error": {"code": "E_BRIDGE", "message": str(exc)},
                        "next_call": {"tool": "bkit_instances", "arguments": {}},
                        "data": None,
                    },
                    "isError": True,
                },
            })
            return
        failed = not response.get("ok", False)
        if lookup and not failed:
            failed = not response["result"]["response"]["ok"]
        _reply({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "content": _content_for(response),
                "structuredContent": _structured_result(name, response, arguments),
                "isError": failed,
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

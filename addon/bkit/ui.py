"""Visible status and controls for the bkit loopback bridge."""

from __future__ import annotations

import time

import bpy


class BKIT_OT_bridge_start(bpy.types.Operator):
    bl_idname = "bkit.bridge_start"
    bl_label = "Start bkit bridge"
    bl_description = "Start the loopback bridge for MCP clients"

    def execute(self, _context):
        from bkit import start_server

        try:
            start_server()
        except Exception as exc:  # noqa: BLE001 - report startup errors in Blender
            self.report({"ERROR"}, f"bkit failed to start: {exc}")
            return {"CANCELLED"}
        return {"FINISHED"}


class BKIT_OT_bridge_stop(bpy.types.Operator):
    bl_idname = "bkit.bridge_stop"
    bl_label = "Stop bkit bridge"
    bl_description = "Stop accepting MCP requests without disabling the add-on"

    def execute(self, _context):
        from bkit import stop_server

        stop_server()
        return {"FINISHED"}


class VIEW3D_PT_bkit_bridge(bpy.types.Panel):
    bl_label = "bkit Bridge"
    bl_idname = "VIEW3D_PT_bkit_bridge"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "bkit"

    def draw(self, _context):
        from bkit import _server, bl_info

        layout = self.layout
        server = _server
        running = bool(server and server.running)
        from bkit.protocol import DEFAULT_PORT
        port = server.port if server else DEFAULT_PORT

        status = layout.box()
        version = ".".join(str(part) for part in bl_info["version"])
        status.label(text=f"bkit {version}")
        status.label(
            text="服务状态：正在监听" if running else "服务状态：已停止",
            icon="CHECKMARK" if running else "CANCEL",
        )
        status.label(text=f"地址：127.0.0.1:{port}")
        if running and server.last_request_at is None:
            status.label(text="Agent 请求：尚未收到")
        elif running:
            elapsed = max(0, int(time.time() - server.last_request_at))
            status.label(text=f"最近请求：{elapsed} 秒前（累计 {server.request_count} 次）")
        status.label(text="MCP 请求按次建立连接；监听中表示服务已就绪")

        row = status.row()
        row.enabled = running
        row.operator("bkit.bridge_stop", icon="PAUSE")
        row = status.row()
        row.enabled = not running
        row.operator("bkit.bridge_start", icon="PLAY")


CLASSES = (BKIT_OT_bridge_start, BKIT_OT_bridge_stop, VIEW3D_PT_bkit_bridge)

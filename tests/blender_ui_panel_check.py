"""Check the Blender 5.3 sidebar bridge panel and server controls."""

import sys
from pathlib import Path
from types import SimpleNamespace

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
import bkit
from bkit import commands


class Layout:
    def __init__(self):
        self.labels = []
        self.enabled = True

    def box(self):
        return self

    def label(self, *, text, icon=None):
        self.labels.append((text, icon))

    def row(self):
        return self

    def operator(self, name, icon=None):
        return (name, icon)

    def prop(self, *_args, **_kwargs):
        return None


assert bpy.app.background and bpy.app.version[:2] == (5, 3)
assert ".".join(map(str, bkit.bl_info["version"])) == commands.cmd_ping({})["version"]
bkit.register()
assert bkit._server is not None and bkit._server.running
assert hasattr(bpy.types, "VIEW3D_PT_bkit_bridge")

panel = bpy.types.VIEW3D_PT_bkit_bridge
port = bkit._server.port
layout = Layout()
panel.draw(SimpleNamespace(layout=layout), SimpleNamespace(preferences=bpy.context.preferences))
assert any("正在监听" in text for text, _icon in layout.labels), layout.labels
assert any(f"127.0.0.1:{port}" in text for text, _icon in layout.labels), layout.labels
assert any("尚未收到" in text for text, _icon in layout.labels), layout.labels

bkit.stop_server()
layout = Layout()
panel.draw(SimpleNamespace(layout=layout), SimpleNamespace(preferences=bpy.context.preferences))
assert any("已停止" in text for text, _icon in layout.labels), layout.labels
bkit.start_server()
assert bkit._server is not None and bkit._server.running

bkit.unregister()
print("BLENDER_53_BKIT_UI_OK", bpy.app.version_string, bkit.bl_info["version"])

import bpy, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from bkit import commands

def call(domain, verb, target, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb, "props": props or {}})

print("KF1", call("animation", "keyframe", "Cube", {"data_path": "location", "frame": 1, "value": [0, 0, 0]}))
print("KF2", call("animation", "keyframe", "Cube", {"data_path": "location", "frame": 25, "value": [0, 0, 3]}))
print("LIST", call("animation", "list", "Cube", {"data_path": "location"}))
print("DEL", call("animation", "delete", "Cube", {"data_path": "location", "frame": 25}))
print("LIST2", call("animation", "list", "Cube", {"data_path": "location"}))
print("CLEAR", call("animation", "clear", "Cube"))
print("ANIM_OK")

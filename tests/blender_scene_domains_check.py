import bpy, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from bkit import commands, txn
bpy.utils.register_class(txn.BKIT_OT_txn_apply)

def call(domain, verb, target, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb, "props": props or {}})

print("CAT", [d["name"] for d in commands.cmd_catalog({})["domains"]])
print("LIGHT_CREATE", call("light", "create", "KeyLight", {"type": "SUN", "energy": 3.0, "color": [1.0, 0.95, 0.9]}))
print("LIGHT_SET", call("light", "set", "KeyLight", {"energy": 5.0}))
print("CAM_CREATE", call("camera", "create", "Cam2", {"lens": 35, "location": [3, -3, 2], "rotation": [1.1, 0, 0.78]}))
print("CAM_SET", call("camera", "set", "Cam2", {"lens": 50, "active": True}))
print("WORLD_CREATE", call("world", "create", "TestWorld", {}))
print("WORLD_SET", call("world", "set", "TestWorld", {"color": [0.05, 0.06, 0.08], "strength": 1.5}))
print("SCENE_SET", call("scene", "set", "", {"resolution_x": 1280, "resolution_y": 720, "samples": 32}))
print("SCENE_BAD", end=" ")
try:
    call("scene", "set", "", {"engine": "BLENDER_EEVEE"})
    print("OK")
except Exception as exc:
    print("ERR", getattr(exc, "code", "?"), str(exc)[:100])
print("ALL4_OK")

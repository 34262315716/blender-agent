import bpy, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from bkit import commands

bpy.ops.mesh.primitive_cube_add(location=(0, 0, 0))
bpy.context.object.name = "TestCube"

print("PING", commands.cmd_ping({}))
listed = commands.cmd_scene_list({"limit": 10})
print("LIST", listed["count"], [o["name"] for o in listed["objects"]])
changed = commands.cmd_object_set({"name": "TestCube", "location": [1, 2, 3], "scale": [2, 2, 2]})
print("SET", changed["before"]["location"], "->", changed["after"]["location"], changed["after"]["scale"])
got = commands.cmd_object_get({"name": "TestCube"})
print("GET", got["name"], got["location"], got["dimensions"])
try:
    commands.cmd_object_get({"name": "Missing"})
except Exception as exc:
    print("MISS", getattr(exc, "code", "?"), str(exc))
print("BLENDER_CMD_OK")

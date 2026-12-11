import bpy, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from bkit import commands

bpy.ops.mesh.primitive_cube_add(location=(0, 0, 0))
bpy.context.object.name = "Base01"

print("CATALOG", commands.cmd_catalog({})["domains"])
print("SCHEMA", commands.cmd_catalog({"domain": "modifier", "verb": "add"}))
print("LIST", commands.cmd_query({"target": "scene", "what": "list", "limit": 5})["objects"][0]["name"])

added = commands.cmd_edit({"target": "Base01", "domain": "modifier", "verb": "add",
                           "props": {"name": "Bevel", "type": "BEVEL", "width": 0.002}})
print("ADD", added)
print("MODS", commands.cmd_query({"target": "object", "what": "modifiers", "name": "Base01"}))
setted = commands.cmd_edit({"target": "Base01", "domain": "modifier", "verb": "set",
                            "props": {"name": "Bevel", "width": 0.005, "segments": 3}})
print("SET", setted)
removed = commands.cmd_edit({"target": "Base01", "domain": "modifier", "verb": "remove",
                             "props": {"name": "Bevel"}})
print("RM", removed)
try:
    commands.cmd_edit({"target": "Base01", "domain": "modifier", "verb": "add",
                       "props": {"name": "X", "type": "BEVEL", "bogus": 1}})
except Exception as exc:
    print("BADPROP", getattr(exc, "code", "?"), exc)
try:
    commands.cmd_edit({"target": ["A", "B"], "domain": "transform", "verb": "set", "props": {"scale": [1,1,1]}})
except Exception as exc:
    print("BATCH", getattr(exc, "code", "?"), exc)
print("DOMAIN_OK")

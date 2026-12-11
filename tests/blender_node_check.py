import bpy, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from bkit import commands

def call(domain, verb, target, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb, "props": props or {}})

print("MAT", call("material", "create", "NodeMat", {"color": [0.5, 0.5, 0.5]}))
print("LIST", call("node", "list", "NodeMat"))
print("ADD", call("node", "add", "NodeMat", {"type": "ShaderNodeTexNoise", "name": "Noise"}))
print("LINK", call("node", "link", "NodeMat", {"from_node": "Noise", "from_socket": "Fac", "to_node": "Principled BSDF", "to_socket": "Roughness"}))
print("SET", call("node", "set", "NodeMat", {"name": "Noise", "Scale": 8.0}))
print("LIST2", [n["name"] for n in call("node", "list", "NodeMat")["nodes"]])
print("RM", call("node", "remove", "NodeMat", {"name": "Noise"}))
print("NODE_OK")

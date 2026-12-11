import bpy, sys, tempfile, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from bkit import commands

def call(domain, verb, target, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb, "props": props or {}})

out = os.path.join(tempfile.gettempdir(), "bkit_export_test.obj")
print("EXPORT", call("io", "export", "", {"format": "obj", "path": out}))
print("EXISTS", os.path.getsize(out))
print("IMPORT", call("io", "import", "", {"format": "obj", "path": out}))
print("OBJS", [o.name for o in bpy.data.objects][:6])
print("IO_OK")

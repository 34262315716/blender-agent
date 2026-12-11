import bpy, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from bkit import commands, txn
bpy.utils.register_class(txn.BKIT_OT_txn_apply)
bpy.ops.mesh.primitive_cube_add()
bpy.context.object.name = "U02"
print("PUSH", bpy.ops.ed.undo_push(message="before txn"))
steps = [{"target": "U02", "domain": "modifier", "verb": "add", "props": {"name": "Bevel", "type": "BEVEL"}},
         {"target": "U02", "domain": "transform", "verb": "set", "props": {"location": [5, 0, 0]}}]
print("APPLY", commands.cmd_txn({"steps": steps, "dry_run": False}))
print("AFTER", len(bpy.data.objects["U02"].modifiers), list(bpy.data.objects["U02"].location))
try:
    print("UNDO", bpy.ops.ed.undo())
    print("UNDONE", len(bpy.data.objects["U02"].modifiers), list(bpy.data.objects["U02"].location))
except Exception as exc:
    print("UNDO_ERR", type(exc).__name__, str(exc)[:140])
print("DONE")

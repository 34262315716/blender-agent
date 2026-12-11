import bpy, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from bkit import commands, txn
bpy.utils.register_class(txn.BKIT_OT_txn_apply)

bpy.ops.mesh.primitive_cube_add(location=(0, 0, 0))
bpy.context.object.name = "Box01"

ok_steps = [
    {"target": "Box01", "domain": "transform", "verb": "set", "props": {"location": [1, 0, 0]}},
    {"target": "Box01", "domain": "modifier", "verb": "add", "props": {"name": "Bevel", "type": "BEVEL", "width": 0.002}},
]
print("DRY", commands.cmd_txn({"steps": ok_steps}))
print("BEFORE", list(bpy.data.objects["Box01"].location), len(bpy.data.objects["Box01"].modifiers))
print("APPLY", commands.cmd_txn({"steps": ok_steps, "dry_run": False}))
print("AFTER", list(bpy.data.objects["Box01"].location), [m.name for m in bpy.data.objects["Box01"].modifiers])

bad_steps = [
    {"target": "Box01", "domain": "transform", "verb": "set", "props": {"scale": [2, 2, 2]}},
    {"target": "Ghost", "domain": "transform", "verb": "set", "props": {"scale": [3, 3, 3]}},
]
try:
    print("DRY_BAD", commands.cmd_txn({"steps": bad_steps}))
except Exception as exc:
    print("DRY_BAD_ERR", getattr(exc, "code", "?"), exc)
try:
    print("APPLY_BAD", commands.cmd_txn({"steps": bad_steps, "dry_run": False}))
except Exception as exc:
    print("APPLY_BAD_ERR", getattr(exc, "code", "?"), exc)
print("PARTIAL", list(bpy.data.objects["Box01"].scale))
print("TXN_OK")

import bpy, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from bkit import commands, txn
bpy.utils.register_class(txn.BKIT_OT_txn_apply)

bpy.ops.mesh.primitive_cube_add(location=(0, 0, 0))
bpy.context.object.name = "V01"
bpy.data.objects["V01"].dimensions = (2.0, 2.0, 2.0)
bpy.data.objects["V01"].modifiers.new("Bevel", "BEVEL")

checks = [
    {"kind": "exists", "target": "V01"},
    {"kind": "modifier", "target": "V01", "name": "Bevel"},
    {"kind": "dimension", "target": "V01", "expected": [2.0, 2.0, 2.0]},
    {"kind": "location", "target": "V01", "expected": [0.0, 0.0, 0.0]},
    {"kind": "count", "expected": len(bpy.context.scene.objects)},
    {"kind": "material", "target": "V01"},
]
print("ALL", commands.cmd_verify({"checks": checks}))
bad = [
    {"kind": "modifier", "target": "V01", "name": "Mirror"},
    {"kind": "dimension", "target": "V01", "expected": [3.0, 3.0, 3.0]},
    {"kind": "nonsense"},
]
print("BAD", commands.cmd_verify({"checks": bad}))
print("VERIFY_OK")

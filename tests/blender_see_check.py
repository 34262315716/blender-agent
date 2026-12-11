import bpy, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from bkit import commands, txn
bpy.utils.register_class(txn.BKIT_OT_txn_apply)

bpy.ops.mesh.primitive_cube_add()
bpy.ops.object.camera_add(location=(4, -4, 3), rotation=(1.1, 0, 0.78))
bpy.context.scene.camera = bpy.context.object
bpy.ops.object.light_add(type="SUN", location=(3, -3, 5))

t0 = time.time()
result = commands.cmd_see({"width": 320, "height": 240})
elapsed = time.time() - t0
print("SEE", "bytes", result["bytes"], "b64", len(result["image"]), "px", result["width"], result["height"], "sec", round(elapsed, 2))
print("PNG_OK", result["image"][:4])
print("RESTORED", bpy.context.scene.render.resolution_x, bpy.context.scene.render.image_settings.file_format)
try:
    bpy.context.scene.camera = None
    commands.cmd_see({})
except Exception as exc:
    print("NOCAM", getattr(exc, "code", "?"), exc)
print("SEE_OK")


import bpy, json, time, os
R = {"started": True}
def dump():
    with open(r"E:/file/blender-agent/probe/p9.json","w",encoding="utf-8") as f: json.dump(R,f,ensure_ascii=False,indent=1,default=str)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
cube=bpy.context.object
bpy.ops.object.mode_set(mode="EDIT")
R["loopcut_poll"] = bool(bpy.ops.mesh.loopcut.poll()) if hasattr(bpy.ops.mesh,"loopcut") else None
dump()
t0=time.perf_counter()
try:
    ret=bpy.ops.mesh.loopcut("INVOKE_DEFAULT")
    R["loopcut_invoke"]=str(ret)
except Exception as e:
    R["loopcut_invoke"]=f"{type(e).__name__}: {e}"
R["loopcut_s"]=round(time.perf_counter()-t0,2)
R["mode_after"]=bpy.context.mode
bpy.ops.object.mode_set(mode="OBJECT")
dump()

# join with 2 selected
bpy.ops.object.select_all(action="DESELECT")
bpy.ops.mesh.primitive_cube_add(location=(3,0,0)); b2=bpy.context.object
cube.select_set(True); b2.select_set(True); bpy.context.view_layer.objects.active=cube
try: R["join"]=str(bpy.ops.object.join())
except Exception as e: R["join"]=f"{type(e).__name__}: {e}"
# modifier apply single
bpy.ops.object.select_all(action="DESELECT"); cube.select_set(True); bpy.context.view_layer.objects.active=cube
m=cube.modifiers.new("Sol","SOLIDIFY")
try: R["modifier_apply"]=str(bpy.ops.object.modifier_apply(modifier=m.name))
except Exception as e: R["modifier_apply"]=f"{type(e).__name__}: {e}"
R["mods_after"]=len(cube.modifiers)
# wm.append proper
try:
    R["append"]=str(bpy.ops.wm.append(filepath="E:/file/blender-agent/probe/out/probe.blend/Object/Cube", directory="E:/file/blender-agent/probe/out/probe.blend/Object/", filename="Cube"))
except Exception as e:
    R["append"]=f"{type(e).__name__}: {e}"
dump()
print("PROBE_JSON_BEGIN"); print(json.dumps(R,ensure_ascii=False,indent=1,default=str)); print("PROBE_JSON_END")

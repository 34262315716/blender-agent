
import bpy, threading, time, json, traceback
R = {"started": True}
PATH = r"E:/file/blender-agent/probe/p7.json"
def dump():
    with open(PATH, "w", encoding="utf-8") as f: json.dump(R, f, ensure_ascii=False, indent=1, default=str)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
bpy.ops.object.camera_add(location=(5,-5,3)); cam=bpy.context.object; cam.rotation_euler=(1.1,0,0.8)
bpy.context.scene.camera=cam
bpy.ops.object.light_add(type="AREA", location=(2,-2,4))
sc=bpy.context.scene; sc.render.engine="BLENDER_EEVEE"
sc.render.resolution_x=512; sc.render.resolution_y=512
sc.render.image_settings.file_format="PNG"; sc.render.filepath=r"E:/file/blender-agent/probe/out/p7.png"
R["job_running_before"]=bpy.app.is_job_running("RENDER")

def worker():
    time.sleep(0.3)
    d={}
    try: d["job_running_mid"]=bpy.app.is_job_running("RENDER")
    except Exception as e: d["job_running_mid"]=f"{type(e).__name__}: {e}"
    try:
        r=bpy.ops.mesh.primitive_cube_add(location=(3,0,0)); d["op_mid"]=str(r)
    except Exception as e: d["op_mid"]=f"{type(e).__name__}: {e}"
    try:
        bpy.data.objects.new("MidThread", None); d["data_mid"]="ok"
    except Exception as e: d["data_mid"]=f"{type(e).__name__}: {e}"
    R["thread"]=d; dump()

t=threading.Thread(target=worker, daemon=True); t.start()
t0=time.perf_counter()
try:
    bpy.ops.render.render(write_still=True)
    R["render"]="ok"
except Exception as e:
    R["render"]=f"{type(e).__name__}: {e}"
R["render_s"]=round(time.perf_counter()-t0,2)
t.join(5)
R["names_after"]=[o.name for o in bpy.data.objects]
R["job_running_after"]=bpy.app.is_job_running("RENDER")
dump()
print("PROBE_JSON_BEGIN"); print(json.dumps(R, ensure_ascii=False, indent=1, default=str)); print("PROBE_JSON_END")

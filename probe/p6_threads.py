
import bpy, threading, time, json, traceback

R = {"main_thread": threading.current_thread().name}
result = {}
PATH = r"E:/file/blender-agent/probe/p6.json"

def dump():
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1, default=str)

def worker():
    d = {}
    try:
        d["data_read"] = len(bpy.data.objects)
    except Exception as e:
        d["data_read"] = f"{type(e).__name__}: {e}"
    try:
        bpy.data.objects.new("T", None)
        d["data_write"] = "ok"
    except Exception as e:
        d["data_write"] = f"{type(e).__name__}: {e}"
    try:
        d["op_call"] = str(bpy.ops.mesh.primitive_cube_add())
    except Exception as e:
        d["op_call"] = f"{type(e).__name__}: {e}"
    try:
        bpy.context.view_layer.update()
        d["view_layer_update"] = "ok"
    except Exception as e:
        d["view_layer_update"] = f"{type(e).__name__}: {e}"
    result.update(d)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
t = threading.Thread(target=worker, name="bpy-probe")
t.start(); t.join(10)
R["thread_finished"] = not t.is_alive()
R["thread_result"] = result
R["objects_after"] = [o.name for o in bpy.data.objects]
dump()

# blocking evidence
tick = {"n": 0, "stop": False}
def sampler():
    while not tick["stop"]:
        tick["n"] += 1
        time.sleep(0.01)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
bpy.ops.object.camera_add(location=(5,-5,3))
cam = bpy.context.object; cam.rotation_euler = (1.1, 0, 0.8)
bpy.context.scene.camera = cam
bpy.ops.object.light_add(type="AREA", location=(2,-2,4))
bpy.context.scene.render.engine = "BLENDER_EEVEE"
sc = bpy.context.scene
sc.render.resolution_x = 256; sc.render.resolution_y = 256
sc.render.image_settings.file_format = "PNG"
sc.render.filepath = r"E:/file/blender-agent/probe/out/blocking.png"
s = threading.Thread(target=sampler, daemon=True); s.start()
t0 = time.perf_counter(); err = None
try:
    bpy.ops.render.render(write_still=True)
except Exception as e:
    err = f"{type(e).__name__}: {e}"
elapsed = time.perf_counter() - t0
tick["stop"] = True
R["render_blocking"] = {"seconds": round(elapsed, 2), "sampler_ticks": tick["n"],
                        "ticks_per_sec": round(tick["n"]/elapsed, 1) if elapsed else 0,
                        "error": err,
                        "note": "Python sampler thread keeps ticking while main thread is inside render; the call is synchronous"}
dump()
print("PROBE_JSON_BEGIN"); print(json.dumps(R, ensure_ascii=False, indent=1, default=str)); print("PROBE_JSON_END")

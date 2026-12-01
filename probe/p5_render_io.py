
import bpy, json, time, traceback, os, tempfile

R={}
def attempt(label, fn):
    t0=time.perf_counter()
    try:
        v=fn(); R[label]={"ok":True,"ms":round((time.perf_counter()-t0)*1000,1),"value":v}; return v
    except Exception as e:
        R[label]={"ok":False,"ms":round((time.perf_counter()-t0)*1000,1),"error":f"{type(e).__name__}: {e}","tb":traceback.format_exc().splitlines()[-4:]}; return None

# clean scene
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=1)
cube=bpy.context.object; cube.name="Cube"
bpy.ops.object.light_add(type="AREA", location=(2,-2,3)); light=bpy.context.object; light.data.energy=500
cam_data=bpy.data.cameras.new("Cam"); cam=bpy.data.objects.new("Cam",cam_data)
bpy.context.scene.collection.objects.link(cam); bpy.context.scene.camera=cam
cam.location=(5,-5,4); cam.rotation_euler=(1.1,0,0.8)
sc=bpy.context.scene
sc.render.resolution_x=64; sc.render.resolution_y=64; sc.render.resolution_percentage=100
sc.render.image_settings.file_format="PNG"
outdir=r"E:/file/blender-agent/probe/out"; os.makedirs(outdir, exist_ok=True)
sc.render.filepath=os.path.join(outdir,"render_")

def render_engine(engine, samples=None):
    sc.render.engine=engine
    if samples is not None and engine=="CYCLES":
        sc.cycles.samples=samples
        sc.cycles.device="CPU"
    p=os.path.join(outdir,f"{engine.lower()}.png")
    sc.render.filepath=p
    t=time.perf_counter(); bpy.ops.render.render(write_still=True); dt=round(time.perf_counter()-t,2)
    return {"engine":engine,"seconds":dt,"exists":os.path.exists(p),"bytes":os.path.getsize(p) if os.path.exists(p) else 0}

attempt("render_eevee", lambda: render_engine("BLENDER_EEVEE"))
attempt("render_workbench", lambda: render_engine("BLENDER_WORKBENCH"))
attempt("render_cycles", lambda: render_engine("CYCLES", samples=1))

# save / open / dirty
def save_open():
    p=os.path.join(outdir,"probe.blend")
    sc.render.filepath=os.path.join(outdir,"x_")
    d={"dirty_before":bpy.data.is_dirty}
    t=time.perf_counter(); bpy.ops.wm.save_as_mainfile(filepath=p); d["save_s"]=round(time.perf_counter()-t,3)
    d["exists"]=os.path.exists(p); d["size_mb"]=round(os.path.getsize(p)/1048576,2) if os.path.exists(p) else 0
    d["dirty_after"]=bpy.data.is_dirty; d["filepath"]=bpy.data.filepath
    t=time.perf_counter(); bpy.ops.wm.open_mainfile(filepath=p); d["open_s"]=round(time.perf_counter()-t,3)
    d["objects_after"]=len(bpy.data.objects)
    return d
attempt("save_open", save_open)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
cube=bpy.context.object; cube.name="Cube"

# vse with length
def vse():
    se=bpy.context.scene.sequence_editor_create()
    s=se.strips.new_effect(name="C", type="COLOR", channel=1, frame_start=1, length=10)
    d={"ok":True,"id":s.bl_idname,"type":s.type,"len":len(se.strips)}
    try:
        s2=se.strips.new_effect(name="T", type="TEXT", channel=2, frame_start=1, length=10)
        d["text"]=s2.bl_idname
    except Exception as e:
        d["text_err"]=f"{type(e).__name__}: {e}"
    try:
        d["scene_strip"]=se.strips.new_scene(name="S", scene=bpy.context.scene, channel=3, frame_start=1, length=10).bl_idname
    except Exception as e:
        d["scene_err"]=f"{type(e).__name__}: {e}"
    return d
attempt("vse", vse)

# datatypes per-item
def dt():
    d={}
    def part(k, fn):
        try: d[k]=fn()
        except Exception as e: d[k]=f"ERR {type(e).__name__}: {e}"
    cu=bpy.data.curves.new("C","CURVE")
    part("curve_dims", lambda: [i.identifier for i in cu.bl_rna.properties["dimensions"].enum_items])
    sp=cu.splines.new("BEZIER")
    part("spline_type", lambda: sp.type)
    part("spline_types", lambda: [i.identifier for i in sp.bl_rna.properties["type"].enum_items])
    part("font", lambda: bpy.data.curves.new("T","FONT").type)
    part("metaball", lambda: bpy.data.metaballs.new("MB").type)
    part("volume", lambda: bpy.data.volumes.new("V").type)
    part("pointcloud", lambda: bpy.data.pointclouds.new("PC").type)
    part("gp_new", lambda: bpy.data.grease_pencils.new("GP").name if "grease_pencils" in dir(bpy.data) else "no-domain")
    part("gp_layers", lambda: len(getattr(bpy.data.grease_pencils.new("GP2"),"layers",[])) if "grease_pencils" in dir(bpy.data) else None)
    part("hair_curves", lambda: bpy.data.hair_curves.new("HC").name if "hair_curves" in dir(bpy.data) else "no-domain")
    return d
attempt("datatypes", dt)

# modifier apply on cube
def mod_apply():
    bpy.ops.object.select_all(action="DESELECT")
    cube.select_set(True); bpy.context.view_layer.objects.active=cube
    m=cube.modifiers.new("Bevel","BEVEL")
    r=bpy.ops.object.modifier_apply(modifier=m.name)
    d={"result":str(r),"mods":len(cube.modifiers),"polys":len(cube.data.polygons)}
    return d
attempt("modifier_apply", mod_apply)

# shade smooth op + auto smooth
def smooth():
    d={}
    try:
        bpy.ops.object.shade_smooth(); d["shade_smooth"]="ok"
    except Exception as e: d["shade_smooth"]=f"{type(e).__name__}: {e}"
    try:
        bpy.ops.object.shade_auto_smooth(angle=0.5); d["shade_auto_smooth"]="ok"
    except Exception as e: d["shade_auto_smooth"]=f"{type(e).__name__}: {e}"
    try:
        bpy.ops.object.shade_flat(); d["shade_flat"]="ok"
    except Exception as e: d["shade_flat"]=f"{type(e).__name__}: {e}"
    return d
attempt("smooth_ops", smooth)

# is_job_running during render cannot be sampled from same thread; check api only
R["job_types_doc"]=(bpy.app.is_job_running.__doc__ or "")[:300]

# NLA & driver & fcurve data API
def anim():
    ob=cube
    ob.animation_data_create()
    act=bpy.data.actions.new("A"); ob.animation_data.action=act
    ob.keyframe_insert("location", frame=1)
    ob.keyframe_insert("rotation_euler", frame=1)
    tr=ob.animation_data.nla_tracks.new(); tr.name="T"
    st=tr.strips.new("S", 1, act) if hasattr(tr,"strips") else None
    fc=ob.animation_data.action.layers[0].strips[0].channelbag(ob.animation_data.action.slots[0]).fcurves[0]
    kp={"fcurves":len(ob.animation_data.action.layers[0].strips[0].channelbag(ob.animation_data.action.slots[0]).fcurves),
        "nla_tracks":len(ob.animation_data.nla_tracks),
        "strip": bool(st), "kp_count":len(fc.keyframe_points) if fc else None,
        "fc_props":[p for p in fc.bl_rna.properties.keys() if p in ("data_path","array_index","keyframe_points","modifiers")]}
    return kp
attempt("animation", anim)

# constraints via data API
def constraints():
    ob=cube
    c=ob.constraints.new("TRACK_TO")
    c.target=bpy.data.objects.get("Cam")
    c.track_axis="TRACK_NEGATIVE_Z"; c.up_axis="UP_Y"
    return {"count":len(ob.constraints),"type":c.type,"target":c.target.name if c.target else None}
attempt("constraints", constraints)

# io: quick export/import roundtrip
def io():
    d={}
    p=os.path.join(outdir,"cube.glb")
    try:
        bpy.ops.export_scene.gltf(filepath=p, export_format="GLB"); d["gltf_export"]=os.path.getsize(p)
    except Exception as e: d["gltf_export"]=f"{type(e).__name__}: {e}"
    p2=os.path.join(outdir,"cube.obj")
    try:
        bpy.ops.wm.obj_export(filepath=p2); d["obj_export"]=os.path.getsize(p2)
    except Exception as e: d["obj_export"]=f"{type(e).__name__}: {e}"
    p3=os.path.join(outdir,"cube.stl")
    try:
        bpy.ops.wm.stl_export(filepath=p3); d["stl_export"]=os.path.getsize(p3)
    except Exception as e: d["stl_export"]=f"{type(e).__name__}: {e}"
    p4=os.path.join(outdir,"cube.fbx")
    try:
        bpy.ops.export_scene.fbx(filepath=p4); d["fbx_export"]=os.path.getsize(p4)
    except Exception as e: d["fbx_export"]=f"{type(e).__name__}: {e}"
    return d
attempt("io", io)

print("PROBE_JSON_BEGIN")
print(json.dumps(R, ensure_ascii=False, indent=1, default=str))
print("PROBE_JSON_END")

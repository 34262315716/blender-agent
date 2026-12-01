
import bpy, json, time, traceback

R = {}
def attempt(label, fn):
    t0=time.perf_counter()
    try:
        v=fn(); R[label]={"ok":True,"ms":round((time.perf_counter()-t0)*1000,1),"value":v}; return v
    except Exception as e:
        R[label]={"ok":False,"ms":round((time.perf_counter()-t0)*1000,1),"error":f"{type(e).__name__}: {e}","tb":traceback.format_exc().splitlines()[-4:]}; return None

# scene with mesh
bpy.ops.mesh.primitive_cube_add()
cube=bpy.context.object; cube.name="Cube"
bpy.ops.object.select_all(action="SELECT"); bpy.context.view_layer.objects.active=cube

def count_poll(cat):
    mod=getattr(bpy.ops,cat); names=[n for n in dir(mod) if not n.startswith("_")]
    p=[]
    for n in names:
        try:
            if getattr(mod,n).poll(): p.append(n)
        except Exception: pass
    return {"total":len(names),"pass":len(p),"names":p[:30]}

R["poll_object_mode"]={"mesh":count_poll("mesh"),"armature":count_poll("armature"),"pose":count_poll("pose"),"uv":count_poll("uv"),"node":count_poll("node"),"sequencer":count_poll("sequencer"),"sculpt":count_poll("sculpt")}

bpy.ops.object.mode_set(mode="EDIT")
R["mode_now"]=bpy.context.mode
R["poll_edit_mesh"]={"mesh":count_poll("mesh"),"uv":count_poll("uv")}
bpy.ops.object.mode_set(mode="OBJECT")

# armature edit/pose modes
arm=bpy.data.armatures.new("A"); armob=bpy.data.objects.new("Arm",arm)
bpy.context.scene.collection.objects.link(armob); bpy.context.view_layer.objects.active=armob
bpy.ops.object.mode_set(mode="EDIT")
eb=arm.edit_bones.new("B"); eb.head=(0,0,0); eb.tail=(0,1,0)
R["poll_edit_armature"]=count_poll("armature")
bpy.ops.object.mode_set(mode="POSE")
R["poll_pose_mode"]=count_poll("pose")
bpy.ops.object.mode_set(mode="OBJECT")

# VSE data API
def vse():
    sc=bpy.context.scene
    se=sc.sequence_editor_create()
    d={"editor":bool(se),"props":[p for p in se.bl_rna.properties.keys() if p in ("strips","sequences")]}
    coll=se.strips
    d["coll_type"]=type(coll).__name__
    errs=[]
    for call in [
        ("color", lambda: coll.new_effect(name="C", type="COLOR", channel=1, frame_start=1, frame_end=10)),
        ("color2", lambda: coll.new_effect(name="C2", type="COLOR", channel=2, frame_start=1)),
    ]:
        try:
            s=call[1](); d[call[0]]={"ok":True,"id":s.bl_idname,"props":[p for p in s.bl_rna.properties.keys() if p in ("type","channel","frame_start","frame_final_start","color","transform")]}
        except Exception as e:
            d[call[0]]={"ok":False,"err":f"{type(e).__name__}: {e}"}
    return d
R["vse"]=attempt("vse", vse)

# curves / splines / other datatypes
def other():
    d={}
    cu=bpy.data.curves.new("C","CURVE")
    d["curve_dims"]=[i.identifier for i in cu.bl_rna.properties["dimensions"].enum_items]
    sp=cu.splines.new("BEZIER")
    d["spline_type"]=sp.type
    d["spline_types_enum"]=[i.identifier for i in sp.bl_rna.properties["type"].enum_items]
    d["font"]=bpy.data.curves.new("T","FONT").type
    d["metaball"]=bpy.data.metaballs.new("MB").type
    d["volume"]=bpy.data.volumes.new("V").type
    d["pointcloud"]=bpy.data.pointclouds.new("PC").type
    d["pc_attrs"]=[p for p in bpy.data.pointclouds.new("PC2").bl_rna.properties.keys() if p in ("points","attributes")][:5]
    d["grease_pencils_domain"]="grease_pencils" in dir(bpy.data)
    gp=bpy.data.grease_pencils.new("GP") if "grease_pencils" in dir(bpy.data) else None
    d["gp"]=bool(gp)
    if gp:
        d["gp_props"]=[p for p in gp.bl_rna.properties.keys() if p in ("layers","attributes","is_editmode")][:8]
        d["gp_layers"]=len(getattr(gp,"layers",[]))
    return d
R["datatypes"]=attempt("datatypes", other)

# action layered internals
def action_layers():
    ob=bpy.data.objects.new("K",None); bpy.context.scene.collection.objects.link(ob)
    ob.location=(1,2,3); ob.keyframe_insert("location", frame=1)
    act=ob.animation_data.action
    lay=act.layers[0]; strip=lay.strips[0]
    d={"layer":lay.name if hasattr(lay,"name") else "?","strip_count":len(lay.strips)}
    d["strip_props"]=[p for p in strip.bl_rna.properties.keys() if "channel" in p or p in ("frame_start","frame_end","type")]
    d["has_channelbag"]=hasattr(strip,"channelbag")
    try:
        cb=strip.channelbag(act.slots[0])
        d["channelbag"]=bool(cb); d["fcurves"]=len(cb.fcurves) if cb else None
    except Exception as e:
        d["channelbag_err"]=f"{type(e).__name__}: {e}"
    try:
        d["fcurves_attr_on_action"]=hasattr(act,"fcurves")
    except Exception: pass
    bpy.data.objects.remove(ob, do_unlink=True)
    return d
R["action_layers"]=attempt("action_layers", action_layers)

# undo push then undo
def undo_test():
    d={}
    ob=bpy.data.objects.new("U",None); bpy.context.scene.collection.objects.link(ob)
    try:
        bpy.ops.ed.undo_push(message="probe-start"); d["undo_push"]="ok"
    except Exception as e:
        d["undo_push"]=f"{type(e).__name__}: {e}"
    ob.location=(7,7,7); bpy.context.view_layer.update()
    try:
        bpy.ops.ed.undo(); d["undo"]="ok"; d["loc_after_undo"]=tuple(ob.location)
    except Exception as e:
        d["undo"]=f"{type(e).__name__}: {e}"
    try:
        bpy.ops.ed.redo(); d["redo"]="ok"; d["loc_after_redo"]=tuple(ob.location)
    except Exception as e:
        d["redo"]=f"{type(e).__name__}: {e}"
    d["undo_history_ops"]=hasattr(bpy.ops.ed,"undo_history")
    return d
R["undo"]=attempt("undo", undo_test)

# timers in background
def timer_test():
    d={}
    state={"fired":0}
    def cb():
        state["fired"]+=1
        return None
    try:
        bpy.app.timers.register(cb, first_interval=0.01)
        d["registered"]=True
    except Exception as e:
        d["registered"]=f"{type(e).__name__}: {e}"
    t0=time.time()
    try:
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=3)
        d["redraw_timer"]="ok"
    except Exception as e:
        d["redraw_timer"]=f"{type(e).__name__}: {e}"
    d["elapsed"]=round(time.time()-t0,3)
    d["fired"]=state["fired"]
    bpy.app.timers.unregister(cb)
    return d
R["timers"]=attempt("timers", timer_test)

# modal-ish op: transform.translate invoke
def modal_test():
    d={}
    bpy.ops.object.select_all(action="SELECT")
    try:
        r=bpy.ops.transform.translate("INVOKE_DEFAULT")
        d["transform_invoke"]=str(r)
    except Exception as e:
        d["transform_invoke"]=f"{type(e).__name__}: {e}"
    return d
R["modal"]=attempt("modal", modal_test)

# operators: modifier apply with context
def mod_apply():
    ob=bpy.context.object
    m=ob.modifiers.new("Bevel","BEVEL")
    r=bpy.ops.object.modifier_apply(modifier=m.name)
    return {"result":str(r),"mods":len(ob.modifiers),"verts":len(ob.data.vertices)}
R["modifier_apply"]=attempt("modifier_apply", mod_apply)

print("PROBE_JSON_BEGIN")
print(json.dumps(R, ensure_ascii=False, indent=1, default=str))
print("PROBE_JSON_END")

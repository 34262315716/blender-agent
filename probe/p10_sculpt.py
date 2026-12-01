
import bpy, json, time
R={}
def attempt(label, fn):
    t0=time.perf_counter()
    try:
        v=fn(); R[label]={"ok":True,"ms":round((time.perf_counter()-t0)*1000,1),"value":v}
    except Exception as e:
        R[label]={"ok":False,"ms":round((time.perf_counter()-t0)*1000,1),"error":f"{type(e).__name__}: {e}"}

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
ob=bpy.context.object
attempt("mode_enum", lambda: [i.identifier for i in bpy.types.Object.bl_rna.properties["mode"].enum_items])
attempt("enter_sculpt", lambda: (bpy.ops.object.mode_set(mode="SCULPT"), bpy.context.mode)[1])
attempt("sculpt_poll", lambda: {n: bool(getattr(bpy.ops.sculpt,n).poll()) for n in ("brush_stroke","paint_stroke","detail_flood_fill","remesh") if hasattr(bpy.ops.sculpt,n)})
def stroke():
    r=bpy.ops.sculpt.brush_stroke(stroke=[{"name":"Draw","location":(0.0,0.0,0.0),"size":60.0,"pressure":0.8,"time":0.0}])
    return str(r)
attempt("sculpt_stroke", stroke)
attempt("exit_sculpt", lambda: (bpy.ops.object.mode_set(mode="OBJECT"), bpy.context.mode)[1])
attempt("mode_enum_all", lambda: [i.identifier for i in bpy.types.Object.bl_rna.properties["mode"].enum_items])
attempt("handlers_count", lambda: sum(1 for n in dir(bpy.app.handlers) if not n.startswith("_") and isinstance(getattr(bpy.app.handlers,n), list)))
attempt("gp_ops_poll_obj", lambda: {n: bool(getattr(bpy.ops.grease_pencil,n).poll()) for n in ("layer_add","frame_add","draw") if hasattr(bpy.ops.grease_pencil,n)})
attempt("gp_data", lambda: (lambda gp: {"layers": len(gp.layers), "layer_props": [p for p in gp.layers[0].bl_rna.properties.keys()][:8] if len(gp.layers) else []})(bpy.data.grease_pencils.new("GP")))
attempt("eevee_props", lambda: [p for p in bpy.types.SceneEEVEE.bl_rna.properties.keys()][:20] if hasattr(bpy.types,"SceneEEVEE") else "no SceneEEVEE")
attempt("cycles_props", lambda: [p for p in bpy.types.CyclesRenderSettings.bl_rna.properties.keys() if p in ("samples","device","use_denoising","denoiser","preview_samples")])
attempt("view_layer_props", lambda: [p for p in bpy.types.ViewLayer.bl_rna.properties.keys() if p in ("objects","layer_collection","use","name")])
attempt("collection_props", lambda: [p for p in bpy.types.Collection.bl_rna.properties.keys() if p in ("objects","children","hide_viewport","hide_render","color_tag")])
print("PROBE_JSON_BEGIN"); print(json.dumps(R,ensure_ascii=False,indent=1,default=str)); print("PROBE_JSON_END")

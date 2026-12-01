
import bpy, json, time, os, traceback
R = {}
def attempt(label, fn):
    t0=time.perf_counter()
    try:
        v=fn(); R[label]={"ok":True,"ms":round((time.perf_counter()-t0)*1000,1),"value":v}
    except Exception as e:
        R[label]={"ok":False,"ms":round((time.perf_counter()-t0)*1000,1),"error":f"{type(e).__name__}: {e}"}

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
cube=bpy.context.object

# object type enum
attempt("object_types", lambda: [i.identifier for i in bpy.types.Object.bl_rna.properties["type"].enum_items])

# VSE full
def vse():
    se=bpy.context.scene.sequence_editor_create()
    d={"strip_collection": type(se.strips).__name__, "count_before": len(se.strips)}
    created={}
    for typ,kw in [("COLOR",{}),("TEXT",{}),("ADJUSTMENT",{}),("GAUSSIAN_BLUR",{}),("WIPE",{}),("SCENE",{})]:
        try:
            extra={"scene": bpy.context.scene} if typ=="SCENE" else {}
            s=se.strips.new_effect(name=typ, type=typ, channel=len(created)+1, frame_start=1, length=10, **extra)
            created[typ]=s.type
        except Exception as e:
            created[typ]=f"ERR {type(e).__name__}: {e}"
    d["created"]=created
    d["count_after"]=len(se.strips)
    d["strip_attrs"]=[p for p in bpy.types.Strip.bl_rna.properties.keys() if p in ("type","channel","frame_start","frame_final_start","frame_final_end","blend_type","transform","color","text")]
    return d
attempt("vse", vse)

# compositor end to end
def comp():
    sc=bpy.context.scene
    ng=bpy.data.node_groups.new("CompProbe","CompositorNodeTree")
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl=ng.nodes.new("CompositorNodeRLayers")
    out=ng.nodes.new("NodeGroupOutput")
    ng.links.new(rl.outputs["Image"], out.inputs[0])
    sc.compositing_node_group=ng
    sc.use_nodes=True
    sc.render.engine="BLENDER_WORKBENCH"
    sc.render.resolution_x=64; sc.render.resolution_y=64
    sc.render.filepath=r"E:/file/blender-agent/probe/out/comp.png"
    bpy.ops.render.render(write_still=True)
    return {"group":ng.name,"nodes":[n.bl_idname for n in ng.nodes],"exists":os.path.exists(sc.render.filepath)}
attempt("compositor", comp)

# GN bake surface
def gn():
    d={}
    d["object_bake_ops"]=[n for n in dir(bpy.ops.object) if "bake" in n or "geometry" in n or "simulation" in n]
    d["nodesmod_props"]=[p for p in bpy.types.NodesModifier.bl_rna.properties.keys() if "bake" in p or p in ("node_group","show_viewport","show_render")]
    d["gn_tree_props"]=[p for p in bpy.types.GeometryNodeTree.bl_rna.properties.keys() if p in ("is_modifier","interface","bake_target")]
    return d
attempt("gn_bake", gn)

# drivers
def drv():
    ob=bpy.data.objects.new("D",None); bpy.context.scene.collection.objects.link(ob)
    fc=ob.driver_add("location",0)
    fc.driver.type="SCRIPTED"
    fc.driver.expression="sin(frame*0.1)*2"
    return {"type":fc.driver.type,"expr":fc.driver.expression,"is_simple":fc.driver.is_simple_expression}
attempt("drivers", drv)

# asset append from saved blend
def append_test():
    src=r"E:/file/blender-agent/probe/out/probe.blend"
    if not os.path.exists(src):
        # create one
        bpy.ops.wm.save_as_mainfile(filepath=src)
    before=len(bpy.data.objects)
    with bpy.data.libraries.load(src, link=False) as (df,dt):
        dt.objects=[n for n in df.objects][:1]
    names=[o.name for o in dt.objects if o]
    return {"available":[n for n in df.objects][:5] if False else "n/a","loaded":names,"objects_before":before,"objects_after":len(bpy.data.objects)}
attempt("append", append_test)

# text / font / gp
def text_gp():
    d={}
    cu=bpy.data.curves.new("T","FONT"); cu.body="Hello"
    d["text_body"]=cu.body
    d["text_props"]=[p for p in cu.bl_rna.properties.keys() if p in ("body","size","align_x","font","extrude","bevel_depth")]
    d["gp_domain"]= "grease_pencils" in dir(bpy.data)
    gp=bpy.data.grease_pencils.new("GP")
    d["gp_layers_after"]=len(gp.layers)
    lay=gp.layers.new("L") if hasattr(gp.layers,"new") else None
    d["gp_layer"]=bool(lay)
    d["gp_layer_props"]=[p for p in bpy.types.GreasePencilLayer.bl_rna.properties.keys() if p in ("frames","name","opacity","use_mask")] if hasattr(bpy.types,"GreasePencilLayer") else []
    return d
attempt("text_gp", text_gp)

# smoke test ops
def smoke():
    d={}
    def run(label, fn):
        try:
            t=time.perf_counter(); r=fn(); d[label]={"ok":True,"ms":round((time.perf_counter()-t)*1000,1),"ret":str(r)}
        except Exception as e:
            d[label]={"ok":False,"err":f"{type(e).__name__}: {e}"}
    run("transform_apply", lambda: bpy.ops.object.transform_apply(location=True, rotation=True, scale=True))
    run("duplicate", lambda: bpy.ops.object.duplicate())
    run("join", lambda: bpy.ops.object.join())
    run("origin_set", lambda: bpy.ops.object.origin_set(type="ORIGIN_CENTER_OF_MASS"))
    run("shade_auto_smooth", lambda: bpy.ops.object.shade_auto_smooth(angle=0.5))
    run("mode_edit", lambda: bpy.ops.object.mode_set(mode="EDIT"))
    run("mesh_subdivide", lambda: bpy.ops.mesh.subdivide(number_cuts=1))
    run("mesh_bevel", lambda: bpy.ops.mesh.bevel(offset=0.05, segments=2))
    run("mesh_select_all", lambda: bpy.ops.mesh.select_all(action="SELECT"))
    run("uv_smart_project", lambda: bpy.ops.uv.smart_project(angle_limit=1.15))
    run("mode_object", lambda: bpy.ops.object.mode_set(mode="OBJECT"))
    run("modifier_add_data", lambda: (cube.modifiers.new("Sol","SOLIDIFY"), len(cube.modifiers))[1])
    run("modifier_apply", lambda: bpy.ops.object.modifier_apply(modifier="Sol"))
    run("convert", lambda: bpy.ops.object.convert(target="MESH"))
    run("rigidbody_world", lambda: bpy.ops.rigidbody.world_add())
    run("rigidbody_object_add", lambda: bpy.ops.rigidbody.object_add())
    run("scene_new", lambda: bpy.ops.scene.new(type="NEW"))
    run("scene_delete", lambda: bpy.ops.scene.delete())
    run("material_new", lambda: bpy.ops.material.new())
    run("pref_addon_enable", lambda: bpy.ops.preferences.addon_enable(module="cycles"))
    run("wm_append", lambda: bpy.ops.wm.append(filepath=r"E:/file/blender-agent/probe/out/probe.blend/Object/Cube"))
    run("particle_system_add", lambda: bpy.ops.object.particle_system_add() if hasattr(bpy.ops.object,"particle_system_add") else "no-op")
    return d
attempt("smoke", smoke)

print("PROBE_JSON_BEGIN")
print(json.dumps(R, ensure_ascii=False, indent=1, default=str))
print("PROBE_JSON_END")


import bpy, json, time, traceback, sys, faulthandler
faulthandler.enable()
print("PROBE_START", flush=True)

R = {}
OUTPATH = r"E:/file/blender-agent/probe/p2_partial.json"
def flush():
    try:
        with open(OUTPATH, "w", encoding="utf-8") as f:
            json.dump(R, f, ensure_ascii=False, indent=1, default=str)
    except Exception as e:
        print("flush fail", e, flush=True)
def attempt(label, fn):
    t0 = time.perf_counter()
    try:
        v = fn()
        R[label] = {"ok": True, "ms": round((time.perf_counter()-t0)*1000, 1), "value": v}
        return v
    except Exception as e:
        R[label] = {"ok": False, "ms": round((time.perf_counter()-t0)*1000, 1),
                    "error": f"{type(e).__name__}: {e}", "tb": traceback.format_exc().splitlines()[-3:]}
        return None

def props(cls):
    try:
        return sorted(cls.bl_rna.properties.keys())
    except Exception:
        return []

# --- environment
flush()
R["addons"] = sorted(bpy.context.preferences.addons.keys())
flush()
R["engine_now"] = bpy.context.scene.render.engine
flush()
R["engine_set_cycles"] = attempt("engine_set_cycles", lambda: (setattr(bpy.context.scene.render, "engine", "CYCLES"), bpy.context.scene.render.engine)[1])
flush()
R["engine_set_workbench"] = attempt("engine_set_workbench", lambda: (setattr(bpy.context.scene.render, "engine", "BLENDER_WORKBENCH"), bpy.context.scene.render.engine)[1])
flush()
R["engine_enum_after_cycles"] = attempt("engine_enum_after_cycles", lambda: [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items])
flush()
R["renderengine_types"] = sorted([n for n in dir(bpy.types) if isinstance(getattr(bpy.types, n), type) and issubclass(getattr(bpy.types, n), bpy.types.RenderEngine)])

# --- property existence done right
def blprops(cls_name):
    c = getattr(bpy.types, cls_name, None)
    return c is not None and (sorted(c.bl_rna.properties.keys()) if hasattr(c, "bl_rna") else [])

checks = {
  "Action": ["slots", "layers", "fcurves", "groups", "is_action_layered", "frame_range"],
  "Scene": ["compositing_node_group", "node_tree", "use_nodes", "sequence_editor", "eevee", "render", "cycles", "view_settings", "world"],
  "SequenceEditor": ["strips", "sequences"],
  "Mesh": ["use_auto_smooth", "shade_smooth"],
  "Object": ["modifiers", "particle_systems", "rigid_body", "soft_body", "field", "animation_data"],
  "NodesModifier": ["node_group", "bake_target"],
  "GeometryNodeTree": ["interface", "is_modifier"],
  "World": ["node_tree", "use_nodes", "mist_settings"],
  "Material": ["node_tree", "use_nodes", "surface_render_method"],
  "Strip": ["type", "channel", "frame_final_start"],
  "GreasePencil": ["layers"],
  "Curves": ["splines", "bevel_depth"],
}
flush()
R["bl_rna_checks"] = {cls: {a: (a in blprops(cls)) for a in attrs} for cls, attrs in checks.items()}

# --- actions / layered action API
def action_probe():
    ob = bpy.data.objects.new("A", None); bpy.context.scene.collection.objects.link(ob)
    ob.location = (0,0,0)
    ob.keyframe_insert("location", index=0, frame=1)
    ob.location.x = 2
    ob.keyframe_insert("location", index=0, frame=10)
    act = ob.animation_data.action
    d = {"name": act.name, "props": [p for p in props(type(act)) if p in ("slots","layers","fcurves","groups","frame_range","is_action_layered")]}
    d["has_slots_attr"] = hasattr(act, "slots")
    d["has_layers_attr"] = hasattr(act, "layers")
    d["fcurves_access"] = None
    try:
        d["fcurves_access"] = len(act.fcurves)
    except Exception as e:
        d["fcurves_access"] = f"{type(e).__name__}: {e}"
    try:
        d["layers_len"] = len(act.layers)
        d["slots_len"] = len(act.slots)
        if len(act.slots):
            d["slot"] = [s.identifier for s in act.slots]
    except Exception as e:
        d["layer_error"] = f"{type(e).__name__}: {e}"
    d["drivers_api"] = {"obj_driver_add": hasattr(ob, "driver_add"), "fcurve_modifiers": [n for n in dir(bpy.types.FModifier) if not n.startswith("_")][:10]}
    drv = ob.driver_add("scale", 0)
    d["driver_created"] = drv.driver is not None
    d["driver_type"] = drv.driver.type
    bpy.data.objects.remove(ob, do_unlink=True)
    return d
flush()
R["actions"] = attempt("actions", action_probe)

# --- compositor
def comp_probe():
    sc = bpy.context.scene
    d = {"scene_props": [p for p in props(bpy.types.Scene) if "compos" in p or p in ("node_tree","use_nodes")]}
    d["use_nodes_attr"] = hasattr(sc, "use_nodes")
    if hasattr(sc, "use_nodes"):
        sc.use_nodes = True
    d["node_tree_attr"] = hasattr(sc, "node_tree")
    d["compositing_node_group_attr"] = hasattr(sc, "compositing_node_group")
    ng = None
    if hasattr(sc, "compositing_node_group"):
        ng = sc.compositing_node_group
        if ng is None:
            ng = bpy.data.node_groups.new("Comp", "CompositorNodeTree")
            sc.compositing_node_group = ng
    d["group_type"] = getattr(getattr(ng, "bl_idname", None), "__str__", lambda: None)() if ng else None
    if ng:
        n = ng.nodes.new("CompositorNodeGlare")
        d["added_node"] = n.bl_idname
        d["node_count"] = len(ng.nodes)
        d["interface_api"] = [x for x in dir(ng.interface) if not x.startswith("_")][:12]
    return d
flush()
R["compositor"] = attempt("compositor", comp_probe)

# --- VSE
def vse_probe():
    sc = bpy.context.scene
    se = sc.sequence_editor_create()
    d = {"editor_props": [p for p in props(type(se)) if p in ("strips","sequences","meta_stack")]}
    coll = getattr(se, "strips", None)
    if coll is None:
        coll = getattr(se, "sequences", None)
    d["collection_attr"] = "strips" if hasattr(se, "strips") else ("sequences" if hasattr(se, "sequences") else None)
    s = coll.new_effect(name="C", type="COLOR", channel=1, frame_start=1, frame_end=10)
    d["created_strip"] = s.bl_idname
    d["strip_props"] = [p for p in props(type(s)) if p in ("type","channel","frame_start","frame_final_start","transform","color")]
    d["api_new_effect"] = True
    return d
flush()
R["vse"] = attempt("vse", vse_probe)

# --- geometry nodes
def gn_probe():
    me = bpy.data.meshes.new("M"); ob = bpy.data.objects.new("GN", me)
    bpy.context.scene.collection.objects.link(ob)
    ng = bpy.data.node_groups.new("GNTest", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n1 = ng.nodes.new("GeometryNodeMeshGrid"); n1.inputs["Size X"].default_value = 1.0
    n2 = ng.nodes.new("GeometryNodeSetPosition")
    n3 = ng.nodes.new("GeometryNodeDistributePointsOnFaces")
    ng.links.new(n1.outputs["Mesh"], n2.inputs["Geometry"])
    ng.links.new(n2.outputs["Geometry"], n3.inputs["Mesh"])
    out = ng.nodes.new("NodeGroupOutput")
    ng.links.new(n3.outputs["Points"], out.inputs[0]) if False else None
    mod = ob.modifiers.new("GN", "NODES")
    mod.node_group = ng
    return {"node_group": ng.name, "nodes": [n.bl_idname for n in ng.nodes], "modifier_type": mod.type,
            "node_group_set": mod.node_group.name if mod.node_group else None,
            "evaluated_ok": bool(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))}
flush()
R["geometry_nodes"] = attempt("geometry_nodes", gn_probe)

# --- material / texture / world
def shading_probe():
    mat = bpy.data.materials.new("M"); mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"), None)
    inputs = [s.name for s in bsdf.inputs] if bsdf else []
    tex = bpy.data.textures.new("T", type="CLOUDS")
    w = bpy.data.worlds.new("W"); w.use_nodes = True
    return {"material_nodes": [n.bl_idname for n in nt.nodes][:8], "principled_inputs": inputs,
            "texture_type": tex.type, "world_nodes": [n.bl_idname for n in w.node_tree.nodes],
            "material_props_sample": [p for p in props(type(mat)) if p in ("use_nodes","surface_render_method","blend_method","use_backface_culling","displacement_method")],
            "world_props_sample": [p for p in props(type(w)) if p in ("use_nodes","color","node_tree")]}
flush()
R["shading"] = attempt("shading", shading_probe)

# --- lights / cameras
def light_probe():
    ld = bpy.data.lights.new("L", type="AREA"); ob = bpy.data.objects.new("L", ld)
    cam = bpy.data.cameras.new("C"); co = bpy.data.objects.new("C", cam)
    return {"light_props": [p for p in props(type(ld)) if p in ("energy","shape","size","spot_size","use_shadow","temperature")],
            "camera_props": [p for p in props(type(cam)) if p in ("lens","sensor_width","dof","shift_x","type")],
            "dof_props": props(type(cam.dof)) if hasattr(cam, "dof") else []}
flush()
R["light_camera"] = attempt("light_camera", light_probe)

# --- physics
def physics_probe():
    sc = bpy.context.scene
    R2 = {}
    R2["rigidbody_op"] = attempt("rigidbody_world_add", lambda: (bpy.ops.rigidbody.world_add(), bool(sc.rigidbody_world))[1])
    me = bpy.data.meshes.new("PM"); ob = bpy.data.objects.new("Phys", me)
    sc.collection.objects.link(ob)
    for mt in ("CLOTH", "FLUID", "SOFT_BODY", "COLLISION"):
        m = attempt("mod_" + mt, lambda mt=mt: ob.modifiers.new("m", mt).type)
    ps = attempt("particle_system", lambda: (ob.modifiers.new("ps", "PARTICLE_SYSTEM"), len(ob.particle_systems))[1])
    R2["particle"] = ps
    R2["particles_domain"] = ("particles" in dir(bpy.data))
    R2["field_types"] = [i.identifier for i in bpy.types.FieldSettings.bl_rna.properties["type"].enum_items]
    R2["fluid_ops"] = [o for o in dir(bpy.ops.fluid) if not o.startswith("_")]
    R2["bake_api"] = {n.__name__: [x for x in dir(n) if "bake" in x.lower()] for n in [bpy.types.Object, bpy.types.PointCache]}
    # force field object
    R2["effector"] = attempt("effector", lambda: (bpy.ops.object.effector_add(type="FORCE"), bpy.context.object.type)[1])
    return R2
flush()
R["physics"] = attempt("physics", physics_probe)

# --- rigging/animation
def rig_probe():
    arm = bpy.data.armatures.new("Arm"); ob = bpy.data.objects.new("Arm", arm)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.edit_bones.new("Bone"); eb.head = (0,0,0); eb.tail = (0,1,0)
    eb2 = arm.edit_bones.new("Bone2"); eb2.head = (0,1,0); eb2.tail = (0,2,0); eb2.parent = eb
    bpy.ops.object.mode_set(mode="OBJECT")
    ob.pose.bones["Bone"].constraints.new("COPY_ROTATION")
    act = bpy.data.actions.new("Act")
    flags = {"edit_bones": len(arm.edit_bones), "bones": len(arm.bones), "pose_bones": len(ob.pose.bones),
             "constraint": len(ob.pose.bones["Bone"].constraints), "action": act.name}
    return flags
flush()
R["rig"] = attempt("rig", rig_probe)

# --- other object data types
def datatypes_probe():
    d = {}
    d["curve_types"] = [i.identifier for i in bpy.types.Curve.bl_rna.properties["dimensions"].enum_items]
    cu = bpy.data.curves.new("C", "CURVE"); d["spline_types"] = [i.identifier for i in bpy.types.Spline.bl_rna.properties["type"].enum_items]
    d["text_curve"] = bpy.data.curves.new("T", "FONT").type
    d["metaball"] = bpy.data.metaballs.new("MB").type
    d["volume"] = bpy.data.volumes.new("V").type
    d["pointcloud"] = bpy.data.pointclouds.new("PC").type
    d["grease_pencils"] = len(bpy.data.grease_pencils)
    d["hair_curves"] = hasattr(bpy.data, "hair_curves")
    d["gp_v3"] = hasattr(bpy.data, "hair_curves")
    return d
flush()
R["datatypes"] = attempt("datatypes", datatypes_probe)

# --- IO ops enumeration
def io_probe():
    d = {}
    for cat in ("import_scene", "export_scene", "import_anim", "export_anim", "import_curve", "wm", "file"):
        try:
            d[cat] = [x for x in dir(getattr(bpy.ops, cat)) if not x.startswith("_")]
        except Exception as e:
            d[cat] = str(e)
    return d
flush()
R["io_ops"] = attempt("io_ops", io_probe)

# --- undo probe
def undo_probe():
    sc = bpy.context.scene
    ob = bpy.data.objects.new("U", None); sc.collection.objects.link(ob)
    d = {}
    d["global_undo"] = bpy.context.preferences.edit.use_global_undo
    d["undo_ops"] = [o for o in dir(bpy.ops.ed) if not o.startswith("_")]
    ob.location = (5,5,5)
    bpy.context.view_layer.update()
    try:
        bpy.ops.ed.undo()
        d["undo_call"] = "ok"
    except Exception as e:
        d["undo_call"] = f"{type(e).__name__}: {e}"
    d["location_after_undo"] = tuple(ob.location)
    try:
        bpy.ops.ed.redo()
        d["redo_call"] = "ok"
        d["location_after_redo"] = tuple(ob.location)
    except Exception as e:
        d["redo_call"] = f"{type(e).__name__}: {e}"
    return d
flush()
R["undo"] = attempt("undo", undo_probe)

# --- context override / missing context tests
def ctx_probe():
    d = {}
    ob = bpy.data.objects.new("O", None); bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    d["poll_modifier_apply"] = bpy.ops.object.modifier_apply.poll()
    d["poll_transform_apply"] = bpy.ops.object.transform_apply.poll()
    d["poll_mode_set_edit"] = bpy.ops.object.mode_set.poll()
    d["poll_view3d"] = bpy.ops.view3d.view_axis.poll() if hasattr(bpy.ops.view3d, "view_axis") else None
    d["poll_wm_window_new"] = bpy.ops.wm.window_new.poll() if hasattr(bpy.ops.wm, "window_new") else None
    try:
        with bpy.context.temp_override(active_object=ob, selected_objects=[ob], object=ob):
            d["override_mode_set"] = bpy.ops.object.mode_set(mode="EDIT") and bpy.context.mode
            bpy.ops.object.mode_set(mode="OBJECT")
    except Exception as e:
        d["override_mode_set"] = f"{type(e).__name__}: {e}"
    try:
        bpy.ops.object.select_all(action="SELECT")
        d["select_all"] = "ok"
    except Exception as e:
        d["select_all"] = f"{type(e).__name__}: {e}"
    return d
flush()
R["context"] = attempt("context", ctx_probe)

flush()
print("PROBE_JSON_BEGIN")
print(json.dumps(R, ensure_ascii=False, indent=1, default=str))
print("PROBE_JSON_END")


import bpy, sys, json, platform, traceback, collections

out = {}
def safe(fn, default=None):
    try:
        return fn()
    except Exception as e:
        return {"__error__": f"{type(e).__name__}: {e}"}

out["blender_version"] = bpy.app.version_string
out["version_tuple"] = list(bpy.app.version)
out["python"] = sys.version.split()[0]
out["platform"] = platform.platform()
out["binary_path"] = bpy.app.binary_path
out["config_dir"] = bpy.utils.user_resource("CONFIG")
out["script_dir"] = bpy.utils.user_resource("SCRIPTS")

# build options (features compiled in)
bo = bpy.app.build_options
out["build_options"] = {n: bool(getattr(bo, n)) for n in dir(bo) if not n.startswith("_") and isinstance(getattr(bo, n), (bool, int))}

# context in background
out["context_bg"] = {
    "window": str(bpy.context.window),
    "screen": str(bpy.context.screen),
    "area": str(bpy.context.area),
    "scene": getattr(bpy.context.scene, "name", None),
    "view_layer": getattr(bpy.context.view_layer, "name", None),
    "mode": bpy.context.mode,
    "preferences_ok": hasattr(bpy.context, "preferences"),
}

# data collections
out["data_blocks"] = [n for n in dir(bpy.data) if n and n[0].islower() and not n.startswith("_") and hasattr(getattr(bpy.data, n), "__len__")]

# RNA classes
types = [n for n in dir(bpy.types) if isinstance(getattr(bpy.types, n), type)]
out["rna_class_count"] = len(types)

def subclasses(base):
    res = []
    B = getattr(bpy.types, base, None)
    if B is None:
        return res
    for n in dir(bpy.types):
        t = getattr(bpy.types, n)
        if isinstance(t, type) and issubclass(t, B) and t is not B:
            ident = getattr(getattr(t, "bl_rna", None), "identifier", None) or n
            res.append(ident)
    return sorted(set(res))

out["modifier_types"] = subclasses("Modifier")
out["constraint_types"] = subclasses("Constraint")
out["texture_types"] = subclasses("Texture")
out["strip_types"] = subclasses("Strip")
out["light_types"] = subclasses("Light")
out["node_tree_types"] = subclasses("NodeTree")
out["render_engine_types"] = subclasses("RenderEngine")
out["shader_node_prefixes"] = {p: len([n for n in types if n.startswith(p)]) for p in ["ShaderNode", "GeometryNode", "CompositorNode", "TextureNode", "FunctionNode", "NodeGroup"]}
out["node_class_total"] = len([n for n in types if n.startswith(("ShaderNode", "GeometryNode", "CompositorNode", "TextureNode", "FunctionNode"))])

# key API presence probes
def has(path, attr):
    obj = bpy.types
    for part in path.split("."):
        obj = getattr(obj, part, None)
        if obj is None:
            return False
    return attr in dir(obj)

probes = {
  "Action.slots": has("Action", "slots"),
  "Action.layers": has("Action", "layers"),
  "Action.fcurves": has("Action", "fcurves"),
  "Action.groups": has("Action", "groups"),
  "Scene.compositing_node_group": has("Scene", "compositing_node_group"),
  "Scene.node_tree": has("Scene", "node_tree"),
  "Scene.use_nodes": has("Scene", "use_nodes"),
  "Scene.sequence_editor": has("Scene", "sequence_editor"),
  "Mesh.use_auto_smooth": has("Mesh", "use_auto_smooth"),
  "Mesh.shade_smooth": has("Mesh", "shade_smooth"),
  "Object.modifiers": has("Object", "modifiers"),
  "Object.particle_systems": has("Object", "particle_systems"),
  "Object.rigid_body": has("Object", "rigid_body"),
  "Object.soft_body": has("Object", "soft_body"),
  "Object.field": has("Object", "field"),
  "NodesModifier.node_group": has("NodesModifier", "node_group"),
  "GeometryNodeTree.interface": has("GeometryNodeTree", "interface"),
  "SequenceEditor.strips": has("SequenceEditor", "strips"),
  "SequenceEditor.sequences": has("SequenceEditor", "sequences"),
  "Scene.eevee": has("Scene", "eevee"),
  "Scene.cycles": has("Scene", "cycles"),
  "World.node_tree": has("World", "node_tree"),
  "Material.node_tree": has("Material", "node_tree"),
  "Material.surface_render_method": has("Material", "surface_render_method"),
  "Scene.render": has("Scene", "render"),
  "Scene.view_settings": has("Scene", "view_settings"),
  "Scene.sequencer_colorspace_settings": has("Scene", "sequencer_colorspace_settings"),
  "Object.grease_pencil": has("Object", "grease_pencil"),
  "GreasePencil": hasattr(bpy.types, "GreasePencil"),
  "GreasePencilv3": hasattr(bpy.types, "GreasePencilv3"),
  "PointCloud": hasattr(bpy.types, "PointCloud"),
  "Volume": hasattr(bpy.types, "Volume"),
  "Curves": hasattr(bpy.types, "Curves"),
  "HairCurves": hasattr(bpy.types, "HairCurves"),
  "AssetLibraryReference": hasattr(bpy.types, "AssetLibraryReference"),
  "bpy.app.timers": hasattr(bpy.app, "timers"),
  "bpy.app.handlers": hasattr(bpy.app, "handlers"),
  "bpy.msgbus": hasattr(bpy, "msgbus"),
  "bpy.app.is_job_running": hasattr(bpy.app, "is_job_running"),
  "bpy.app.translations": hasattr(bpy.app, "translations"),
}
out["attribute_probes"] = probes

out["handlers"] = [n for n in dir(bpy.app.handlers) if not n.startswith("_")]
out["timers"] = [n for n in dir(bpy.app.timers) if not n.startswith("_")]
out["msgbus"] = [n for n in dir(bpy.msgbus) if not n.startswith("_")]
out["is_job_running_doc"] = (getattr(bpy.app.is_job_running, "__doc__", "") or "")[:400]

# operator inventory
cat_counts = {}
op_total = 0
fail_cats = []
for cat in dir(bpy.ops):
    if cat.startswith("_"):
        continue
    try:
        mod = getattr(bpy.ops, cat)
        ops = [x for x in dir(mod) if not x.startswith("_")]
    except Exception as e:
        fail_cats.append([cat, f"{type(e).__name__}: {e}"])
        continue
    if ops:
        cat_counts[cat] = len(ops)
        op_total += len(ops)
out["ops_total"] = op_total
out["ops_categories"] = dict(sorted(cat_counts.items(), key=lambda kv: -kv[1]))
out["ops_failed_categories"] = fail_cats

# render engines available
out["render_engines"] = safe(lambda: [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items])
out["image_formats"] = safe(lambda: [i.identifier for i in bpy.types.ImageFormatSettings.bl_rna.properties["file_format"].enum_items])
out["texture_type_enum"] = safe(lambda: [i.identifier for i in bpy.types.Texture.bl_rna.properties["type"].enum_items])
out["light_type_enum"] = safe(lambda: [i.identifier for i in bpy.types.Light.bl_rna.properties["type"].enum_items])
out["strip_type_enum"] = safe(lambda: [i.identifier for i in bpy.types.Strip.bl_rna.properties["type"].enum_items] if hasattr(bpy.types, "Strip") else None)

print("PROBE_JSON_BEGIN")
print(json.dumps(out, ensure_ascii=False, indent=1))
print("PROBE_JSON_END")

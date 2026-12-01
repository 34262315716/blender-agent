
import bpy, json, collections, time

# prepare a context: mesh object active + selected, camera, light
bpy.ops.mesh.primitive_cube_add()
cube = bpy.context.object
cube.name = "ProbeCube"
bpy.ops.object.camera_add(location=(5,-5,3))
bpy.ops.object.light_add(type="AREA", location=(2,-2,4))
bpy.context.view_layer.objects.active = cube
for o in bpy.context.scene.objects:
    o.select_set(True)
bpy.context.view_layer.objects.active = cube
bpy.context.view_layer.update()

out = {"mode": bpy.context.mode, "active": cube.name,
       "poll_pass": {}, "poll_fail": {}, "poll_raise": {}, "totals": {}}

for cat in dir(bpy.ops):
    if cat.startswith("_"):
        continue
    mod = getattr(bpy.ops, cat)
    names = [n for n in dir(mod) if not n.startswith("_")]
    if not names:
        continue
    p, f, r = [], [], []
    for n in names:
        op = getattr(mod, n)
        try:
            ok = bool(op.poll())
        except Exception as e:
            r.append([n, f"{type(e).__name__}: {e}"[:160]])
            continue
        (p if ok else f).append(n)
    out["poll_pass"][cat] = len(p)
    out["poll_fail"][cat] = len(f)
    out["poll_raise"][cat] = len(r)
    out["totals"][cat] = [len(p), len(f), len(r)]
    # keep sample names for modeling-relevant categories
    if cat in ("object","mesh","curve","armature","pose","particle","rigidbody","fluid","cloth","scene","material","texture","world","camera","render","node","sequencer","anim","nla","action","graph","uv","sculpt","paint","image","constraint","collection","transform","geometry","pointcloud","curves","grease_pencil","import_scene","export_scene","wm","ed","file"):
        out.setdefault("fail_samples", {})[cat] = f[:40]
        out.setdefault("raise_samples", {})[cat] = r[:15]

print("PROBE_JSON_BEGIN")
print(json.dumps(out, ensure_ascii=False, indent=1))
print("PROBE_JSON_END")

"""Real-Blender check for the uv / texture / shading domains.

    blender -b --factory-startup --python tests/blender_shading_check.py

Run from the addon checkout. It prints one line per step and a final
RESULT_JSON line; nothing here touches the user's Blender session (background
process, factory startup, temporary files only).
"""

import json
import os
import struct
import sys
import tempfile
import zlib

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "addon")))

from bkit import commands  # noqa: E402

RESULTS = []
TMP = tempfile.mkdtemp(prefix="bkit_shading_check_")


def call(domain, verb, target, props=None):
    return commands.cmd_edit({"target": target, "domain": domain,
                              "verb": verb, "props": props or {}})


def step(label, function):
    try:
        value = function()
    except Exception as exc:  # noqa: BLE001 - the point is to report it
        entry = {"label": label, "ok": False, "code": getattr(exc, "code", None),
                 "error": type(exc).__name__ + ": " + str(exc)[:240]}
        RESULTS.append(entry)
        print(label, "ERR", entry["code"], entry["error"][:200])
        return None
    RESULTS.append({"label": label, "ok": True, "value": value})
    print(label, "OK", json.dumps(value, default=str)[:320])
    return value


def expect_error(label, function):
    try:
        function()
    except Exception as exc:  # noqa: BLE001
        entry = {"label": label, "ok": True, "code": getattr(exc, "code", None),
                 "error": str(exc)[:200]}
        RESULTS.append(entry)
        print(label, "EXPECTED", entry["code"], str(exc)[:160])
        return entry
    RESULTS.append({"label": label, "ok": False, "error": "expected a CommandError"})
    print(label, "UNEXPECTED SUCCESS")
    return None


def write_png(path, width, height):
    raw = b"".join(b"\x00" + b"\x00\x00\x00\xff" * width for _ in range(height))

    def chunk(tag, payload):
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    with open(path, "wb") as stream:
        stream.write(b"\x89PNG\r\n\x1a\n"
                     + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw))
                     + chunk(b"IEND", b""))


def make_cube(name, location=(0.0, 0.0, 0.0)):
    verts = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
             (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    faces = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
             (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    return obj


print("BLENDER", bpy.app.version_string)
bpy.ops.wm.read_factory_settings(use_empty=True)

cube = make_cube("Cube")
other = make_cube("Other", (4.0, 0.0, 0.0))
bpy.context.view_layer.objects.active = other
other.select_set(True)
cube.select_set(False)


# ------------------------------------------------------------------------ uv

step("UV_CREATE", lambda: call("uv", "create", "Cube", {"name": "UVMap"}))
step("UV_LIST", lambda: call("uv", "list", "Cube"))


def unwrap_and_assert(method):
    result = call("uv", "unwrap", "Cube", {"method": method, "margin": 0.02})
    assert bpy.context.mode == "OBJECT", bpy.context.mode
    assert bpy.context.view_layer.objects.active is other
    assert other.select_get() and not cube.select_get()
    return result


for method in ("smart_project", "angle_based", "cube_project", "cylinder_project",
               "sphere_project", "lightmap_pack"):
    step("UV_UNWRAP_" + method.upper(), lambda method=method: unwrap_and_assert(method))

step("UV_MARK_SEAM", lambda: call("uv", "mark_seam", "Cube", {"edges": [0, 1]}))
step("UV_CLEAR_SEAM", lambda: call("uv", "clear_seam", "Cube", {}))
step("UV_PACK", lambda: call("uv", "pack", "Cube", {"rotate": True, "margin": 0.01}))
step("UV_TRANSFORM", lambda: call("uv", "transform", "Cube",
                                  {"uv_scale": [0.9, 0.9], "uv_offset": [0.01, 0.02],
                                   "uv_rotate": 0.1}))
step("UV_PROJECT_Z", lambda: call("uv", "project_from_view", "Cube", {"axis": "Z"}))


def unwrap_from_open_edit():
    bpy.context.view_layer.objects.active = other
    other.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    assert bpy.context.mode == "EDIT_MESH", bpy.context.mode
    result = call("uv", "unwrap", "Cube", {"method": "smart_project"})
    mode = bpy.context.mode
    active = bpy.context.view_layer.objects.active.name if bpy.context.view_layer.objects.active else None
    bpy.ops.object.mode_set(mode="OBJECT")
    return {"result_mode": result["mode_before"], "result_after": result["mode_after"],
            "mode_after_call": mode, "active_after_call": active,
            "other_selected": other.select_get()}


step("UV_RESTORE_OPEN_EDIT", unwrap_from_open_edit)


def unwrap_failure_keeps_state():
    from bkit import domains_shading

    original = domains_shading._call_uv_operator

    def boom(*args, **kwargs):
        raise domains_shading.CommandError("E_INTERNAL", "simulated viewport loss")

    domains_shading._call_uv_operator = boom
    try:
        call("uv", "unwrap", "Cube", {"method": "smart_project"})
        return {"raised": False}
    except Exception as exc:  # noqa: BLE001
        return {"raised": True, "code": getattr(exc, "code", None),
                "mode": bpy.context.mode,
                "active": bpy.context.view_layer.objects.active.name
                if bpy.context.view_layer.objects.active else None,
                "other_selected": other.select_get()}
    finally:
        domains_shading._call_uv_operator = original


step("UV_FAILURE_RESTORES", unwrap_failure_keeps_state)

# ------------------------------------------------------------------- texture

png_path = os.path.join(TMP, "albedo.png")
write_png(png_path, 8, 4)

step("TEXTURE_CREATE_CLOUDS", lambda: call("texture", "create", "texture",
                                            {"type": "CLOUDS", "name": "CloudA",
                                             "noise_scale": 0.4}))
step("TEXTURE_LOAD", lambda: call("texture", "load_image", "texture",
                                  {"path": png_path, "name": "Albedo"}))
step("TEXTURE_SET_COLORSPACE", lambda: call("texture", "set", "texture",
                                            {"name": "Albedo", "color_space": "Non-Color"}))
step("TEXTURE_CREATE_IMAGE", lambda: call("texture", "create", "texture",
                                          {"type": "IMAGE", "name": "AlbedoTex",
                                           "image": "Albedo"}))
step("TEXTURE_PACK", lambda: call("texture", "pack", "texture", {"name": "Albedo"}))
step("TEXTURE_LIST", lambda: call("texture", "list", "texture", {}))
expect_error("TEXTURE_WAVE_REMOVED", lambda: call("texture", "create", "texture",
                                                  {"type": "WAVE", "name": "Wave"}))


def unpack_image():
    # WRITE_LOCAL resolves // against the current file directory; keep every
    # unpacked side file inside TMP instead of the checkout.
    os.chdir(TMP)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(TMP, "check.blend"))
    result = call("texture", "unpack", "texture", {"name": "Albedo"})
    result["written"] = os.path.exists(os.path.join(TMP, "textures", "albedo.png"))
    return result


step("TEXTURE_UNPACK", unpack_image)

# ------------------------------------------------------------------- shading

step("MATERIAL_CREATE", lambda: call("material", "create", "Paint",
                                      {"color": [0.8, 0.2, 0.1]}))


def principled_and_assert():
    result = call("shading", "principled_set", "Paint",
                  {"roughness": 0.25, "base_color": [0.1, 0.5, 0.2], "metallic": 0.6})
    material = bpy.data.materials["Paint"]
    node = material.node_tree.nodes.get(result["node"])
    values = {"roughness": node.inputs["Roughness"].default_value,
              "metallic": node.inputs["Metallic"].default_value,
              "base_color": list(node.inputs["Base Color"].default_value)}
    return {"result": result, "values": values}


step("SHADING_PRINCIPLED", principled_and_assert)


def zh_node_name():
    bpy.context.preferences.view.language = "zh_HANS"
    try:
        call("material", "create", "PaintZh", {})
        names = [node.name for node in bpy.data.materials["PaintZh"].node_tree.nodes]
        result = call("shading", "principled_set", "PaintZh", {"roughness": 0.33})
        return {"node_names": names, "result": result}
    finally:
        bpy.context.preferences.view.language = "en_US"


step("SHADING_ZH_NODE", zh_node_name)


def node_by_type():
    material = bpy.data.materials["Paint"]
    node = material.node_tree.nodes.get("Principled BSDF")
    if node is not None:
        node.name = "CustomShader"
    result = call("shading", "principled_set", "Paint", {"ior": 1.4})
    return {"result": result, "value": material.node_tree.nodes["CustomShader"].inputs["IOR"].default_value}


step("SHADING_BY_TYPE", node_by_type)
step("IMAGE_TEXTURE_BASE", lambda: call("shading", "texture_link", "Paint",
                                        {"image": "Albedo", "socket": "Base Color"}))
step("IMAGE_TEXTURE_NORMAL", lambda: call("shading", "texture_link", "Paint",
                                          {"image": "Albedo", "socket": "Normal"}))
step("SHADING_MATERIAL_PROP", lambda: call("shading", "principled_set", "",
                                           {"material": "Paint", "roughness": 0.5}))


def auto_uv():
    auto = make_cube("AutoCube", (8.0, 0.0, 0.0))
    material = bpy.data.materials.new("AutoPaint")
    material.use_nodes = True
    tree = material.node_tree
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images["Albedo"]
    auto.data.materials.append(material)
    result = call("shading", "auto_uv", "AutoCube", {})
    return {"result": result, "uv_layers": [layer.name for layer in auto.data.uv_layers],
            "mode": bpy.context.mode}


step("SHADING_AUTO_UV", auto_uv)


def material_slots():
    for name in ("Red", "Blue"):
        call("material", "create", name, {"color": [0.5, 0.5, 0.5]})
    result = call("shading", "material_slots", "AutoCube",
                  {"slots": [{"slot": 0, "material": "Red"},
                             {"slot": 1, "material": "Blue"}]})
    slots = [slot.material.name if slot.material else None
             for slot in bpy.data.objects["AutoCube"].material_slots]
    return {"result": result, "slots": slots}


step("SHADING_MATERIAL_SLOTS", material_slots)
step("TEXTURE_REMOVE", lambda: call("texture", "remove", "texture", {"name": "CloudA"}))

print("RESULT_JSON", json.dumps(RESULTS, default=str))

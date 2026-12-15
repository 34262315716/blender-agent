"""Blender 5.3 integration checks for the 2026-12-15 capability additions.

Run: blender -b --factory-startup --python-exit-code 7 --python tests/blender_new_capabilities_check.py
"""

import os
import sys
import tempfile
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
from bkit import commands  # noqa: E402


def edit(target, domain, verb, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb,
                              "props": props or {}})


def make_cube(name="CheckCube"):
    mesh = bpy.data.meshes.new(name + "Mesh")
    mesh.from_pydata(
        [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
         (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)], [],
        [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
         (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def run():
    folder = tempfile.mkdtemp(prefix="bkit_new_check_")
    cube = make_cube("CheckCube")

    # io export usd / alembic with options and object selection
    usd_path = os.path.join(folder, "scene.usda")
    result = edit("", "io", "export", {"format": "usd", "path": usd_path,
                                       "options": {"export_animation": False},
                                       "objects": ["CheckCube"]})
    assert os.path.exists(usd_path) and result["format"] == "usd", result
    abc_path = os.path.join(folder, "cache.abc")
    result = edit("", "io", "export", {"format": "alembic", "path": abc_path})
    assert os.path.exists(abc_path), result
    print("IO_OK")

    # world HDRI
    edit("CheckWorld", "world", "create", {})
    hdri_path = os.path.join(folder, "sky.hdr")
    with open(hdri_path, "wb") as stream:
        stream.write(b"#?RADIANCE\n")
    result = edit("CheckWorld", "world", "set", {"hdri": hdri_path})
    assert "hdri" in result["set"], result
    world = bpy.data.worlds.get("CheckWorld")
    assert any(node.type == "TEX_ENVIRONMENT" for node in world.node_tree.nodes)
    print("HDRI_OK")

    # scene color management
    result = edit("", "scene", "set", {"view_transform": "Standard", "exposure": 0.5,
                                       "gamma": 1.2, "file_format": "PNG"})
    assert bpy.context.scene.view_settings.view_transform == "Standard", result
    assert bpy.context.scene.view_settings.exposure == 0.5, result
    print("COLOR_MGMT_OK")

    # render passes / denoising / file format
    result = edit("", "render", "set",
                  {"passes": ["diffuse", "glossy", "normal", "z", "ao"],
                   "denoising": True, "file_format": "PNG"})
    vl = bpy.context.view_layer
    assert vl.use_pass_diffuse_direct and vl.use_pass_normal and vl.use_pass_ambient_occlusion, result
    assert bpy.context.scene.cycles.use_denoising, result
    print("RENDER_PASSES_OK")

    # camera sensor / shift / dof
    result = edit("CheckCam", "camera", "create",
                  {"lens": 35, "sensor_width": 36, "sensor_fit": "HORIZONTAL",
                   "shift_x": 0.1, "shift_y": -0.05, "dof": True,
                   "focus_distance": 5.0, "aperture_fstop": 2.0})
    cam = bpy.data.objects.get("CheckCam")
    assert cam.type == "CAMERA" and cam.data.sensor_fit == "HORIZONTAL", result
    assert cam.data.dof.use_dof and abs(cam.data.shift_x - 0.1) < 1e-5, result
    assert abs(cam.data.dof.aperture_fstop - 2.0) < 1e-5, result
    print("CAMERA_OK")

    # vertex colors
    edit("CheckCube", "data", "color_create",
         {"name": "Col", "domain": "CORNER", "data_type": "BYTE_COLOR"})
    result = edit("CheckCube", "data", "color_set",
                  {"name": "Col", "color": [1, 0, 0, 1], "indices": [0, 1]})
    assert result["set"] == 2, result
    colors = edit("CheckCube", "data", "color_list", {})
    assert len(colors["colors"]) == 1, colors
    print("VERTEX_COLOR_OK")

    # material duplicate
    edit("CheckMat", "material", "create", {"color": [0.8, 0.2, 0.1], "roughness": 0.4})
    result = edit("CheckMat", "material", "duplicate", {"new_name": "CheckMat_Dark"})
    assert bpy.data.materials.get("CheckMat_Dark") is not None, result
    print("MATERIAL_DUP_OK")

    # object collection instance (requires an EMPTY in Blender 5.3)
    edit("CheckParts", "collection", "create", {})
    edit("CheckInst", "object", "create", {"type": "EMPTY"})
    commands.cmd_focus({"finish": True})
    inst = bpy.data.objects.get("CheckInst")
    result = edit("CheckInst", "object", "instance", {"collection": "CheckParts"})
    assert inst.instance_type == "COLLECTION", result
    edit("CheckInst", "object", "instance_clear", {})
    assert inst.instance_type == "NONE"
    print("INSTANCE_OK")

    # meshx normal tools
    result = edit("CheckCube", "meshx", "auto_smooth", {"angle": 30})
    assert result["angle"] == 30.0, result
    result = edit("CheckCube", "meshx", "clear_custom_normals", {})
    assert "cleared" in result, result
    result = edit("CheckCube", "meshx", "quad", {"angle": 40})
    assert result["faces_before"] >= result["faces_after"], result
    print("MESHX_NORMALS_OK")

    # physics soft body
    result = edit("", "physics", "soft_body", {"object": "CheckCube", "enabled": True})
    assert result["enabled"], result
    assert any(modifier.type == "SOFT_BODY" for modifier in cube.modifiers), result
    edit("", "physics", "soft_body", {"object": "CheckCube", "enabled": False})
    assert not any(modifier.type == "SOFT_BODY" for modifier in cube.modifiers)
    print("SOFT_BODY_OK")

    # animation: interpolation, loop check, actions, drivers
    edit("CheckCube", "animation", "keyframe",
         {"data_path": "location", "frame": 1, "value": [0, 0, 0], "interpolation": "LINEAR"})
    edit("CheckCube", "animation", "keyframe",
         {"data_path": "location", "frame": 10, "value": [0, 0, 0], "interpolation": "LINEAR"})
    listing = edit("CheckCube", "animation", "list", {"data_path": "location"})
    assert listing["channels"], listing
    assert "LINEAR" in listing["channels"][0]["interpolations"], listing
    loop = edit("CheckCube", "animation", "loop_check", {"data_path": "location"})
    assert loop["loop"] is True, loop
    result = edit("CheckCube", "animation", "action_create", {"name": "AN_Check"})
    assert bpy.data.actions.get("AN_Check") is not None, result
    actions = edit("CheckCube", "animation", "action_list", {})
    assert "AN_Check" in actions["actions"], actions
    edit("CheckCube", "animation", "action_assign", {"name": "AN_Check"})
    result = edit("CheckCube", "animation", "driver_add",
                  {"data_path": "location", "index": 0, "expression": "frame/24"})
    assert result["expression"] == "frame/24", result
    drivers = edit("CheckCube", "animation", "driver_list", {})
    assert drivers["drivers"], drivers
    edit("CheckCube", "animation", "driver_remove", {"data_path": "location", "index": 0})
    print("ANIMATION_OK")

    # geometry nodes node types
    result = edit("", "geometry_nodes", "node_types", {"pattern": "Distribute"})
    assert "GeometryNodeDistributePointsOnFaces" in result["node_types"], result
    print("GN_TYPES_OK")

    # texture bake: minimal Cycles diffuse bake into a 64x64 image
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    bpy.context.view_layer.objects.active = cube
    cube.select_set(True)
    uv_layer = cube.data.uv_layers.new(name="UVMap")
    for loop in cube.data.loops:
        uv_layer.data[loop.index].uv = (0.5, 0.5)
    image = bpy.data.images.new("BakeTarget", 64, 64)
    material = bpy.data.materials.get("CheckMat")
    material.use_nodes = True
    tree = material.node_tree
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tree.nodes.active = tex
    cube.data.materials.append(material)
    result = edit("", "texture", "bake",
                  {"object": "CheckCube", "type": "DIFFUSE", "margin": 4,
                   "pass_filter": {"COLOR"}})
    assert result["baked"] is True, result
    print("BAKE_OK")

    print("NEW_CAPABILITIES_OK 5.3")


run()

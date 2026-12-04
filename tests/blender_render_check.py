"""Real-Blender check for the render / compositing / stage domains.

    blender -b --factory-startup --python tests/blender_render_check.py

tests/test_render_compositing_stage.py covers the logic against fake bpy.
This script is the ground truth for the parts the fake cannot model:
bpy.ops.render.render (still + animation), the compositor node group and the
real scene.unit_settings / gravity / frame_set / window.scene switch.
"""

import hashlib
import json
import os
import sys
import tempfile

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "addon")))

from bkit import commands

TMP = tempfile.mkdtemp(prefix="bkit_render_check_")


def call(domain, verb, target="", props=None):
    return commands.cmd_edit({"target": target, "domain": domain,
                              "verb": verb, "props": props or {}})


def step(label, function):
    try:
        value = function()
        print(label, "OK", json.dumps(value, default=str)[:600])
        return value
    except Exception as exc:  # noqa: BLE001 - the point is to report it
        print(label, "ERR", getattr(exc, "code", "?"), str(exc)[:300])
        return None


def setup_scene():
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    bpy.ops.object.camera_add(location=(4.0, -4.0, 3.0),
                              rotation=(1.1, 0.0, 0.78))
    bpy.context.scene.camera = bpy.context.object
    bpy.ops.object.light_add(type="SUN", location=(3.0, -3.0, 6.0))
    world = bpy.context.scene.world
    if world is not None:
        world.use_nodes = True


def main():
    setup_scene()
    results = {}

    print("VERSION", bpy.app.version_string, "background", bpy.app.background)
    print("ENGINE_ENUM", [item.identifier for item in
                          bpy.context.scene.render.bl_rna.properties["engine"].enum_items])

    # 1. engine assignment-and-readback: the enum only lists EEVEE, but all
    #    three engines must be assignable.
    for engine in ("BLENDER_EEVEE", "CYCLES", "BLENDER_WORKBENCH"):
        results["engine_" + engine] = step(
            "ENGINE_" + engine,
            lambda engine=engine: call("render", "set", "",
                                       {"engine": engine, "samples": 1}),
        )

    # 2. Workbench at 64x64 keeps the check fast.
    step("SET_FAST", lambda: call("render", "set", "", {
        "engine": "BLENDER_WORKBENCH", "resolution_x": 64, "resolution_y": 64,
        "resolution_percentage": 100, "samples": 1,
    }))
    results["status"] = step("STATUS", lambda: call("render", "status"))

    still_path = os.path.join(TMP, "still.png")
    results["still"] = step("STILL", lambda: call("render", "still", "",
                                                  {"path": still_path}))
    results["still_exists"] = os.path.isfile(still_path)
    results["still_bytes"] = os.path.getsize(still_path) if results["still_exists"] else 0

    frame_path = os.path.join(TMP, "frame7.png")
    results["still_frame"] = step("STILL_FRAME",
                                  lambda: call("render", "still", "",
                                               {"path": frame_path, "frame": 7}))
    results["frame_restored"] = bpy.context.scene.frame_current

    anim_path = os.path.join(TMP, "anim.png")
    results["animation"] = step("ANIMATION", lambda: call(
        "render", "animation", "",
        {"path": anim_path, "frame_start": 1, "frame_end": 2}))

    results["cancel"] = step("CANCEL", lambda: call("render", "cancel"))

    # 3. Compositor: create the node group, add Blur, wire it in, render.
    results["comp_create"] = step("COMP_CREATE",
                                  lambda: call("compositing", "create", "", {}))
    results["comp_add"] = step("COMP_ADD", lambda: call(
        "compositing", "node_add", "",
        {"type": "CompositorNodeBlur", "name": "Blur", "location": [200, 0, 0]}))
    results["comp_link"] = step("COMP_LINK", lambda: call(
        "compositing", "node_link", "",
        {"from_node": "Render Layers", "from_socket": "Image",
         "to_node": "Blur", "to_socket": "Image"}))
    results["comp_set"] = step("COMP_SET", lambda: call(
        "compositing", "node_set", "", {"name": "Blur", "Size": [3.0, 3.0]}))
    results["comp_set_bad"] = step("COMP_SET_BAD", lambda: call(
        "compositing", "node_set", "", {"name": "Blur", "Size": 3.0}))
    results["comp_list"] = step("COMP_LIST", lambda: call("compositing", "node_list"))
    comp_path = os.path.join(TMP, "composited.png")
    results["comp_preview"] = step("COMP_PREVIEW",
                                   lambda: call("compositing", "preview", "",
                                                {"path": comp_path}))
    results["comp_exists"] = os.path.isfile(comp_path)

    # Prove the preview really evaluates the compositor: invert the image and
    # compare the two files.
    results["comp_invert_add"] = step("COMP_INVERT_ADD", lambda: call(
        "compositing", "node_add", "",
        {"type": "CompositorNodeInvert", "name": "Invert", "location": [400, 0, 0]}))
    results["comp_invert_in"] = step("COMP_INVERT_IN", lambda: call(
        "compositing", "node_link", "",
        {"from_node": "Render Layers", "from_socket": "Image",
         "to_node": "Invert", "to_socket": "Color"}))
    results["comp_invert_out"] = step("COMP_INVERT_OUT", lambda: call(
        "compositing", "node_link", "",
        {"from_node": "Invert", "from_socket": "Color",
         "to_node": "Group Output", "to_socket": "Image"}))
    inverted_path = os.path.join(TMP, "composited_invert.png")
    results["comp_preview_invert"] = step("COMP_PREVIEW_INVERT", lambda: call(
        "compositing", "preview", "", {"path": inverted_path}))

    def digest(path):
        with open(path, "rb") as stream:
            return hashlib.sha256(stream.read()).hexdigest()

    if os.path.isfile(comp_path) and os.path.isfile(inverted_path):
        results["comp_output_changed"] = digest(comp_path) != digest(inverted_path)
    results["comp_remove"] = step("COMP_REMOVE", lambda: call(
        "compositing", "node_remove", "", {"name": "Blur"}))

    # 4. Stage: units, gravity, frame, list.  activate goes last because it
    #    changes bpy.context.scene.
    results["units"] = step("UNITS", lambda: call(
        "stage", "units", "",
        {"system": "IMPERIAL", "scale_length": 0.0254, "length_unit": "INCHES"}))
    results["gravity"] = step("GRAVITY",
                              lambda: call("stage", "gravity", "", {"value": 9.81}))
    results["frame"] = step("FRAME", lambda: call(
        "stage", "frame", "", {"current": 3, "start": 1, "end": 10}))
    results["scenes"] = step("SCENES", lambda: call("stage", "list"))
    bpy.data.scenes.new("Scene2")
    results["activate"] = step("ACTIVATE",
                               lambda: call("stage", "activate", "",
                                            {"name": "Scene2"}))
    results["active_scene"] = bpy.context.scene.name
    step("ACTIVATE_BACK", lambda: call("stage", "activate", "", {"name": "Scene"}))

    print("RESULT", json.dumps({key: bool(value) if key.startswith("comp_")
                                or key in ("still", "animation", "cancel")
                                else value for key, value in results.items()},
                               default=str)[:4000])
    print("TMP", TMP)
    print("DONE")


main()

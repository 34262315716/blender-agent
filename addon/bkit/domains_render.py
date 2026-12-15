"""Render domain: output settings, stills, animation, status and cancel.

Blender 5.3 no longer lists CYCLES / BLENDER_WORKBENCH in the RNA enum for
`scene.render.engine` even though assigning them works.  Engine selection is
therefore done by assignment-and-readback, never by enum validation.

Rendering is synchronous.  These verbs block the calling thread (the socket
client owns the timeout); no background thread or job machinery is started
here.  Use them from headless Blender for batch work.
"""

from __future__ import annotations

import os
import time
from typing import Any

import bpy

from bkit import plan
from bkit.protocol import CommandError

Str = "str"
Int = "int"
Bool = "bool"
Any_ = "any"

# view_layer pass attributes; "ao" is an alias for ambient_occlusion.
PASS_ATTRS = {
    "combined": ("use_pass_combined",),
    "z": ("use_pass_z",),
    "mist": ("use_pass_mist",),
    "normal": ("use_pass_normal",),
    "diffuse": ("use_pass_diffuse_direct", "use_pass_diffuse_indirect",
                "use_pass_diffuse_color"),
    "glossy": ("use_pass_glossy_direct", "use_pass_glossy_indirect",
               "use_pass_glossy_color"),
    "transmission": ("use_pass_transmission_direct", "use_pass_transmission_indirect",
                     "use_pass_transmission_color"),
    "subsurface": ("use_pass_subsurface_direct", "use_pass_subsurface_indirect",
                   "use_pass_subsurface_color"),
    "emission": ("use_pass_emit",),
    "emit": ("use_pass_emit",),
    "shadow": ("use_pass_shadow",),
    "ambient_occlusion": ("use_pass_ambient_occlusion",),
    "ao": ("use_pass_ambient_occlusion",),
    "environment": ("use_pass_environment",),
    "material_index": ("use_pass_material_index",),
    "object_index": ("use_pass_object_index",),
    "position": ("use_pass_position",),
    "cryptomatte_object": ("use_pass_cryptomatte_object",),
    "cryptomatte_material": ("use_pass_cryptomatte_material",),
    "cryptomatte_asset": ("use_pass_cryptomatte_asset",),
}
VOLUME_PASS_ATTRS = {
    "volume": ("use_pass_volume_direct", "use_pass_volume_indirect",
               "use_pass_volume_scatter", "use_pass_volume_transmit"),
}

# identifier -> candidates to try, in order.  Builds disagree (4.2+ reports
# BLENDER_EEVEE_NEXT, 5.3 reports EEVEE in the enum), so aliases are explicit.
ENGINE_ALIASES = {
    "EEVEE": ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"),
    "BLENDER_EEVEE": ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"),
    "BLENDER_EEVEE_NEXT": ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"),
    "CYCLES": ("CYCLES",),
    "WORKBENCH": ("BLENDER_WORKBENCH", "BLENDER_WORKBENCH_NEXT"),
    "BLENDER_WORKBENCH": ("BLENDER_WORKBENCH", "BLENDER_WORKBENCH_NEXT"),
}


def _scene(target: str) -> Any:
    if target:
        scene = bpy.data.scenes.get(target)
        if scene is None:
            raise CommandError("E_NOT_FOUND", f"no scene named {target!r}")
        return scene
    scene = bpy.context.scene
    if scene is None:
        raise CommandError("E_NOT_FOUND", "no active scene")
    return scene


def _set_engine(scene: Any, value: str) -> str:
    key = value.strip().upper()
    candidates = list(ENGINE_ALIASES.get(key, ()))
    if value not in candidates:
        candidates.insert(0, value)
    tried: list[str] = []
    for candidate in candidates:
        if candidate in tried:
            continue
        tried.append(candidate)
        try:
            scene.render.engine = candidate
        except (TypeError, ValueError):
            continue
        if str(scene.render.engine) == candidate:
            return candidate
    raise CommandError("E_BAD_ARGS",
                       f"cannot set engine {value!r}; tried {tried}; "
                       "use BLENDER_EEVEE, CYCLES or BLENDER_WORKBENCH")


def _samples_target(scene: Any, engine: str) -> tuple[str, Any]:
    """Return (label, attribute holder) for the render sample count."""
    if "CYCLES" in str(engine).upper():
        cycles = getattr(scene, "cycles", None)
        if cycles is not None and hasattr(cycles, "samples"):
            return "cycles", cycles
    eevee = getattr(scene, "eevee", None)
    if eevee is not None and hasattr(eevee, "taa_render_samples"):
        return "eevee", eevee
    cycles = getattr(scene, "cycles", None)
    if cycles is not None and hasattr(cycles, "samples"):
        return "cycles", cycles
    raise CommandError("E_CONFLICT", "this Blender build exposes no render sample setting")


def _set_samples(scene: Any, value: int) -> str:
    label, holder = _samples_target(scene, scene.render.engine)
    if label == "cycles":
        holder.samples = int(value)
    else:
        holder.taa_render_samples = int(value)
    return label


def _render_set(scene: Any, props: dict) -> dict:
    applied: list[str] = []
    if "engine" in props:
        _set_engine(scene, props["engine"])
        applied.append("engine")
    if "samples" in props:
        applied.append("samples:" + _set_samples(scene, props["samples"]))
    render = scene.render
    for key in ("resolution_x", "resolution_y", "resolution_percentage",
                "filepath", "film_transparent", "fps"):
        if key in props:
            setattr(render, key, props[key])
            applied.append(key)
    # Validate the merged range before touching it, so a rejected call leaves
    # the scene unchanged.
    start = int(props.get("frame_start", scene.frame_start))
    end = int(props.get("frame_end", scene.frame_end))
    if start > end:
        raise CommandError("E_CONFLICT",
                           f"frame_start {start} exceeds frame_end {end}; "
                           "pass both with start <= end")
    for key in ("frame_start", "frame_end"):
        if key in props:
            setattr(scene, key, props[key])
            applied.append(key)
    if "passes" in props:
        passes = props["passes"]
        if not isinstance(passes, (list, tuple)) or not passes:
            raise CommandError("E_BAD_ARGS", "passes must be a non-empty list of pass names")
        view_layer = bpy.context.view_layer
        for name in passes:
            key = str(name).strip().lower()
            attrs = PASS_ATTRS.get(key) or VOLUME_PASS_ATTRS.get(key)
            if attrs is None:
                raise CommandError("E_BAD_ARGS",
                                   f"unknown pass {name!r}; use {sorted(PASS_ATTRS)}")
            if key in VOLUME_PASS_ATTRS:
                target = getattr(view_layer, "cycles", view_layer)
            else:
                target = view_layer
            found = [attr for attr in attrs if hasattr(target, attr)]
            if not found:
                raise CommandError("E_UNSUPPORTED", f"this Blender has no {attrs[0]}")
            for attr in found:
                setattr(target, attr, True)
        applied.append("passes")
    if "denoising" in props:
        cycles = getattr(scene, "cycles", None)
        if cycles is None or not hasattr(cycles, "use_denoising"):
            raise CommandError("E_UNSUPPORTED", "this scene has no Cycles denoising setting")
        cycles.use_denoising = bool(props["denoising"])
        applied.append("denoising")
    if "file_format" in props:
        render.image_settings.file_format = str(props["file_format"])
        applied.append("file_format")
    return {
        "scene": scene.name,
        "set": applied,
        "engine": render.engine,
        "resolution": [render.resolution_x, render.resolution_y],
        "resolution_percentage": render.resolution_percentage,
        "samples": {"eevee": getattr(getattr(scene, "eevee", None),
                                     "taa_render_samples", None),
                    "cycles": getattr(getattr(scene, "cycles", None), "samples", None)},
        "filepath": render.filepath,
        "frame_range": [scene.frame_start, scene.frame_end],
        "fps": render.fps,
        "film_transparent": bool(render.film_transparent),
    }


def _move_to_frame(scene: Any, frame: int) -> None:
    if hasattr(scene, "frame_set"):
        scene.frame_set(int(frame))
    else:
        scene.frame_current = int(frame)


def _written_file(path: str, since: float) -> str | None:
    """Find the file a render actually produced.

    Blender appends the frame number before the extension when the filepath
    has no '#' placeholder (foo.png -> foo0001.png for animation, and for a
    still that lands on the current frame).  Exact path wins; the directory
    scan is the fallback.
    """
    if os.path.isfile(path):
        return path
    folder = os.path.dirname(path) or "."
    stem = os.path.splitext(os.path.basename(path))[0]
    try:
        entries = os.listdir(folder)
    except OSError:
        return None
    best = None
    best_mtime = since - 1.0
    for entry in entries:
        if not entry.startswith(stem):
            continue
        candidate = os.path.join(folder, entry)
        if not os.path.isfile(candidate):
            continue
        mtime = os.path.getmtime(candidate)
        if mtime >= best_mtime:
            best, best_mtime = candidate, mtime
    return best


IMAGE_EXTENSIONS = {
    "PNG": ".png", "JPEG": ".jpg", "JPEG2000": ".jp2", "OPEN_EXR": ".exr",
    "OPEN_EXR_MULTILAYER": ".exr", "TIFF": ".tif", "TARGA": ".tga",
    "TARGA_RAW": ".tga", "BMP": ".bmp", "WEBP": ".webp", "HDR": ".hdr",
    "CINEON": ".cin", "DPX": ".dpx", "FFMPEG": ".mp4", "AVI_JPEG": ".avi",
    "AVI_RAW": ".avi",
}


def _image_extension(scene: Any) -> str:
    fmt = str(scene.render.image_settings.file_format or "PNG")
    return IMAGE_EXTENSIONS.get(fmt, "." + fmt.lower())


def _frame_path(scene: Any, path: str, frame: int) -> str:
    """Reproduce Blender's animation frame path.

    Measured on 5.1.2: `render.filepath = ".../anim.png"` with an animation
    render writes `.../anim.png0001.png` — the whole filepath is a prefix, the
    4-digit frame and the image extension are appended.  A '#' template is
    substituted in place instead, with no extension appended.
    """
    if "#" in path:
        digits = path.count("#")
        return path.replace("#" * digits, str(frame).zfill(digits), 1)
    return f"{path}{frame:04d}{_image_extension(scene)}"


def _render_still(scene: Any, props: dict) -> dict:
    path = plan.absolute_path(props.get("path"), "path")
    had_frame = "frame" in props
    frame = int(props["frame"]) if had_frame else int(scene.frame_current)
    previous_path = scene.render.filepath
    previous_frame = int(scene.frame_current)
    started = time.monotonic()
    try:
        scene.render.filepath = path
        if had_frame:
            _move_to_frame(scene, frame)
        bpy.ops.render.render(write_still=True)
    finally:
        scene.render.filepath = previous_path
        if had_frame:
            scene.frame_current = previous_frame
    elapsed = time.monotonic() - started
    written = _written_file(path, started)
    if written is None:
        raise CommandError("E_INTERNAL",
                           f"render finished but no file appeared at {path!r}")
    return {
        "rendered": written,
        "bytes": os.path.getsize(written),
        "frame": frame,
        "seconds": round(elapsed, 3),
        "format": scene.render.image_settings.file_format,
    }


def _render_animation(scene: Any, props: dict) -> dict:
    path = plan.absolute_path(props.get("path"), "path")
    start = int(props.get("frame_start", scene.frame_start))
    end = int(props.get("frame_end", scene.frame_end))
    if start > end:
        raise CommandError("E_BAD_ARGS",
                           f"frame_start {start} exceeds frame_end {end}")
    previous_path = scene.render.filepath
    previous_range = (scene.frame_start, scene.frame_end)
    started = time.monotonic()
    try:
        scene.render.filepath = path
        scene.frame_start = start
        scene.frame_end = end
        bpy.ops.render.render(animation=True)
    finally:
        scene.render.filepath = previous_path
        scene.frame_start, scene.frame_end = previous_range
    elapsed = time.monotonic() - started
    expected = end - start + 1
    found = []
    missing = []
    for frame in range(start, end + 1):
        candidate = _frame_path(scene, path, frame)
        if os.path.isfile(candidate):
            found.append(candidate)
        else:
            missing.append(frame)
    if not found:
        # Fallback: some paths (relative '//', video containers) do not follow
        # the frame-path rule.  Count anything that starts with the prefix.
        folder = os.path.dirname(path) or "."
        prefix = os.path.basename(path)
        try:
            entries = os.listdir(folder)
        except OSError:
            entries = []
        for entry in entries:
            candidate = os.path.join(folder, entry)
            if entry.startswith(prefix) and os.path.isfile(candidate):
                found.append(candidate)
        if found:
            missing = list(range(start, start + max(0, expected - len(found))))
    if not found:
        raise CommandError("E_INTERNAL",
                           f"animation render produced no frames at {path!r}")
    if "#" in path:
        pattern = path.replace("#" * path.count("#"), "####", 1)
    else:
        pattern = path + "####" + _image_extension(scene)
    return {
        "rendered": path,
        "pattern": pattern,
        "frame_start": start,
        "frame_end": end,
        "frames": expected,
        "files": len(found),
        "missing": len(missing),
        "bytes": sum(os.path.getsize(item) for item in found),
        "seconds": round(elapsed, 3),
        "format": scene.render.image_settings.file_format,
    }


def _is_rendering() -> bool:
    try:
        return bool(bpy.app.is_job_running("RENDER"))
    except (AttributeError, TypeError, RuntimeError):
        return False


def _render_status(scene: Any) -> dict:
    render = scene.render
    return {
        "scene": scene.name,
        "engine": render.engine,
        "resolution": [render.resolution_x, render.resolution_y],
        "resolution_percentage": render.resolution_percentage,
        "samples": {"eevee": getattr(getattr(scene, "eevee", None),
                                     "taa_render_samples", None),
                    "cycles": getattr(getattr(scene, "cycles", None), "samples", None)},
        "filepath": render.filepath,
        "file_format": render.image_settings.file_format,
        "frame_range": [scene.frame_start, scene.frame_end],
        "frame_current": scene.frame_current,
        "fps": render.fps,
        "film_transparent": bool(render.film_transparent),
        "camera": scene.camera.name if scene.camera else None,
        "rendering": _is_rendering(),
        "background": bool(getattr(bpy.app, "background", False)),
    }


def _render_cancel(scene: Any) -> dict:
    try:
        result = bpy.ops.render.cancel()
    except (AttributeError, RuntimeError, TypeError) as exc:
        return {"cancelled": False, "detail": str(exc)}
    flags = sorted(result) if isinstance(result, (set, list, tuple)) else []
    cancelled = "CANCELLED" not in flags
    return {"cancelled": cancelled, "result": flags or None}


def _render_apply(target: str, obj: Any, verb: str, props: dict) -> dict:
    scene = _scene(target)
    if verb == "set":
        return _render_set(scene, props)
    if verb == "still":
        return _render_still(scene, props)
    if verb == "animation":
        return _render_animation(scene, props)
    if verb == "status":
        return _render_status(scene)
    if verb == "cancel":
        return _render_cancel(scene)
    raise CommandError("E_BAD_ARGS", f"unsupported render verb {verb!r}")


def _render_precheck(target: str, verb: str, props: dict) -> None:
    if verb in ("still", "animation"):
        plan.absolute_path(props.get("path"), "path")
    if verb == "set":
        for key in ("resolution_x", "resolution_y"):
            if key in props and props[key] < 1:
                raise CommandError("E_BAD_ARGS", f"{key} must be at least 1")
        if "resolution_percentage" in props and props["resolution_percentage"] < 1:
            raise CommandError("E_BAD_ARGS", "resolution_percentage must be at least 1")
        if "samples" in props and props["samples"] < 0:
            raise CommandError("E_BAD_ARGS", "samples must not be negative")
        if "fps" in props and props["fps"] < 1:
            raise CommandError("E_BAD_ARGS", "fps must be at least 1")
        if ("frame_start" in props and "frame_end" in props
                and props["frame_start"] > props["frame_end"]):
            raise CommandError("E_BAD_ARGS", "frame_start must not exceed frame_end")
    if verb == "animation":
        start = props.get("frame_start")
        end = props.get("frame_end")
        if start is not None and end is not None and start > end:
            raise CommandError("E_BAD_ARGS", "frame_start must not exceed frame_end")


DOMAINS = {
    "render": {
        "label": "Rendering (engine, resolution, samples, still, animation, status, cancel)",
        "verbs": {
            "set": {
                "engine": Str,
                "resolution_x": Int,
                "resolution_y": Int,
                "resolution_percentage": Int,
                "samples": Int,
                "filepath": Str,
                "film_transparent": Bool,
                "fps": Int,
                "frame_start": Int,
                "frame_end": Int,
                "passes": Any_,
                "denoising": Bool,
                "file_format": Str,
            },
            "still": {"path": Str, "frame": Int},
            "animation": {"path": Str, "frame_start": Int, "frame_end": Int},
            "status": {},
            "cancel": {},
        },
        "target_kind": "scene",
        "no_target_verbs": ("set", "still", "animation", "status", "cancel"),
        "precheck": _render_precheck,
        "apply": _render_apply,
    },
}

"""Main-thread state for edits made outside Blender's built-in operators."""

import bpy

from bkit.protocol import CommandError

_edited = False
_reload = None
_modifier_rev: dict = {}
_modifier_seen: dict = {}
_focus: str | None = None
_focus_mode = "precision"
_workflow: dict | None = None
_file_epoch = 0


def file_epoch():
    return _file_epoch


def snapshot_edit_state():
    return _edited, _modifier_rev.copy(), _modifier_seen.copy()


def restore_edit_state(state):
    global _edited, _modifier_rev, _modifier_seen
    _edited, _modifier_rev, _modifier_seen = state


def focus_get():
    """Name of the object currently in focus, or None (cleared if it vanished)."""
    global _focus
    if _focus is not None and bpy.data.objects.get(_focus) is None:
        _focus = None
    return _focus


def focus_set(name):
    global _focus
    _focus = name


def focus_clear():
    global _focus
    _focus = None


def focus_mode(mode=None):
    global _focus_mode
    if mode is not None:
        _focus_mode = mode
    return _focus_mode


def invalidate_acceptance(*_args):
    if _workflow is not None:
        _workflow["checked_object"] = None


def depsgraph_updated(_scene, depsgraph):
    if any(update.is_updated_transform or update.is_updated_geometry for update in depsgraph.updates):
        invalidate_acceptance()


def workflow_get():
    """Current workflow state, or None when no workflow was started."""
    return _workflow


def workflow_set(value):
    global _workflow
    _workflow = value


def workflow_clear():
    global _workflow
    _workflow = None


def workflow_count_edit():
    """Count one edit toward the next forced review."""
    if _workflow is not None and _workflow.get("active"):
        _workflow["edit_count"] = int(_workflow.get("edit_count", 0)) + 1
        invalidate_acceptance()


def _modifier_key(obj):
    uid = getattr(obj, "session_uid", None)
    return (obj.name, uid if uid is not None else id(obj))


def modifier_changed(obj):
    """Record a stack change: apply must wait until the result is viewed."""
    key = _modifier_key(obj)
    _modifier_rev[key] = _modifier_rev.get(key, 0) + 1


def modifier_seen(obj):
    """Record that the current modifier result of obj was just viewed."""
    key = _modifier_key(obj)
    _modifier_seen[key] = _modifier_rev.get(key, 0)


def require_modifier_seen(obj):
    """Reject modifier.apply after an unseen stack change."""
    key = _modifier_key(obj)
    revision = _modifier_rev.get(key, 0)
    if _modifier_seen.get(key, -1) < revision:
        raise CommandError(
            "E_CONFLICT",
            f"modifier stack of {obj.name!r} changed since it was last viewed; "
            f"view the result first with bkit_see object={obj.name!r}")


def is_dirty():
    return _edited or bpy.data.is_dirty


def require_ready():
    if _reload is not None:
        raise CommandError("E_CONFLICT", "file reload pending; wait for the new file")


def begin_reload(callback):
    global _reload
    require_ready()

    def run():
        global _reload
        _reload = None
        callback()
        return None

    timers = bpy.app.timers
    timers.register(run, first_interval=0.15)
    if not timers.is_registered(run):
        return False
    _reload = run
    return True


def mark_edited(label=None):
    global _edited
    _edited = True
    # Direct RNA edits do not tell the GUI to show its unsaved-file prompt.
    if label and not getattr(bpy.app, "background", True) and bpy.context.mode == "OBJECT":
        if bpy.context.preferences.edit.use_global_undo and bpy.ops.ed.undo_push.poll():
            bpy.ops.ed.undo_push(message=label)


def saved(path):
    global _edited
    # Save Copy also invokes save_post, but does not change the active path.
    if path == bpy.data.filepath:
        _edited = False


def loaded(_path):
    global _edited, _reload, _focus, _focus_mode, _workflow, _file_epoch
    _file_epoch += 1
    _edited = False
    _reload = None
    _focus = None
    _focus_mode = "precision"
    _workflow = None
    _modifier_rev.clear()
    _modifier_seen.clear()


def register():
    handlers = bpy.app.handlers
    for events, callback in _handler_pairs(handlers):
        if callback not in events:
            events.append(handlers.persistent(callback))


def unregister():
    global _reload
    if _reload is not None and bpy.app.timers.is_registered(_reload):
        bpy.app.timers.unregister(_reload)
    _reload = None
    handlers = bpy.app.handlers
    for events, callback in _handler_pairs(handlers):
        if callback in events:
            events.remove(callback)


def _handler_pairs(handlers):
    for name, callback in (("load_post", loaded), ("save_post", saved),
                           ("depsgraph_update_post", depsgraph_updated),
                           ("undo_post", invalidate_acceptance), ("redo_post", invalidate_acceptance)):
        events = getattr(handlers, name, None)
        if events is not None:
            yield events, callback

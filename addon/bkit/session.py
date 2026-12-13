"""Main-thread state for edits made outside Blender's built-in operators."""

import bpy

from bkit.protocol import CommandError

_edited = False
_reload = None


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
    global _edited, _reload
    _edited = False
    _reload = None


def register():
    handlers = bpy.app.handlers
    for events, callback in ((handlers.load_post, loaded), (handlers.save_post, saved)):
        if callback not in events:
            events.append(handlers.persistent(callback))


def unregister():
    global _reload
    if _reload is not None and bpy.app.timers.is_registered(_reload):
        bpy.app.timers.unregister(_reload)
    _reload = None
    handlers = bpy.app.handlers
    for events, callback in ((handlers.load_post, loaded), (handlers.save_post, saved)):
        if callback in events:
            events.remove(callback)

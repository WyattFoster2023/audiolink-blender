"""AudioLink for Blender: music-reactive texture in the style of AudioLink (llealloo/AudioLink)."""
import bpy
from bpy.app.handlers import persistent

from . import fileplayer, live, texture, ui
from .state import FILE_INFO


def _deferred_init():
    """Load the saved file once Blender is fully up (context is restricted during startup / load)."""
    for sc in bpy.data.scenes:
        p = getattr(sc, "audiolink", None)
        if p is None:
            continue
        live.refresh_sources()
        try:
            p.source = p.source_id or live.default_source()
        except TypeError:
            pass
        if p.mode == 'FILE' and p.filepath and not FILE_INFO["path"]:
            try:
                if bpy.app.background:
                    fileplayer.load_file(p.filepath, sc)
                else:
                    fileplayer.load_file_async(p.filepath, sc)
            except Exception as e:
                print("AudioLink: could not load %r: %s" % (p.filepath, e))
        break
    return None


@persistent
def _on_load_post(*_):
    """A different .blend was opened: drop the previous file's audio, then load this file's."""
    live.stop(restore=False)
    fileplayer.stop_timers()
    fileplayer.unload()
    if not bpy.app.timers.is_registered(_deferred_init):
        bpy.app.timers.register(_deferred_init, first_interval=0.3)


def _remove(lst, fn):
    lst[:] = [f for f in lst if getattr(f, "__name__", "") != fn.__name__]


def register():
    for c in ui.CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.audiolink = bpy.props.PointerProperty(type=ui.AL_Props)
    h = bpy.app.handlers
    for lst, fn in ((h.frame_change_pre, fileplayer.update), (h.render_init, fileplayer.render_begin),
                    (h.render_complete, fileplayer.render_end), (h.render_cancel, fileplayer.render_end),
                    (h.load_post, _on_load_post)):
        _remove(lst, fn)
        lst.append(fn)
    bpy.app.timers.register(_deferred_init, first_interval=0.3)


def unregister():
    live.stop(restore=False)
    fileplayer.stop_timers()
    for fn in (_deferred_init,):
        try:
            if bpy.app.timers.is_registered(fn):
                bpy.app.timers.unregister(fn)
        except Exception:
            pass
    h = bpy.app.handlers
    for lst, fn in ((h.frame_change_pre, fileplayer.update), (h.render_init, fileplayer.render_begin),
                    (h.render_complete, fileplayer.render_end), (h.render_cancel, fileplayer.render_end),
                    (h.load_post, _on_load_post)):
        _remove(lst, fn)
    for c in reversed(ui.CLASSES):
        try:
            bpy.utils.unregister_class(c)
        except Exception:
            pass
    try:
        del bpy.types.Scene.audiolink
    except Exception:
        pass

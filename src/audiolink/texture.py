"""The 128x64 float "AudioLink" image that materials sample."""
import bpy
import numpy as np

from . import dsp
from .config import IMAGE_NAME, TEX_W, TEX_H


def get_image():
    """Fetch (or create) the image by name every time.

    Python references to datablocks go stale on undo / file reload, so never cache the result.
    """
    img = bpy.data.images.get(IMAGE_NAME)
    if img is None:
        img = bpy.data.images.new(IMAGE_NAME, TEX_W, TEX_H, float_buffer=True)
        img.colorspace_settings.name = "Non-Color"
    elif tuple(img.size) != (TEX_W, TEX_H):
        img.scale(TEX_W, TEX_H)
    return img


def nudge(img):
    """Make Eevee / the viewport notice a texture change without the timeline running."""
    img.update()
    try:
        img.update_tag()
    except Exception:
        pass
    try:
        bpy.context.scene.update_tag()
    except Exception:
        pass


def write(st, fps, do_nudge=False):
    px = dsp.pack_texture(st, fps)
    img = get_image()
    img.pixels.foreach_set(px.ravel())
    if do_nudge:
        nudge(img)
    else:
        img.update()


def tag_redraw():
    try:
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type in {'VIEW_3D', 'IMAGE_EDITOR', 'NODE_EDITOR'}:
                    area.tag_redraw()
    except Exception:
        pass

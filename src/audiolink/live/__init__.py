"""Live system-audio capture: backend-agnostic controller (ring buffer, 90 Hz simulation tick)."""
import sys
import time as _time

import bpy
import numpy as np

from .. import dsp, texture
from ..config import SIM_FPS, SR, WIN
from ..state import LIVE

RING = SR * 2
_BACKEND = [None]        # backend instance, or None when unavailable
_REASON = [""]
_PROBED = [False]
SOURCE_ITEMS = [("", "No live backend", "")]


def get_backend():
    """Pick the capture backend for this OS once.  Import problems only disable live mode."""
    if _PROBED[0]:
        return _BACKEND[0]
    be, why = None, ""
    try:
        if sys.platform.startswith("linux"):
            from .pulse import PulseBackend
            be = PulseBackend()
        elif sys.platform == "win32":
            from .wasapi import WasapiBackend
            be = WasapiBackend()
        else:
            why = "Live capture is not supported on this OS yet (use Audio File mode)"
        if be is not None:
            ok, why = be.available()
            if not ok:
                be = None
    except Exception as e:
        be, why = None, "live backend failed to load: %s" % e
    _BACKEND[0], _REASON[0], _PROBED[0] = be, why, True
    return be


def unavailable_reason():
    get_backend()
    return _REASON[0]


def refresh_sources():
    be = get_backend()
    if be is None:
        items = [("", "Unavailable", unavailable_reason())]
    else:
        items = be.list_sources() or [(be.default_source, "Default output", "")]
    SOURCE_ITEMS[:] = items
    return items


def default_source():
    be = get_backend()
    return be.default_source if be else ""


def _push(a):
    """Called from the backend's capture thread."""
    ring = LIVE["ring"]
    if ring is None:
        return
    if len(a) >= RING:
        a = a[-RING:]
    m = len(a)
    with LIVE["lock"]:
        w = LIVE["wpos"]; end = w + m
        if end <= RING:
            ring[w:end] = a
        else:
            c = RING - w; ring[w:] = a[:c]; ring[:m - c] = a[c:]
        LIVE["wpos"] = end % RING
        LIVE["frames"] += m
        LIVE["last_data"] = _time.perf_counter()


def _windows(n):
    """The n newest 90 Hz 'frames' of audio: window i ends (n-1-i)/SIM_FPS seconds before now."""
    hop = SR // SIM_FPS
    with LIVE["lock"]:
        w = LIVE["wpos"]; ring = LIVE["ring"]
        out = []
        for i in range(n):
            e = w - (n - 1 - i) * hop
            buf = ring[(np.arange(e - WIN, e)) % RING]
            out.append((buf[:, 0].copy(), buf[:, 1].copy()))
    return out


def _tick():
    if not LIVE["active"]:
        return None
    be = LIVE["backend"]
    now = _time.perf_counter()
    if now - LIVE["chk"] > 1.0:
        LIVE["chk"] = now
        try:
            err = be.check()
        except Exception as e:
            err = "capture check failed: %s" % e
        if err:
            LIVE["error"] = err
            stop(restore=True)
            return None
    elapsed = min(now - LIVE["last"], 0.25); LIVE["last"] = now
    LIVE["acc"] += elapsed
    n = int(LIVE["acc"] * SIM_FPS)               # emulate Unity's per-frame update at SIM_FPS,
    if n < 1:                                    # however slowly Blender can redraw
        return 1.0 / SIM_FPS
    LIVE["acc"] -= n / SIM_FPS
    n = min(n, 12)
    LIVE["fps"] += (1.0 / max(elapsed, 1e-3) - LIVE["fps"]) * 0.1
    silent = now - LIVE["last_data"] > 0.15      # source went quiet / paused: feed silence
    wins = [(np.zeros(WIN, np.float32),) * 2] * n if silent else _windows(n)
    try:
        for i, (L, R) in enumerate(wins):
            LIVE["k"] += 1
            dsp.step_core(LIVE["st"], 1.0 / SIM_FPS, L, R, now - LIVE["t0"] - (n - 1 - i) / SIM_FPS, LIVE["k"])
        texture.write(LIVE["st"], SIM_FPS, do_nudge=True)
        LIVE["level"] = LIVE["st"]["out"]["vu"][0]
    except Exception as e:
        LIVE["error"] = "analysis error: %r" % (e,)
        print("AudioLink live error:", e)
        stop(restore=True)
        return None
    texture.tag_redraw()
    return 1.0 / SIM_FPS


def _set_file_playback(scene, live):
    try:
        se = scene.sequence_editor
        if se:
            coll = se.strips if hasattr(se, "strips") else se.sequences
            for s in coll:
                if s.name == "AudioLinkSound":
                    s.mute = live
        scene.sync_mode = 'NONE' if live else 'AUDIO_SYNC'
    except Exception as e:
        print("AudioLink: could not toggle file playback:", e)


def start(scene, source):
    be = get_backend()
    if be is None:
        raise RuntimeError(unavailable_reason() or "no live backend")
    stop(restore=False)
    LIVE["error"] = ""
    LIVE.update(ring=np.zeros((RING, 2), np.float32), wpos=0, frames=0, last_data=0.0)
    try:
        be.start(source, _push)
    except Exception as e:
        LIVE["error"] = str(e)
        raise
    now = _time.perf_counter()
    LIVE.update(active=True, backend=be, k=0, error="", source=source, chk=now, acc=0.0,
                st=dsp.make_state(), fps=float(SIM_FPS), level=0.0, t0=now, last=now)
    _set_file_playback(scene, True)
    bpy.app.timers.register(_tick, first_interval=0.0)


def stop(restore=True, scene=None):
    was = LIVE["active"]
    LIVE["active"] = False
    be, LIVE["backend"] = LIVE["backend"], None
    if be is not None:
        try:
            be.stop()
        except Exception:
            pass
    try:
        if bpy.app.timers.is_registered(_tick):
            bpy.app.timers.unregister(_tick)
    except Exception:
        pass
    if was and restore:
        from .. import fileplayer
        sc = scene or bpy.context.scene
        _set_file_playback(sc, False)
        try:
            fileplayer.update(sc)
        except Exception:
            pass

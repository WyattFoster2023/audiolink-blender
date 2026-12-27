"""Offline mode: decode an audio file, follow the timeline, stay deterministic for renders."""
import copy
import math
import os
import shutil
import subprocess
import threading
import time as _time

import bpy
import numpy as np
from bpy.app.handlers import persistent

from . import dsp, texture
from .config import FRAME_START, SIM_FPS, SR, WIN, SNAP_EVERY, DEBUG
from .state import FILE_INFO, LOAD, WARM, LIVE

try:
    import aud
except Exception:           # extremely unusual, but file mode should degrade, not crash
    aud = None

Lp = np.zeros(WIN * 2, np.float32)
Rp = Lp.copy()
ST = dsp.make_state()
SNAPS = {}

FILE_BUDGET = 0.012          # seconds of simulation per UI update while seeking interactively
CATCHUP_BUDGET = 0.030       # per background catch-up tick (redraws are throttled separately)
_cu = dict(last_draw=0.0)
RENDERING = [False]          # set by render handlers: renders must be exact, never time-sliced


# ---------------------------------------------------------------- decoding
def _ffmpeg_decode(path):
    exe = shutil.which("ffmpeg")
    if not exe:
        return None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)       # no console flash on Windows
    p = subprocess.run([exe, "-v", "error", "-nostdin", "-i", path, "-vn", "-f", "f32le",
                        "-ac", "2", "-ar", str(SR), "-"], capture_output=True, timeout=900,
                       creationflags=flags)
    if p.returncode != 0 or not p.stdout:
        return None
    a = np.frombuffer(p.stdout, dtype="<f4")
    a = a[: len(a) // 2 * 2].reshape(-1, 2)
    return a[:, 0].copy(), a[:, 1].copy()


def _aud_decode(path):
    if aud is None:
        raise RuntimeError("Blender's audio module (aud) is unavailable and ffmpeg was not found")
    snd = aud.Sound(path)
    try:
        if snd.specs[0] != SR:
            snd = snd.resample(SR, True)
    except Exception as e:
        print("AudioLink: aud resample failed:", e)
    data = np.asarray(snd.data(), dtype=np.float32)
    if data.ndim == 1:
        data = data[:, None]
    rate = snd.specs[0]
    if rate != SR:   # fallback linear resample
        n = int(len(data) * SR / rate)
        xi = np.linspace(0, len(data) - 1, n)
        data = np.stack([np.interp(xi, np.arange(len(data)), data[:, c])
                         for c in range(data.shape[1])], 1).astype(np.float32)
    return data[:, 0].copy(), (data[:, 1] if data.shape[1] > 1 else data[:, 0]).copy()


def decode_file(path):
    """Any format -> (L, R) float32 at 48 kHz.  ffmpeg when on PATH (own process), else Blender's aud."""
    try:
        r = _ffmpeg_decode(path)
    except Exception as e:
        print("AudioLink: ffmpeg decode failed, falling back to aud:", e)
        r = None
    return r if r is not None else _aud_decode(path)


# ---------------------------------------------------------------- loading
def _sound_strips(scene):
    se = scene.sequence_editor
    if not se:
        return None
    return se.strips if hasattr(se, "strips") else se.sequences


def apply_loaded(path, L, R, scene):
    """Main-thread part of loading: install the audio, add the sequencer strip, reset caches."""
    global Lp, Rp, ST
    pad = np.zeros(WIN, np.float32)
    Lp = np.concatenate([pad, L, pad]); Rp = np.concatenate([pad, R, pad])
    if not scene.sequence_editor:
        scene.sequence_editor_create()
    coll = _sound_strips(scene)
    for s in list(coll):
        if s.name == "AudioLinkSound":
            coll.remove(s)
    strip = coll.new_sound("AudioLinkSound", path, channel=1, frame_start=FRAME_START)
    strip.mute = bool(LIVE["active"])
    scene.sync_mode = 'NONE' if LIVE["active"] else 'AUDIO_SYNC'
    ST = dsp.make_state(); SNAPS.clear()
    WARM.update(st=dsp.make_state(), done=bool(bpy.app.background))
    FILE_INFO.update(path=path, seconds=len(L) / SR, error="", catchup=0.0)
    if not bpy.app.background and not bpy.app.timers.is_registered(_warm_tick):
        bpy.app.timers.register(_warm_tick, first_interval=0.5)
    print("AudioLink: loaded %s (%.1fs)" % (os.path.basename(path), len(L) / SR))


def unload():
    """Forget the loaded audio (new .blend opened)."""
    global Lp, Rp, ST
    Lp = np.zeros(WIN * 2, np.float32); Rp = Lp.copy()
    ST = dsp.make_state(); SNAPS.clear()
    WARM.update(st=None, done=True)
    FILE_INFO.update(path="", seconds=0.0, error="", catchup=0.0)


def load_file(path, scene=None):
    """Synchronous load (background mode / scripts)."""
    scene = scene or bpy.context.scene
    path = bpy.path.abspath(path)
    if not os.path.isfile(path):
        FILE_INFO.update(path=path, seconds=0.0, error="File not found")
        raise FileNotFoundError(path)
    L, R = decode_file(path)
    apply_loaded(path, L, R, scene)


def load_file_async(path, scene):
    """Decode in a worker thread, install when finished: no UI freeze."""
    path = bpy.path.abspath(path)
    if not os.path.isfile(path):
        FILE_INFO.update(error="File not found: " + os.path.basename(path))
        raise FileNotFoundError(path)
    if LOAD["busy"]:
        raise RuntimeError("a file is already loading")
    LOAD.update(busy=True, result=None, error=None, scene=scene.name)
    FILE_INFO["error"] = ""

    def work():
        try:
            L, R = decode_file(path)
            LOAD["result"] = (path, L, R)
        except Exception as e:
            LOAD["error"] = str(e) or repr(e)
    threading.Thread(target=work, daemon=True).start()
    bpy.app.timers.register(_poll_load, first_interval=0.1)


def _poll_load():
    if LOAD["result"] is None and LOAD["error"] is None:
        texture.tag_redraw()
        return 0.15
    LOAD["busy"] = False
    if LOAD["error"]:
        FILE_INFO["error"] = "Load failed: " + LOAD["error"][:50]
        texture.tag_redraw()
        return None
    path, L, R = LOAD["result"]; LOAD["result"] = None
    sc = bpy.data.scenes.get(LOAD["scene"]) or bpy.context.scene
    try:
        apply_loaded(path, L, R, sc)
        update(sc)
    except Exception as e:
        FILE_INFO["error"] = "Load failed: %s" % e
        print("AudioLink load error:", e)
    texture.tag_redraw()
    return None


def _warm_tick():
    """Idle-time pre-simulation of the whole track so later seeks are near-instant."""
    w = WARM
    if w["st"] is None or w["done"]:
        return None
    if LIVE["active"] or LOAD["busy"] or bpy.app.timers.is_registered(_catchup_tick):
        return 0.3
    st = w["st"]
    kend = int(len(Lp) / SR * SIM_FPS) - 1
    t0 = _time.perf_counter()
    while st["k"] < kend and _time.perf_counter() - t0 < 0.006:
        _step(st, st["k"] + 1)
        if st["k"] % SNAP_EVERY == 0 and st["k"] not in SNAPS:
            SNAPS[st["k"]] = copy.deepcopy(st)
    if st["k"] >= kend:
        w["done"] = True
        return None
    return 0.03


# ---------------------------------------------------------------- simulation
def _step(st, k):
    """Offline step: the audio window comes from the loaded file at simulated time k/SIM_FPS."""
    dt = 1.0 / SIM_FPS
    e = min(max(int(k * dt * SR), 0), len(Lp) - WIN)
    dsp.step_core(st, dt, Lp[e:e + WIN], Rp[e:e + WIN], k * dt, k)


def advance_to(k, budget=None):
    """Bring the offline state to simulated frame k.  With a budget it may return False (not there yet)."""
    global ST
    cur = ST['k']
    cand = [s for s in SNAPS if s <= k]
    best = max(cand) if cand else -1
    if k < cur or best > cur:                    # go back, or jump forward to a cached snapshot
        ST = copy.deepcopy(SNAPS[best]) if cand else dsp.make_state()
    t0 = _time.perf_counter()
    while ST['k'] < k:
        _step(ST, ST['k'] + 1)
        if ST['k'] % SNAP_EVERY == 0 and ST['k'] not in SNAPS:
            SNAPS[ST['k']] = copy.deepcopy(ST)
        if budget is not None and ST['k'] < k and _time.perf_counter() - t0 > budget:
            return False
    return True


def _target(scene):
    fps = scene.render.fps / scene.render.fps_base
    return int(math.floor((scene.frame_current - FRAME_START) / fps * SIM_FPS + 1e-6))


def _catchup_tick():
    sc = bpy.context.scene
    if LIVE["active"]:
        return None
    k = _target(sc)
    if k < 0:
        return None
    done = advance_to(k, CATCHUP_BUDGET)
    FILE_INFO["catchup"] = 0.0 if done else ST['k'] / max(k, 1)
    now = _time.perf_counter()
    if done or now - _cu["last_draw"] > 0.5:       # redrawing the viewport is the expensive part
        _cu["last_draw"] = now
        texture.write(ST, SIM_FPS, do_nudge=True)
        texture.tag_redraw()
    return None if done else 0.0


@persistent
def update(scene, *_):
    """frame_change_pre handler: follow the timeline.  Does nothing while live capture runs."""
    global ST
    if LIVE["active"] or not FILE_INFO["path"]:
        return
    k = _target(scene)
    if k < 0:
        ST = dsp.make_state()
        texture.write(ST, SIM_FPS)
        return
    exact = bpy.app.background or RENDERING[0]
    done = advance_to(k, None if exact else FILE_BUDGET)
    texture.write(ST, SIM_FPS)
    if not done:
        FILE_INFO["catchup"] = ST['k'] / max(k, 1)
        if not bpy.app.timers.is_registered(_catchup_tick):
            bpy.app.timers.register(_catchup_tick, first_interval=0.0)
    else:
        FILE_INFO["catchup"] = 0.0
    if DEBUG and scene.frame_current % 24 == 0 and ST['out'] is not None:
        print("f%d bands=%s rms=%.3f ag=%.3f" % (scene.frame_current,
              np.round(ST['hist'][:, 0], 3), ST['out']['vu'][0], ST['ag'][0]))


@persistent
def render_begin(*a):
    RENDERING[0] = True


@persistent
def render_end(*a):
    RENDERING[0] = False


def stop_timers():
    for fn in (_poll_load, _warm_tick, _catchup_tick):
        try:
            if bpy.app.timers.is_registered(fn):
                bpy.app.timers.unregister(fn)
        except Exception:
            pass

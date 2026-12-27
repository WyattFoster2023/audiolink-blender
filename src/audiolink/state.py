"""Shared runtime state.  Plain dicts so every module sees the same objects."""
import threading

from .config import SIM_FPS

# Offline (file) mode
FILE_INFO = {"path": "", "seconds": 0.0, "error": "", "catchup": 0.0}
LOAD = dict(busy=False, result=None, error=None, scene="")
WARM = dict(st=None, done=True)

# Live mode (backend-agnostic)
LIVE = dict(active=False, backend=None, ring=None, wpos=0, frames=0, last_data=0.0,
            lock=threading.Lock(), last=0.0, t0=0.0, fps=float(SIM_FPS), st=None, k=0,
            error="", source="", level=0.0, chk=0.0, acc=0.0)

"""Linux: PipeWire / PulseAudio capture through the `parec` and `pactl` command-line tools."""
import json
import os
import shutil
import subprocess
import threading
import time

import numpy as np

from .base import Backend
from ..config import SR

DEFAULT_MONITOR = "@DEFAULT_MONITOR@"


def _pactl_json(*args):
    out = subprocess.run(["pactl", "--format=json", *args], capture_output=True, text=True, timeout=4).stdout
    return json.loads(out)


class PulseBackend(Backend):
    name = "pulse"
    label = "PipeWire / PulseAudio"
    default_source = DEFAULT_MONITOR

    def __init__(self):
        self.proc = None
        self.thread = None
        self.source = ""

    def available(self):
        if not (shutil.which("parec") and shutil.which("pactl")):
            return False, "needs 'parec' and 'pactl' (pipewire-pulse / pulseaudio-utils)"
        return True, ""

    def list_sources(self):
        items = [(DEFAULT_MONITOR, "Default output (monitor)", "Whatever your default speakers play")]
        try:
            for si in _pactl_json("list", "sink-inputs"):
                pr = si.get("properties", {})
                name = pr.get("application.name") or pr.get("media.name") or "stream"
                media = pr.get("media.name", "")
                label = "App: %s%s" % (name, (" - " + media) if media and media != name else "")
                items.append(("stream:%d" % si["index"], label[:60], "Capture only this app's audio"))
            srcs = _pactl_json("list", "sources")
            for s in srcs:
                if s["name"].endswith(".monitor"):
                    items.append((s["name"], "Monitor: " + s.get("description", s["name"]), s["name"]))
            for s in srcs:
                if not s["name"].endswith(".monitor"):
                    items.append((s["name"], "Input: " + s.get("description", s["name"]), s["name"]))
        except Exception as e:
            print("AudioLink: could not list sources:", e)
        return items

    def start(self, source, push):
        self.stop()
        cmd = ["parec", "--format=float32le", "--rate=%d" % SR, "--channels=2", "--latency-msec=20"]
        if source.startswith("stream:"):
            cmd.append("--monitor-stream=" + source.split(":", 1)[1])
        else:
            cmd.append("--device=" + source)
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        time.sleep(0.25)
        if proc.poll() is not None:
            raise RuntimeError(proc.stderr.read().decode(errors="replace").strip() or "parec exited")
        self.proc, self.source, self._chk = proc, source, time.perf_counter()
        self.thread = threading.Thread(target=self._reader, args=(proc, push), daemon=True)
        self.thread.start()

    def _reader(self, proc, push):
        fd = proc.stdout.fileno(); rem = b""
        while self.proc is proc:
            try:
                data = os.read(fd, 16384)
            except OSError:
                break
            if not data:
                break
            data = rem + data
            n = (len(data) // 8) * 8
            rem = data[n:]
            if n:
                push(np.frombuffer(data[:n], dtype="<f4").reshape(-1, 2))

    def stop(self):
        proc, self.proc = self.proc, None
        if proc is not None:
            try:
                proc.terminate(); proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def check(self):
        if self.proc is None or self.proc.poll() is not None:
            return "capture process ended"
        now = time.perf_counter()
        if self.source.startswith("stream:") and now - self._chk > 1.0:    # per-app: watch the stream
            self._chk = now
            try:
                idx = self.source.split(":", 1)[1]
                out = subprocess.run(["pactl", "list", "short", "sink-inputs"], capture_output=True,
                                     text=True, timeout=1).stdout
                if idx not in [ln.split("\t")[0] for ln in out.splitlines() if ln.strip()]:
                    return "App stream ended - refresh sources and pick it again"
            except Exception:
                pass
        return None

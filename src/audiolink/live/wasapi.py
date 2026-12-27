"""Windows: WASAPI loopback capture (whatever the selected output device is playing).

Needs the small `PyAudioWPatch` wheel, which the Windows build of the extension bundles.  If the
import fails the backend just reports itself unavailable; file mode is unaffected.
"""
import numpy as np

from .base import Backend
from ..config import SR

DEFAULT = "loopback:default"


class _Resampler:
    """Streaming linear resampler to 48 kHz (only used when the device runs at another rate)."""

    def __init__(self, rate):
        self.step = rate / float(SR)     # input samples per output sample
        self.pos = 0.0
        self.prev = None

    def __call__(self, a):
        if self.prev is not None:
            a = np.concatenate([self.prev, a])
        n = int((len(a) - 1 - self.pos) / self.step) + 1
        if n <= 0:
            self.prev = a
            return np.zeros((0, 2), np.float32)
        x = self.pos + np.arange(n) * self.step
        i = np.minimum(x.astype(np.int64), len(a) - 2)
        f = (x - i).astype(np.float32)[:, None]
        out = a[i] * (1 - f) + a[i + 1] * f
        used = int(x[-1] + self.step)
        self.pos = x[-1] + self.step - used
        self.prev = a[used:]
        return out.astype(np.float32)


class WasapiBackend(Backend):
    name = "wasapi"
    label = "Windows WASAPI loopback"
    default_source = DEFAULT

    def __init__(self):
        self.pa = None
        self.stream = None

    def _import(self):
        import pyaudiowpatch as pyaudio     # noqa: lazy on purpose
        return pyaudio

    def available(self):
        try:
            self._import()
        except Exception as e:
            return False, "PyAudioWPatch is not installed (%s)" % e
        return True, ""

    def _loopbacks(self, pa):
        try:
            return list(pa.get_loopback_device_info_generator())
        except Exception:
            return []

    def list_sources(self):
        items = [(DEFAULT, "Default output (loopback)", "Whatever your default speakers play")]
        pa = None
        try:
            pa = self._import().PyAudio()
            for d in self._loopbacks(pa):
                items.append(("loopback:%d" % d["index"], "Loopback: " + d["name"][:55], d["name"]))
        except Exception as e:
            print("AudioLink: could not list WASAPI devices:", e)
        finally:
            if pa is not None:
                try:
                    pa.terminate()
                except Exception:
                    pass
        return items

    def _pick(self, pa, pyaudio, source):
        if source.startswith("loopback:") and source != DEFAULT:
            return pa.get_device_info_by_index(int(source.split(":", 1)[1]))
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        spk = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
        if not spk.get("isLoopbackDevice"):
            for lb in self._loopbacks(pa):
                if spk["name"] in lb["name"]:
                    return lb
            raise RuntimeError("no loopback device found for '%s'" % spk["name"])
        return spk

    def start(self, source, push):
        self.stop()
        try:
            pyaudio = self._import()
        except Exception as e:
            raise RuntimeError("PyAudioWPatch missing: %s" % e)
        pa = pyaudio.PyAudio()
        try:
            dev = self._pick(pa, pyaudio, source)
            ch = max(1, min(int(dev["maxInputChannels"]), 8))
            rate = int(dev["defaultSampleRate"])
            rs = _Resampler(rate) if rate != SR else None

            def cb(in_data, frames, t, status):
                a = np.frombuffer(in_data, dtype=np.float32)
                a = a[: len(a) // ch * ch].reshape(-1, ch)
                a = np.repeat(a, 2, axis=1) if ch == 1 else a[:, :2]
                a = np.ascontiguousarray(a, dtype=np.float32)
                push(rs(a) if rs else a)
                return (None, pyaudio.paContinue)

            self.stream = pa.open(format=pyaudio.paFloat32, channels=ch, rate=rate, input=True,
                                  input_device_index=dev["index"],
                                  frames_per_buffer=max(256, rate // 100), stream_callback=cb)
            self.pa = pa
        except Exception as e:
            try:
                pa.terminate()
            except Exception:
                pass
            raise RuntimeError(str(e) or repr(e))

    def stop(self):
        s, self.stream = self.stream, None
        pa, self.pa = self.pa, None
        try:
            if s is not None:
                s.stop_stream(); s.close()
        except Exception:
            pass
        try:
            if pa is not None:
                pa.terminate()
        except Exception:
            pass

    def check(self):
        try:
            if self.stream is not None and not self.stream.is_active():
                return "capture stream ended (device removed?)"
        except Exception:
            return "capture stream ended"
        return None

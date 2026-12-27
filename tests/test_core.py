"""Tests that run without Blender:  python -m unittest discover -s tests"""
import importlib
import os
import sys
import types
import unittest

import numpy as np

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "audiolink")


def _load(name):
    """Import audiolink.<name> without executing audiolink/__init__ (which needs bpy)."""
    if "audiolink" not in sys.modules:
        pkg = types.ModuleType("audiolink"); pkg.__path__ = [SRC]
        sys.modules["audiolink"] = pkg
    if name.startswith("live.") and "audiolink.live" not in sys.modules:   # skip live/__init__ (needs bpy)
        sub = types.ModuleType("audiolink.live"); sub.__path__ = [os.path.join(SRC, "live")]
        sys.modules["audiolink.live"] = sub
    return importlib.import_module("audiolink." + name)


dsp = _load("dsp")
SR, WIN = dsp.SR, dsp.WIN


def sine(freq, n, amp=0.5):
    t = np.arange(n) / SR
    s = (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    return s, s.copy()


class DspTests(unittest.TestCase):
    def run_frames(self, L, R, frames=90):
        st = dsp.make_state()
        for k in range(frames):
            e = k * (SR // 90)
            dsp.step_core(st, 1 / 90, L[e:e + WIN], R[e:e + WIN], k / 90, k)
        return st

    def test_silence_is_zero_and_finite(self):
        z = np.zeros(SR * 2, np.float32)
        px = dsp.pack_texture(self.run_frames(z, z), 90)
        self.assertTrue(np.isfinite(px).all())
        self.assertEqual(px[0:4, :, 0].max(), 0.0)

    def test_bass_tone_lights_bass_band_only(self):
        L, R = sine(60, SR * 2)
        px = dsp.pack_texture(self.run_frames(L, R), 90)
        bands = px[0:4, 0, 0]
        self.assertGreater(bands[0], 0.5)
        self.assertLess(bands[3], 0.05)

    def test_treble_tone_lights_treble_band(self):
        L, R = sine(8000, SR * 2)
        px = dsp.pack_texture(self.run_frames(L, R), 90)
        self.assertGreater(px[3, 0, 0], 0.5)

    def test_deterministic(self):
        L, R = sine(440, SR * 2)
        a = dsp.pack_texture(self.run_frames(L, R), 90)
        b = dsp.pack_texture(self.run_frames(L, R), 90)
        self.assertTrue(np.array_equal(a, b))

    def test_texture_shape_and_version_pixel(self):
        px = dsp.pack_texture(dsp.make_state(), 90)
        self.assertEqual(px.shape, (64, 128, 4))
        self.assertAlmostEqual(float(px[22, 0, 0]), 3.02, places=5)


class LiveBackendTests(unittest.TestCase):
    def test_resampler_44k1_to_48k(self):
        wasapi = _load("live.wasapi")
        rs = wasapi._Resampler(44100)
        n_in = 0; n_out = 0
        for _ in range(100):
            blk = np.random.rand(441, 2).astype(np.float32)
            n_in += len(blk); n_out += len(rs(blk))
        self.assertAlmostEqual(n_out / n_in, 48000 / 44100, delta=0.01)

    def test_wasapi_unavailable_without_wheel_does_not_raise(self):
        wasapi = _load("live.wasapi")
        sys.modules.pop("pyaudiowpatch", None)
        be = wasapi.WasapiBackend()
        ok, why = be.available()
        self.assertFalse(ok); self.assertIn("PyAudioWPatch", why)
        self.assertEqual(be.list_sources()[0][0], wasapi.DEFAULT)   # still returns the default entry
        with self.assertRaises(RuntimeError):
            be.start(wasapi.DEFAULT, lambda a: None)

    def test_wasapi_with_fake_pyaudio(self):
        wasapi = _load("live.wasapi")
        got = []

        class Stream:
            def __init__(s, cb): s.cb = cb; s.active = True
            def is_active(s): return s.active
            def stop_stream(s): s.active = False
            def close(s): pass

        class PA:
            def get_host_api_info_by_type(s, t): return {"defaultOutputDevice": 3}
            def get_device_info_by_index(s, i):
                return {"index": i, "name": "Speakers", "isLoopbackDevice": False}
            def get_loopback_device_info_generator(s):
                yield {"index": 7, "name": "Speakers [Loopback]", "isLoopbackDevice": True,
                       "maxInputChannels": 2, "defaultSampleRate": 44100.0}
            def open(s, **kw):
                self.stream = Stream(kw["stream_callback"]); self.kw = kw; return self.stream
            def terminate(s): pass

        fake = types.ModuleType("pyaudiowpatch")
        fake.PyAudio = PA; fake.paWASAPI = 13; fake.paFloat32 = 1; fake.paContinue = 0
        sys.modules["pyaudiowpatch"] = fake
        try:
            be = wasapi.WasapiBackend()
            self.assertTrue(be.available()[0])
            be.start(wasapi.DEFAULT, got.append)
            self.assertEqual(self.kw["input_device_index"], 7)
            blk = np.random.rand(441, 2).astype(np.float32)
            self.stream.cb(blk.tobytes(), 441, None, 0)
            self.assertTrue(len(got) == 1 and got[0].shape[1] == 2 and len(got[0]) > 400)
            self.assertIsNone(be.check())
            be.stop()
        finally:
            sys.modules.pop("pyaudiowpatch", None)


if __name__ == "__main__":
    unittest.main()

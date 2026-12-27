"""Tunables for the AudioLink emulation.

These mirror the values AudioLink.cs pushes into the shader material at Start (they override the
shader's Properties defaults), plus the shader's own constants.  Edit them here if you want
different behaviour; everything else reads them at call time.
"""
import time as _time

FRAME_START = 1             # timeline frame where the sound strip starts
SIM_FPS = 90                # emulated "Unity frame rate" (AudioLink smoothing is per-frame)
DEBUG = False               # print a status line every 24 frames (offline mode)

GAIN, BASS, TREBLE = 1.0, 1.0, 1.0
FADE_LENGTH, FADE_EXP_FALLOFF = 0.25, 0.75
X0, X1, X2, X3 = 0.0, 0.25, 0.5, 0.75
THRESH = (0.45, 0.45, 0.45, 0.45)
AUTOGAIN, AUTOGAIN_DERATE = True, 0.1
SOURCE_VOLUME = 1.0

# shader constants
LOG_ATT, CONTRAST_SLOPE, CONTRAST_OFFSET = 0.68, 0.63, 0.62
WAVE_CLAMP = 2.0
HIST_RATE = 90.0            # AUDIOLINK_4BAND_TARGET_RATE
THEME_MODE = 0              # 0 = ColorChord colors, 1 = custom, 2 = persistent ColorChord colors
CUSTOM_THEME = ((1, 1, 0, 1), (0, 0, 1, 1), (1, 0, 0, 1), (0, 1, 0, 1))

# Wall-clock base for the time pixels (approximate, see README "Fidelity")
UNIX0 = _time.time()
_lt = _time.localtime(UNIX0)
TOD0 = _lt.tm_hour * 3600 + _lt.tm_min * 60 + _lt.tm_sec

# Analysis geometry (do not change: the texture layout depends on it)
SR, WIN, SAMPHIST = 48000, 4092, 3069
NB, HALF = 240, 1534
SNAP_EVERY = SIM_FPS * 2

IMAGE_NAME = "AudioLink"
TEX_W, TEX_H = 128, 64

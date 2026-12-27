# AudioLink for Blender

Music-reactive shaders in Blender, using the same data layout as
[AudioLink](https://github.com/llealloo/AudioLink). A numpy port of its shader passes writes a 128×64 float
image named `AudioLink`; materials sample fixed pixels from it (bass, treble, DFT, waveform, ColorChord, ...).

[![AudioLink for Blender demo](docs/demo.gif)](https://wyattfoster2023.github.io/audiolink-blender/demo.mp4)

- **Audio File mode:** deterministic, follows the timeline, exact in renders.
- **Live Capture mode:** analyses system audio in real time.
- Blender 4.2+ on Linux and Windows.

## Install

Preferences → Get Extensions → Repositories → **+** → Add Remote Repository:

```
https://wyattfoster2023.github.io/audiolink-blender/index.json
```

Then install **AudioLink** from the list. Or download the zip from [Releases](../../releases) and use
*Install from Disk*. The panel is in the 3D Viewport sidebar (`N`) → **AudioLink**.

## Use

1. **Audio File:** choose a file (wav, mp3, flac, ogg, ...) and press *Load*. It is added to the sequencer
   so playback and renders stay in sync.
2. **Live Capture:** pick a source and press *Start Live*. File audio is muted while live is on.
3. In a material, sample the `AudioLink` image (Closest, Non-Color, Extend), or use
   **Create 'AudioLink Sample' Node Group** and set **Column** (0-127) and **Row** (0-63).
   Example: bass = column 0, row 0.

### Platforms

| | File mode | Live mode |
|---|---|---|
| Linux | yes | PipeWire / PulseAudio via `parec` + `pactl`: default output, a single app, any monitor or input |
| Windows | yes | WASAPI loopback (bundled `PyAudioWPatch`). Experimental, not yet tested on real hardware |
| macOS | yes | not supported (needs a virtual device such as BlackHole) |

If a live backend can't load, the panel says why and file mode keeps working. `ffmpeg` on `PATH` speeds up
decoding; otherwise Blender's built-in decoder is used.

## Pixel map

Row 0 is the bottom; sample at `((x+0.5)/128, (y+0.5)/64)`.

| Rows | Content |
|---|---|
| 0-3 | 4-band (bass, low-mid, high-mid, treble), 128 columns of history |
| 4-5 | DFT, 240 bins (R mag, G EQ'd, B filtered, A phase) |
| 6-21 | Waveform (R 24k mono, G 48k mono, B 12k mono, A 24k side) |
| 22 | General: version/fps, time, RMS/peak L/R, markers, autogain; ColorChord internals and colors (cols 12+) |
| 23 | Theme colors, clocks, unix time, persistent ColorChord colors |
| 24-26 | ColorChord strip and lights |
| 27 | Autocorrelator |
| 28-31 | Filtered AudioLink (cols 0-15), chronotensity (16-23), filtered VU (24-27), beat detector (29) |

## Fidelity

Behaviour-compatible, not bit-exact. Known gaps: exact encoding of the time pixels; same-frame vs
previous-frame pass reads; Unity's audio buffer sample order; ColorChord `CCCOLORS` ids 10-11 (left 0);
media/player pixels and global strings. The simulation emulates a fixed 90 Hz frame rate (`SIM_FPS`).
Captures from a real Unity/VRChat session for comparison are welcome.

Tunables (gain, fade, band edges, thresholds, theme) are in [`config.py`](src/audiolink/config.py).

## Development

```
python -m unittest discover -s tests    # no Blender needed
python tools/build.py                   # dist/audiolink-<version>.zip (needs Blender on PATH or BLENDER=...)
```

Release: `python tools/bump_version.py 0.2.0`, commit, `git tag v0.2.0`, `git push --follow-tags`.

## License

MIT. Reimplements AudioLink's algorithms (MIT, © llealloo and contributors); contains none of its code or assets.
Author: [wyattfoster.com](https://wyattfoster.com)

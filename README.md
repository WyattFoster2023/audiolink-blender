# AudioLink for Blender

Music-reactive shaders in Blender, driven by the same data layout as
[AudioLink](https://github.com/llealloo/AudioLink) (the system behind Poiyomi's audio-reactive features).
A numpy re-implementation of AudioLink's shader passes writes a **128×64 float image** called `AudioLink`;
your materials sample fixed pixels from it (bass, treble, DFT, waveform, ColorChord, ...).

![AudioLink for Blender demo (12 s loop)](docs/demo.gif)

*An audio file driving materials in Blender; the grid on the left is the live 128×64 AudioLink texture.
Download the full 46 s render: [720p (7 MB)](https://github.com/WyattFoster2023/audiolink-blender/raw/main/docs/demo.mp4)
or [1080p (35 MB)](https://github.com/WyattFoster2023/audiolink-blender/releases/download/v0.1.0/audiolink-demo-1080p.mp4).*

* **Audio File mode**: deterministic, follows the timeline, exact in F12 / animation renders.
* **Live Capture mode**: analyses system audio in real time (Spotify, a browser, a game, ...).
* Runs on Blender 4.2+ (tested on 5.3) on Linux and Windows. File mode needs nothing else.

## Install

**Recommended (gets updates inside Blender):**

1. Blender → Edit → Preferences → **Get Extensions** → *Repositories* (top-right ⌄ menu) → **+** → *Add Remote Repository*.
2. URL: `https://wyattfoster2023.github.io/audiolink-blender/index.json` (check for updates on, then OK).
3. Search for **AudioLink** in the extensions list and click *Install*. New releases show up as an *Update* button there.

**Manual:** download `audiolink-<version>.zip` from [Releases](../../releases) → Preferences → Get Extensions → ⌄ menu → **Install from Disk…**.

Then in the 3D Viewport press `N` → **AudioLink** tab. Build from source with `python tools/build.py`
(needs Blender on `PATH` or `BLENDER=...`; output in `dist/`).

## Use

1. **Audio File**: choose a file (wav/mp3/flac/ogg/...) and press *Load*. A sound strip is added to the
   sequencer, so playback is in sync and rendering is exact. The first seek far from the start catches up in
   the background; idle time pre-caches the track so later seeks are instant.
2. **Live Capture**: pick a source and press *Start Live*. No need to press play. File audio is muted while
   live is on and restored when you stop.
3. In a material, sample the image `AudioLink` (Closest interpolation, Non-Color, Extend), or press
   **Create 'AudioLink Sample' Node Group** and add it from *Add → Group*: set **Column** (0-127) and
   **Row** (0-63) and read its Color/Value. Example: bass = column 0, row 0.

### Platform notes

| | File mode | Live mode |
|---|---|---|
| Linux | yes | PipeWire / PulseAudio via `parec` + `pactl` (default output, a single app's stream, any monitor or input) |
| Windows | yes | WASAPI loopback of the default or a chosen output device (bundled `PyAudioWPatch` wheel). **Experimental**: written against the library's documented API but not yet tested on real hardware, please report issues. |
| macOS | yes | not supported yet (loopback needs a virtual device such as BlackHole) |

The live backends are isolated: if one cannot load, the panel says why and file mode keeps working.
`ffmpeg` on `PATH` makes file decoding faster and more format-tolerant; without it Blender's built-in decoder is used.

## Pixel map (row 0 = bottom, sample at `((x+0.5)/128, (y+0.5)/64)`)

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

The goal is behaviour-compatible output, not bit-exact. Known approximations: the time pixels' exact encoding;
whether a pass reads same-frame or previous-frame data; sample ordering in Unity's audio buffer; ColorChord
`CCCOLORS` ids 10-11 (undefined in the original, left 0); media/player pixels and global strings are not
ported. Smoothing in AudioLink is per-frame, so the simulation emulates a fixed 90 Hz Unity frame rate
(`SIM_FPS` in `config.py`). Real AudioLink captures from a Unity/VRChat session for comparison are welcome.

Tunables (gain, fade, band edges, thresholds, theme) live in [`src/audiolink/config.py`](src/audiolink/config.py).

## Layout

```
src/audiolink/      the extension (dsp.py is pure numpy; texture/fileplayer/live/ui use bpy)
  live/             capture backends: pulse.py (Linux), wasapi.py (Windows), controller in __init__.py
tests/              python -m unittest discover -s tests   (no Blender needed)
tools/build.py      builds dist/audiolink-<version>.zip
```

## Releasing (maintainers)

```
python tools/bump_version.py 0.2.0     # manifest + CHANGELOG
git commit -am "Release 0.2.0" && git tag v0.2.0 && git push --follow-tags
```

The `Release` workflow tests, builds, attaches the zip to a GitHub Release and publishes it to the
`gh-pages` branch together with the `index.json` that Blender's update channel reads.

## Links

Author: [wyattfoster.com](https://wyattfoster.com)

## License

MIT. Reimplements AudioLink's algorithms (MIT, © llealloo and contributors); contains none of its code or assets.

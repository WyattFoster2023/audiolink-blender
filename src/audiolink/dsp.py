"""AudioLink analysis core: a numpy port of the llealloo/AudioLink shader passes.

No Blender imports here, so it can be unit-tested outside Blender.  `step_core` advances the
simulated Unity per-frame state by one frame; `pack_texture` lays that state out as the 128x64
RGBA float texture (row 0 = bottom, same pixel map as AudioLink).
"""
import math
import colorsys

import numpy as np

from .config import *  # noqa: F401,F403  (tunables)

# ====================== DFT matrices (Pass1AudioDFT) ======================
LUT = np.zeros(NB, np.float32)
LUT[52:58] = [0.001,0.002,0.003,0.004,0.005,0.006]
LUT[58:212] = [
 0.008,0.01,0.012,0.014,0.017,0.02,0.022,0.025,0.029,0.032,0.036,
 0.04,0.044,0.048,0.053,0.057,0.062,0.067,0.072,0.078,0.083,0.089,
 0.095,0.101,0.107,0.114,0.121,0.128,0.135,0.142,0.149,0.157,0.164,
 0.172,0.18,0.188,0.196,0.205,0.213,0.222,0.23,0.239,0.248,0.257,
 0.266,0.276,0.285,0.294,0.304,0.313,0.323,0.333,0.342,0.352,0.362,
 0.372,0.381,0.391,0.401,0.411,0.421,0.431,0.441,0.451,0.46,0.47,
 0.48,0.49,0.499,0.509,0.519,0.528,0.538,0.547,0.556,0.565,0.575,
 0.584,0.593,0.601,0.61,0.619,0.627,0.636,0.644,0.652,0.66,0.668,
 0.676,0.684,0.691,0.699,0.706,0.713,0.72,0.727,0.734,0.741,0.747,
 0.754,0.76,0.766,0.772,0.778,0.784,0.79,0.795,0.801,0.806,0.811,
 0.816,0.821,0.826,0.831,0.835,0.84,0.844,0.848,0.853,0.857,0.861,
 0.864,0.868,0.872,0.875,0.879,0.882,0.885,0.888,0.891,0.894,0.897,
 0.899,0.902,0.904,0.906,0.909,0.911,0.913,0.914,0.916,0.918,0.919,
 0.921,0.922,0.924,0.925,0.926,0.927,0.928,0.928,0.929,0.929,0.93]
LUT[212:240] = [0.93,0.93,0.931,0.931,0.93,0.93,0.93,0.93,0.929,0.929,0.928,0.927,
                0.926,0.925,0.924,0.923,0.922,0.92,0.919,0.917,0.915,0.913,0.911,
                0.909,0.907,0.905,0.903,0.9]

_idx = np.arange(HALF, dtype=np.float64)
MS = np.zeros((NB, HALF), np.float32)
MC = np.zeros((NB, HALF), np.float32)
for _n in range(NB):
    _f = 13.75 * 2.0 ** (_n / 24.0)
    _dphi = 2 * math.pi * _f / 24000.0
    _hw = 96000.0 / _f
    _w = np.maximum(0.0, _hw - np.abs(_idx - (HALF - _hw)))
    _ph = _dphi * (_idx - HALF)
    _tot = _w.sum()
    MS[_n] = (_w * np.sin(_ph) / _tot)
    MC[_n] = (_w * np.cos(_ph) / _tot)
BIN_FRAC = (np.arange(NB) / NB).astype(np.float32)
EQ = (1 - BIN_FRAC) * BASS + BIN_FRAC * TREBLE
TREBLE_MUL = LUT * 5.0 + 1.0
EDGES = [int(0.123 * 240 + (240 - 0.123 * 240) * x) for x in (X0, X1, X2, X3)] + [240]
_TC = math.tan(1.57 * CONTRAST_SLOPE)
_sat = lambda v: min(max(v, 0.0), 1.0)

# Pass7 autocorrelator: R_x = sum B^2 cos(w x 15), G_x = sum B^2 * (4 if i%4<2) * cos(w x 15 + 0.32 i), i<120
_ii = np.arange(120); _xx = np.arange(128)[:, None]
_wi = 2 * math.pi * 13.75 * 2.0 ** (_ii / 24.0) / 48000.0
AC_R = np.cos(_wi * _xx * 15.0).astype(np.float32)
AC_G = (np.cos(_wi * _xx * 15.0 + 0.32 * _ii) * np.where((_ii % 4) < 2, 4.0, 0.0)).astype(np.float32)

def nwrap(a, b):
    d = (b - a) % 24.0
    return d - 24.0 if d > 12.0 else d

def cc_rgb(binv, I, root=0.0):
    note = (4.0 - binv * 0.5 + root) % 12.0
    if note < 4.0:   hue = note / 24.0
    elif note < 8.0: hue = (note - 2.0) / 12.0
    else:            hue = (note - 4.0) / 8.0
    val = min(max(I - 0.1, 0.0), 1.0)
    return colorsys.hsv_to_rgb(hue % 1.0, 1.0, val)

def cc_pass(st, dt, B, peak_l):
    """ColorChord note tracking (CCINTERNAL), CCCOLORS and CCLIGHTS state."""
    vu = peak_l * GAIN
    nmin = 0.1 * vu
    notes = st['cc_notes'].copy(); notes[:, 1] = 0.0
    nb = st['cc_notesB'].copy(); sb = st['cc_sumB'].copy()
    last = float(B[24]); this = float(B[25])
    for i in range(26, 192):
        nxt = float(B[i])
        if this > last and this > nxt and this > nmin:
            dA = this - nxt; dB = this - last
            f = float((i - 1) % 24)
            f += -(1.0 - dA / dB) if dA < dB else (1.0 - dB / dA)
            closest, cd, free = -1, 1e9, -1
            for j in range(10):
                if notes[j, 2] > 0:
                    d = abs(nwrap(notes[j, 0], f))
                    if d < 3.0 and d < cd:
                        cd, closest = d, j
                elif free < 0:
                    free = j
            I = this * 8.0
            if closest >= 0:
                notes[closest, 0] += nwrap(notes[closest, 0], f) * 0.05
                notes[closest, 1] = max(notes[closest, 1], I) + 0.3 * I
            elif free >= 0:
                used = set(int(nb[j, 0]) for j in range(10) if notes[j, 2] > 0)
                sid = int(sb[0])
                for _ in range(10):
                    sid += 1
                    if sid > 1023: sid = 0
                    if sid not in used: break
                sb[0] = sid
                notes[free] = (f, I, I, I); nb[free] = (sid, dt, 0.0, 0.0)
        last = this; this = nxt
    leftover = this
    summ = np.zeros(4)
    a1 = 0.0018 ** dt; c1 = 0.6 * dt; a2 = 5.822e-5 ** dt
    for i in range(10):
        n1 = notes[i]
        for j in range(i + 1, 10):
            if notes[j, 2] > 0 and n1[2] > 0:
                w_ = nwrap(n1[0], notes[j, 0])
                if abs(w_) < 3.0:
                    n1[0] += w_ * 0.5; n1[1] += leftover
                    notes[j] = 0.0; nb[j] = (i, -1.0, 0.0, 0.0)
        if n1[2] >= 0:
            n1[0] %= 24.0
            y, z, w = n1[1], n1[2], n1[3]
            n1[2] = y + (z - y) * a1 - c1
            n1[3] = y + (w - y) * a2
            nb[i, 1] += dt
            if n1[2] < nmin:
                n1[:] = -1.0; nb[i] = 0.0
        if n1[2] >= 0:
            n1[1] = max(n1[2] - vu, 0.0) ** 1.5
            summ += (1.0, n1[1], n1[2], n1[3])
    slot = -1000.0
    count = int((notes[:, 2] > 0).sum())
    for r in range(10):
        best, sid = 100.0, -1
        for j in range(10):
            if notes[j, 2] > 0:
                g = (-notes[0, 0] + 0.5 + notes[j, 0]) % 24.0
                if slot < g < best:
                    best, sid = g, j
        slot = best; nb[r, 2] = sid
    sb[2] = count; sb[1] = 0.0
    st['cc_notes'] = notes; st['cc_notesB'] = nb; st['cc_sumB'] = sb; st['cc_sum'] = summ

    # CCCOLORS (global cols 25..35, id = col-24; ids 10,11 index past the 10 notes -> undefined, left 0)
    col22 = np.zeros((11, 4)); col23 = st['cc_col23'].copy()
    for idn in range(1, 10):
        f, y, z, w = notes[idn]
        col22[idn - 1] = (*cc_rgb(f % 24.0, z * 0.4), 1.0)
        prev = col23[idn - 1, :3]; nc = np.array(cc_rgb(f % 24.0, 1.1))
        col23[idn - 1] = (*(prev + (nc - prev) * _sat(z)), z)
    st['cc_col22'] = col22; st['cc_col23'] = col23

    # CCLIGHTS: per-column cell (slot, threshold), colors row 25
    cells = st['cl_cells']
    cells[:, 1] -= 0.01
    cxi = cells[:, 0].astype(int)
    cond = (notes[cxi, 1] < cells[:, 1]) | (cells[:, 1] <= 0) | (notes[cxi, 2] < 0)
    if cond.any():
        pos = np.where(notes[:, 1] > 0)[0]
        total = float(notes[pos, 1].sum()) if len(pos) else 0.0
        xs = np.arange(128)[cond]
        tx = st['out_t'] / 20.0                       # _Time.x
        rr = np.cos(xs * 137.945 + 1.0 * 942.32 + tx * 593.46) * 442.5662
        rr = rr - np.floor(rr)
        for x, r in zip(xs, rr):
            chosen = -1
            if total > 0:
                sofar = 0.0
                for kk in pos:
                    sofar += notes[kk, 1]
                    if sofar / total > r:
                        chosen = int(kk); break
            if chosen >= 0 and notes[chosen, 2] > 0:
                cells[x] = (chosen, 0.5 * notes[chosen, 1])
            else:
                cells[x] = (0.0, 0.0)
    st['cl_cells'] = cells

# ====================== state / simulation ======================
def make_state():
    return dict(k=-1, dft_f=np.zeros(NB, np.float32), hist=np.zeros((4, 128), np.float32),
                prog=0.0, fal=np.zeros((16, 4)), chrono=np.zeros((8, 4), np.int64),
                fvu=np.zeros(4), ag=np.zeros(2), out=None,
                p29=np.zeros(4), p30=np.zeros(4), p31=np.zeros(4),
                mv=np.zeros(4), mt=np.zeros(4), beat=np.zeros((4, 4)),
                cc_notes=np.zeros((10, 4)), cc_notesB=np.zeros((10, 4)),
                cc_sumB=np.zeros(4), cc_sum=np.zeros(4),
                cc_col22=np.zeros((11, 4)), cc_col23=np.zeros((11, 4)),
                cl_cells=np.zeros((128, 2)), out_t=0.0)

def step_core(st, dt, L, R, t, k):
    """One AudioLink 'frame': L/R are the newest WIN (4092) samples at 48 kHz, t is elapsed seconds."""
    mid = (L + R) * 0.5; side = (L - R) * 0.5

    # --- Pass2: waveform (R=24k mono, G=48k mono, B=12k mono, A=24k side) ---
    inc = 1.0 / min(max(SOURCE_VOLUME, 0.001), 1.0)
    if AUTOGAIN:
        inc *= 1.0 / (st['ag'][0] + AUTOGAIN_DERATE)
    wf = np.zeros((2048, 4), np.float32)
    wf[:2046, 0] = mid.reshape(-1, 2).mean(1)[:2046]
    wf[:, 1]     = mid[:2048]
    wf[:1023, 2] = mid.reshape(-1, 4).mean(1)[:1023]
    wf[:2046, 3] = side.reshape(-1, 2).mean(1)[:2046]
    wf = np.clip(wf * inc, -WAVE_CLAMP, WAVE_CLAMP)

    # --- Pass1: DFT ---
    x = wf[:HALF, 0]
    S = MS @ x; C = MC @ x
    mag = np.sqrt(S * S + C * C) * 2.5 * GAIN
    alpha = np.arctan2(C, S)
    mag = mag * TREBLE_MUL
    c = 0.3 + (0.9 - 0.3) * FADE_LENGTH
    filt = mag * (1 - c) + st['dft_f'] * c
    eq = filt * EQ
    st['dft_f'] = filt.astype(np.float32)

    # --- Pass5: VU + autogain ---
    xv = wf[:1024, 0]; av = wf[:1024, 3]
    Lc = xv + av; Rc = xv - av
    rms_l = float(np.sqrt((Lc * Lc).mean())); rms_r = float(np.sqrt((Rc * Rc).mean()))
    pk_l = float(np.abs(Lc).max()); pk_r = float(np.abs(Rc).max())
    dp = pk_l * ((st['ag'][0] + AUTOGAIN_DERATE) if AUTOGAIN else 1.0)
    if dp > st['ag'][0]:
        agx = 0.5 * dp + 0.5 * st['ag'][0]
    else:
        agx = 0.005 * dp + 0.995 * st['ag'][0]
    agy = 0.05 * pk_l + 0.95 * st['ag'][1]

    # --- Pass3: 4 band ---
    st['prog'] += dt * HIST_RATE
    steps = int(st['prog']); st['prog'] -= steps
    steps = min(steps, 128)
    bands = np.zeros(4)
    for b in range(4):
        lo, hi = EDGES[b], EDGES[b + 1]
        m = float(eq[lo:hi].mean()) if hi > lo else 0.0
        m1 = _sat(m * math.log(1.1) / math.log(1.1 + LOG_ATT ** 4 * (1 - m))) / (THRESH[b] ** 2)
        m2 = _sat(m1 * _TC + m1 + CONTRAST_OFFSET * _TC - _TC)
        last = float(st['hist'][b, 0]) - (1 - FADE_LENGTH) ** 3
        last = _sat(last * (1 + (last - 1) ** 4 * FADE_EXP_FALLOFF - FADE_EXP_FALLOFF))
        v = max(last, m2)
        bands[b] = v
        row = st['hist'][b]
        if steps > 0:
            old = row.copy()
            if steps >= 128:
                row[:] = 0
            else:
                row[steps:] = old[:128 - steps]
                for j in range(1, steps):
                    row[j] = v + (old[0] - v) * (j / steps)
        row[0] = v

    # --- Pass: chronotensity (uses previous filtered values), then filtered AudioLink ---
    fal = st['fal']
    for b in range(4):
        base = bands[b]
        for kk in range(8):
            mode = kk // 2; odd = kk & 1
            heavy = fal[0, b]
            comp = fal[4, b] if odd else base
            D = comp - heavy
            if mode == 0:   V = max(D, 0.0)
            elif mode == 1: V = D
            elif mode == 2: V = max(-D, 0.0)
            else:           V = max(-(base - 0.05), 0.0) * 2.0 if odd else max(base - 0.05, 0.0) * 0.5
            st['chrono'][kk, b] = (int(st['chrono'][kk, b]) + int(math.floor(V * dt * 1048576))) % (1 << 32)
    for kk in range(16):
        for b in range(4):
            fal[kk, b] = bands[b] + (fal[kk, b] - bands[b]) * (0.55 ** ((kk + 1) * dt))

    # --- filtered VU rows 28-31 (cols 24-27) ---
    for cc in range(4):
        filt_c = rms_l + (st['fvu'][cc] - rms_l) * (0.046 ** ((cc + 1) * dt))
        st['fvu'][cc] = filt_c
        prev = st['p29'][cc]; mk = st['p30'][cc]; timer = st['p31'][cc]
        speed = 0.1 - 0.05 * abs(prev - mk)
        st['p29'][cc] = max(filt_c, prev + (mk - prev) * speed)
        peak = (filt_c > mk) or (timer > 0.5)
        st['p30'][cc] = filt_c if peak else mk
        st['p31'][cc] = 0.0 if peak else timer + dt
    # --- GENERALVU markers (pixels 9, 10) ---
    RP = np.array([rms_l, pk_l, rms_r, pk_r])
    mt = st['mt'] + dt
    po = (st['mv'] < RP) | (mt > 1.0)
    st['mt'] = np.where(po, 0.0, mt); st['mv'] = np.where(po, RP, st['mv'])
    # --- beat detector column (29, rows 28-31), "early development" in the original ---
    for b in range(4):
        pv = st['beat'][b].copy(); nowv = bands[b]; bd = 0.0
        if pv[0] > pv[1] and pv[0] > nowv:
            bd = pv[2]; pv[2] = 0.0
        st['beat'][b] = (nowv, pv[0], pv[2] + 1.0, bd)
    # --- autocorrelator (row 27) ---
    b2 = (st['dft_f'][:120].astype(np.float64)) ** 2
    ac = np.stack([AC_R @ b2, AC_G @ b2]).astype(np.float32)
    # --- ColorChord notes / colors / lights ---
    st['out_t'] = t
    cc_pass(st, dt, st['dft_f'], pk_l)

    st['ag'] = np.array([agx, agy])
    st['out'] = dict(mag=mag, eq=eq, filt=filt, alpha=alpha, wf=wf,
                     vu=(rms_l, pk_l, rms_r, pk_r), t=t, ac=ac)
    st['k'] = k

# ====================== texture packing ======================
def pack_texture(st, fps):
    """Simulation state -> (64, 128, 4) float32 pixel array."""
    px = np.zeros((TEX_H, TEX_W, 4), np.float32)
    px[22, 0] = (3.02, 3.00, fps, 1.02)             # version / fps
    o = st['out']
    if o is not None:
        k = st['k']; t = o['t']
        tmp = np.zeros((256, 4), np.float32)
        tmp[:NB, 0] = o['mag']; tmp[:NB, 1] = o['eq']; tmp[:NB, 2] = o['filt']; tmp[:NB, 3] = o['alpha']
        px[4:6] = tmp.reshape(2, 128, 4)                # ALPASS_DFT
        px[6:22] = o['wf'].reshape(16, 128, 4)          # ALPASS_WAVEFORM
        # GENERALVU row 22
        px[22, 1] = (k % 7776000, fps, fps, math.floor(t))
        px[22, 2] = (t % 1024.0, math.floor(t / 1024.0), 0, 0)      # elapsed (10-bit field style, approximate)
        tod = TOD0 + t
        px[22, 3] = (tod % 1024.0, math.floor(tod / 1024.0), 0, 0)  # time of day (approximate encoding)
        px[22, 4] = (t % 1024.0, math.floor(t / 1024.0), 0, 0)      # network time (approximate encoding)
        px[22, 7] = (0, 1.0 / max(fps, 1.0), 0, 1)
        px[22, 8] = o['vu']                             # RMS L, peak L, RMS R, peak R
        px[22, 9] = st['mv']; px[22, 10] = st['mt']     # markers
        px[22, 11, :2] = st['ag']                       # autogain state
        # row 23: theme colors, clock, unix time
        cc22, cc23 = st['cc_col22'], st['cc_col23']
        for i in range(4):
            if THEME_MODE == 0:   px[23, i] = cc22[i]
            elif THEME_MODE == 1: px[23, i] = CUSTOM_THEME[i]
            else:                 px[23, i] = cc23[i]
        px[23, 4] = (st['prog'], t, 0, 1)
        unix = UNIX0 + t
        px[23, 5] = (math.floor(unix / 86400.0), 0, 0, 0)
        px[23, 6] = ((unix % 86400.0) * 1000.0, 0, 0, 0)
        # ALPASS_AUDIOLINK (+history)
        h = st['hist']
        px[0:4, :, 0] = h; px[0:4, :, 1] = h; px[0:4, :, 2] = h; px[0:4, :, 3] = 1.0
        # ColorChord: CCINTERNAL (12,22) 12x2
        notes, nb = st['cc_notes'], st['cc_notesB']
        px[22, 12] = st['cc_sum']; px[22, 13:23] = notes
        px[23, 12] = st['cc_sumB']; px[23, 13:23] = nb
        # CCCOLORS (25..35)
        px[22, 25:36] = cc22; px[23, 25:36] = cc23
        # CCSTRIP row 24
        total = float(st['cc_sum'][1])
        segs = []; cum = 0.0
        if total > 0:
            for r in range(10):
                sid = int(nb[r, 2])
                pk = st['cc_sum'] if sid < 0 else notes[sid]
                if pk[1] <= 0: continue
                cum += pk[1] / total
                segs.append((cum, (*cc_rgb(pk[0], pk[3] * 0.3), 1.0)))
        for x in range(128):
            u = (x + 0.5) / 128.0
            px[24, x] = (0, 0, 0, 1)
            for cu, col in segs:
                if cu >= u:
                    px[24, x] = col; break
        # CCLIGHTS rows 25-26
        cells = st['cl_cells']
        for x in range(128):
            cx, cy = cells[x]
            if cy > 0:
                n = notes[int(cx)]
                px[25, x] = (*cc_rgb(n[0] % 24.0, n[3] / 3.0), 1.0)
            else:
                px[25, x] = (0, 0, 0, 1)
            px[26, x] = (cx, cy, 0, 1)
        # autocorrelator row 27
        px[27, :, 0] = o['ac'][0]; px[27, :, 1] = o['ac'][1]; px[27, :, 3] = 1.0
        # rows 28-31: filtered AL (0-15), chronotensity (16-23), filtered VU (24-27), beat (29)
        for b in range(4):
            for kk in range(16):
                v = st['fal'][kk, b]; px[28 + b, kk] = (v, v, v, 1.0)
            for kk in range(8):
                n = int(st['chrono'][kk, b])
                px[28 + b, 16 + kk] = (n & 1023, (n >> 10) & 1023, (n >> 20) & 1023, n >> 30)
            px[28 + b, 29] = st['beat'][b]
        for cc in range(4):
            v = st['fvu'][cc]; px[28, 24 + cc] = (v, v, v, v)
            v = st['p29'][cc]; px[29, 24 + cc] = (v, v, v, v)
            v = st['p30'][cc]; px[30, 24 + cc] = (v, v, v, v)
            v = st['p31'][cc]; px[31, 24 + cc] = (v, v, v, v)
    return px

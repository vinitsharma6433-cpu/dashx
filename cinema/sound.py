"""Music and sound effects for a story, made from maths only (no recordings, no copyright). A new tune for every seed."""
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

SR = 48000
T = lambda d: np.arange(int(d * SR)) / SR
hz = lambda m: 440 * 2 ** ((m - 69) / 12)


def make(story, lengths, path, seed=0, voice=None):
    rng = np.random.default_rng(seed)
    sec = lambda b: b.get("dur") or lengths[b["scene"]][0]
    total = sum(map(sec, story["blocks"])); talk = bool(voice)
    N = int(round(total * SR))
    M, F = np.zeros((N, 2)), np.zeros((N, 2))

    def put(b, t, x, g=1.0, p=0.0):
        i = int(t * SR)
        if i < 0: x, i = x[-i:], 0
        x = x[:max(0, N - i)]
        b[i:i + len(x), 0] += x * g * (1 - p) ** .5
        b[i:i + len(x), 1] += x * g * (1 + p) ** .5

    nz = lambda d: rng.standard_normal(int(d * SR))
    filt = lambda x, lo, hi: sosfilt(butter(2, [lo, hi], "band", fs=SR, output="sos"), x)

    def bell(m, d=1.6):
        t = T(d); f = hz(m)
        return sum(a * np.sin(2 * np.pi * f * k * t) * np.exp(-t * q) for k, a, q in ((1, 1, 3.2), (2, .35, 5), (3.01, .25, 8), (5.42, .12, 14))) * np.minimum(1, t / .002)

    def pizz(m, d=.4):
        t = T(d); f = hz(m)
        return sum(np.sin(2 * np.pi * f * k * t) * np.exp(-t * (8 + 4 * k)) / k for k in (1, 2, 3, 4)) * np.minimum(1, t / .002)

    def pluck(m, d):
        t = T(d); f = hz(m)
        return sum(np.sin(2 * np.pi * f * k * t + k) / k for k in range(1, 7)) * np.exp(-t * 4) * np.minimum(1, t / .004)

    def pad(m, d):
        t = T(d); f = hz(m)
        return sum(np.sin(2 * np.pi * f * (1 + c) * k * t) / k ** 1.6 for k in (1, 2, 3, 4) for c in (-.003, 0, .0035)) * np.minimum(1, t / .2) * np.minimum(1, (d - t) / .25)

    def brass(m, d):
        t = T(d); f = hz(m)
        return np.tanh(1.4 * sum(np.sin(2 * np.pi * f * k * t + k) / k for k in range(1, 9))) * np.minimum(1, t / .02) * np.minimum(1, np.maximum(0, (d - t) / .08))

    def kick(d=.45, f0=150, f1=48, q=9):
        t = T(d); return np.sin(2 * np.pi * np.cumsum(f1 + (f0 - f1) * np.exp(-t * 28)) / SR) * np.exp(-t * q)

    def snare():
        t = T(.22); return filt(nz(.22), 900, 7000) * np.exp(-t * 22) + .5 * np.sin(2 * np.pi * 190 * t) * np.exp(-t * 26)

    def hat():
        t = T(.06); return filt(nz(.06), 7000, 15000) * np.exp(-t * 70)

    def whoosh(d, lo, hi, pk):
        k = T(d) / d; return filt(nz(d), min(lo, hi), max(lo, hi)) * np.where(k < pk, (k / pk) ** 2, ((1 - k) / (1 - pk)) ** 1.5)

    boom = lambda: kick(1.6, 190, 34, 2.6) + .5 * filt(nz(1.6), 60, 500) * np.exp(-T(1.6) * 4)
    bounce = lambda: kick(.3, 260, 85, 15) + .5 * filt(nz(.3), 300, 2500) * np.exp(-T(.3) * 45)

    def crowd(d=1.7):
        t = T(d); return sum(filt(nz(d), f, f * 1.35) for f in (420, 760, 1150)) * np.minimum(1, t / .15) * np.exp(-t * 1.4)

    def crack(t0, g=.8):
        t = T(.35)
        put(F, t0, filt(nz(.35), 1100, 7500) * np.exp(-t * 60) * 1.5 + np.sin(2 * np.pi * 620 * t) * np.exp(-t * 42) + .7 * np.sin(2 * np.pi * 1180 * t) * np.exp(-t * 60), g)
        put(F, t0, kick(.6, 220, 45, 7), g)

    # ---- effects of each scene (times are measured from the start of the scene) ----
    def fx(name, s):
        if name == "lake":
            put(F, s, boom(), .7); put(F, s, whoosh(3.3, 40, 300, .5), .9)
            for i in range(9): put(F, s + .2 + i * .4 + rng.random() * .2, kick(.22, 120, 260, 14), .3, rng.uniform(-.5, .5))
        elif name == "two_stumps":
            for i in range(3): put(F, s + i * 1.9, whoosh(1.1, 400, 3500, .7), .6)
        elif name == "three_stumps":
            put(F, s + .9, whoosh(.4, 500, 4000, .9), .6); put(F, s + 1.3, kick(.4, 200, 60, 10), .9); put(F, s + 3.1, boom(), 1.0); put(F, s + 3.2, crowd(), .3)
        elif name in ("old_bat", "new_bat", "metal_bat"):
            for i in range(3): crack(s + i * 2.2 + 1.21, .7)
        elif name == "wide_bat":
            put(F, s + .35, whoosh(.4, 400, 3000, .8), .6); put(F, s + .75, boom(), .6)
            for i in range(3): crack(s + .9 + i * 1.9 + .95, .7)
        elif name == "ship":
            t = T(1.5); put(F, s + .2, sum(np.sin(2 * np.pi * f * t) for f in (110, 138, 165)) * np.minimum(1, t / .15) * np.minimum(1, (1.5 - t) / .3), .22); put(F, s, whoosh(5, 100, 700, .5), .5)
        elif name == "air":
            put(F, s, whoosh(5, 300, 2600, .4), .6)
        elif name == "cold":
            for i in range(3): put(F, s + i * 3.2 + .62, bounce(), .9); put(F, s + i * 3.2 + 1.3, bounce(), .5); put(F, s + i * 3.2 + 1.63, bounce(), .6)
        elif name in ("frog_ice", "islands", "islands_ice"):
            put(F, s, whoosh(4.5, 300, 2400, .4), .35); put(F, s + .3, bell(98, .6), .12); put(F, s + 1.1, bell(93, .6), .1)
        elif name == "frog_wake":
            for i in range(4): put(F, s + 1.3 + i * .63, kick(.25, 90, 45, 12), .9)
            for i in range(3): put(F, s + 3.1 + i * 1.1, pizz(76 + 3 * i), .5)
        elif name == "crater":
            put(F, s, whoosh(4, 80, 500, .4), .8)
        elif name == "ornament":
            put(F, s + 1.15, whoosh(.65, 400, 3000, .5), .3); put(F, s + 3.0, bell(96, .4), .12); put(F, s + 3.0, filt(nz(.12), 2000, 9000) * np.exp(-T(.12) * 70), .6)
        elif name == "bat":
            put(F, s, whoosh(.52, 500, 3500, .92), .25); put(F, s + .52, bounce(), .8); put(F, s + 1.12, whoosh(.48, 600, 5000, .95), .6, .5)
        elif name == "sky":
            crack(s); put(F, s + .04, whoosh(1.4, 500, 6000, .12), .34); put(F, s + .15, crowd(), .14); put(F, s + 1.95, whoosh(.6, 700, 5000, .5), .28, -.2)
        elif name == "tree":
            put(F, s + .05, whoosh(.75, 500, 4500, .93), .35, -.4); put(F, s + .8, kick(.5, 200, 55, 9), .7)
            for i, m in enumerate((72, 76, 79, 84, 88, 91, 96, 100)): put(F, s + .8 + i * .075, bell(m), .1, (-1) ** i * .5)
        elif name == "planet":
            t = T(4.4); f = hz(np.interp(t, [0, .6, .9, 1.6, 1.9, 2.8, 3.2, 4.4], [69, 69, 76, 76, 72, 72, 81, 81])) * (1 + .012 * np.sin(2 * np.pi * 5.8 * t))
            put(F, s + .1, np.sin(2 * np.pi * np.cumsum(f) / SR) * np.minimum(1, t / .4) * np.minimum(1, (4.4 - t) / .4), .10, .15)
            put(F, s + 2.3, whoosh(1.2, 150, 1500, .8), .3); put(F, s + 3.5, boom(), .4)
        elif name == "meteor":
            put(F, s, boom(), .45); t = T(2.6); put(F, s, filt(nz(2.6), 90, 900) * (.4 + .6 * t / 2.6) * np.minimum(1, (2.6 - t) / .1), .5)
        elif name == "stumps":
            t = T(.8); put(F, s, filt(nz(.8), 200, 3000) * (t / .8) ** 3, .9); put(F, s + .8, boom(), 1.0); t = T(.5)
            for i, f in enumerate((540, 870, 1240)): put(F, s + .8 + i * .03, np.sin(2 * np.pi * f * t) * np.exp(-t * 26), .35, (i - 1) * .5)
            put(F, s + .8, filt(nz(.5), 1200, 8000) * np.exp(-t * 22), .55); put(F, s + .9, crowd(), .16)
        elif name == "countdown":
            for tt in (1.2, 1.8, 2.4, 3.0): put(F, s + tt, bounce(), .8); put(F, s + tt, brass(77 if tt < 3 else 89, .16), .05)
            put(F, s + 3.0, whoosh(.62, 500, 6000, .96), .5)
        elif name == "bowled":
            put(F, s, boom(), .9); put(F, s + .1, crowd(), .14)
            for i in range(5):
                t = T(.5); put(F, s + i * .1, sum(np.sin(2 * np.pi * f * t) for f in (523 + i * 70, 1311 + i * 130, 2207)) * np.exp(-t * 9), .1, (-1) ** i * .5)
        elif name == "rise":
            for i in range(4): put(F, s + .4 + i * .2, kick(.3, 170, 60, 14), .6)
            put(F, s + 1.0, boom(), .45)
            for a, p in ((.9, 0), (1.55, .5), (2.3, -.4), (3.2, .5)): put(F, s + a, kick(.5, 160, 45, 9) * .6 + filt(nz(.5), 200, 3000) * np.exp(-T(.5) * 12) * .5, .3, p)
        elif name == "window":
            t = T(1.35); put(F, s + 1.55, np.sin(2 * np.pi * np.cumsum(1500 - 650 * t / 1.35) / SR) * np.minimum(1, t / .1), .09); crack(s + 1.5, .5)
        elif name == "glass":
            for _ in range(46):
                t = T(.5); put(F, s + rng.random() ** 2 * .75, np.sin(2 * np.pi * rng.uniform(2300, 9500) * t) * np.exp(-t * rng.uniform(12, 34)), .1 * rng.uniform(.4, 1), rng.uniform(-.7, .7))
            put(F, s, filt(nz(.4), 1800, 13000) * np.exp(-T(.4) * 13), .8); put(F, s, kick(.3, 240, 90, 16), .6)
            for i, m in enumerate((43, 42, 36)): put(F, s + 1.32 + i * .17, brass(m, .15 if i < 2 else .75), .22)
            for k in range(5):
                d = .17; u = T(d); f = hz([67, 69, 72, 69, 76][k]) * (1 + .05 * np.sin(np.pi * u / d))
                put(F, s + 1.65 + k * .2, filt(np.tanh(2 * sum(np.sin(2 * np.pi * np.cumsum(f) / SR * j) / j for j in range(1, 10))), 600, 2600) * np.sin(np.pi * u / d) ** .5, .24)
        elif name == "run":
            for i in range(15): put(F, s + i * .11, kick(.12, 200, 90, 26), .4 if i % 2 == 0 else .2); put(F, s + i * .11 + .05, filt(nz(.05), 500, 3000) * np.exp(-T(.05) * 70), .35)
            put(F, s + 1.1, whoosh(.65, 500, 5000, .7), .35)
        elif name == "shelf":
            for i in range(11): put(F, s + .3 + i * .09, pizz(60 + [0, 2, 4, 5, 7, 9, 11, 12, 14, 16, 19][i]), .34, -.5 + i * .1)
        elif name == "rolo":
            put(F, s, boom(), .8); put(F, s + 1.6, boom(), .7)
            for i in range(6): put(F, s + .3 + i * .13, kick(.18, 150, 70, 18), .5, (-1) ** i * .4)      # chest beat
        elif name == "volcano":
            put(F, s, whoosh(3.3, 40, 260, .5), .8); put(F, s + .45, boom(), .8); put(F, s + .5, whoosh(1.6, 300, 2600, .3), .4)
        elif name == "ice":
            put(F, s, whoosh(3.3, 500, 4200, .5), .3)
            for i in range(9): t = T(.9); put(F, s + .15 + i * .33, np.sin(2 * np.pi * (1320, 1760, 1980, 2637)[i % 4] * t) * np.exp(-t * 6), .07, rng.uniform(-.6, .6))
            for x in (1.17, 2.13, 3.1): put(F, s + x, kick(.16, 170, 80, 16), .5)
        elif name == "lab":
            put(F, s + .15, whoosh(.6, 2500, 400, .3), .4); put(F, s + .75, boom(), .5)
            for i in range(18): t = T(.11); put(F, s + rng.random() * 3.1, np.sin(2 * np.pi * np.cumsum(500 + 5200 * t) / SR) * np.exp(-t * 32), .12, rng.uniform(-.6, .6))
        elif name == "desert":
            put(F, s, whoosh(3.3, 200, 1500, .5), .45)
            for i, m in enumerate((62, 65, 69)): put(F, s + .1 + i * .2, brass(m, .5), .05)
        elif name == "ancient":
            for i, m in enumerate((57, 62, 64, 69)): put(F, s + .05 + i * .2, brass(m, .5), .06)
            for x in (.55, 1.25, 1.85): put(F, s + x, whoosh(.45, 3800, 700, .15), .45); put(F, s + x, kick(.14, 260, 110, 20), .4)
        elif name == "fort":
            put(F, s, boom(), .5); put(F, s + .35, whoosh(2.4, 300, 3500, .4), .3)
            for i, m in enumerate((57, 64, 69)): put(F, s + .1 + i * .18, brass(m, .5), .07)
        elif name == "peak":
            put(F, s, whoosh(1.4, 80, 700, .3), .45); put(F, s + .7, whoosh(1.9, 200, 2600, .75), .5); put(F, s + 2.5, boom(), .6)
            for i in range(8): t = T(.12); put(F, s + rng.random() * 1.2, np.sin(2 * np.pi * np.cumsum(500 + 5000 * t) / SR) * np.exp(-t * 30), .12, rng.uniform(-.6, .6))      # bubbles
        elif name == "deep":
            put(F, s, whoosh(3.0, 80, 600, .4), .5)
            for i in range(16): t = T(.12); put(F, s + rng.random() * 2.8, np.sin(2 * np.pi * np.cumsum(450 + 5000 * t) / SR) * np.exp(-t * 30), .13, rng.uniform(-.6, .6))      # bubbles
        elif name == "dawn":
            for i, m in enumerate((72, 76, 79, 84, 88)): put(F, s + .3 + i * .28, bell(m), .1, (-1) ** i * .4)
            put(F, s, whoosh(2.8, 200, 2500, .8), .22)
        elif name == "moon":
            put(F, s, kick(.5, 170, 50, 8), .7); put(F, s + .75, boom(), .6); put(F, s + .8, whoosh(2.2, 150, 1200, .4), .25)
        elif name == "tv":
            t = T(1.5); put(F, s, filt(nz(1.5), 1500, 7000) * (.5 + .5 * np.sin(2 * np.pi * 9 * t)), .07); put(F, s + 1.55, bell(91, .8), .2); put(F, s + 1.55, boom(), .6)
            for i in range(3): put(F, s + .62 + i * 1.25, bounce(), .4)
        elif name.startswith("end_"):
            put(F, s - .15, whoosh(.4, 600, 5000, .4), .3); put(F, s, kick(.6, 180, 45, 7), .7)

    s, quiet, starts = 0.0, [], []
    for b in story["blocks"]:
        fx(b["scene"], s); starts.append((b["scene"], s)); d = sec(b)
        if b["scene"] == "glass": quiet.append((s, s + d))          # the joke needs silence
        s += d

    # ---- a new tune for this seed ----
    beat = 60 / float(rng.choice([112, 120, 128, 136])); root = int(rng.choice([57, 59, 60, 62, 64]))
    minor = starts[0][0] in ("planet", "meteor"); prog = [[0, 9, 5, 7], [0, 5, 9, 7], [0, 7, 9, 5]][rng.integers(3)] if not minor else [[0, 8, 3, 10], [0, 3, 8, 7]][rng.integers(2)]
    scale = [0, 2, 4, 7, 9, 12, 14, 16] if not minor else [0, 3, 5, 7, 10, 12, 15, 17]
    tone = {"bells": bell, "pizz": pizz}[story.get("music", "pizz")]
    motif = [int(rng.integers(0, 6))]
    for _ in range(7): motif.append(int(np.clip(motif[-1] + rng.choice([-2, -1, 1, 1, 2]), 0, 7)))
    rest = set(rng.choice(np.arange(1, 8), 2, replace=False).tolist())
    lift = starts[1][1] if len(starts) > 1 else 0
    i, t = 0, 0.0
    while t < total - .75:
        if not any(a <= t < b for a, b in quiet):
            full = t >= lift; bar = (i // 8) % 4; ch = root + prog[bar] - (12 if prog[bar] > 6 else 0)
            if i % 8 == 0:
                third = 3 if (minor and prog[bar] in (0, 7)) or (not minor and prog[bar] == 9) else 4
                for j, n in enumerate((0, third, 7)): put(M, t, pad(ch + n, min(beat * 4, total - t)), .035, (-1) ** j * .5)
            if full:
                if i % 2 == 0: put(M, t, kick(), .5 if i % 4 == 0 else .28)
                if i % 4 == 2: put(M, t, snare(), .24)
                put(M, t, hat(), .18 if i % 2 else .1)
                if i % 2 == 0 or i % 8 == 7: put(M, t, pluck(ch - 24, .3), .2)
            if (i % 8) not in rest: put(M, t, tone(root + 12 + scale[motif[i % 8]]), .17 if full else .22, .2 * (-1) ** i)
        i += 1; t = i * beat / 2
    for j, n in enumerate((0, 4 if not minor else 3, 7, 12)): put(M, total - .75, bell(root + 12 + n, .75), .1, (-1) ** j * .3)

    n = int(1.7 * SR); ir = rng.standard_normal((n, 2)) * np.exp(-np.arange(n) / SR * 3.8)[:, None]
    ir = sosfilt(butter(2, [300, 6000], "band", fs=SR, output="sos"), ir, axis=0); ir /= np.sqrt((ir ** 2).sum(0))
    x = M * (.8 if talk else 1) + F; x = x + .2 * np.stack([fftconvolve(x[:, c], ir[:, c])[:N] for c in (0, 1)], 1)
    k = int(.5 * SR); x[-k:] *= np.linspace(1, 0, k)[:, None] ** 1.5
    x = np.tanh(x / np.percentile(np.abs(x), 99.9) * 1.05)
    if talk:                                                   # the voice on top, the music steps back while someone talks
        sr, v = wavfile.read(str(voice)); v = v.astype(float) / 32768; v = np.interp(np.arange(int(len(v) * SR / sr)) * sr / SR, np.arange(len(v)), v)[:N]; v = np.pad(v, (0, N - len(v)))
        w = int(.12 * SR); env = np.convolve(np.abs(v), np.ones(w) / w, "same"); duck = 1 - .62 * np.clip(env / .05, 0, 1); w = int(.2 * SR); duck = np.convolve(np.pad(duck, w, "edge"), np.ones(w) / w, "same")[w:-w]
        x = x * .30 * duck[:, None] + v[:, None] * .95; x = np.tanh(x)
    wavfile.write(str(path), SR, (x * .85 * 32767).astype(np.int16))
    return total

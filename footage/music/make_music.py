"""The channel's background track - synthesised here from sine waves and noise, so it is ours outright.

    python make_music.py       -> pmst-bed.wav / pmst-bed.mp3 (75 s, loops seamlessly)

A calm-but-forward bed for the "I asked AI" Shorts: A minor, 96 BPM, Am - F - C - G.
Built to sit under speech: little between 1 and 4 kHz (where words live), but enough above 150 Hz that
a phone speaker - which plays almost nothing below that - still carries it. The build ducks it
further whenever someone talks.

Shape (30 bars, 2.5 s each):  1-4 pad | 5-12 + bass, kick | 13-24 + arp, hats, clap | 25-28 pad + arp | 29-30 pad
The last bars fall back to the opening texture, so the end runs straight into the start when looped.
"""
import os, subprocess, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SR, BPM, BARS = 44100, 96, 30
BEAT = 60 / BPM
BAR = 4 * BEAT
N = int(BARS * BAR * SR)
rng = np.random.default_rng(7)                       # fixed seed: the same track every run

def hz(midi): return 440 * 2 ** ((midi - 69) / 12)
# Am, F, C, G - voiced close, around middle C
CHORDS = [[57, 60, 64], [53, 57, 60], [55, 60, 64], [55, 59, 62]]
ROOTS = [45, 41, 48, 43]

def env(n, a, r):
    """Attack/release envelope over n samples."""
    e = np.ones(n)
    a, r = int(a * SR), int(r * SR)
    e[:a] = np.linspace(0, 1, a); e[-r:] *= np.linspace(1, 0, r)
    return e

def lowpass(x, cutoff):
    a = np.exp(-2 * np.pi * cutoff / SR)
    y = np.empty_like(x); s = 0.0
    for i in range(len(x)):                          # one-pole; fine for a 75 s render
        s = (1 - a) * x[i] + a * s; y[i] = s
    return y

def lp(x, cutoff, poles=2):
    for _ in range(poles):
        x = lowpass(x, cutoff)
    return x

def at(bar, beat=0.0): return int((bar * BAR + beat * BEAT) * SR)

def pad_note(f, n, detune):
    t = np.arange(n) / SR
    x = sum(np.sin(2 * np.pi * f * k * (1 + detune) * t) / k ** 1.4 for k in range(1, 9))
    return x * env(n, 0.6, 0.8)

def section(bar):
    """Which layers play in this bar."""
    return {"pad": True,
            "bass": 4 <= bar < 24,
            "kick": 4 <= bar < 24,
            "arp": 12 <= bar < 28,
            "hats": 12 <= bar < 24,
            "clap": 12 <= bar < 24}

L, R = np.zeros(N), np.zeros(N)
def add(x, start, gain, pan=0.0):
    end = min(N, start + len(x)); x = x[:end - start] * gain
    L[start:end] += x * (1 - pan) ** 0.5; R[start:end] += x * (1 + pan) ** 0.5

# --- pad: each chord held a bar, slightly detuned left/right for width ---------
EXTRA = int(BAR * SR * 0.25)                         # the last chord rings past the end...
pad_l, pad_r = np.zeros(N + EXTRA), np.zeros(N + EXTRA)
for bar in range(BARS):
    ch = CHORDS[bar % 4]; n = int(BAR * SR * 1.25)  # overlap into the next bar for a smooth change
    s = at(bar); e = s + n
    for m in ch:
        pad_l[s:e] += pad_note(hz(m), n, -0.004)[:e - s]
        pad_r[s:e] += pad_note(hz(m), n, +0.004)[:e - s]
for p in (pad_l, pad_r):
    p[:EXTRA] += p[N:]                               # ...and is folded onto the start, so the loop has no dip
pad_l, pad_r = lp(pad_l[:N], 2400), lp(pad_r[:N], 2400)
L += pad_l * 0.15; R += pad_r * 0.15

# --- bass: root on the eighths, short and round ---------------------------------
for bar in range(BARS):
    if not section(bar)["bass"]: continue
    f = hz(ROOTS[bar % 4])
    for k, beat in enumerate([0, 1.5, 2, 3, 3.5]):
        n = int(BEAT * SR * (0.9 if k in (0, 2) else 0.45)); t = np.arange(n) / SR
        x = (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t)) * env(n, 0.005, 0.12)
        add(x, at(bar, beat), 0.20)

# --- drums ------------------------------------------------------------------------
def kick():
    n = int(0.35 * SR); t = np.arange(n) / SR
    f = 45 + 75 * np.exp(-t * 28)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)
def clap():
    n = int(0.22 * SR); t = np.arange(n) / SR
    x = rng.standard_normal(n) * np.exp(-t * 22)
    return lp(x - lp(x, 900, 1), 3500, 1)           # band around 1-3 kHz, kept quiet
def hat():
    n = int(0.05 * SR); t = np.arange(n) / SR
    x = rng.standard_normal(n); x = x - lp(x, 7000, 2)
    return x * np.exp(-t * 90)
K, C, H = kick(), clap(), hat()
for bar in range(BARS):
    s = section(bar)
    for beat in range(4):
        if s["kick"] and beat in (0, 2): add(K, at(bar, beat), 0.38)
        if s["kick"] and beat == 2: add(K, at(bar, beat + 0.75), 0.17)
        if s["clap"] and beat in (1, 3): add(C, at(bar, beat), 0.16)
        if s["hats"]:
            for sub, g in ((0.5, 0.12), (0.0, 0.06)):          # offbeat louder, a little swing
                add(H, at(bar, beat + sub + (0.04 if sub else 0)), g, pan=0.3)

# --- arp: chord tones two octaves up, sixteenths, soft plucks with an echo ----------
for bar in range(BARS):
    if not section(bar)["arp"]: continue
    ch = [m + 12 for m in CHORDS[bar % 4]]
    pattern = [ch[0], ch[1], ch[2], ch[1] + 12, ch[2], ch[1], ch[0] + 12, ch[1]]
    for i in range(16):
        m = pattern[i % 8]; n = int(0.35 * SR); t = np.arange(n) / SR
        x = (np.sin(2 * np.pi * hz(m) * t) + 0.2 * np.sin(4 * np.pi * hz(m) * t)) * np.exp(-t * 11)
        g = 0.10 * (0.6 if i % 2 else 1.0)
        add(x, at(bar, i / 4), g, pan=-0.35)
        add(x, at(bar, i / 4 + 0.75), g * 0.35, pan=0.45)        # dotted-eighth echo, other side

# --- master: gentle glue, quiet top end, loop crossfade, level ----------------------
mix = np.stack([L, R], 1)
mix = np.tanh(mix * 1.4) / 1.4
fade = int(0.01 * SR)                                 # clicks only; the loop itself needs no fade
mix[:fade] *= np.linspace(0, 1, fade)[:, None]; mix[-fade:] *= np.linspace(1, 0, fade)[:, None]
mix *= 0.5 / np.abs(mix).max()                        # -6 dBFS peak; the build sets the real level

out = os.path.join(HERE, "pmst-bed.wav")
with wave.open(out, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((mix * 32767).astype(np.int16).tobytes())
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", out, "-b:a", "192k", out.replace(".wav", ".mp3")], check=True)
print(f"{out}  {N / SR:.1f}s  ({BARS} bars at {BPM} BPM)")

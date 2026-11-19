"""The AI's on-screen presence: a glowing orb with a ring of bars driven by the AI voice.

Rendered at half size with numpy and upscaled by ffmpeg (the softness reads as glow).
Frames outside the AI's lines are black - build.py only shows this layer while the AI talks.
"""
import subprocess, wave
import numpy as np

W, H, FPS = 500, 680, 30          # rendered size; output is 2x
NBARS, NBANDS = 128, 64
TEAL, VIOLET = np.array([94, 234, 212], np.float32), np.array([167, 139, 250], np.float32)

def read_wav(path):
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    return sr, a

def band_levels(a, sr, frames):
    """Per-frame log-spaced band levels (0..1) and loudness, with fast attack / slow release."""
    hop, win = sr / FPS, 2048
    edges = np.geomspace(90, 7000, NBANDS + 1)
    freqs = np.fft.rfftfreq(win, 1 / sr)
    idx = [np.where((freqs >= lo) & (freqs < hi))[0] for lo, hi in zip(edges, edges[1:])]
    hann = np.hanning(win).astype(np.float32)
    tilt = np.linspace(0, 16, NBANDS, dtype=np.float32)   # lift the quieter highs so the whole ring moves
    bands, rms = np.zeros((frames, NBANDS), np.float32), np.zeros(frames, np.float32)
    prev_b, prev_r = np.zeros(NBANDS, np.float32), 0.0
    for f in range(frames):
        c = int(f * hop)
        seg = a[max(0, c - win // 2): c + win // 2]
        if len(seg) < win:
            seg = np.pad(seg, (0, win - len(seg)))
        mag = np.abs(np.fft.rfft(seg * hann))
        b = np.array([mag[i].mean() if len(i) else 0 for i in idx], np.float32)
        b = np.clip((20 * np.log10(b + 1e-6) + 10 + tilt) / 45, 0, 1)
        r = float(np.clip((20 * np.log10(np.sqrt((seg ** 2).mean()) + 1e-6) + 45) / 35, 0, 1))
        prev_b = np.maximum(b, prev_b * 0.82)
        prev_r = max(r, prev_r * 0.88)
        bands[f], rms[f] = prev_b, prev_r
    return bands, rms

def render(ai_wav, segments, total, out):
    sr, a = read_wav(ai_wav)
    frames = int(round(total * FPS))
    bands, rms = band_levels(a, sr, frames)

    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = W / 2, H * 0.44
    rho = np.hypot(x - cx, y - cy)
    theta = (np.arctan2(x - cx, -(y - cy)) + np.pi) / (2 * np.pi)         # 0 at the bottom, 0.5 at the top
    bar = np.minimum((theta * NBARS).astype(np.int32), NBARS - 1)
    in_bar = (theta * NBARS) % 1 < 0.55
    # mirrored left/right: low frequencies at the top, highs at the bottom
    band_of_bar = (NBANDS - 1) - np.minimum(np.arange(NBARS), NBARS - 1 - np.arange(NBARS)) * (NBANDS - 1) // (NBARS // 2 - 1)
    mix = (np.cos(theta * 2 * np.pi) * 0.5 + 0.5)[..., None]               # teal <-> violet around the ring
    ring_col = TEAL * mix + VIOLET * (1 - mix)
    bg = np.array([11, 16, 32], np.float32) + np.exp(-(rho / 330) ** 2)[..., None] * np.array([30, 16, 66], np.float32)
    black = np.zeros((H, W, 3), np.uint8).tobytes()

    def active(t): return any(s <= t <= e for s, e in segments)

    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-vf", "scale=1000:1360:flags=bicubic",
                           "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    for f in range(frames):
        t = f / FPS
        if not active(t):
            ff.stdin.write(black); continue
        lev, b = rms[f], bands[f][band_of_bar]
        r0 = 95 * (1 + 0.10 * lev)
        img = bg.copy()
        # ripples drifting out from the orb
        for j in range(3):
            rr = r0 + ((t * 55 + j * 75) % 225)
            img += (np.exp(-((rho - rr) / 2.2) ** 2) * (1 - (rr - r0) / 225) * (0.25 + 0.6 * lev))[..., None] * ring_col * 0.6
        # ring of bars
        length = 6 + 90 * b[bar]
        lit = in_bar & (rho > r0 + 10) & (rho < r0 + 10 + length)
        img = np.where(lit[..., None], ring_col * (0.55 + 0.45 * np.clip((rho - r0) / 120, 0, 1))[..., None], img)
        # orb: bright core, slow swirl, soft glow
        core = np.clip(1 - rho / r0, 0, 1) ** 0.55
        swirl = 0.18 * np.sin(theta * 2 * np.pi * 3 + t * 1.6 + rho / 18) * (rho < r0)
        tone = (np.cos(theta * 2 * np.pi + t * 0.7) * 0.5 + 0.5)[..., None]
        orb_col = TEAL * tone + VIOLET * (1 - tone)
        img += (core * (0.75 + 0.35 * lev) + swirl)[..., None] * orb_col
        img += (np.exp(-((rho - r0) / 26) ** 2) * (0.35 + 0.65 * lev))[..., None] * orb_col * 0.7
        ff.stdin.write(np.clip(img, 0, 255).astype(np.uint8).tobytes())
    ff.stdin.close()
    if ff.wait():
        raise SystemExit("ai_visual: ffmpeg failed")

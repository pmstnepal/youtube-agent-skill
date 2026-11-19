"""EP03's look for the host card: a new shirt colour, warm light with film grain, a warm studio backdrop.

Everything here works on the finished avatar frames, so the face and teeth are never regenerated -
the shirt is recoloured, not redrawn, and keeps its own folds and texture.

    recolor(rgb, alpha)  the blue polo -> SHIRT colour, only inside the host's matte
    backdrop(n)          frame n of a slowly drifting warm bokeh studio backdrop (stage size)
    warm(frame, n)       warm key light from the left, warm grade, film grain - applied to the whole
                         stage after the mic goes on, so host, mic and backdrop share one light
"""
import numpy as np
import cv2

W, H = 1000, 1360
SHIRT_HUE = 172                  # OpenCV hue (0-180): deep wine red
SHIRT_SAT, SHIRT_VAL = 0.80, 0.78

# below the collar line (with a soft ramp): the head moves a little, the shirt never reaches the hair
SHIRT_ZONE = np.clip((np.arange(H, dtype=np.float32)[:, None] - 760) / 80, 0, 1) * np.ones((1, W), np.float32)

def recolor(rgb, alpha):
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV).astype(np.float32)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    blue = ((h > 95) & (h < 130) & (s > 50)).astype(np.float32) * (alpha > 0.5)
    blue *= SHIRT_ZONE                                      # the hair has blue highlights too - shirt only
    blue = cv2.GaussianBlur(blue, (0, 0), 2.0)              # soft edge where the collar meets the neck
    out = hsv.copy()
    out[..., 0] = SHIRT_HUE
    out[..., 1] = np.clip(s * SHIRT_SAT, 0, 255)
    out[..., 2] = np.clip(v * SHIRT_VAL, 0, 255)
    new = cv2.cvtColor(out.astype(np.uint8), cv2.COLOR_HSV2RGB).astype(np.float32)
    return rgb * (1 - blue[..., None]) + new * blue[..., None]

# backdrop: a dark warm wall with out-of-focus lamps, drawn once large and drifted slowly
_rng = np.random.default_rng(11)
_PAD = 160
_base = None

def _make_base():
    y, x = np.mgrid[0:H + _PAD, 0:W + _PAD].astype(np.float32)
    wall = np.stack([28 + 18 * (y / (H + _PAD)), 18 + 8 * (y / (H + _PAD)), 14 + 4 * (y / (H + _PAD))], -1)
    glow = np.exp(-(((x - 260) / 520) ** 2 + ((y - 380) / 620) ** 2))[..., None] * np.array([70, 38, 14], np.float32)
    img = wall + glow
    bokeh = np.zeros_like(img)
    for _ in range(26):                                    # soft discs: amber lamps, a few cool ones
        cx, cy = _rng.uniform(0, W + _PAD), _rng.uniform(0, H * 0.75)
        r = _rng.uniform(26, 90)
        col = np.array([255, 170, 80], np.float32) if _rng.random() > 0.15 else np.array([140, 190, 255], np.float32)
        d = np.hypot(x - cx, y - cy)
        bokeh += np.clip((r - d) / 6, 0, 1)[..., None] * col * _rng.uniform(0.10, 0.28)
    bokeh = cv2.GaussianBlur(bokeh, (0, 0), 6)
    return img + bokeh

def backdrop(n):
    global _base
    if _base is None:
        _base = _make_base()
    ox = int(_PAD / 2 + 60 * np.sin(n / 30 * 0.05))        # a slow sideways drift, like a gentle camera move
    oy = int(_PAD / 2 + 25 * np.sin(n / 30 * 0.031))
    return _base[oy:oy + H, ox:ox + W]

_y, _x = np.mgrid[0:H, 0:W].astype(np.float32)
KEY = (0.82 + 0.30 * np.exp(-(((_x - 250) / 520) ** 2 + ((_y - 420) / 560) ** 2)))[..., None]   # warm key, upper left
VIGNETTE = (1 - 0.35 * (((_x - W / 2) / (W * 0.7)) ** 2 + ((_y - H * 0.45) / (H * 0.75)) ** 2)).clip(0.55, 1)[..., None]
WARM = np.array([1.11, 1.02, 0.84], np.float32)
_grain_rng = np.random.default_rng(5)

def warm(frame, n):
    f = frame * KEY * VIGNETTE * WARM
    f = 255 * (f / 255) ** 0.95                            # lift the mids a touch
    grey = f.mean(-1, keepdims=True); f = grey + (f - grey) * 1.12     # a little more colour in the skin
    g = _grain_rng.standard_normal((H // 2, W // 2)).astype(np.float32)
    g = cv2.resize(g, (W, H), interpolation=cv2.INTER_LINEAR) * 5.0     # fine film grain, a little soft
    return np.clip(f + g[..., None], 0, 255)

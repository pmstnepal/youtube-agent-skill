"""EP04's look for the host card: the shirt as in the approved portrait (the tee below was tried and
not used), warm light with film grain, a warm
studio backdrop (the cold turn for the reveal is a grade in build.py, not here).

Everything here works on the finished avatar frames, so the face and teeth are never regenerated -
the shirt is recoloured, not redrawn, and keeps its own folds and texture.

    tee(rgb, alpha)      the blue polo -> a crew-neck tee in TEE colour: collar and buttons smoothed away,
                         the real folds and light kept as shading, a ribbed neckline drawn at the neck base
    recolor(rgb, alpha)  (ep03) the polo recoloured, collar kept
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

# the tee: colour (RGB, mid-tone) and the neckline - an arc through the neck base, stage coordinates
TEES = {"mustard": (196, 142, 34), "teal": (22, 128, 128), "coral": (232, 98, 78), "cobalt": (40, 82, 196),
        "olive": (112, 122, 52), "black": (34, 34, 38)}
TEE = TEES["mustard"]
NECK = dict(cx=470, cy=1000, rx=215, ry=190)       # the bottom of the ellipse is the front of the neckline
RIB = 18                                           # neckband width, px
_yy, _xx = np.mgrid[0:H, 0:W].astype(np.float32)
_e = ((_xx - NECK["cx"]) / NECK["rx"]) ** 2 + ((_yy - (NECK["cy"] - NECK["ry"])) / NECK["ry"]) ** 2
BELOW = np.clip((np.sqrt(_e) - 1) * NECK["ry"] / 4, 0, 1) * (_yy > NECK["cy"] - NECK["ry"])         + (_yy <= NECK["cy"] - NECK["ry"]) * (np.abs(_xx - NECK["cx"]) > NECK["rx"])      # outside the neck hole
BAND = np.exp(-(((np.sqrt(_e) - 1) * NECK["ry"] - RIB / 2) / (RIB / 2)) ** 4) * (_yy > NECK["cy"] - NECK["ry"] - 40)

# the shoulder line: the neckline inside the neck hole, then sloping down and out over the shoulders
_side = np.abs(_xx - NECK["cx"]) - NECK["rx"]
SHOULDER = np.where(_side > 0, NECK["cy"] - NECK["ry"] + 0.25 * _side, 9999)
ABOVE = np.clip((SHOULDER - _yy) / 6, 0, 1) * (_side > 0) * (_yy > 680)

def tee(rgb, alpha):
    """-> (rgb, alpha): the alpha changes too - the polo collar standing above the shoulders is removed."""
    hsv = cv2.cvtColor(rgb.astype(np.uint8), cv2.COLOR_RGB2HSV).astype(np.float32)
    h, s = hsv[..., 0], hsv[..., 1]
    blue = cv2.dilate(((h > 90) & (h < 135) & (s > 30)).astype(np.float32), np.ones((9, 9), np.uint8))
    blue *= (_yy > 680)
    body = (alpha > 0.5) * SHIRT_ZONE
    front = body * BELOW
    collar = (alpha > 0.5) * blue * (1 - front)          # polo collar that a tee would not have
    cut = cv2.GaussianBlur(collar * ABOVE, (0, 0), 2)     # above the shoulders: gone, the backdrop shows
    neck = cv2.GaussianBlur(collar * (1 - ABOVE), (0, 0), 2.5)   # beside the neck: the neck, in shadow
    # neck skin: the polo's open V, below the beard, where it is lit and not blue
    v = (np.abs(_xx - NECK["cx"]) < 110) & (_yy > 880) & (_yy < 980) & (blue < 0.5) & (alpha > 0.5) & (rgb.mean(-1) > 90)
    skin = np.median(rgb[v], 0) if v.sum() > 50 else np.array([150, 105, 85], np.float32)
    shade_skin = rgb.mean(-1, keepdims=True) / max(skin.mean(), 1)
    rgb = rgb * (1 - neck[..., None]) + skin * 0.62 * np.clip(shade_skin, 0.5, 1.1) * neck[..., None]
    m = cv2.GaussianBlur(np.clip(front, 0, 1), (0, 0), 1.5)
    # shading: the light falls off softly across the body; the polo's own folds are kept only faintly, so the
    # collar flaps and placket - strong shapes in the polo - do not show through as "folds" on the tee
    lum = rgb.mean(-1) * m
    norm = lambda sg: cv2.GaussianBlur(lum, (0, 0), sg) / np.maximum(cv2.GaussianBlur(m, (0, 0), sg), 1e-3)
    light, folds = norm(40), norm(10)
    ref = np.median(light[m > 0.9]) if (m > 0.9).any() else 1
    sh = (light / max(ref, 1)) ** 0.7 * (1 + 0.25 * np.clip(folds / np.maximum(light, 1) - 1, -0.5, 0.5))
    sh = np.clip(sh, 0.45, 1.35) * (1 - 0.22 * BAND)
    knit = cv2.GaussianBlur(np.random.default_rng(3).standard_normal((H, W)).astype(np.float32), (0, 0), 0.8) * 0.025
    new = np.array(TEE, np.float32) * (sh + knit)[..., None]
    return rgb * (1 - m[..., None]) + np.clip(new, 0, 255) * m[..., None], alpha * (1 - cut)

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

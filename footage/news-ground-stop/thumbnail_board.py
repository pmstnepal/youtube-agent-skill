"""News Short thumbnail v2 (1080x1920): a departures board stopped dead, stamped GROUNDED.

    python thumbnail_board.py   -> out/thumb/thumbnail-board.jpg

Everything on it is true for the night: every US airport was under the ground stop, and "3,500
planes in the air" is Sec. Duffy's figure. No airline names or flight numbers - the board is an
illustration, not a photo of a real one. The host is the same stage as thumbnail.py.
"""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ep02-discipline"))
sys.path.insert(0, os.path.join(HERE, "..", "ep03-agree"))
from host_matte import Matte  # noqa: E402
from mic_layer import layer   # noqa: E402
import look                   # noqa: E402

T = os.path.join(HERE, "out", "thumb")
KIT = os.path.join(os.path.expanduser("~"), ".claude", "youtube", "host")
W, H = 1080, 1920
AMBER, WHITE, INK, RED = (255, 179, 92), (255, 255, 255), (20, 12, 8), (254, 82, 82)
FLAP = (255, 196, 40)                                   # split-flap yellow
F = lambda name, size: ImageFont.truetype("C:/Windows/Fonts/" + name, size)
FACE_TOP, SCALE = 900, 1.0
BOARD = (40, 250, 1040, 900)                            # x0, y0, x1, y1
ROWS = [("NEW YORK", "GROUND STOP"), ("CHICAGO", "GROUND STOP"), ("ATLANTA", "GROUND STOP"),
        ("DALLAS", "GROUND STOP"), ("LOS ANGELES", "GROUND STOP"), ("DENVER", "GROUND STOP")]

os.makedirs(T, exist_ok=True)
k = np.linspace(0, 1, H)[:, None, None]
bg = (np.array([14, 10, 12]) * (1 - k) + np.array([58, 30, 18]) * k).astype(np.uint8)
img = Image.fromarray(np.repeat(bg, W, axis=1), "RGB")

# host, lower half - same stage as the video
host = json.load(open(os.path.join(KIT, "host.json")))
rgb = np.asarray(Image.open(os.path.join(KIT, host["approved_portrait"]["image"])).convert("RGB").resize((1000, 1360), Image.LANCZOS))
m = Matte()
for _ in range(6):
    a = m(rgb)
A = a[..., None]; mic = np.asarray(layer(), np.float32); ma = mic[..., 3:] / 255
stage = look.warm((rgb * A + look.backdrop(0) * (1 - A)) * (1 - ma) + mic[..., :3] * ma, 0)
stage = Image.fromarray(stage.astype(np.uint8)).resize((round(1000 * SCALE * 1.08), round(1360 * SCALE * 1.08)), Image.LANCZOS)
x0 = (stage.width - W) // 2
stage = stage.crop((x0, 0, x0 + W, min(stage.height, H - FACE_TOP)))
ramp = np.clip(np.arange(stage.height) / 200, 0, 1)
img.paste(stage, (0, FACE_TOP), Image.fromarray((ramp * 255).astype(np.uint8)[:, None].repeat(W, 1), "L"))

d = ImageDraw.Draw(img)

# the board: dark housing, a header strip, split-flap rows
x0, y0, x1, y1 = BOARD
d.rounded_rectangle((x0 - 10, y0 - 10, x1 + 10, y1 + 10), radius=26, fill=(48, 48, 52))
d.rounded_rectangle(BOARD, radius=20, fill=(10, 10, 12))
d.rectangle((x0, y0 + 18, x1, y0 + 100), fill=(22, 22, 26))
d.text((x0 + 36, y0 + 59), "DEPARTURES", font=F("bahnschrift.ttf", 56), fill=WHITE, anchor="lm")
# plane glyph next to the header: fuselage, wings, tail
px, py = x1 - 90, y0 + 59
d.polygon([(px - 52, py + 4), (px + 48, py - 4), (px + 58, py), (px + 48, py + 6), (px - 52, py + 10)], fill=WHITE)
d.polygon([(px + 2, py + 2), (px - 26, py + 40), (px - 12, py + 40), (px + 22, py + 4)], fill=WHITE)
d.polygon([(px + 2, py), (px - 22, py - 32), (px - 10, py - 32), (px + 22, py - 2)], fill=WHITE)
d.polygon([(px - 50, py + 4), (px - 62, py - 18), (px - 52, py - 18), (px - 36, py + 4)], fill=WHITE)
row_h = (y1 - y0 - 130) / len(ROWS)
for i, (city, status) in enumerate(ROWS):
    ry = y0 + 120 + i * row_h + row_h / 2
    for cx in range(x0 + 30, x1 - 30, 46):                     # the flap tiles
        d.rectangle((cx, ry - row_h * 0.38, cx + 40, ry + row_h * 0.38), fill=(26, 26, 30))
    d.line((x0 + 30, ry, x1 - 30, ry), fill=(6, 6, 8), width=2)    # the flap split
    d.text((x0 + 44, ry), city, font=F("consolab.ttf", 50), fill=FLAP, anchor="lm")
    d.text((x1 - 44, ry), status, font=F("consolab.ttf", 50), fill=RED, anchor="rm")

# the stamp: red, rotated, slightly rough
stamp = Image.new("RGBA", (820, 220), (0, 0, 0, 0)); sd = ImageDraw.Draw(stamp)
sd.rounded_rectangle((10, 10, 810, 210), radius=24, outline=RED + (255,), width=16)
sd.text((410, 112), "GROUNDED", font=F("ariblk.ttf", 112), fill=RED + (255,), anchor="mm")
rough = (np.random.default_rng(7).random((220, 820)) > 0.12).astype(np.uint8) * 255
alpha = np.minimum(np.asarray(stamp)[..., 3], rough)
stamp.putalpha(Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(0.8)))
stamp = stamp.rotate(-9, expand=True, resample=Image.BICUBIC)
img.paste(stamp, ((W - stamp.width) // 2, 470), stamp)

# headline above the board, the hook below it
d.rounded_rectangle((W // 2 - 200, 60, W // 2 + 200, 130), radius=35, fill=RED)
d.text((W // 2, 95), "NEWS UPDATE", font=F("arialbd.ttf", 44), fill=WHITE, anchor="mm")
d.text((W // 2, 150), "EVERY US AIRPORT", font=F("ariblk.ttf", 74), fill=WHITE, stroke_width=6, stroke_fill=INK, anchor="ma")
d.text((W // 2, 940), "3,500 PLANES", font=F("ariblk.ttf", 128), fill=AMBER, stroke_width=10, stroke_fill=INK, anchor="ma")
d.text((W // 2, 1090), "WERE IN THE AIR", font=F("ariblk.ttf", 76), fill=WHITE, stroke_width=8, stroke_fill=INK, anchor="ma")
d.rounded_rectangle((W // 2 - 210, 1780, W // 2 + 210, 1870), radius=45, fill=AMBER)
d.text((W // 2, 1825), "PMST Nepal", font=F("arialbd.ttf", 50), fill=INK, anchor="mm")

out = os.path.join(T, "thumbnail-board.jpg")
img.save(out, quality=90)
print(out, os.path.getsize(out) // 1024, "KB")

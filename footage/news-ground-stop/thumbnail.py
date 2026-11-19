"""News Short thumbnail (1080x1920): the headline on top, the host below - same shot as the video.

    python thumbnail.py   -> out/thumb/thumbnail.jpg

The host is the approved portrait through the video's pipeline (matte, backdrop, mic, warm light),
as in ep04's thumbnail_portrait.py, without the AI particles - this one has no AI character.
"""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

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
FONTS = "C:/Windows/Fonts/"
FACE_TOP, SCALE = 640, 1.18

os.makedirs(T, exist_ok=True)
k = np.linspace(0, 1, H)[:, None, None]
bg = (np.array([18, 12, 10]) * (1 - k) + np.array([58, 32, 16]) * k).astype(np.uint8)
img = Image.fromarray(np.repeat(bg, W, axis=1), "RGB")

host = json.load(open(os.path.join(KIT, "host.json")))
rgb = np.asarray(Image.open(os.path.join(KIT, host["approved_portrait"]["image"])).convert("RGB").resize((1000, 1360), Image.LANCZOS))
m = Matte()
for _ in range(6):
    a = m(rgb)
A = a[..., None]; mic = np.asarray(layer(), np.float32); ma = mic[..., 3:] / 255
stage = rgb * A + look.backdrop(0) * (1 - A)
stage = look.warm(stage * (1 - ma) + mic[..., :3] * ma, 0)
stage = Image.fromarray(stage.astype(np.uint8)).resize((round(1000 * SCALE), round(1360 * SCALE)), Image.LANCZOS)
x0 = (stage.width - W) // 2
stage = stage.crop((x0, 0, x0 + W, min(stage.height, H - FACE_TOP)))
ramp = np.clip(np.arange(stage.height) / 220, 0, 1)
img.paste(stage, (0, FACE_TOP), Image.fromarray((ramp * 255).astype(np.uint8)[:, None].repeat(W, 1), "L"))

d = ImageDraw.Draw(img)
def text(xy, s, size, fill, font="ariblk.ttf", stroke=8, anchor="ma"):
    d.text(xy, s, font=ImageFont.truetype(FONTS + font, size), fill=fill, stroke_width=stroke,
           stroke_fill=INK, anchor=anchor)

d.rounded_rectangle((W // 2 - 200, 80, W // 2 + 200, 150), radius=35, fill=RED)
d.text((W // 2, 115), "NEWS UPDATE", font=ImageFont.truetype(FONTS + "arialbd.ttf", 44), fill=WHITE, anchor="mm")
text((W // 2, 185), "US FLIGHTS", 130, WHITE)
text((W // 2, 315), "GROUNDED", 150, AMBER, stroke=10)
text((W // 2, 500), "3:36 PM - 8:15 PM ET", 64, WHITE, "arialbd.ttf", 6)
d.rounded_rectangle((W // 2 - 210, 1780, W // 2 + 210, 1870), radius=45, fill=AMBER)
d.text((W // 2, 1825), "PMST Nepal", font=ImageFont.truetype(FONTS + "arialbd.ttf", 50), fill=INK, anchor="mm")

out = os.path.join(T, "thumbnail.jpg")
img.save(out, quality=90)
print(out, os.path.getsize(out) // 1024, "KB")

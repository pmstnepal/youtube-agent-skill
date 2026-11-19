"""EP01 thumbnail (1280x720): your face right, the AI orb, the question left.

    python thumbnail.py   -> out/thumb/thumbnail.jpg
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "out", "thumb")
W, H = 1280, 720
TEAL, VIOLET, WHITE, INK = (94, 234, 212), (167, 139, 250), (255, 255, 255), (11, 16, 32)
FONTS = "C:/Windows/Fonts/"

# background: navy -> violet diagonal
y, x = np.mgrid[0:H, 0:W].astype(np.float32)
k = np.clip((x / W) * 0.6 + (y / H) * 0.4, 0, 1)[..., None]
bg = (np.array([11, 16, 32]) * (1 - k) + np.array([40, 20, 82]) * k).astype(np.uint8)
img = Image.fromarray(bg, "RGB")

# glow for the orb goes down first, so it never tints the face
gm = Image.new("L", (W, H), 0)
ImageDraw.Draw(gm).ellipse((380, 430, 720, 770), fill=140)
img = Image.composite(Image.new("RGB", (W, H), VIOLET), img, gm.filter(ImageFilter.GaussianBlur(55)))

# face: right side, only its left edge fades into the background
face = Image.open(os.path.join(T, "face.png")).convert("RGB")       # 1000x1000
face = face.crop((90, 40, 810, 940)).resize((576, 720), Image.LANCZOS)
ramp = np.clip(np.arange(576) / 110, 0, 1)
mask = Image.fromarray((ramp * 255).astype(np.uint8)[None, :].repeat(720, 0), "L")
img.paste(face, (W - 576, 0), mask)

# orb: cut from the AI stage with a soft circular mask, between the words and the face
orb = Image.open(os.path.join(T, "orb.png")).convert("RGB")         # 1000x1360, orb centre ~(500, 598)
orb = orb.crop((150, 248, 850, 948)).resize((230, 230), Image.LANCZOS)
om = Image.new("L", (230, 230), 0); ImageDraw.Draw(om).ellipse((6, 6, 224, 224), fill=255)
img.paste(orb, (440, 485), om.filter(ImageFilter.GaussianBlur(8)))

d = ImageDraw.Draw(img)
def text(xy, s, size, fill, font="ariblk.ttf", stroke=6):
    d.text(xy, s, font=ImageFont.truetype(FONTS + font, size), fill=fill, stroke_width=stroke, stroke_fill=INK)

text((64, 56), "I  ASKED  AI", 46, TEAL, "arialbd.ttf", 0)
text((58, 120), "HOW DO I", 104, WHITE)
text((58, 238), "STOP", 132, WHITE)
text((58, 380), "SCROLLING?", 100, TEAL)
# brand pill
d.rounded_rectangle((60, 600, 330, 662), radius=31, fill=TEAL)
d.text((195, 631), "PMST Nepal", font=ImageFont.truetype(FONTS + "arialbd.ttf", 32), fill=INK, anchor="mm")

out = os.path.join(T, "thumbnail.jpg")
img.save(out, quality=92)
print(out, os.path.getsize(out) // 1024, "KB")

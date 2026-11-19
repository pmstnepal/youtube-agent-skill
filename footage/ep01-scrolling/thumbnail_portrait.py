"""EP01 Shorts thumbnail (1080x1920 portrait): the question on top, your face below, the orb between.

    python thumbnail_portrait.py   -> out/thumb/thumbnail-portrait.jpg
Uses face.png / orb.png already pulled into out/thumb by the landscape thumbnail step.
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "out", "thumb")
W, H = 1080, 1920
TEAL, VIOLET, WHITE, INK = (94, 234, 212), (167, 139, 250), (255, 255, 255), (11, 16, 32)
FONTS = "C:/Windows/Fonts/"
FACE_TOP = 700

# background: navy -> violet, top to bottom
k = np.clip(np.linspace(0, 1, H), 0, 1)[:, None, None]
bg = (np.array([11, 16, 32]) * (1 - k) + np.array([40, 20, 82]) * k).astype(np.uint8)
img = Image.fromarray(np.repeat(bg, W, axis=1), "RGB")

# orb glow first, so it never tints the face
gm = Image.new("L", (W, H), 0)
ImageDraw.Draw(gm).ellipse((700, 760, 1100, 1160), fill=150)
img = Image.composite(Image.new("RGB", (W, H), VIOLET), img, gm.filter(ImageFilter.GaussianBlur(60)))

# face: full width, its top edge fading into the background
face = Image.open(os.path.join(T, "face.png")).convert("RGB")       # 1000x1000
face = face.resize((1300, 1300), Image.LANCZOS).crop((45, 0, 1125, 1300))   # face centred (it sits left of centre in the frame)
ramp = np.clip(np.arange(1300) / 160, 0, 1)
mask = Image.fromarray((ramp * 255).astype(np.uint8)[:, None].repeat(W, 1), "L")
img.paste(face, (0, FACE_TOP), mask)

# orb, on the wall right of your head
orb = Image.open(os.path.join(T, "orb.png")).convert("RGB")         # 1000x1360, orb centre ~(500, 598)
orb = orb.crop((150, 248, 850, 948)).resize((300, 300), Image.LANCZOS)
om = Image.new("L", (300, 300), 0); ImageDraw.Draw(om).ellipse((8, 8, 292, 292), fill=255)
img.paste(orb, (760, 810), om.filter(ImageFilter.GaussianBlur(10)))

d = ImageDraw.Draw(img)
def text(xy, s, size, fill, font="ariblk.ttf", stroke=8, anchor="ma"):
    d.text(xy, s, font=ImageFont.truetype(FONTS + font, size), fill=fill, stroke_width=stroke,
           stroke_fill=INK, anchor=anchor)

text((W // 2, 120), "I  ASKED  AI", 64, TEAL, "arialbd.ttf", 0)
text((W // 2, 215), "HOW DO I", 150, WHITE)
text((W // 2, 375), "STOP", 190, WHITE)
text((W // 2, 590), "SCROLLING?", 132, TEAL, anchor="ma")
# brand pill, on the shirt below the face
d.rounded_rectangle((W // 2 - 210, 1780, W // 2 + 210, 1870), radius=45, fill=TEAL)
d.text((W // 2, 1825), "PMST Nepal", font=ImageFont.truetype(FONTS + "arialbd.ttf", 50), fill=INK, anchor="mm")

out = os.path.join(T, "thumbnail-portrait.jpg")
img.save(out, quality=90)
print(out, os.path.getsize(out) // 1024, "KB")

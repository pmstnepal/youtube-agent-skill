"""EP02 Shorts thumbnail (1080x1920 portrait): the question on top, the host below, the orb beside.

    python thumbnail_portrait.py   -> out/thumb/thumbnail-portrait.jpg

Same layout as ep01. The face is the approved portrait from the host kit (sharp, real teeth),
cut out with the same matte as the video, so the thumbnail and the Short show the same face.
"""
import json, os, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from host_matte import Matte

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "out", "thumb")
KIT = os.path.join(os.path.expanduser("~"), ".claude", "youtube", "host")
W, H = 1080, 1920
TEAL, VIOLET, WHITE, INK = (94, 234, 212), (167, 139, 250), (255, 255, 255), (11, 16, 32)
FONTS = "C:/Windows/Fonts/"
FACE_TOP, FACE_W = 640, 1180
ORB_AT = 20.0                       # seconds into ai_stage.mp4 - mid "Motivation is weather", orb lit

os.makedirs(T, exist_ok=True)

# background: navy -> violet, top to bottom
k = np.linspace(0, 1, H)[:, None, None]
bg = (np.array([11, 16, 32]) * (1 - k) + np.array([40, 20, 82]) * k).astype(np.uint8)
img = Image.fromarray(np.repeat(bg, W, axis=1), "RGB")

# orb glow first, so it never tints the face
gm = Image.new("L", (W, H), 0)
ImageDraw.Draw(gm).ellipse((720, 700, 1120, 1100), fill=150)
img = Image.composite(Image.new("RGB", (W, H), VIOLET), img, gm.filter(ImageFilter.GaussianBlur(60)))

# host: the approved portrait, matted (a few passes so the recurrent matte settles on a still)
host = json.load(open(os.path.join(KIT, "host.json")))
face = Image.open(os.path.join(KIT, host["approved_portrait"]["image"])).convert("RGB")
face = face.resize((FACE_W, round(face.height * FACE_W / face.width)), Image.LANCZOS)
rgb, m = np.asarray(face), Matte()
for _ in range(6):
    alpha = m(rgb)
alpha = Image.fromarray((alpha * 255).astype(np.uint8), "L")
img.paste(face.crop(((FACE_W - W) // 2, 0, (FACE_W + W) // 2, face.height)), (0, FACE_TOP),
          alpha.crop(((FACE_W - W) // 2, 0, (FACE_W + W) // 2, face.height)))

# orb, on the wall right of the head
orb_png = os.path.join(T, "orb.png")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(ORB_AT), "-i", os.path.join(HERE, "out", "ai_stage.mp4"),
                "-frames:v", "1", orb_png], check=True)
orb = Image.open(orb_png).convert("RGB")                               # 1000x1360, orb centre ~(500, 598)
orb = orb.crop((150, 248, 850, 948)).resize((300, 300), Image.LANCZOS)
om = Image.new("L", (300, 300), 0); ImageDraw.Draw(om).ellipse((22, 22, 278, 278), fill=255)   # inside the stage edge, so no square shows
img.paste(orb, (770, 760), om.filter(ImageFilter.GaussianBlur(10)))

d = ImageDraw.Draw(img)
def text(xy, s, size, fill, font="ariblk.ttf", stroke=8, anchor="ma"):
    d.text(xy, s, font=ImageFont.truetype(FONTS + font, size), fill=fill, stroke_width=stroke,
           stroke_fill=INK, anchor=anchor)

text((W // 2, 110), "I  ASKED  AI", 64, TEAL, "arialbd.ttf", 0)
text((W // 2, 200), "MOTIVATION", 140, WHITE)
text((W // 2, 360), "OR", 110, WHITE)
text((W // 2, 480), "DISCIPLINE?", 134, TEAL)
# brand pill, on the shirt below the face
d.rounded_rectangle((W // 2 - 210, 1780, W // 2 + 210, 1870), radius=45, fill=TEAL)
d.text((W // 2, 1825), "PMST Nepal", font=ImageFont.truetype(FONTS + "arialbd.ttf", 50), fill=INK, anchor="mm")

out = os.path.join(T, "thumbnail-portrait.jpg")
img.save(out, quality=90)
print(out, os.path.getsize(out) // 1024, "KB")

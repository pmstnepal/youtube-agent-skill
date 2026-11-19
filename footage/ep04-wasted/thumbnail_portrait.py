"""EP04 Shorts thumbnail (1080x1920 portrait): the number on top, the host below, the AI's particles beside.

    python thumbnail_portrait.py   -> out/thumb/thumbnail-portrait.jpg

The host is the approved portrait put through the same pipeline as the video - matte, the portrait's
own shirt, this episode's backdrop (look.py), the mic, the warm light - so the thumbnail is the same shot as
the Short. The particles come from fx/particles-test.mp4 (ai_particles.py run on voice/ai2), which
exists before the episode is built; the build uses this thumbnail as its cover frame.
"""
import json, os, subprocess, sys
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
AMBER, WHITE, INK = (255, 179, 92), (255, 255, 255), (20, 12, 8)
FONTS = "C:/Windows/Fonts/"
FACE_TOP, SCALE = 600, 1.18          # the stage (1000x1360) scaled up, its top fading into the background
AI_SRC, AI_AT = os.path.join(HERE, "fx", "particles-test.mp4"), 6.4

os.makedirs(T, exist_ok=True)

# background: warm near-black -> deep brown, top to bottom
k = np.linspace(0, 1, H)[:, None, None]
bg = (np.array([18, 12, 10]) * (1 - k) + np.array([58, 32, 16]) * k).astype(np.uint8)
img = Image.fromarray(np.repeat(bg, W, axis=1), "RGB")

# host stage: portrait -> matte -> shirt -> backdrop -> mic -> warm light, exactly like the video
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

# the AI's particles, on the wall right of the head
ai_png = os.path.join(T, "ai.png")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(AI_AT), "-i", AI_SRC, "-frames:v", "1", ai_png], check=True)
ai = Image.open(ai_png).convert("RGB").crop((200, 298, 800, 898)).resize((340, 340), Image.LANCZOS)   # centre (500, 598)
am = Image.new("L", (340, 340), 0); ImageDraw.Draw(am).ellipse((20, 20, 320, 320), fill=255)
img.paste(ai, (730, 640), am.filter(ImageFilter.GaussianBlur(18)))

d = ImageDraw.Draw(img)
def text(xy, s, size, fill, font="ariblk.ttf", stroke=8, anchor="ma"):
    d.text(xy, s, font=ImageFont.truetype(FONTS + font, size), fill=fill, stroke_width=stroke,
           stroke_fill=INK, anchor=anchor)

text((W // 2, 100), "I  ASKED  AI  TO  COUNT", 58, AMBER, "arialbd.ttf", 0)
text((W // 2, 185), "8 YEARS", 196, WHITE, stroke=10)
text((W // 2, 430), "GONE?", 124, AMBER)
# brand pill, on the shirt below the face
d.rounded_rectangle((W // 2 - 210, 1780, W // 2 + 210, 1870), radius=45, fill=AMBER)
d.text((W // 2, 1825), "PMST Nepal", font=ImageFont.truetype(FONTS + "arialbd.ttf", 50), fill=INK, anchor="mm")

out = os.path.join(T, "thumbnail-portrait.jpg")
img.save(out, quality=90)
print(out, os.path.getsize(out) // 1024, "KB")

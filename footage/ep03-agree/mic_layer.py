"""The podcast mic as a fixed layer over the host card (1000x1360).

    python mic_layer.py      -> mic/mic-stage.png (RGBA, stage size) + mic/mic-check.jpg

The mic is your real one, cut out of the ep02 footage (mic/mic.png, from mic/frame.png). It goes on
top of the finished avatar clip - never on the photo before animation, or the model cannot see the
mouth. Placed over the lower-left half of the mouth so the upper lip and the movement stay visible.
"""
import os
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1000, 1360
HEAD = (152, 202)            # grille centre inside mic.png
AT, SCALE = (440, 775), 0.62  # grille centre on the stage, size vs the original frame
ARM_SLOPE = 0.2              # the boom arm drops 0.2 px per px towards the right edge

def layer():
    mic = Image.open(os.path.join(HERE, "mic", "mic.png")).convert("RGBA")
    mic = mic.resize((round(mic.width * SCALE), round(mic.height * SCALE)), Image.LANCZOS)
    a = np.asarray(mic, np.float32).copy()
    # neutral black: the cut-out came from warmer light than the graded avatar
    lum = a[..., :3].mean(2, keepdims=True)
    a[..., :3] = lum * np.array([0.96, 0.98, 1.06]) * 0.92
    out = np.zeros((H, W, 4), np.float32)
    x0, y0 = round(AT[0] - HEAD[0] * SCALE), round(AT[1] - HEAD[1] * SCALE)
    h, w = min(H - y0, a.shape[0]), min(W - x0, a.shape[1])
    out[y0:y0 + h, x0:x0 + w] = a[:h, :w]
    # the arm and the cable were cut by the edge of the original frame: carry them on to the stage edge
    edge = x0 + w - 1
    col = out[:, edge].copy()
    for x in range(edge + 1, W):
        out[:, x] = np.roll(col, round((x - edge) * ARM_SLOPE), axis=0)
    return Image.fromarray(out.clip(0, 255).astype(np.uint8), "RGBA")

if __name__ == "__main__":
    m = layer(); m.save(os.path.join(HERE, "mic", "mic-stage.png"))
    st = Image.open(os.path.join(HERE, "mic", "stage.png")).convert("RGB")
    st.paste(m, (0, 0), m); st.crop((100, 250, 1000, 1360)).save(os.path.join(HERE, "mic", "mic-check.jpg"), quality=88)
    print("mic/mic-stage.png")

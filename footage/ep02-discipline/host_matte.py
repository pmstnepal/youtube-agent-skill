"""EP02 host card: your take aligned to the guide, colour-graded, background taken to near black.

    python host_matte.py --test     -> analysis/matte-test.jpg (before/after stills, quick)
    python host_matte.py            -> out/host_ep02.mp4 (1000x1360, 30 fps, guide length)

Alignment: the guide track (played aloud while filming) starts OFFSET seconds into the camera
clip - found by cross-correlating the camera audio with guide/ep02-guide.wav.
Matting: RobustVideoMatting (mobilenetv3, ONNX, CPU); it keeps state between frames, so edges
stay stable instead of flickering.
"""
import json, os, subprocess, sys, time
import numpy as np
import onnxruntime as ort

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "raw", "C0100.MP4")
MODEL = os.path.join(HERE, "..", "models", "rvm", "rvm_mobilenetv3_fp32.onnx")
OFFSET = 21.716          # guide t=0 in camera time
CAM_END = 95.5           # past this you reach for the camera; the last clean frame is held
W, H, FPS = 1000, 1360, 30
# portrait crop around you (face ~x1680 in the 3840 frame), then a gentle grade:
# a touch more contrast and colour, lifted mids, light sharpening
LOOK = ("crop=1588:2160:886:0,scale=1000:1360:flags=lanczos,fps=30,"
        "eq=contrast=1.10:saturation=1.12:gamma=1.03,colorbalance=rm=-0.02:bm=0.02,unsharp=5:5:0.5")
BG = np.array([10, 12, 22], np.float32)       # near-black navy, matches the channel's dark look

def frames(start, dur):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", SRC,
                          "-vf", LOOK, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    n = W * H * 3
    while True:
        buf = p.stdout.read(n)
        if len(buf) < n:
            break
        yield np.frombuffer(buf, np.uint8).reshape(H, W, 3)
    p.wait()

class Matte:
    def __init__(self):
        self.s = ort.InferenceSession(MODEL, providers=["CPUExecutionProvider"])
        self.rec = [np.zeros((1, 1, 1, 1), np.float32)] * 4
        self.dsr = np.array([0.375], np.float32)

    def __call__(self, rgb):
        src = (rgb.astype(np.float32) / 255).transpose(2, 0, 1)[None]
        fgr, pha, *self.rec = self.s.run(None, {"src": src, "r1i": self.rec[0], "r2i": self.rec[1],
                                                "r3i": self.rec[2], "r4i": self.rec[3], "downsample_ratio": self.dsr})
        return pha[0, 0]

def composite(rgb, alpha):
    a = alpha[..., None]
    bg = BG + rgb.astype(np.float32) * 0.06          # a faint trace of the room keeps it from looking cut out
    return np.clip(rgb * a + bg * (1 - a), 0, 255).astype(np.uint8)

if __name__ == "__main__":
    total = json.load(open(os.path.join(HERE, "guide", "timeline.json")))["total"]
    m = Matte()
    if "--test" in sys.argv:
        from PIL import Image
        tiles = []
        for t in (5.0, 20.0, 40.0, 60.0):           # guide time
            for i, f in enumerate(frames(OFFSET + t - 1.0, 1.0)):   # warm the recurrent state for a second
                alpha = m(f)
            tiles.append(np.concatenate([f, composite(f, alpha)], 1))
        Image.fromarray(np.concatenate(tiles, 0)).resize((800, 1088 * 2)).save(os.path.join(HERE, "analysis", "matte-test.jpg"), quality=88)
        print("analysis/matte-test.jpg")
        sys.exit(0)

    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    out = os.path.join(HERE, "out", "host_ep02.mp4")
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-vf", "tpad=stop_mode=clone:stop_duration=10",
                           "-t", f"{total:.3f}", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", out],
                          stdin=subprocess.PIPE)
    t0, n = time.time(), 0
    for f in frames(OFFSET, min(total, CAM_END - OFFSET)):
        ff.stdin.write(composite(f, m(f)).tobytes()); n += 1
        if n % 150 == 0:
            print(f"  {n / FPS:5.1f}s rendered ({n / (time.time() - t0):.1f} fps)", flush=True)
    ff.stdin.close(); ff.wait()
    print(f"done: {out}  {n} frames")

"""EP02 host card from the approved portrait (yt-host) instead of the filmed take.

    python host_avatar.py          -> cost of each window, nothing sent
    python host_avatar.py --go     -> host-avatar/w*.mp4 (paid), then out/host_ep02_avatar.mp4

One clip per stretch of time you are on screen. A window runs from cut to cut (the middle of the gaps
either side), so the clip already holds the pauses around your line and nothing is frozen. The AI
lines are covered by the orb, so they need no clip. Windows stay under the 15 s per-job limit.
The card is guide-timed like host_ep02.mp4, so build.py swaps one for the other.
"""
import json, os, subprocess, sys, time, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from host_matte import Matte, composite, W, H, FPS          # noqa: E402  (same matte + background as the filmed card)

AVATAR = os.path.join(HERE, "..", "..", "skills", "yt-host", "avatar.py")
WORK = os.path.join(HERE, "host-avatar")
GRADE = "eq=contrast=1.06:saturation=1.08:gamma=1.0,unsharp=5:5:0.3"
SR = 44100

g = json.load(open(os.path.join(HERE, "guide", "timeline.json")))
L = {l["stem"]: l for l in g["lines"]}
mid = lambda a, b: (L[a]["end"] + L[b]["start"]) / 2
WINDOWS = [                                                  # guide time, seconds
    (g["count_in"] - 0.4, mid("you2", "ai1")),               # you1 + you2
    (mid("ai1", "you3"), mid("you3", "ai2")),
    (mid("ai2", "you4"), mid("you4", "ai3")),
    (mid("ai3", "you5"), mid("you5", "you6")),
    (mid("you5", "you6"), g["total"]),                       # you6 + the end-card tail
]

def guide_audio():
    with wave.open(os.path.join(HERE, "guide", "ep02-guide.wav")) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16)

def clip_frames(path, n):
    """Exactly n frames at 30 fps, stage size; a short clip holds its last frame."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-vf", f"fps={FPS},scale={W}:{H}:flags=lanczos,{GRADE}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    last, k = None, 0
    while k < n:
        buf = p.stdout.read(W * H * 3)
        if len(buf) < W * H * 3:
            break
        last = np.frombuffer(buf, np.uint8).reshape(H, W, 3); k += 1
        yield last
    p.stdout.close(); p.wait()
    for _ in range(n - k):
        yield last

if __name__ == "__main__":
    os.makedirs(WORK, exist_ok=True)
    audio = guide_audio()
    clips = []
    for i, (a, b) in enumerate(WINDOWS):
        wav, mp4 = os.path.join(WORK, f"w{i}.wav"), os.path.join(WORK, f"w{i}.mp4")
        with wave.open(wav, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes(audio[int(a * SR):int(b * SR)].tobytes())
        clips.append(mp4)
        if os.path.exists(mp4):
            print(f"w{i}: done"); continue
        args = [sys.executable, AVATAR, wav, mp4] + (["--go"] if "--go" in sys.argv else [])
        subprocess.run(args, check=True)
    if not all(os.path.exists(c) for c in clips):
        sys.exit("dry run - add --go to generate")

    # the card on the guide timeline: frames before the first window and between windows hold the
    # nearest clip frame; the orb covers those stretches anyway
    fw = [(round(a * FPS), round(b * FPS)) for a, b in WINDOWS]
    total = round(g["total"] * FPS)
    out = os.path.join(HERE, "out", "host_ep02_avatar.mp4")
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", out],
                          stdin=subprocess.PIPE)
    m, n, t0, held = Matte(), 0, time.time(), None
    def put(rgb):
        global n
        ff.stdin.write(composite(rgb, m(rgb)).tobytes()); n += 1
        if n % 300 == 0:
            print(f"  {n / FPS:5.1f}s ({n / (time.time() - t0):.1f} fps)", flush=True)
    for (s, e), clip in zip(fw, clips):
        frames = clip_frames(clip, e - s)
        first = next(frames)
        while n < s:
            put(held if held is not None else first)
        put(first)
        for f in frames:
            put(f); held = f
    while n < total:
        put(held)
    ff.stdin.close(); ff.wait()
    print(f"done: {out}  {n} frames")

"""EP04 host card: the approved portrait (yt-host) talking, the podcast mic on top.

    python host_avatar.py          -> cost of each window, nothing sent
    python host_avatar.py --go     -> host-avatar/w*.mp4 (paid), then out/host_ep04.mp4

Windows are worked out from the timeline: each run of your lines, from the cut before it to the cut
after it (the middle of the gaps), split under the 15 s per-job limit. The AI lines are covered by
the orb, so they need no clip. Same matte and background as ep02; the mic goes on last, after the
background, so the matte never sees it. look.py sets this episode's light and backdrop; the shirt stays as in the approved portrait.
"""
import json, os, subprocess, sys, time, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ep02-discipline"))
sys.path.insert(0, os.path.join(HERE, "..", "ep03-agree"))           # the mic layer; look.py is this episode's own
from host_matte import Matte, W, H, FPS                     # noqa: E402
from mic_layer import layer                                 # noqa: E402
import look                                                 # noqa: E402  (shirt colour, warm light, backdrop)

AVATAR = os.path.join(HERE, "..", "..", "skills", "yt-host", "avatar.py")
WORK = os.path.join(HERE, "host-avatar")
GRADE = "eq=contrast=1.06:saturation=1.08:gamma=1.0,unsharp=5:5:0.3"
SR, MAX_JOB = 44100, 14.5

g = json.load(open(os.path.join(HERE, "guide", "timeline.json")))
L = g["lines"]
cut = lambda i: (L[i - 1]["end"] + L[i]["start"]) / 2        # the cut before line i
WINDOWS = []
for i, l in enumerate(L):
    if l["spk"] != "YOU" or (i and L[i - 1]["spk"] == "YOU"):
        continue
    j = i
    while j + 1 < len(L) and L[j + 1]["spk"] == "YOU":
        j += 1
    a = g["count_in"] - 0.4 if i == 0 else cut(i)
    b = g["total"] if j == len(L) - 1 else cut(j + 1)
    while b - a > MAX_JOB:                                   # split at a cut inside the run
        k = max(k for k in range(i + 1, j + 1) if cut(k) - a <= MAX_JOB)
        WINDOWS.append((a, cut(k))); a = cut(k)
    WINDOWS.append((a, b))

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
    with wave.open(os.path.join(HERE, "guide", "ep04-guide.wav")) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    clips = []
    for i, (a, b) in enumerate(WINDOWS):
        wav, mp4 = os.path.join(WORK, f"w{i}.wav"), os.path.join(WORK, f"w{i}.mp4")
        with wave.open(wav, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes(audio[int(a * SR):int(b * SR)].tobytes())
        clips.append(mp4)
        if os.path.exists(mp4):
            print(f"w{i}: done"); continue
        subprocess.run([sys.executable, AVATAR, wav, mp4] + (["--go"] if "--go" in sys.argv else []), check=True)
    if not all(os.path.exists(c) for c in clips):
        sys.exit(f"dry run - {sum(b - a for a, b in WINDOWS):.1f}s in {len(WINDOWS)} clips; add --go to generate")

    mic = np.asarray(layer(), np.float32)
    mic_rgb, mic_a = mic[..., :3], mic[..., 3:] / 255
    fw = [(round(a * FPS), round(b * FPS)) for a, b in WINDOWS]
    total = round(g["total"] * FPS)
    out = os.path.join(HERE, "out", "host_ep04.mp4"); os.makedirs(os.path.dirname(out), exist_ok=True)
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", out],
                          stdin=subprocess.PIPE)
    m, n, t0, held = Matte(), 0, time.time(), None
    def put(rgb):
        global n
        a = m(rgb); A = a[..., None]
        frame = rgb * A + look.backdrop(n) * (1 - A)              # the shirt as in the approved portrait
        frame = frame * (1 - mic_a) + mic_rgb * mic_a
        frame = look.warm(frame, n)
        ff.stdin.write(frame.astype(np.uint8).tobytes()); n += 1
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

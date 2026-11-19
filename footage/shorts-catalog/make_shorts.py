"""Shorts cut from PMST Nepal's own catalogue videos (Baini, Garibi, Maha Sagar, Hey Kancha live, the
Prashant Tamang interview). Same layout and audio chain as shorts-9to5/make_shorts.py, one SOURCES entry
per video.

    python make_shorts.py              -> out/<id>.mp4 + fx/<id>-sheet.jpg for every Short
    python make_shorts.py b1 g1        -> just those

Layout (1080x1920): a 4:5 crop of the picture in the middle (y 260-1610), a blurred copy behind it, the
hook on top, the credit under it. Nothing below y 1610, so YouTube's title bar never covers the picture.
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(HERE, "..", "personal")
OUT = os.path.join(HERE, "out")
FONT = "C\\:/Windows/Fonts/ariblk.ttf"
FONT2 = "C\\:/Windows/Fonts/arialbd.ttf"

# key: (file, source width, picture y, picture height, credit line)
SOURCES = {
    "baini": ("Baini (selin) - VTEN Ft. Pema Man Singh Tamang (Official).mp4", 1280, 0, 720,
              "Baini (Selin)  |  VTEN ft. Pema Man Singh Tamang"),
    "garibi": ("Garibi - Samir Ghishing _VTEN_ (Official Music Video).mp4", 1280, 0, 540,
               "Garibi  |  Samir Ghising (VTEN)"),
    "mahasagar": ("MAHA SAGAR _ Nima Rumba _ Celebrating 30+ Years _ Full music video.mp4", 1280, 46, 616,
                  "Maha Sagar  |  Nima Rumba"),
    "kancha": ("Live Performance-Hey Kancha by Sangita Shakya(Thapa) & Dharma Manandhar.mp4", 1280, 0, 720,
               "Hey Kancha (Live)  |  Sangita Shakya & Dharma Manandhar"),
    "prashant": ("Live Interview with Prashant Tamang ( Indian Idol Seasion 3 winner ) @ The Tenzing's Show _ Recorded.mp4",
                 1280, 0, 590, "Prashant Tamang  |  The Tenzing's Show"),     # 590: above the show's lower third
}

# id: (source, start, end, hook line 1, hook line 2, crop x-centre as a fraction of the frame)
# start/end snap to the quietest 20 ms within +-1 s (snap()), so no cut lands on a word or a beat
SHORTS = {
    "b1": ("baini", 70.9, 109.8, "11 MILLION VIEWS", "PIANO + RAP", 0.50),              # Pema's piano chorus
    "b2": ("baini", 169.5, 203.0, "BAINI (SELIN)", "VTEN x PEMA MAN SINGH TAMANG", 0.50),  # the story's turn
    "b3": ("baini", 215.0, 245.0, "VTEN", "BAINI (SELIN)", 0.50),
    "g1": ("garibi", 172.2, 205.2, "5.7 MILLION VIEWS", "GARIBI  ·  VTEN", 0.50),      # the streets verse
    "g2": ("garibi", 34.5, 58.5, "GARIBI", "THE CHORUS  ·  VTEN", 0.50),               # chorus (its dark title shot cut)
    "m1": ("mahasagar", 109.5, 142.0, "NIMA RUMBA", "30+ YEARS OF MUSIC", 0.50),       # the song kicks in
    "m2": ("mahasagar", 253.0, 285.0, "MAHA SAGAR", "NIMA RUMBA", 0.50),               # the snowfield
    "k1": ("kancha", 58.0, 95.0, "HEY KANCHA", "THE CLASSIC DUET, LIVE", 0.50),
    "k2": ("kancha", 125.0, 160.0, "HEY KANCHA  ·  LIVE", "DHARMA MANANDHAR", 0.50),
    # the interview: the show cuts to Prashant full-frame when he sings (tonal peaks at 20:45, 45:45, 49:45)
    "p1": ("prashant", 1238.0, 1272.0, "PRASHANT TAMANG", "INDIAN IDOL 3 WINNER", 0.47),
    "p2": ("prashant", 2978.0, 3018.0, "PRASHANT TAMANG", "LIVE ON THE TENZING'S SHOW", 0.47),
    "p3": ("prashant", 2735.0, 2772.0, "PRASHANT TAMANG", "INDIAN IDOL 3 WINNER", 0.47),
}
WIDE = {}          # id: (start, end) in source seconds shown full-width instead of cropped
PUSH = {}          # id: n -> a slow push-in over the last n seconds
DROP = {}          # id: (start, end) source span cut out

def fit(text, size, max_w=960):
    """Largest font size <= size at which the hook line fits inside max_w px (Arial Black)."""
    from PIL import ImageFont
    while size > 30 and ImageFont.truetype("C:/Windows/Fonts/ariblk.ttf", size).getlength(text) > max_w:
        size -= 2
    return size

def snap(path, t, r=1.0):
    """The quietest 20 ms point within +-r s of t (a gap between phrases or beats)."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t - r)}", "-t", f"{2 * r}", "-i", path,
                          "-f", "s16le", "-ac", "1", "-ar", "8000", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32)
    e = (a[:len(a) // 160 * 160].reshape(-1, 160) ** 2).mean(1)
    return round(max(0, t - r) + (int(e.argmin()) * 160 + 80) / 8000, 2)

def esc(s):
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’")

def build(key):
    src, a, b, h1, h2, cx = SHORTS[key]
    file, sw, pic_y, pic_h, credit = SOURCES[src]
    a, b = snap(os.path.join(SRC_DIR, file), a), snap(os.path.join(SRC_DIR, file), b)
    d = b - a
    w0, w1 = WIDE.get(key, (0, 0))
    wide = f"between(t,{w0 - a:.2f},{w1 - a:.2f})" if key in WIDE else "0"
    cut_v = cut_a = push = ""
    if key in DROP:
        x0, x1 = DROP[key][0] - a, DROP[key][1] - a
        cut_v = f"select='not(between(t,{x0:.2f},{x1:.2f}))',setpts=N/FRAME_RATE/TB,"
        cut_a = (f"asplit[p0][q0];[p0]atrim=0:{x0:.2f}[p1];[q0]atrim={x1:.2f},asetpts=PTS-STARTPTS[q1];"
                 f"[p1][q1]acrossfade=d=0.06,")              # a hard audio splice clicks
        d -= x1 - x0
    if key in PUSH:
        t0 = d - PUSH[key]
        z = f"(1+0.10*max(0,t-{t0:.2f})/{PUSH[key]})"
        push = (f",scale=w='trunc(1080*{z}/2)*2':h='trunc(1350*{z}/2)*2':eval=frame:flags=lanczos,"
                f"crop=1080:1350:'(iw-1080)/2':'(ih-1350)/2'")
    cw = round(pic_h * 4 / 5)                        # 4:5 crop of the picture
    x = max(0, min(sw - cw, round(cx * sw - cw / 2)))
    wh = round(1080 * pic_h / sw)
    vf = (
        f"[0:v]{cut_v}crop={sw}:{pic_h}:0:{pic_y},split=3[f][g][w];"
        f"[g]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:3,eq=brightness=-0.18[bg];"
        f"[f]crop={cw}:{pic_h}:{x}:0,scale=1080:1350:flags=lanczos{push}[fg];"
        f"[w]scale=1080:{wh}:flags=lanczos[wd];"
        f"[bg][fg]overlay=0:260[c0];"
        f"[c0][wd]overlay=0:{260 + (1350 - wh) // 2}:enable='{wide}'[c1];[c1]"
        f"drawtext=fontfile='{FONT}':text='{esc(h1)}':fontsize={fit(h1, 72)}:fontcolor=white:borderw=6:bordercolor=black:x=(w-tw)/2:y=58,"
        f"drawtext=fontfile='{FONT}':text='{esc(h2)}':fontsize={fit(h2, 64)}:fontcolor=0xffb35c:borderw=6:bordercolor=black:x=(w-tw)/2:y=142,"
        f"drawtext=fontfile='{FONT2}':text='{esc(credit)}':fontsize={min(30, fit(credit, 30, 1000))}:fontcolor=white@0.8:x=(w-tw)/2:y=220,"
        f"fade=t=in:st=0:d=0.25,fade=t=out:st={d - 0.3:.2f}:d=0.3[v]"
    )
    af = f"[0:a]{cut_a}afade=t=in:st=0:d=0.3,afade=t=out:st={d - 0.6:.2f}:d=0.6,adeclick,lowpass=f=17000,loudnorm=I=-14:TP=-2:LRA=11,aresample=192000,alimiter=limit=0.63:level=false:attack=1:release=60,aresample=48000[a]"
    out = os.path.join(OUT, f"{key}.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a}", "-t", f"{d}", "-i", os.path.join(SRC_DIR, file),
                    "-filter_complex", vf + ";" + af, "-map", "[v]", "-map", "[a]", "-r", "30", "-t", f"{d:.2f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", out], check=True)
    sheet = os.path.join(HERE, "fx", f"{key}-sheet.jpg")
    n = 6
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", out, "-vf",
                    f"fps={n / d:.4f},scale=270:480,tile={n}x1", "-frames:v", "1", sheet], check=True)
    print(f"{key}: {d:.1f}s  {out}")

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True); os.makedirs(os.path.join(HERE, "fx"), exist_ok=True)
    for k in (sys.argv[1:] or SHORTS):
        build(k)

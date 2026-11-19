"""Four Shorts cut from the official "9 to 5" music video (PMST Nepal's own song, own footage).

    python make_shorts.py            -> out/s1..s4.mp4 + fx/s*-sheet.jpg (frames to check)
    python make_shorts.py s2         -> just that one

Layout (1080x1920): the 16:9 shot cropped to 4:5 in the middle (y 260-1610), a blurred copy of the
same shot behind it, the hook on top, the song credit under it. Nothing below y 1610, so YouTube's
title/channel bar never covers the picture. No lyric captions - the vocals are Nepali and an ASR
transcript of them is not reliable; the story is told by the picture.
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "personal", "9 to 5 - Pema Man Singh Tamang (Official) __ Guitar Tap & Solo.mp4")
OUT = os.path.join(HERE, "out")
FONT = "C\\:/Windows/Fonts/ariblk.ttf"
FONT2 = "C\\:/Windows/Fonts/arialbd.ttf"
PIC_Y, PIC_H = 86, 548                          # the picture inside the source's 2.35:1 letterbox (cropdetect)
CREDIT = "9 to 5  |  Pema Man Singh Tamang"

# id: (start, end, hook line 1, hook line 2, crop x-centre as a fraction of the 16:9 frame)
# WIDE: spans (seconds into the source) shown full-width instead of cropped - the title animation
SHORTS = {
    "s1": (12.0, 50.5, "WHEN THE MEETING", "COULD'VE BEEN AN EMAIL", 0.50),
    "s2": (112.0, 129.5, "GUITAR TAPPING", "WATCH THE RIGHT HAND", 0.45),
    "s3": (166.0, 184.2, "ACOUSTIC GUITAR", "+ TRUMPET", 0.50),
    "s4": (184.5, 234.4, "5 PM: OFFICE PARTY", "9 AM: THE CLEANER ARRIVES", 0.50),
}
WIDE = {"s1": (41.6, 46.6)}
PUSH = {"s4": 6.0}                                   # a slow push-in over the last n seconds (a still punchline)
DROP = {"s4": (209.6, 210.4)}                      # source spans cut out: a dip to black between shots

def fit(text, size, max_w=960):
    """Largest font size <= size at which the hook line fits inside max_w px (Arial Black)."""
    from PIL import ImageFont
    while size > 30 and ImageFont.truetype("C:/Windows/Fonts/ariblk.ttf", size).getlength(text) > max_w:
        size -= 2
    return size

def esc(s):
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’")

def build(key):
    a, b, h1, h2, cx = SHORTS[key]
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
    cw = round(PIC_H * 4 / 5)                        # 4:5 crop of the picture inside the letterbox
    x = max(0, min(1280 - cw, round(cx * 1280 - cw / 2)))
    vf = (
        f"[0:v]{cut_v}crop=1280:{PIC_H}:0:{PIC_Y},split=3[f][g][w];"
        f"[g]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:3,eq=brightness=-0.18[bg];"
        f"[f]crop={cw}:{PIC_H}:{x}:0,scale=1080:1350:flags=lanczos{push}[fg];"
        f"[w]scale=1080:{round(1080 * PIC_H / 1280)}:flags=lanczos[wd];"
        f"[bg][fg]overlay=0:260[c0];"
        f"[c0][wd]overlay=0:{260 + (1350 - round(1080 * PIC_H / 1280)) // 2}:enable='{wide}'[c1];[c1]"
        f"drawtext=fontfile='{FONT}':text='{esc(h1)}':fontsize={fit(h1, 72)}:fontcolor=white:borderw=6:bordercolor=black:x=(w-tw)/2:y=58,"
        f"drawtext=fontfile='{FONT}':text='{esc(h2)}':fontsize={fit(h2, 64)}:fontcolor=0xffb35c:borderw=6:bordercolor=black:x=(w-tw)/2:y=142,"
        f"drawtext=fontfile='{FONT2}':text='{esc(CREDIT)}':fontsize=30:fontcolor=white@0.8:x=(w-tw)/2:y=220,"
        f"fade=t=in:st=0:d=0.25,fade=t=out:st={d - 0.3:.2f}:d=0.3[v]"
    )
    af = f"[0:a]{cut_a}afade=t=in:st=0:d=0.3,afade=t=out:st={d - 0.6:.2f}:d=0.6,adeclick,lowpass=f=17000,loudnorm=I=-14:TP=-2:LRA=11,aresample=192000,alimiter=limit=0.63:level=false:attack=1:release=60,aresample=48000[a]"
    out = os.path.join(OUT, f"{key}.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a}", "-t", f"{d}", "-i", SRC,
                    "-filter_complex", vf + ";" + af, "-map", "[v]", "-map", "[a]", "-r", "30", "-t", f"{d:.2f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", out], check=True)
    # six frames to check framing
    sheet = os.path.join(HERE, "fx", f"{key}-sheet.jpg")
    n = 6
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", out, "-vf",
                    f"fps={n / d:.4f},scale=270:480,tile={n}x1", "-frames:v", "1", sheet], check=True)
    print(f"{key}: {d:.1f}s  {out}")

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True); os.makedirs(os.path.join(HERE, "fx"), exist_ok=True)
    for k in (sys.argv[1:] or SHORTS):
        build(k)

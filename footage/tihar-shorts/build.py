"""Cut vertical Shorts from the PMST Tihar song (source.mp4, 1280x720 with a 1280x548 picture).

Layout (1080x1920): blurred full-frame background, a sharp centre-square crop of the picture,
title on top, "full song" pointer below. Cut windows avoid the credit lower-thirds
(0:46-0:59, 3:12-3:21) and the end credits (from 3:37).

    python build.py            # render all
    python build.py 1 3        # render only Shorts 1 and 3
    python build.py --still 1  # one frame of Short 1 for a layout check
"""
import os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = "source.mp4"
OUT = "out"
FONT = "fonts/Nirmala.ttc"                 # Devanagari + Latin, copied from C:/Windows/Fonts

PIC = "crop=1280:548:0:86"                 # strip the letterbox bars

# n, start, end, top line, second line
SHORTS = [
    (1, 135.5, 160.5, "तिहार गीत", "Sing along this Tihar"),
    (2,  59.0,  92.5, "देउसी भैलो", "Deusi Bhailo Song 2083"),
    (3,  20.0,  45.5, "तिहार आयो", "Tihar Song 2083"),
    (4, 201.5, 216.5, "तिहार गीत", "Tihar dance vibes"),
    (5,  95.0, 120.5, "देउसी भैलो", "Deusi Bhailo Song"),
]

FOOT = "पूरा गीत  |  Full song below"


def text(t, size, y, color="white"):
    return (f"drawtext=fontfile={FONT}:text='{t}':fontsize={size}:fontcolor={color}"
            f":x=(w-text_w)/2:y={y}:borderw=3:bordercolor=black@0.6")


def graph(top, sub, dur, audio=True):
    fade = f"fade=t=in:st=0:d=0.3,fade=t=out:st={dur - 0.6:.2f}:d=0.6"
    g = (
        f"[0:v]{PIC},split[p1][p2];"
        f"[p1]scale=-2:1920,crop=1080:1920,boxblur=30:2,eq=brightness=-0.18[bg];"
        f"[p2]crop=548:548:(iw-548)/2:0,scale=1080:1080:flags=lanczos[fg];"
        f"[bg][fg]overlay=0:420,"
        f"{text(top, 104, 175)},{text(sub, 54, 315, '#ffd166')},{text(FOOT, 46, 1560)},"
        f"{fade},format=yuv420p[v]"
    )
    if audio:
        g += f";[0:a]volume=-1dB,afade=t=in:st=0:d=0.3,afade=t=out:st={dur - 0.8:.2f}:d=0.8[a]"
    return g


def render(n, start, end, top, sub, still=False):
    dur = end - start
    name = f"{OUT}/tihar-short-{n}"
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{start}", "-t", f"{dur}", "-i", SRC,
           "-filter_complex", graph(top, sub, dur, audio=not still), "-map", "[v]"]
    if still:
        cmd += ["-ss", "3", "-frames:v", "1", f"{name}-still.jpg"]
    else:
        cmd += ["-map", "[a]", "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-r", "25",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", f"{name}.mp4"]
    subprocess.run(cmd, check=True)
    print(f"Short {n}: {start:.1f}-{end:.1f}s ({dur:.1f}s) -> {cmd[-1]}")


if __name__ == "__main__":
    os.chdir(HERE)
    os.makedirs(OUT, exist_ok=True)
    os.makedirs("fonts", exist_ok=True)
    if not os.path.exists(FONT):
        shutil.copy("C:/Windows/Fonts/Nirmala.ttc", FONT)
    args = sys.argv[1:]
    still = "--still" in args
    pick = {int(a) for a in args if a.isdigit()}
    for s in SHORTS:
        if not pick or s[0] in pick:
            render(*s, still=still)

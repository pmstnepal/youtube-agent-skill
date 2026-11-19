"""Build the news Short (1080x1920): the US nationwide ground stop, Fri 13 Nov 2026.

    python build.py      -> out/news.mp4, then out/news-final.mp4 (+ the logo outro, yt-host/logo.py)

Inputs: guide/timeline.json + guide/guide.wav + guide/words.json (word times, faster-whisper),
out/host.mp4 (host_avatar.py), out/thumb/thumbnail.jpg (cover frame), the kit's music.
Layout and palette as ep04, minus the AI character and the drama: the host only, a fact card per
line, the music bed ducked under the voice. Captions sit at y 1560, clear of YouTube's bottom bar.
"""
import json, os, subprocess, sys, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EP01 = os.path.join(HERE, "..", "ep01-scrolling")
SKILLS = os.path.join(HERE, "..", "..", "skills", "yt-host")
OUT = os.path.join(HERE, "out")
KIT = os.path.join(os.path.expanduser("~"), ".claude", "youtube", "host")
MUSIC = json.load(open(os.path.join(KIT, "host.json")))["music"]
FPS, SR = 30, 48000
KICKER, TITLE = "NEWS UPDATE", "US flights grounded"
COVER, TAIL = 0.4, 1.2
CARDS = {"n1": "US FLIGHTS GROUNDED", "n2": "3:36 PM  TO  8:15 PM ET",
         "n3": "AIRSPACE REOPENED\\NDELAYS CONTINUE", "n4": "FULL STORY\\NNEXT VIDEO"}

g = json.load(open(os.path.join(HERE, "guide", "timeline.json")))
W_ = json.load(open(os.path.join(HERE, "guide", "words.json")))
START = g["count_in"] - 0.4
lines = [dict(l, start=l["start"] - START, end=l["end"] - START) for l in g["lines"]]
TOTAL = lines[-1]["end"] + TAIL
last = lines[-1]
FOLLOW = last["start"] + next(s for w, s, _ in W_["n5"] if w.lower().startswith("follow"))

def decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16)

def ts(t):
    h, r = divmod(max(t, 0), 3600); m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02}:{s:05.2f}"

def chunks(text, width=24):
    out, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            out.append(cur); cur = w
        else:
            cur = f"{cur} {w}".strip()
    return out + [cur]

os.makedirs(OUT, exist_ok=True)
N = int(TOTAL * SR)
mix = decode(os.path.join(HERE, "guide", "guide.wav"))[int(START * SR):][:N]
with wave.open(os.path.join(OUT, "mix.wav"), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(np.pad(mix, (0, N - len(mix))).tobytes())

# --- captions -----------------------------------------------------------------
ACCENT, RED = "&H005CB3FF", "&H005252FE"               # amber; the brand red #fe5252 (BGR)
ev = []
def add(start, end, style, text, layer=0): ev.append(f"Dialogue: {layer},{ts(start)},{ts(end)},{style},,0,0,0,,{text}")

add(0, TOTAL, "Kicker", f"{{\\pos(540,110)\\c{RED}}}● {KICKER}")
add(0, TOTAL, "Title", "{\\pos(540,175)}" + TITLE)
for l in lines:
    s, e = l["start"], l["end"]
    parts = chunks(l["text"])
    wts = np.array([len(p) for p in parts], float)
    edges = s + np.concatenate([[0], np.cumsum(wts)]) / wts.sum() * (e - s)
    for p, a, b in zip(parts, edges[:-1], edges[1:]):
        add(a, b, "Cap", f"{{\\pos(540,1560)}}{p}")
    if l["stem"] in CARDS:
        add(s, e, "Card", f"{{\\pos(540,1380)\\fad(200,200)}}{CARDS[l['stem']]}")
add(last["start"], FOLLOW, "Card", "{\\pos(540,1380)\\fad(200,150)}CHECK WITH\\NYOUR AIRLINE")
add(FOLLOW, TOTAL, "End", "{\\pos(540,1330)\\fad(250,0)\\fs78}FOLLOW + SUBSCRIBE")
add(FOLLOW, TOTAL, "Kicker", "{\\pos(540,1450)\\fad(250,0)\\fs56\\bord4\\3c&H201010&\\c&H00FFFFFF&}PMST Nepal")

ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Kicker,Arial,38,{ACCENT},&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,6,0,1,0,0,5,0,0,0,1
Style: Title,Arial,62,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
Style: Cap,Arial,72,&H00FFFFFF,&H000000FF,&H00201010,&H00000000,-1,0,0,0,100,100,0,0,1,6,0,5,0,0,0,1
Style: Card,Arial Black,64,{ACCENT},&H000000FF,&H00201010,&H00000000,0,0,0,0,100,100,2,0,1,5,0,5,0,0,0,1
Style: End,Arial,96,{ACCENT},&H000000FF,&H00201010,&H00000000,-1,0,0,0,100,100,2,0,1,6,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ev) + "\n"
open(os.path.join(OUT, "captions.ass"), "w", encoding="utf-8").write(ass)

# --- video ----------------------------------------------------------------------
fc_graph = (
    f"gradients=s=1080x1920:c0=0x120c0a:c1=0x3a2010:c2=0x120c0a:nb_colors=3:x0=0:y0=0:x1=1080:y1=1920:speed=0.004:d={TOTAL:.2f}:r=30,format=yuv420p,"
    "drawbox=x=36:y=226:w=1008:h=1368:color=0xffb35c@0.40:t=4[bg];"
    "[0:v]fps=30,setpts=PTS-STARTPTS[host];"
    "[2:v]scale=1080:1920,format=yuv420p[cover];"
    "[bg][host]overlay=40:230[v1];"
    f"[v1]subtitles=captions.ass:fontsdir={os.path.relpath(os.path.join(EP01, 'fonts'), OUT).replace(os.sep, '/')}[v2];"
    f"[v2][cover]overlay=0:0:enable='lt(t,{COVER})'[v];"
    "[1:a]aformat=channel_layouts=stereo,asplit=2[vo][key];"
    f"[3:a]aloop=loop=-1:size=2e9,atrim=0:{TOTAL:.3f},volume={MUSIC['gain_db'] - 3}dB,"
    f"afade=t=out:st={TOTAL - MUSIC['fade_out_s']:.3f}:d={MUSIC['fade_out_s']}[bed];"
    "[bed][key]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350[duck];"
    "[vo][duck]amix=inputs=2:duration=first:normalize=0,"
    "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
)
subprocess.run(["ffmpeg", "-v", "error", "-stats", "-y",
                "-ss", f"{START:.3f}", "-i", "host.mp4", "-i", "mix.wav",
                "-loop", "1", "-t", f"{COVER + 0.1:.2f}", "-i", os.path.join("thumb", "thumbnail.jpg"),
                "-i", os.path.join(KIT, MUSIC["file"]),
                "-filter_complex", fc_graph, "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{TOTAL:.2f}", "news.mp4"],
               cwd=OUT, check=True)
subprocess.run([sys.executable, os.path.join(SKILLS, "logo.py"), os.path.join(OUT, "news.mp4"),
                os.path.join(OUT, "news-final.mp4"), "--outro"], check=True)
print(f"done: out/news-final.mp4  ({TOTAL:.1f}s + logo outro)")

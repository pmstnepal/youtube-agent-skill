"""Build the EP02 Short (1080x1920): your filmed take + the guide audio + the AI orb.

    python build.py            -> out/ep02.mp4         (the filmed take)
    python build.py --avatar   -> out/ep02-avatar.mp4  (the approved portrait, from host_avatar.py)

Inputs: guide/timeline.json + guide/ep02-guide.wav (from guide.py), out/host_ep02.mp4 (from
host_matte.py, already aligned to the guide). The count-in beeps are trimmed off the front.
Layout and AI visual are the same as ep01.
"""
import json, os, subprocess, sys, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EP01 = os.path.join(HERE, "..", "ep01-scrolling")
sys.path.insert(0, EP01)
import ai_visual                                       # noqa: E402  (the orb renderer from ep01)

OUT = os.path.join(HERE, "out")
FPS, SR = 30, 48000
TITLE = "Motivation or discipline?"
AVATAR = "--avatar" in sys.argv
HOST, FINAL = ("host_ep02_avatar.mp4", "ep02-avatar.mp4") if AVATAR else ("host_ep02.mp4", "ep02.mp4")
CARDS = {                                              # on-screen text per line (stem -> card)
    "you1": "MOTIVATION\\Nvs DISCIPLINE",
    "ai1": "MOTIVATION = WEATHER",
    "ai2": "SAME TIME · SAME PLACE\\NSAME FIRST STEP",
    "ai3": "NEVER MISS TWICE",
}

g = json.load(open(os.path.join(HERE, "guide", "timeline.json")))
START = g["count_in"] - 0.4                            # cut the beeps, keep a breath before the first line
TOTAL = g["total"] - START
lines = [dict(l, start=l["start"] - START, end=l["end"] - START) for l in g["lines"]]

def decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16)

def write_wav(path, data):
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(data.tobytes())

def ts(t):
    h, r = divmod(max(t, 0), 3600); m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02}:{s:05.2f}"

def chunks(text, n=5):
    w = text.split()
    return [" ".join(w[i:i + n]) for i in range(0, len(w), n)]

# --- audio: the guide itself is the mix; an AI-only track drives the orb ----
os.makedirs(OUT, exist_ok=True)
mix = decode(os.path.join(HERE, "guide", "ep02-guide.wav"))[int(START * SR):][:int(TOTAL * SR)]
write_wav(os.path.join(OUT, "mix.wav"), mix)
ai_only = np.zeros(int(TOTAL * SR) + SR, np.int16)
for l in lines:
    if l["spk"] == "AI":
        a = decode(os.path.join(HERE, "voice", l["stem"] + ".mp3")); s = int(l["start"] * SR)
        ai_only[s:s + len(a)] = a[:len(ai_only) - s]
write_wav(os.path.join(OUT, "ai_only.wav"), ai_only[:int(TOTAL * SR)])

# --- cut points: the middle of each gap, in whole frames ---------------------
cuts = [0.0] + [(a["end"] + b["start"]) / 2 for a, b in zip(lines, lines[1:])] + [TOTAL]
fc = [round(c * FPS) for c in cuts]
ai_segs = [(fc[i] / FPS - 0.05, fc[i + 1] / FPS + 0.05) for i, l in enumerate(lines) if l["spk"] == "AI"]
ai_on = "+".join(f"between(n,{fc[i]},{fc[i + 1] - 1})" for i, l in enumerate(lines) if l["spk"] == "AI")
ai_visual.render(os.path.join(OUT, "ai_only.wav"), ai_segs, TOTAL, os.path.join(OUT, "ai_stage.mp4"))

# --- captions -----------------------------------------------------------------
ACCENT = "&H00D4EA5E"
ev = []
def add(start, end, style, text): ev.append(f"Dialogue: 0,{ts(start)},{ts(end)},{style},,0,0,0,,{text}")

add(0, TOTAL, "Kicker", "{\\pos(540,110)}I ASKED AI")
add(0, TOTAL, "Title", "{\\pos(540,175)}" + TITLE)
for l in lines:
    s, e = l["start"], l["end"]
    add(s, e, "Label", f"{{\\pos(72,268)\\c{ACCENT}}}● {l['spk']}")
    parts = chunks(l["text"])
    wts = np.array([len(p) for p in parts], float)
    edges = s + np.concatenate([[0], np.cumsum(wts)]) / wts.sum() * (e - s)
    for p, a, b in zip(parts, edges[:-1], edges[1:]):
        add(a, b, "Cap", f"{{\\pos(540,1700)}}{p}")
    if l["stem"] in CARDS:
        add(s, e, "Card", f"{{\\pos(540,1460)\\fs58\\fad(200,200)}}{CARDS[l['stem']]}")
q, sub = lines[-2], lines[-1]
add(q["start"], sub["start"], "End", "{\\pos(540,1340)\\fad(250,150)\\fs80}WHAT WILL YOU\\NSTART TOMORROW?")
add(q["start"], sub["start"], "Kicker", "{\\pos(540,1500)\\fad(250,150)\\fs44\\bord4\\3c&H201010&}tell me in the comments")
add(sub["start"], TOTAL, "End", "{\\pos(540,1370)\\fad(250,0)\\fs78}FOLLOW + SUBSCRIBE")
add(sub["start"], TOTAL, "Kicker", "{\\pos(540,1490)\\fad(250,0)\\fs56\\bord4\\3c&H201010&\\c&H00FFFFFF&}PMST Nepal")

ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Kicker,Arial,38,{ACCENT},&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,6,0,1,0,0,5,0,0,0,1
Style: Title,Arial,62,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
Style: Label,Arial,34,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,3,0,1,0,0,4,0,0,0,1
Style: Cap,Arial,72,&H00FFFFFF,&H000000FF,&H00201010,&H00000000,-1,0,0,0,100,100,0,0,1,6,0,5,0,0,0,1
Style: Card,Arial,66,{ACCENT},&H000000FF,&H00201010,&H00000000,-1,0,0,0,100,100,2,0,1,4,0,5,0,0,0,1
Style: End,Arial,96,{ACCENT},&H000000FF,&H00201010,&H00000000,-1,0,0,0,100,100,2,0,1,6,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ev) + "\n"
open(os.path.join(OUT, "captions.ass"), "w", encoding="utf-8").write(ass)

# --- video ----------------------------------------------------------------------
fc_graph = (
    f"gradients=s=1080x1920:c0=0x0b1020:c1=0x24124a:c2=0x0b1020:nb_colors=3:x0=0:y0=0:x1=1080:y1=1920:speed=0.004:d={TOTAL:.2f}:r=30,format=yuv420p,"
    "drawbox=x=36:y=226:w=1008:h=1368:color=0x5eead4@0.35:t=4[bg];"
    "[0:v]fps=30,setpts=PTS-STARTPTS[host];"
    "[2:v]fps=30[ai];"
    f"[bg][host]overlay=40:230[v1];[v1][ai]overlay=40:230:enable='{ai_on}'[v2];"
    f"[v2]subtitles=captions.ass:fontsdir={os.path.relpath(os.path.join(EP01, 'fonts'), OUT).replace(os.sep, '/')}[v];"
    "[1:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
)
subprocess.run(["ffmpeg", "-v", "error", "-stats", "-y",
                "-ss", f"{START:.3f}", "-i", HOST, "-i", "mix.wav", "-i", "ai_stage.mp4",
                "-filter_complex", fc_graph, "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{TOTAL:.2f}", FINAL],
               cwd=OUT, check=True)
print(f"done: out/{FINAL}  {TOTAL:.1f}s")
for l in lines:
    print(f"  {l['start']:5.1f}-{l['end']:5.1f}  {l['spk']:3}  {l['text'][:60]}")

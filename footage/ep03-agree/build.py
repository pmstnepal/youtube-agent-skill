"""Build the EP03 Short (1080x1920): the avatar host with the mic + the voices + the AI orb.

    python build.py      -> out/ep03.mp4

Inputs: guide/timeline.json + guide/ep03-guide.wav (guide.py), out/host_ep03.mp4 (host_avatar.py),
out/thumb/thumbnail-portrait.jpg (thumbnail_portrait.py) for the cover frame, and the channel's music
bed from the host kit (host.json -> music), ducked under the voices.
Layout as ep02, with this episode's own look: the AI as particles instead of the
orb (skills/yt-host/ai_particles.py), a warm palette (amber instead of teal) to match the warm host card. Also new: the first COVER
seconds show the thumbnail, in the silence before the first line, so the Shorts feed's cover frames
match the thumbnail.
"""
import json, os, subprocess, sys, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EP01 = os.path.join(HERE, "..", "ep01-scrolling")
sys.path.insert(0, EP01)
sys.path.insert(0, os.path.join(HERE, "..", "..", "skills", "yt-host"))
import ai_particles                                    # noqa: E402  (the AI as particles - the skill's approved version)

OUT = os.path.join(HERE, "out")
KIT = os.path.join(os.path.expanduser("~"), ".claude", "youtube", "host")
MUSIC = json.load(open(os.path.join(KIT, "host.json")))["music"]
FPS, SR = 30, 48000
TITLE = "AI refused to agree with me"
COVER = 0.4                                            # seconds of thumbnail at the very start
CARDS = {                                              # on-screen text per line (stem -> card)
    "you2": "I'M NOT LAZY...",
    "ai1": "REFUSED.",
    "ai2": "WAITING CAN'T FAIL\\NTHAT'S THE TRAP",
    "ai3": "START BADLY. TODAY.\\N10 MINUTES",
}
FOLLOW_AT = 3.4                                        # seconds into the last line where "and follow" starts

g = json.load(open(os.path.join(HERE, "guide", "timeline.json")))
START = g["count_in"] - 0.4                            # cut the silent count-in, keep a breath before the first line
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

def chunks(text, width=24):
    """Caption lines that fit the frame at size 72: by characters, not word count."""
    out, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            out.append(cur); cur = w
        else:
            cur = f"{cur} {w}".strip()
    return out + [cur]

# --- audio: the guide is the mix; an AI-only track drives the orb -------------
os.makedirs(OUT, exist_ok=True)
mix = decode(os.path.join(HERE, "guide", "ep03-guide.wav"))[int(START * SR):][:int(TOTAL * SR)]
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
ai_particles.render(os.path.join(OUT, "ai_only.wav"), ai_segs, TOTAL, os.path.join(OUT, "ai_stage.mp4"))

# --- captions -----------------------------------------------------------------
ACCENT = "&H005CB3FF"                                  # amber (ASS colours are BGR)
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
last = lines[-1]; follow = last["start"] + FOLLOW_AT
add(last["start"], follow, "End", "{\\pos(540,1340)\\fad(250,150)\\fs88}WHO WON?\\NME or AI")
add(last["start"], follow, "Kicker", "{\\pos(540,1500)\\fad(250,150)\\fs44\\bord4\\3c&H201010&}tell me in the comments")
add(follow, TOTAL, "End", "{\\pos(540,1370)\\fad(250,0)\\fs78}FOLLOW + SUBSCRIBE")
add(follow, TOTAL, "Kicker", "{\\pos(540,1490)\\fad(250,0)\\fs56\\bord4\\3c&H201010&\\c&H00FFFFFF&}PMST Nepal")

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
    f"gradients=s=1080x1920:c0=0x120c0a:c1=0x3a2010:c2=0x120c0a:nb_colors=3:x0=0:y0=0:x1=1080:y1=1920:speed=0.004:d={TOTAL:.2f}:r=30,format=yuv420p,"
    "drawbox=x=36:y=226:w=1008:h=1368:color=0xffb35c@0.40:t=4[bg];"
    "[0:v]fps=30,setpts=PTS-STARTPTS[host];"
    "[2:v]fps=30[ai];"
    "[3:v]scale=1080:1920,format=yuv420p[cover];"
    f"[bg][host]overlay=40:230[v1];[v1][ai]overlay=40:230:enable='{ai_on}'[v2];"
    f"[v2]subtitles=captions.ass:fontsdir={os.path.relpath(os.path.join(EP01, 'fonts'), OUT).replace(os.sep, '/')}[v3];"
    f"[v3][cover]overlay=0:0:enable='lt(t,{COVER})'[v];"
    # music: the kit's bed, looped if the Short is longer, ducked whenever a voice is on, faded out
    "[1:a]aformat=channel_layouts=stereo,asplit=2[vo][key];"
    f"[4:a]aloop=loop=-1:size=2e9,atrim=0:{TOTAL:.3f},volume={MUSIC['gain_db']}dB,"
    f"afade=t=out:st={TOTAL - MUSIC['fade_out_s']:.3f}:d={MUSIC['fade_out_s']}[bed];"
    "[bed][key]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350[duck];"
    "[vo][duck]amix=inputs=2:duration=first:normalize=0,"
    "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
)
subprocess.run(["ffmpeg", "-v", "error", "-stats", "-y",
                "-ss", f"{START:.3f}", "-i", "host_ep03.mp4", "-i", "mix.wav", "-i", "ai_stage.mp4",
                "-loop", "1", "-t", f"{COVER + 0.1:.2f}", "-i", os.path.join("thumb", "thumbnail-portrait.jpg"),
                "-i", os.path.join(KIT, MUSIC["file"]),
                "-filter_complex", fc_graph, "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{TOTAL:.2f}", "ep03.mp4"],
               cwd=OUT, check=True)
print(f"done: out/ep03.mp4  {TOTAL:.1f}s")
for l in lines:
    print(f"  {l['start']:5.1f}-{l['end']:5.1f}  {l['spk']:3}  {l['text'][:60]}")

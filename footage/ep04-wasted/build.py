"""Build the EP04 Short (1080x1920): "I asked AI how much of my life I'm wasting."

    python build.py      -> out/ep04.mp4, then out/ep04-final.mp4 (+ the logo outro, yt-host/logo.py)

Inputs: guide/timeline.json + guide/ep04-guide.wav + guide/words.json (word times, faster-whisper),
out/host_ep04.mp4 (host_avatar.py), out/thumb/thumbnail-portrait.jpg (cover frame), the kit's music.
Layout and palette as ep03. New for the drama:
  the count     during the silence after "Let me count" a counter runs 0 -> 3,042 days, then the
                AI's numbers land as cards on the words that say them, and "8 YEARS" slams in
  the cold      from "Let me count" until the AI's "Take back one hour" the picture goes cold and
                desaturated; the warmth comes back with the answer
  the sound     the music never stops (the silences are filled), but through the cold stretch it is
                muffled and a heartbeat runs under it; a low hit on "eight years"
Captions sit at y 1560, above YouTube's title/channel bar (yt-review found ep03's at 1700 under it).
"""
import json, os, subprocess, sys, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EP01 = os.path.join(HERE, "..", "ep01-scrolling")
SKILLS = os.path.join(HERE, "..", "..", "skills", "yt-host")
sys.path.insert(0, SKILLS)
import ai_particles                                    # noqa: E402  (the AI as particles - the skill's approved version)

OUT = os.path.join(HERE, "out")
KIT = os.path.join(os.path.expanduser("~"), ".claude", "youtube", "host")
MUSIC = json.load(open(os.path.join(KIT, "host.json")))["music"]
FPS, SR = 30, 48000
TITLE = "How many years am I wasting?"
COVER = 0.4                                            # seconds of thumbnail at the very start
TAIL = 1.2                                             # after the last word; the logo outro follows
CARDS = {"you1": "8 YEARS?", "you2": "5 HRS / DAY", "ai3": "1/3 OF EVERY\\NDAY YOU'RE AWAKE"}
FOLLOW_AT = 3.84                                       # seconds into the last line where "follow" starts
DAYS = 3042                                            # 5 h x 365 x 40 / 24

g = json.load(open(os.path.join(HERE, "guide", "timeline.json")))
W_ = json.load(open(os.path.join(HERE, "guide", "words.json")))
START = g["count_in"] - 0.4                            # cut the silent count-in, keep a breath before the first line
lines = [dict(l, start=l["start"] - START, end=l["end"] - START) for l in g["lines"]]
TOTAL = lines[-1]["end"] + TAIL
L = {l["stem"]: l for l in lines}
def word(stem, w, k=0):
    """Start time (in the edit) of the k-th word in a line that starts with w."""
    hits = [s for x, s, _ in W_[stem] if x.lower().strip(".,?!").startswith(w)]
    return L[stem]["start"] + hits[k]

COLD = (L["ai1"]["start"], word("ai4", "take"))       # the cold stretch
SLAM = word("ai2", "eight")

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

# --- audio: voices, an AI-only track for the particles, and the drama fx ----------
os.makedirs(OUT, exist_ok=True)
N = int(TOTAL * SR)
mix = decode(os.path.join(HERE, "guide", "ep04-guide.wav"))[int(START * SR):][:N]
write_wav(os.path.join(OUT, "mix.wav"), np.pad(mix, (0, N - len(mix))))
ai_only = np.zeros(N + SR, np.int16)
for l in lines:
    if l["spk"] == "AI":
        a = decode(os.path.join(HERE, "voice", l["stem"] + ".mp3")); s = int(l["start"] * SR)
        ai_only[s:s + len(a)] = a[:len(ai_only) - s]
write_wav(os.path.join(OUT, "ai_only.wav"), ai_only[:N])

def heartbeat():
    """Lub-dub at 64 bpm through the cold stretch: full in the silences, low under the voices."""
    t = np.arange(N) / SR; out = np.zeros(N, np.float32)
    thump = lambda d, f: np.sin(2 * np.pi * f * d) * np.exp(-d / 0.07) * (d >= 0)
    for b in np.arange(L["ai1"]["end"], COLD[1], 60 / 64):
        for off, amp in ((0, 1.0), (0.26, 0.7)):
            i0 = int((b + off) * SR); d = np.arange(int(0.4 * SR)) / SR
            seg = amp * (thump(d, 52) + 0.5 * thump(d, 78))
            out[i0:i0 + len(seg)] += seg[:max(0, N - i0)]
    talk = np.zeros(N, np.float32)
    for l in lines:
        talk[int(l["start"] * SR):int(l["end"] * SR)] = 1
    talk = np.convolve(talk, np.ones(int(0.15 * SR)) / int(0.15 * SR), "same")
    return out * (1 - 0.7 * talk) * 0.55

def hit(at):
    """A low hit with a falling pitch and a short noise burst - on 'eight years'."""
    d = np.arange(int(1.6 * SR)) / SR
    f = 80 * np.exp(-d * 1.3) + 32
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-d / 0.5)
    noise = np.random.default_rng(4).standard_normal(len(d)) * np.exp(-d / 0.05) * 0.25
    noise = np.convolve(noise, np.ones(24) / 24, "same")
    out = np.zeros(N, np.float32); i0 = int(at * SR)
    seg = (boom + noise) * 0.8; out[i0:i0 + len(seg)] = seg[:max(0, N - i0)]
    return out

fx = heartbeat() + hit(SLAM)
write_wav(os.path.join(OUT, "fx.wav"), (np.clip(fx, -1, 1) * 32767 * 0.9).astype(np.int16))

# --- cut points: the middle of each gap, in whole frames ---------------------
cuts = [0.0] + [(a["end"] + b["start"]) / 2 for a, b in zip(lines, lines[1:])] + [TOTAL]
fc = [round(c * FPS) for c in cuts]
ai_segs = [(fc[i] / FPS - 0.05, fc[i + 1] / FPS + 0.05) for i, l in enumerate(lines) if l["spk"] == "AI"]
ai_on = "+".join(f"between(n,{fc[i]},{fc[i + 1] - 1})" for i, l in enumerate(lines) if l["spk"] == "AI")
ai_particles.render(os.path.join(OUT, "ai_only.wav"), ai_segs, TOTAL, os.path.join(OUT, "ai_stage.mp4"))

# --- captions -----------------------------------------------------------------
ACCENT, ICE = "&H005CB3FF", "&H00FFE8C8"               # amber; a cold white-blue for the cold stretch (BGR)
ev = []
def add(start, end, style, text, layer=0): ev.append(f"Dialogue: {layer},{ts(start)},{ts(end)},{style},,0,0,0,,{text}")

add(0, TOTAL, "Kicker", "{\\pos(540,110)}I ASKED AI")
add(0, TOTAL, "Title", "{\\pos(540,175)}" + TITLE)
for l in lines:
    s, e = l["start"], l["end"]
    add(s, e, "Label", f"{{\\pos(72,268)\\c{ACCENT}}}● {l['spk']}")
    parts = chunks(l["text"])
    wts = np.array([len(p) for p in parts], float)
    edges = s + np.concatenate([[0], np.cumsum(wts)]) / wts.sum() * (e - s)
    for p, a, b in zip(parts, edges[:-1], edges[1:]):
        add(a, b, "Cap", f"{{\\pos(540,1560)}}{p}")
    if l["stem"] in CARDS:
        col = ICE if COLD[0] <= s < COLD[1] else ACCENT
        add(s, e, "Card", f"{{\\pos(540,1400)\\fs58\\c{col}\\fad(200,200)}}{CARDS[l['stem']]}")

# the count: 0 -> 3,042 days in the silence after "Let me count", easing out like a meter settling
c0, c1 = L["ai1"]["end"] + 0.1, L["ai2"]["start"] - 0.1
steps = int((c1 - c0) * FPS)
for i in range(steps):
    k = 1 - (1 - (i + 1) / steps) ** 3
    add(c0 + i / FPS, c0 + (i + 1) / FPS if i < steps - 1 else word("ai2", "76"), "Count",
        f"{{\\pos(540,1180)\\fscx{80 + 50 * k:.0f}\\fscy{80 + 50 * k:.0f}}}{int(DAYS * k):,}\\N{{\\fs44}}DAYS", 1)
# the AI's numbers, each on its own word
n76, n40 = word("ai2", "76"), word("ai2", "40")
add(n76, n40, "Count", "{\\pos(540,1180)\\fad(80,0)}76\\N{\\fs44}DAYS A YEAR", 1)
add(n40, SLAM, "Count", "{\\pos(540,1180)\\fad(80,0)}x 40\\N{\\fs44}YEARS", 1)
add(SLAM, L["you3"]["end"], "Slam", "{\\pos(540,1180)\\t(0,180,\\fscx100\\fscy100)\\fscx160\\fscy160}8 YEARS", 1)
n15 = word("ai4", "15")
add(n15, L["ai4"]["end"] + 0.3, "Count", f"{{\\pos(540,1180)\\c{ACCENT}\\fad(120,200)}}+15\\N{{\\fs44}}DAYS A YEAR BACK", 1)

last = lines[-1]; follow = last["start"] + FOLLOW_AT
add(last["start"], follow, "End", "{\\pos(540,1300)\\fad(250,150)\\fs84}WHAT'S YOUR\\NNUMBER?")
add(last["start"], follow, "Kicker", "{\\pos(540,1450)\\fad(250,150)\\fs44\\bord4\\3c&H201010&}comment your screen time")
add(follow, TOTAL, "End", "{\\pos(540,1330)\\fad(250,0)\\fs78}FOLLOW + SUBSCRIBE")
add(follow, TOTAL, "Kicker", "{\\pos(540,1450)\\fad(250,0)\\fs56\\bord4\\3c&H201010&\\c&H00FFFFFF&}PMST Nepal")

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
Style: Count,Arial Black,120,{ICE},&H000000FF,&H00201010,&H00000000,0,0,0,0,100,100,2,0,1,6,0,5,0,0,0,1
Style: Slam,Arial Black,146,&H00FFFFFF,&H000000FF,&H00201010,&H00000000,0,0,0,0,100,100,2,0,1,8,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ev) + "\n"
open(os.path.join(OUT, "captions.ass"), "w", encoding="utf-8").write(ass)

# --- video ----------------------------------------------------------------------
cold = f"between(t,{COLD[0]:.3f},{COLD[1]:.3f})"
fc_graph = (
    f"gradients=s=1080x1920:c0=0x120c0a:c1=0x3a2010:c2=0x120c0a:nb_colors=3:x0=0:y0=0:x1=1080:y1=1920:speed=0.004:d={TOTAL:.2f}:r=30,format=yuv420p,"
    "drawbox=x=36:y=226:w=1008:h=1368:color=0xffb35c@0.40:t=4[bg];"
    "[0:v]fps=30,setpts=PTS-STARTPTS[host];"
    "[2:v]fps=30[ai];"
    "[3:v]scale=1080:1920,format=yuv420p[cover];"
    f"[bg][host]overlay=40:230[v1];[v1][ai]overlay=40:230:enable='{ai_on}'[v2];"
    # the cold: blue shadows, less colour, a touch darker - a hard switch in, a hard switch back
    f"[v2]colorbalance=rs=-0.10:bs=0.14:rm=-0.08:bm=0.10:rh=-0.04:bh=0.06:enable='{cold}',"
    f"eq=saturation=0.55:brightness=-0.03:contrast=1.08:enable='{cold}',"
    f"drawbox=x=0:y=0:w=iw:h=ih:color=white@0.35:t=fill:enable='between(t,{SLAM:.3f},{SLAM + 0.07:.3f})'[v3];"
    f"[v3]subtitles=captions.ass:fontsdir={os.path.relpath(os.path.join(EP01, 'fonts'), OUT).replace(os.sep, '/')}[v4];"
    f"[v4][cover]overlay=0:0:enable='lt(t,{COVER})'[v];"
    # music: the kit's bed, never silent; muffled through the cold stretch; ducked under the voices
    "[1:a]aformat=channel_layouts=stereo,asplit=2[vo][key];"
    f"[4:a]aloop=loop=-1:size=2e9,atrim=0:{TOTAL:.3f},volume={MUSIC['gain_db']}dB,asplit=2[m1][m2];"
    f"[m1]volume='if({cold},0,1)':eval=frame[mo];"
    f"[m2]lowpass=f=380,lowpass=f=380,volume='if({cold},1.5,0)':eval=frame[mc];"
    f"[mo][mc]amix=inputs=2:normalize=0,afade=t=out:st={TOTAL - MUSIC['fade_out_s']:.3f}:d={MUSIC['fade_out_s']}[bed];"
    "[bed][key]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350[duck];"
    "[5:a]aformat=channel_layouts=stereo[fx];"
    "[vo][duck][fx]amix=inputs=3:duration=first:normalize=0,"
    "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
)
subprocess.run(["ffmpeg", "-v", "error", "-stats", "-y",
                "-ss", f"{START:.3f}", "-i", "host_ep04.mp4", "-i", "mix.wav", "-i", "ai_stage.mp4",
                "-loop", "1", "-t", f"{COVER + 0.1:.2f}", "-i", os.path.join("thumb", "thumbnail-portrait.jpg"),
                "-i", os.path.join(KIT, MUSIC["file"]), "-i", "fx.wav",
                "-filter_complex", fc_graph, "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{TOTAL:.2f}", "ep04.mp4"],
               cwd=OUT, check=True)
subprocess.run([sys.executable, os.path.join(SKILLS, "logo.py"), os.path.join(OUT, "ep04.mp4"),
                os.path.join(OUT, "ep04-final.mp4"), "--outro"], check=True)
print(f"done: out/ep04-final.mp4  ({TOTAL:.1f}s + logo outro)")
print(f"  cold {COLD[0]:.1f}-{COLD[1]:.1f}s, count {c0:.1f}-{c1:.1f}s, slam {SLAM:.1f}s")
for l in lines:
    print(f"  {l['start']:5.1f}-{l['end']:5.1f}  {l['spk']:3}  {l['text'][:60]}")

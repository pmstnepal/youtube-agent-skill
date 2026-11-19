"""Build the EP01 draft Short (1080x1920) from the sample clip + voice lines.

    python build.py            -> out/ep01-draft.mp4

    python build.py --plate    -> out/host_plate.mp4 + out/host_only.wav (lip-sync input)

If out/host_synced.mp4 exists (from lipsync.py) it replaces the plate as the host card.

The host card is cut like a podcast: YOUR lines come from the talking take (C0097, lip-synced
later), the AI's lines from the listening/reaction take (C0098, used as shot).
"""
import json, os, subprocess, sys, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_DIR = os.path.join(HERE, "..", "sample")
GRADE = "scale=1000:1000,fps=30,colortemperature=temperature=5600,eq=contrast=1.06:saturation=1.12"
TALK = {"file": os.path.join(SAMPLE_DIR, "C0097.MP4"), "look": "crop=1900:1900:900:60," + GRADE,
        "start": 10.0}                       # speech runs 9.8-116s, taken in order
LISTEN = {"file": os.path.join(SAMPLE_DIR, "C0098.MP4"), "look": "crop=2160:2160:840:0," + GRADE,
          "starts": [20.0, 36.0, 49.0]}      # mouth closed, hands clear (checked 9-61s)
SR = 48000
LEAD, GAP, TAIL = 0.4, 0.35, 3.0

# (speaker, audio file, line, on-screen text in the panel or None)
LINES = [
    ("YOU", "host-voice/you1.mp3", "You are losing hours to a phone you never meant to pick up. I asked AI why, and what actually stops it.", "WHERE DID THE\\NHOURS GO?"),
    ("YOU", "host-voice/you2.mp3", "So tell me honestly. Why can't I put it down?", None),
    ("AI",  "ai-voice/ai1.mp3",    "Because a feed has no bottom. A book has a last page. A meal has a last bite. Your phone never tells your brain you're done.", None),
    ("YOU", "host-voice/you3.mp3", "Easy for you to say. You don't have a phone.", None),
    ("AI",  "ai-voice/ai2.mp3",    "Fair. So don't fight it with willpower. Put the phone in another room, and do two minutes of the thing you keep avoiding. Two minutes is too small for your brain to argue with.", "PHONE → OTHER ROOM\\N2 MINUTES"),
    ("YOU", "host-voice/you4.mp3", "And after two minutes?", None),
    ("AI",  "ai-voice/ai3.mp3",    "Then you've already started. And starting was the hard part.", None),
    ("YOU", "host-voice/you5.mp3", "Phone in the other room. Two minutes. Tell me in the comments what yours will be.", None),
    ("YOU", "host-voice/you6.mp3", "If this helped, follow and subscribe to PMST Nepal for more videos like this.", None),
]

def decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", os.path.join(HERE, path), "-f", "s16le",
                          "-ac", "1", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16)

def silence(sec): return np.zeros(int(sec * SR), np.int16)

def write_wav(path, data):
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(data.tobytes())

def ts(t):
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02}:{s:05.2f}"

def chunks(text, n=5):
    w = text.split()
    return [" ".join(w[i:i + n]) for i in range(0, len(w), n)]

# --- audio timeline -------------------------------------------------------
mix, ai_only, timeline, t = [silence(LEAD)], [silence(LEAD)], [], LEAD
for spk, f, text, card in LINES:
    a = decode(f); d = len(a) / SR
    timeline.append((spk, t, t + d, text, card))
    mix.append(a); ai_only.append(a if spk == "AI" else np.zeros_like(a))
    mix.append(silence(GAP)); ai_only.append(silence(GAP)); t += d + GAP
mix.append(silence(TAIL)); ai_only.append(silence(TAIL))
TOTAL = t + TAIL
os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
write_wav(os.path.join(HERE, "out", "mix.wav"), np.concatenate(mix))
write_wav(os.path.join(HERE, "out", "ai_only.wav"), np.concatenate(ai_only))
mix_arr, ai_arr = np.concatenate(mix), np.concatenate(ai_only)
write_wav(os.path.join(HERE, "out", "host_only.wav"), (mix_arr.astype(np.int32) - ai_arr).astype(np.int16))

# --- host plate: one piece per line, cut at the middle of each gap -----------
PIECES = os.path.join(HERE, "out", "pieces")
PLATE = os.path.join(HERE, "out", "host_plate.mp4")

FPS = 30

def frame_cuts():
    """Piece boundaries in whole frames: the middle of each gap between lines."""
    cuts = [0.0] + [(a[2] + b[1]) / 2 for a, b in zip(timeline, timeline[1:])] + [TOTAL]
    return [round(c * FPS) for c in cuts]

def build_plate():
    os.makedirs(PIECES, exist_ok=True)
    cuts = [c / FPS for c in frame_cuts()]
    talk_at, listen = TALK["start"], iter(LISTEN["starts"])
    pieces = []
    for i, ((spk, *_), s, e) in enumerate(zip(timeline, cuts, cuts[1:])):
        src = TALK if spk == "YOU" else LISTEN
        start = talk_at if spk == "YOU" else next(listen)
        if spk == "YOU":
            talk_at += e - s
        v, a = os.path.join(PIECES, f"p{i:02}.mp4"), os.path.join(PIECES, f"p{i:02}.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", src["file"], "-t", f"{e - s:.3f}",
                        "-vf", src["look"], "-an", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", v], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", os.path.join(HERE, "out", "host_only.wav"),
                        "-ss", f"{s:.3f}", "-to", f"{e:.3f}", a], check=True)
        pieces.append({"i": i, "spk": spk, "s": s, "e": e, "video": v, "audio": a})
    concat(pieces, [p["video"] for p in pieces], PLATE)
    json.dump({"total": TOTAL, "pieces": pieces}, open(os.path.join(HERE, "out", "timeline.json"), "w"), indent=1)

def concat(pieces, files, out):
    """Join pieces with each one forced to its exact frame count. Lip-sync output can come back a
    frame or two short, and without this the drift adds up and stray frames flash at the cuts."""
    n, fc = len(files), frame_cuts()
    chain = "".join(f"[{k}:v]fps={FPS},scale=1000:1000,setsar=1,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop=15,"
                    f"trim=end_frame={fc[k + 1] - fc[k]},setpts=PTS-STARTPTS[v{k}];" for k in range(n))
    chain += "".join(f"[v{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0[out]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *sum((["-i", f] for f in files), []), "-filter_complex", chain,
                    "-map", "[out]", "-t", f"{TOTAL:.3f}", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", out],
                   check=True)

SYNCED = os.path.join(HERE, "out", "host_synced.mp4")
HAVE_SYNC = os.path.exists(SYNCED)
if "--plate" in sys.argv or not HAVE_SYNC:
    build_plate()
    print(f"plate: out/host_plate.mp4 + out/pieces/  {TOTAL:.1f}s")
    if "--plate" in sys.argv:
        sys.exit(0)

# --- captions (ASS) -------------------------------------------------------
ACCENT, MUTED = "&H00D4EA5E", "&H00B0A49A"   # BGR: teal #5eead4, slate
ev = []
def add(start, end, style, text): ev.append(f"Dialogue: 0,{ts(start)},{ts(end)},{style},,0,0,0,,{text}")

add(0, TOTAL, "Kicker", "{\\pos(540,110)}I ASKED AI")
add(0, TOTAL, "Title", "{\\pos(540,175)}How do I stop scrolling?")
if not HAVE_SYNC:
    add(0, TOTAL, "Draft", "{\\pos(1040,1890)}DRAFT · placeholder host voice")
for spk, s, e, text, card in timeline:
    # whoever speaks owns the stage; the label names them
    add(s, e, "Label", f"{{\\pos(72,268)\\c{ACCENT}}}● {spk}")
    parts = chunks(text)
    weights = np.array([len(p) for p in parts], float); edges = s + np.concatenate([[0], np.cumsum(weights)]) / weights.sum() * (e - s)
    for p, a, b in zip(parts, edges[:-1], edges[1:]):
        add(a, b, "Cap", f"{{\\pos(540,1700)}}{p}")
    if card:
        add(s, e, "Card", f"{{\\pos(540,1460)\\fs58\\fad(200,200)}}{card}")
# the "2 minutes" question while you ask it, then the subscribe card through the sign-off
q_s, sub_s = timeline[-2][1], timeline[-1][1]
add(q_s, sub_s, "End", "{\\pos(540,1360)\\fad(250,150)}WHAT'S YOUR\\N2 MINUTES?")
add(q_s, sub_s, "Kicker", "{\\pos(540,1500)\\fad(250,150)\\fs44\\bord4\\3c&H201010&}tell me in the comments")
add(sub_s, TOTAL, "End", "{\\pos(540,1370)\\fad(250,0)\\fs78}FOLLOW + SUBSCRIBE")
add(sub_s, TOTAL, "Kicker", "{\\pos(540,1490)\\fad(250,0)\\fs56\\bord4\\3c&H201010&\\c&H00FFFFFF&}PMST Nepal")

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
Style: Draft,Arial,26,&H80FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,6,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ev) + "\n"
open(os.path.join(HERE, "out", "captions.ass"), "w", encoding="utf-8").write(ass)

# --- video ----------------------------------------------------------------
# one full-size stage (1000x1360): your face while you talk, the AI visual while it talks
# the AI visual is drawn over its whole window (pauses included), the same frames it is shown on
fc_ = frame_cuts()
ai_segs = [(fc_[i] / FPS - 0.05, fc_[i + 1] / FPS + 0.05) for i, (spk, *_) in enumerate(timeline) if spk == "AI"]
import ai_visual
ai_visual.render(os.path.join(HERE, "out", "ai_only.wav"), ai_segs, TOTAL, os.path.join(HERE, "out", "ai_stage.mp4"))
ai_on = "+".join(f"between(n,{fc_[i]},{fc_[i + 1] - 1})" for i, (spk, *_) in enumerate(timeline) if spk == "AI")
fc = (
    f"gradients=s=1080x1920:c0=0x0b1020:c1=0x24124a:c2=0x0b1020:nb_colors=3:x0=0:y0=0:x1=1080:y1=1920:speed=0.004:d={TOTAL:.2f}:r=30,format=yuv420p,"
    "drawbox=x=36:y=226:w=1008:h=1368:color=0x5eead4@0.35:t=4[bg];"
    "[0:v]fps=30,scale=1360:1360,crop=1000:1360:180:0[host];"     # zoom the square card to fill the stage
    "[2:v]fps=30[ai];"
    f"[bg][host]overlay=40:230[v1];[v1][ai]overlay=40:230:enable='{ai_on}'[v2];"
    "[v2]subtitles=captions.ass:fontsdir=../fonts[v];"
    "[1:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
)
cmd = ["ffmpeg", "-v", "error", "-stats", "-y",
       "-i", SYNCED if HAVE_SYNC else PLATE,
       "-i", "mix.wav", "-i", "ai_stage.mp4",
       "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
       "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{TOTAL:.2f}", "ep01-draft.mp4"]
subprocess.run(cmd, cwd=os.path.join(HERE, "out"), check=True)
print(f"done: out/ep01-draft.mp4  {TOTAL:.1f}s")
for spk, s, e, text, _ in timeline:
    print(f"  {s:5.1f}-{e:5.1f}  {spk:3}  {text[:60]}")

"""EP04 voices + timeline: "I asked AI how much of my life I'm wasting."

    python guide.py     -> voice/*.mp3, guide/ep04-guide.wav, guide/timeline.json

A drama episode: you shrug it off, the AI counts in silence, the number lands, you go quiet. New
here: a line can carry its own pause after it (the 5th field) - the silence after "Let me count" is
where the on-screen counter runs, and the silence after the reveal is the point of the episode.
Voices come from the host kit (~/.claude/youtube/host/host.json). Each line is cached as a file -
delete one to re-voice just that line. Same timeline format as ep02, so host_avatar.py and
build.py work the same way.
"""
import json, os, subprocess, sys, wave
import numpy as np
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT, VOICE = os.path.join(HERE, "guide"), os.path.join(HERE, "voice")
HOST = json.load(open(os.path.join(os.path.expanduser("~"), ".claude", "youtube", "host", "host.json")))
EL = "https://api.elevenlabs.io/v1"
SR = 44100
COUNT_IN, GAP, TAIL = 3.0, 0.45, 2.5    # default gap; dramatic lines set their own
B = ' <break time="0.35s" /> '
BRAND = 'P M S T, <break time="0.3s" /> Nepal'

# voice settings per delivery: (stability, style, speed)
PUSH = (0.35, 0.35, 0.92)        # you, shrugging it off
HOOK = (0.60, 0.10, 0.80)        # the hook: steady and slow, or "eight years" blurs into "ages" and
                                 # "and you don't know it" rolls; never sped up afterwards
SOFT = (0.5, 0.1, 0.82)          # you, after the number
CALM = (0.6, 0.0, 0.85)          # the AI never raises its voice - the number does the work
CTA = (0.5, 0.15, 0.88)          # the sign-off: high style slurs the brand into "PMST and Nepal"

# (speaker, file stem, spoken text, delivery, pause after)
LINES = [
    ("YOU", "you1", f"Eight years.{B}You're wasting them,{B}and you don't know it.{B}I asked AI to count mine.{B}Why did it go quiet?", HOOK, GAP),
    ("YOU", "you2", f"Five hours a day on my phone.{B}That's normal, right?", (0.45, 0.25, 0.92), GAP),
    ("AI",  "ai1",  "Let me count.", CALM, 2.2),
    ("AI",  "ai2",  f"Five hours a day is seventy-six days a year.{B}Over the next forty years...{B}that's eight years.", CALM, 1.6),
    ("YOU", "you3", "No. That can't be right.", PUSH, GAP),
    ("AI",  "ai3",  f"It's a third of every day you're awake.{B}Not lost all at once.{B}Five hours at a time.", CALM, 1.2),
    ("YOU", "you4", f"So,{B}is it too late?", SOFT, GAP),
    ("AI",  "ai4",  f"No.{B}Take back one hour today.{B}That's fifteen days a year.", CALM, GAP),
    ("YOU", "you5", f"Now count yours.{B}What's your screen time?{B}Comment it,{B}and follow {BRAND}, for more.", CTA, GAP),
]

def tts(key, voice_id, text, delivery, path):
    stability, style, speed = delivery
    r = requests.post(f"{EL}/text-to-speech/{voice_id}", params={"output_format": "mp3_44100_128"},
                      headers={"xi-api-key": key}, timeout=120,
                      json={"text": text, "model_id": "eleven_multilingual_v2",
                            "voice_settings": {"stability": stability, "similarity_boost": 0.8, "style": style,
                                               "use_speaker_boost": True, "speed": speed}})
    if not r.ok:
        sys.exit(f"{os.path.basename(path)} failed: HTTP {r.status_code} {r.text[:300]}")
    open(path, "wb").write(r.content)

def decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768

if __name__ == "__main__":
    key = os.environ.get("ELEVENLABS_API_KEY") or sys.exit("ELEVENLABS_API_KEY is not set")
    os.makedirs(OUT, exist_ok=True); os.makedirs(VOICE, exist_ok=True)
    for spk, stem, text, delivery, _ in LINES:
        path = os.path.join(VOICE, stem + ".mp3")
        if not os.path.exists(path):
            print(f"voicing {stem} ...")
            tts(key, HOST["voice" if spk == "YOU" else "ai_voice"]["voice_id"], text, delivery, path)

    track, timeline, t = np.zeros(int(COUNT_IN * SR), np.float32), [], COUNT_IN
    for spk, stem, text, _, pause in LINES:
        a = decode(os.path.join(VOICE, stem + ".mp3"))
        clean = text.replace(B, " ").replace(BRAND, "PMST Nepal").replace('<break time="0.5s" /> ', "")
        timeline.append({"spk": spk, "stem": stem, "start": round(t, 3), "end": round(t + len(a) / SR, 3), "text": clean})
        track = np.concatenate([track, a, np.zeros(int(pause * SR), np.float32)]); t += len(a) / SR + pause
    track = np.concatenate([track, np.zeros(int(TAIL * SR), np.float32)])

    with wave.open(os.path.join(OUT, "ep04-guide.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(track, -1, 1) * 32767).astype(np.int16).tobytes())
    json.dump({"count_in": COUNT_IN, "gap": GAP, "tail": TAIL, "total": round(len(track) / SR, 3), "lines": timeline},
              open(os.path.join(OUT, "timeline.json"), "w"), indent=1)
    print(f"total {len(track) / SR - COUNT_IN:.1f}s of conversation")
    for l in timeline:
        print(f"  {l['start'] - COUNT_IN:5.1f}-{l['end'] - COUNT_IN:5.1f}  {l['spk']:3}  {l['text'][:70]}")

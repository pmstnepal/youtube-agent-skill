"""EP02 guide track: the full conversation with the final timing, to act to while filming.

    python guide.py     -> guide/ep02-guide.mp3 (+ .wav), guide/cue-sheet.md, guide/timeline.json

Your lines use the v2 voice clone (from raw/take1-voice-clone-ready.wav), the AI's use Sarah.
Three beeps count in; the conversation starts on the 4th beat (t = 3.0 s in the track).
The timeline here is the master: the final edit uses the same timing.
Each voice line is cached as a file - delete one to re-voice just that line.
"""
import json, os, subprocess, sys, wave
import numpy as np
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "guide")
VOICE = os.path.join(HERE, "voice")
SAMPLE = os.path.join(HERE, "raw", "take1-voice-clone-ready.mp3")   # ElevenLabs caps uploads at 11 MB
VOICE_ID_FILE = os.path.join(HERE, "voice-id-v2.txt")
EL = "https://api.elevenlabs.io/v1"
AI_VOICE = "EXAVITQu4vr4xnSDxMaL"      # Sarah - same AI voice as ep01
SR = 44100
COUNT_IN, GAP, TAIL = 3.0, 0.7, 3.0     # a little more air than ep01, so you can react
B = ' <break time="0.4s" /> '

# (speaker, file stem, spoken text, where you look, speed)
LINES = [
    ("YOU", "you1", f"You keep waiting to feel motivated before you start.{B}I asked AI which one actually lasts,{B}motivation or discipline.", "LENS", 0.85),
    ("YOU", "you2", f"Be honest.{B}Which one should I trust?", "RIGHT", 0.85),
    ("AI",  "ai1",  f"Neither, the way you think of them.{B}Motivation is weather.{B}It shows up, it leaves, and you can't schedule it.{B}Discipline isn't a stronger feeling.{B}It's a decision you made earlier, so you don't have to make it again today.", "RIGHT (listen)", 0.8),
    ("YOU", "you3", "So... I just force myself, every day?", "RIGHT", 0.75),
    ("AI",  "ai2",  f"No.{B}Force runs out too.{B}Make the decision small and fixed.{B}Same time, same place, same first step.{B}When it's automatic, there's nothing left to argue with.", "RIGHT (listen)", 0.8),
    ("YOU", "you4", "And... what if I miss a day?", "RIGHT", 0.75),
    ("AI",  "ai3",  f"Then the rule is simple.{B}Never miss twice.", "RIGHT (listen)", 0.85),
    ("YOU", "you5", f"Same time, same place, never miss twice.{B}Tell me in the comments what you'll start tomorrow.", "LENS", 0.85),
    # "P.M.S.T. Nepal" runs together ("PMS Tina Paul"); spaced letters plus a short break come out right
    ("YOU", "you6", f'If this helped,{B}follow and subscribe to P M S T, <break time="0.3s" /> Nepal, for more videos like this.', "LENS", 0.85),
]

def check(r, what):
    if not r.ok:
        sys.exit(f"{what} failed: HTTP {r.status_code} {r.text[:300]}")
    return r

def clone(key):
    if os.path.exists(VOICE_ID_FILE):
        return open(VOICE_ID_FILE).read().strip()
    print("cloning voice v2 ...")
    with open(SAMPLE, "rb") as f:
        r = check(requests.post(f"{EL}/voices/add", headers={"xi-api-key": key},
                                data={"name": "PMST host v2", "description": "Host voice v2, mic recording 2026-11-07"},
                                files={"files": ("take1-voice.mp3", f, "audio/mpeg")}, timeout=300), "voice clone")
    vid = r.json()["voice_id"]
    open(VOICE_ID_FILE, "w").write(vid)
    return vid

def tts(key, voice_id, text, speed, path):
    r = check(requests.post(f"{EL}/text-to-speech/{voice_id}", params={"output_format": "mp3_44100_128"},
                            headers={"xi-api-key": key},
                            json={"text": text, "model_id": "eleven_multilingual_v2",
                                  "voice_settings": {"stability": 0.5, "similarity_boost": 0.8, "speed": speed}},
                            timeout=120), os.path.basename(path))
    open(path, "wb").write(r.content)

def decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768

def beep(freq, dur=0.12):
    t = np.arange(int(dur * SR)) / SR
    return 0.35 * np.sin(2 * np.pi * freq * t) * np.minimum(1, (dur - t) * 40)

def mmss(t): return f"{int(t // 60)}:{t % 60:04.1f}"

if __name__ == "__main__":
    key = os.environ.get("ELEVENLABS_API_KEY") or sys.exit("ELEVENLABS_API_KEY is not set")
    os.makedirs(OUT, exist_ok=True); os.makedirs(VOICE, exist_ok=True)
    host = clone(key)
    for spk, stem, text, _, speed in LINES:
        path = os.path.join(VOICE, stem + ".mp3")
        if not os.path.exists(path):
            print(f"voicing {stem} ...")
            tts(key, host if spk == "YOU" else AI_VOICE, text, speed, path)

    # count-in: three beeps one second apart, the conversation starts on the fourth beat
    track = np.zeros(int(COUNT_IN * SR), np.float32)
    for i in range(3):
        b = beep(880); track[int(i * SR): int(i * SR) + len(b)] += b
    timeline, t = [], COUNT_IN
    for spk, stem, text, look, _ in LINES:
        a = decode(os.path.join(VOICE, stem + ".mp3"))
        timeline.append({"spk": spk, "stem": stem, "start": round(t, 3), "end": round(t + len(a) / SR, 3), "look": look,
                         "text": text.replace(B, " ").replace('P M S T, <break time="0.3s" /> Nepal,', "PMST Nepal")})
        track = np.concatenate([track, a, np.zeros(int(GAP * SR), np.float32)]); t += len(a) / SR + GAP
    track = np.concatenate([track, np.zeros(int(TAIL * SR), np.float32)])

    wav = os.path.join(OUT, "ep02-guide.wav")
    with wave.open(wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(track, -1, 1) * 32767).astype(np.int16).tobytes())
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", wav, "-af", "loudnorm=I=-16:TP=-1.5", "-b:a", "192k",
                    os.path.join(OUT, "ep02-guide.mp3")], check=True)
    json.dump({"count_in": COUNT_IN, "gap": GAP, "tail": TAIL, "total": round(len(track) / SR, 3), "lines": timeline},
              open(os.path.join(OUT, "timeline.json"), "w"), indent=1)

    rows = ["| Time | Who | Look | Line |", "|---|---|---|---|", "| 0:00 | - | LENS | beep . beep . beep . (start on the 4th beat) |"]
    for l in timeline:
        act = "say it with the track" if l["spk"] == "YOU" else "listen, react, mouth closed"
        rows.append(f"| {mmss(l['start'])}-{mmss(l['end'])} | {l['spk']} | {l['look']} | {l['text']} *({act})* |")
    rows.append(f"| {mmss(timeline[-1]['end'])}-{mmss(len(track) / SR)} | - | LENS | hold a warm smile until the track ends |")
    open(os.path.join(OUT, "cue-sheet.md"), "w", encoding="utf-8").write(
        "# EP02 cue sheet\n\nPlay ep02-guide.mp3 OUT LOUD from your phone, near the camera (not headphones) - "
        "the camera mic records it, and that is how the edit lines your video up with the final audio.\n\n"
        + "\n".join(rows) + "\n")
    print(f"guide: {os.path.join(OUT, 'ep02-guide.mp3')}  {len(track) / SR:.1f}s")
    for l in timeline:
        print(f"  {mmss(l['start'])}-{mmss(l['end'])}  {l['spk']:3}  {l['look']:15} {l['text'][:55]}")

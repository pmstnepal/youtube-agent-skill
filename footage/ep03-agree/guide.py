"""EP03 voices + timeline: "I asked AI to agree with me. It refused."

    python guide.py     -> voice/*.mp3, guide/ep03-guide.wav, guide/timeline.json

A conflict episode: you push, the AI holds its ground calmly, you give in. Your lines get more
energy than ep02 (lower stability, some style) so the contrast with the calm AI carries the scene.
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
COUNT_IN, GAP, TAIL = 3.0, 0.45, 2.5    # tighter than ep02: an argument does not leave long pauses
B = ' <break time="0.35s" /> '
BRAND = 'P M S T, <break time="0.3s" /> Nepal'

# voice settings per delivery: (stability, style, speed)
PUSH = (0.35, 0.35, 0.92)        # you, arguing
SOFT = (0.5, 0.1, 0.82)          # you, giving in
CALM = (0.6, 0.0, 0.85)          # the AI never raises its voice
CTA = (0.5, 0.15, 0.88)          # the sign-off: high style slurs the brand into "PMST and Nepal"

# (speaker, file stem, spoken text, delivery)
LINES = [
    ("YOU", "you1", f"Waiting for the right time is how you lose years.{B}I asked AI to tell me I'm not lazy.{B}Why did it refuse?", PUSH),
    ("YOU", "you2", f"Come on. Just agree with me.{B}I'm not lazy. I'm waiting for the right time.", PUSH),
    ("AI",  "ai1",  "No. I won't agree with that.", CALM),
    ("YOU", "you3", "You don't even know my situation!", PUSH),
    ("AI",  "ai2",  f"I don't need to.{B}Waiting feels safe, because it can't fail.{B}That's exactly why it never ends.", CALM),
    ("YOU", "you4", 'Okay... <break time="0.5s" /> then what do I do?', SOFT),
    ("AI",  "ai3",  f"Start badly.{B}Today.{B}Ten minutes.{B}The right time shows up after you start. Never before.", CALM),
    ("YOU", "you5", f"So who won, me or AI?{B}Tell me in the comments,{B}and follow {BRAND}, for more.", CTA),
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
    for spk, stem, text, delivery in LINES:
        path = os.path.join(VOICE, stem + ".mp3")
        if not os.path.exists(path):
            print(f"voicing {stem} ...")
            tts(key, HOST["voice" if spk == "YOU" else "ai_voice"]["voice_id"], text, delivery, path)

    track, timeline, t = np.zeros(int(COUNT_IN * SR), np.float32), [], COUNT_IN
    for spk, stem, text, _ in LINES:
        a = decode(os.path.join(VOICE, stem + ".mp3"))
        clean = text.replace(B, " ").replace(BRAND, "PMST Nepal").replace('<break time="0.5s" /> ', "")
        timeline.append({"spk": spk, "stem": stem, "start": round(t, 3), "end": round(t + len(a) / SR, 3), "text": clean})
        track = np.concatenate([track, a, np.zeros(int(GAP * SR), np.float32)]); t += len(a) / SR + GAP
    track = np.concatenate([track, np.zeros(int(TAIL * SR), np.float32)])

    with wave.open(os.path.join(OUT, "ep03-guide.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(track, -1, 1) * 32767).astype(np.int16).tobytes())
    json.dump({"count_in": COUNT_IN, "gap": GAP, "tail": TAIL, "total": round(len(track) / SR, 3), "lines": timeline},
              open(os.path.join(OUT, "timeline.json"), "w"), indent=1)
    print(f"total {len(track) / SR - COUNT_IN:.1f}s of conversation")
    for l in timeline:
        print(f"  {l['start'] - COUNT_IN:5.1f}-{l['end'] - COUNT_IN:5.1f}  {l['spk']:3}  {l['text'][:70]}")

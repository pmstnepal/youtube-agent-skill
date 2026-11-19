"""News Short voice + timeline: the US nationwide ground stop, Fri 13 Nov 2026.

    python guide.py     -> voice/*.mp3, guide/guide.wav, guide/timeline.json

A plain news relay in the host's voice: no AI character, nothing beyond what was reported.
Facts (NBC live blog, Sec. Duffy, FlightAware 7:30 PM ET): stop ordered 3:36 PM ET, airspace
reopened 8:15 PM ET, thousands of delays and cancellations continuing. Same timeline format as
ep04, so host_avatar.py works unchanged. Delete a voice file to re-voice just that line.
"""
import json, os, subprocess, sys, wave
import numpy as np
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT, VOICE = os.path.join(HERE, "guide"), os.path.join(HERE, "voice")
HOST = json.load(open(os.path.join(os.path.expanduser("~"), ".claude", "youtube", "host", "host.json")))
EL = "https://api.elevenlabs.io/v1"
SR = 44100
COUNT_IN, GAP, TAIL = 3.0, 0.4, 2.5
B = ' <break time="0.35s" /> '
BRAND = 'P M S T, <break time="0.3s" /> Nepal'

NEWS = (0.60, 0.10, 0.86)        # steady, like the ep04 hook: clear numbers, no rolling words
CTA = (0.5, 0.15, 0.88)

# (file stem, spoken text, delivery)
LINES = [
    ("n1", f"Hey everyone.{B}You might have heard:{B}today, flights across the entire US were grounded.", NEWS),
    ("n2", f"From three thirty-six,{B}to eight fifteen PM Eastern,{B}planes were held on the ground.", NEWS),
    ("n3", f"The airspace is open again now,{B}but there are still thousands of delays and cancellations.", NEWS),
    ("n4", f"I'm looking into what really caused it,{B}and I'll bring you the full story in my next video.", NEWS),
    ("n5", f"If you're flying,{B}check with your airline first.{B}Till then, stay safe.{B}Follow {BRAND}, for more.", CTA),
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
    for stem, text, delivery in LINES:
        path = os.path.join(VOICE, stem + ".mp3")
        if not os.path.exists(path):
            print(f"voicing {stem} ...")
            tts(key, HOST["voice"]["voice_id"], text, delivery, path)

    track, timeline, t = np.zeros(int(COUNT_IN * SR), np.float32), [], COUNT_IN
    for stem, text, _ in LINES:
        a = decode(os.path.join(VOICE, stem + ".mp3"))
        clean = (text.replace(B, " ").replace(BRAND, "PMST Nepal")       # captions show times as numbers
                 .replace("three thirty-six,", "3:36").replace("eight fifteen PM", "8:15 PM"))
        timeline.append({"spk": "YOU", "stem": stem, "start": round(t, 3), "end": round(t + len(a) / SR, 3), "text": clean})
        track = np.concatenate([track, a, np.zeros(int(GAP * SR), np.float32)]); t += len(a) / SR + GAP
    track = np.concatenate([track, np.zeros(int(TAIL * SR), np.float32)])

    with wave.open(os.path.join(OUT, "guide.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(track, -1, 1) * 32767).astype(np.int16).tobytes())
    json.dump({"count_in": COUNT_IN, "gap": GAP, "tail": TAIL, "total": round(len(track) / SR, 3), "lines": timeline},
              open(os.path.join(OUT, "timeline.json"), "w"), indent=1)
    print(f"total {len(track) / SR - COUNT_IN:.1f}s")
    for l in timeline:
        print(f"  {l['start'] - COUNT_IN:5.1f}-{l['end'] - COUNT_IN:5.1f}  {l['text'][:80]}")

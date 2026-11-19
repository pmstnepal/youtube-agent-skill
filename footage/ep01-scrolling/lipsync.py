"""EP01 with your cloned voice and lip-synced footage.

    python lipsync.py            -> clone voice, voice the lines, lip-sync, rebuild out/ep01-draft.mp4

Needs ELEVENLABS_API_KEY and SYNC_API_KEY as environment variables. Each step caches its
result, so a re-run skips what already succeeded (delete the file to redo a step):
    voice-id.txt            your ElevenLabs voice clone
    host-voice/you*.mp3     your lines in your cloned voice (marker: host-voice/.cloned)
    out/host_synced.mp4     the lip-synced host card
"""
import json, os, subprocess, sys, time
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_VOICE = os.path.join(HERE, "..", "sample", "voice-clone", "my-voice-sample.wav")
VOICE_ID_FILE = os.path.join(HERE, "voice-id.txt")
CLONED_MARK = os.path.join(HERE, "host-voice", ".cloned")
SYNCED = os.path.join(HERE, "out", "host_synced.mp4")
EL = "https://api.elevenlabs.io/v1"
SYNC = "https://api.sync.so/v2"

# <break> adds the pauses a person leaves between sentences; SPEED slows the delivery
# (the first pass came out near 205 wpm against ~113 in the real sample).
B = ' <break time="0.4s" /> '
HOST_LINES = [
    f"You are losing hours to a phone you never meant to pick up.{B}I asked AI why, and what actually stops it.",
    f"So tell me honestly.{B}Why can't I put it down?",
    f"Easy for you to say.{B}You don't have a phone.",
    "And after two minutes?",
    f"Phone in the other room.{B}Two minutes.{B}Tell me in the comments what yours will be.",
    f"If this helped,{B}follow and subscribe to P.M.S.T. Nepal for more videos like this.",
]
SPEED = 0.75

# the AI's voice: an ElevenLabs premade voice (covered by the paid plan's commercial licence)
AI_VOICE = "EXAVITQu4vr4xnSDxMaL"        # Sarah - Mature, Reassuring, Confident
AI_MARK = os.path.join(HERE, "ai-voice", ".elevenlabs")
AI_LINES = [
    f"Because a feed has no bottom.{B}A book has a last page.{B}A meal has a last bite.{B}Your phone never tells your brain you're done.",
    f"Fair.{B}So don't fight it with willpower.{B}Put the phone in another room, and do two minutes of the thing you keep avoiding.{B}Two minutes is too small for your brain to argue with.",
    f"Then you've already started.{B}And starting was the hard part.",
]
AI_SPEEDS = [0.9, 0.78, 0.9]    # line 2 ignores its breaks and rushes (208 wpm at 0.9); 0.78 lands ~147

def voice_ai(el_key):
    if os.path.exists(AI_MARK):
        return
    for i, text in enumerate(AI_LINES, 1):
        print(f"voicing AI line {i} ...")
        r = check(requests.post(f"{EL}/text-to-speech/{AI_VOICE}", params={"output_format": "mp3_44100_128"},
                                headers={"xi-api-key": el_key},
                                json={"text": text, "model_id": "eleven_multilingual_v2",
                                      "voice_settings": {"stability": 0.55, "similarity_boost": 0.75, "speed": AI_SPEEDS[i - 1]}},
                                timeout=120), f"AI line {i}")
        open(os.path.join(HERE, "ai-voice", f"ai{i}.mp3"), "wb").write(r.content)
    open(AI_MARK, "w").write(AI_VOICE)
    # AI line lengths move the cut points, so the host card has to be re-joined
    if os.path.exists(SYNCED):
        os.remove(SYNCED)

def key(name):
    v = os.environ.get(name)
    if not v:
        sys.exit(f"{name} is not set. Add it as a Windows user environment variable and restart VS Code.")
    return v

def check(r, what):
    if not r.ok:
        sys.exit(f"{what} failed: HTTP {r.status_code} {r.text[:400]}")
    return r

def clone_voice(el_key):
    if os.path.exists(VOICE_ID_FILE):
        return open(VOICE_ID_FILE).read().strip()
    print("cloning voice from the sample ...")
    with open(SAMPLE_VOICE, "rb") as f:
        r = check(requests.post(f"{EL}/voices/add", headers={"xi-api-key": el_key},
                                data={"name": "PMST host", "description": "Host voice, cloned from C0097 sample"},
                                files={"files": ("my-voice-sample.wav", f, "audio/wav")}, timeout=300), "voice clone")
    vid = r.json()["voice_id"]
    open(VOICE_ID_FILE, "w").write(vid)
    return vid

def voice_lines(el_key, vid):
    """Voice every line, or only the missing ones once the set is marked as cloned."""
    voiced = False
    for i, text in enumerate(HOST_LINES, 1):
        if os.path.exists(CLONED_MARK) and os.path.exists(os.path.join(HERE, "host-voice", f"you{i}.mp3")):
            continue
        voiced = True
        print(f"voicing line {i} ...")
        r = check(requests.post(f"{EL}/text-to-speech/{vid}", params={"output_format": "mp3_44100_128"},
                                headers={"xi-api-key": el_key},
                                json={"text": text, "model_id": "eleven_multilingual_v2",
                                      "voice_settings": {"stability": 0.5, "similarity_boost": 0.8, "speed": SPEED}}, timeout=120),
                  f"line {i}")
        open(os.path.join(HERE, "host-voice", f"you{i}.mp3"), "wb").write(r.content)
    open(CLONED_MARK, "w").write(vid)
    # the old synced card no longer matches the new audio timing
    if voiced and os.path.exists(SYNCED):
        os.remove(SYNCED)

def submit(sync_key, video, audio):
    with open(video, "rb") as v, open(audio, "rb") as a:
        r = check(requests.post(f"{SYNC}/generate", headers={"x-api-key": sync_key},
                                data={"model": "lipsync-2", "options": '{"sync_mode": "cut_off"}'},
                                files={"video": (os.path.basename(video), v, "video/mp4"),
                                       "audio": (os.path.basename(audio), a, "audio/wav")}, timeout=600),
                  f"lip-sync submit {os.path.basename(video)}")
    return r.json()["id"]

def lipsync(sync_key):
    """Lip-sync only YOUR pieces (talking take). The AI pieces are the listening take, used as shot."""
    if os.path.exists(SYNCED):
        return
    subprocess.run([sys.executable, os.path.join(HERE, "build.py"), "--plate"], check=True)
    tl = json.load(open(os.path.join(HERE, "out", "timeline.json")))
    done_files = []
    # one at a time, and the job id is saved before polling, so a re-run resumes a
    # submitted piece instead of paying for it twice
    for p in tl["pieces"]:
        if p["spk"] != "YOU":
            done_files.append(p["video"]); continue
        done, idfile = p["video"].replace(".mp4", ".synced.mp4"), p["video"] + ".id"
        done_files.append(done)
        if os.path.exists(done):
            continue
        if os.path.exists(idfile):
            gid = open(idfile).read().strip()
            print(f"piece {p['i']} resuming {gid}")
        else:
            gid = submit(sync_key, p["video"], p["audio"])
            open(idfile, "w").write(gid)
            print(f"piece {p['i']} ({p['e'] - p['s']:.1f}s) submitted: {gid}")
        while True:
            time.sleep(10)
            g = check(requests.get(f"{SYNC}/generate/{gid}", headers={"x-api-key": sync_key}, timeout=60), "status").json()
            if g["status"] == "COMPLETED":
                open(done, "wb").write(check(requests.get(g["outputUrl"], timeout=600), "download").content)
                print(f"piece {p['i']} done"); break
            if g["status"] in ("FAILED", "REJECTED"):
                os.remove(idfile)
                sys.exit(f"piece {p['i']} {g['status']}: {g.get('errorCode')} {g.get('error')}")
    # join everything back into one host card, each piece forced to its exact frame count
    # (lip-sync output can come back a frame or two short; the drift flashes at the cuts)
    n = len(done_files)
    want = [round(p["e"] * 30) - round(p["s"] * 30) for p in tl["pieces"]]
    chain = "".join(f"[{k}:v]fps=30,scale=1000:1000,setsar=1,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop=15,"
                    f"trim=end_frame={want[k]},setpts=PTS-STARTPTS[v{k}];" for k in range(n))
    chain += "".join(f"[v{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0[out]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *sum((["-i", f] for f in done_files), []), "-filter_complex", chain,
                    "-map", "[out]", "-t", f"{tl['total']:.3f}", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
                    SYNCED], check=True)
    print("host card synced: out/host_synced.mp4")

if __name__ == "__main__":
    el_key, sync_key = key("ELEVENLABS_API_KEY"), key("SYNC_API_KEY")
    voice_lines(el_key, clone_voice(el_key))
    voice_ai(el_key)
    lipsync(sync_key)
    subprocess.run([sys.executable, os.path.join(HERE, "build.py")], check=True)

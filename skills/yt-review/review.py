#!/usr/bin/env python3
"""review.py - measure a Short before you judge it. Two passes, seven lenses.

    python3 review.py script timeline.json          # the script, with real timings (guide.py output)
    python3 review.py script script.txt             # or plain lines: "YOU: text" / "AI: text" / "[pause 2]"
    python3 review.py cut ep.mp4 [--timeline timeline.json --lead 0.4] [--thumb thumbnail.jpg] [--sheet sheet.jpg]
    python3 review.py ... --json

Each lens gets 0-100 and the verdict is 60% the mean, 40% the weakest - the same weakest-link rule
as hookscore.py, for the same reason: a video leaks at its worst moment, not its average one.

WHAT THIS CAN AND CANNOT TELL YOU. It measures what is countable: timing, rhythm, loudness, how
often the picture changes, whether a comment prompt is there. It cannot tell you whether a line
lands, whether the drama is earned, or whether the viewer cares. Those are the judgment half of
the review (SKILL.md) and they need a person, or Claude, to watch it. A high score here is a floor,
not a promise.
"""
import json, os, re, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "yt-script"))
import hookscore                                       # noqa: E402

WPS = 2.4                     # spoken words per second when a script.txt has no timings
SHORT_BEST = (30, 50)         # where a talking Short is long enough to land and short enough to finish
SHORT_MAX = 60
YOU = re.compile(r"\b(you|your|you're|yourself)\b", re.I)
NUM = re.compile(r"\b(\d[\d,.]*|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|"
                 r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|half|third|quarter)"
                 r"(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?\b", re.I)
ACTION = re.compile(r"^(start|stop|take|put|try|write|open|close|do|pick|choose|walk|turn|set|give|"
                    r"delete|move|make|go|say|ask|leave|drop|begin)\b", re.I)
WHEN = re.compile(r"\b(today|tonight|now|this one|right now|tomorrow morning|minutes?|hours?|seconds?)\b", re.I)
SHAME = re.compile(r"\b(lazy|loser|pathetic|worthless|stupid|failure|useless|weak)\b", re.I)
COMMENT = re.compile(r"\b(comment|comments|tell me|reply|drop)\b", re.I)
ANSWERABLE = re.compile(r"\b(what's your|whats your|what is your|who won|which one|how many|me or|yes or no|"
                        r"your number|your screen time|one word)\b", re.I)
SHARE = re.compile(r"\b(send this|share this|tag someone|someone who|a friend who)\b", re.I)
CONTRAST = re.compile(r"\b(not|never|but|only|until|instead|because|no)\b", re.I)
CONFESS = re.compile(r"\b(I|I'm|my|me)\b")
BRAND = re.compile(r"\bPMST\b")

def words(t): return re.findall(r"[A-Za-z0-9'%$.]+", t)

# --- loading ---------------------------------------------------------------------
def load_script(path):
    """-> list of {spk, text, start, end} in seconds from the first word."""
    if path.endswith(".json"):
        g = json.load(open(path, encoding="utf-8"))
        t0 = g["lines"][0]["start"]
        return [dict(spk=l["spk"], text=l["text"], start=l["start"] - t0, end=l["end"] - t0) for l in g["lines"]]
    lines, t = [], 0.0
    for raw in open(path, encoding="utf-8").read().splitlines():
        raw = raw.strip()
        m = re.match(r"\[pause\s+([\d.]+)\]", raw, re.I)
        if m:
            t += float(m.group(1)); continue
        m = re.match(r"(\w+)\s*:\s*(.+)", raw)
        if not m:
            continue
        d = max(1.0, len(words(m.group(2))) / WPS)
        lines.append(dict(spk=m.group(1).upper(), text=m.group(2), start=t, end=t + d)); t += d + 0.45
    return lines

# --- scoring helpers -------------------------------------------------------------
def clamp(x): return int(max(0, min(100, round(x))))

class Lens:
    def __init__(self, name): self.name, self.score, self.notes = name, 100, []
    def hit(self, pts, msg): self.score -= pts; self.notes.append(("FIX", msg))
    def ok(self, msg): self.notes.append(("ok", msg))
    def look(self, msg): self.notes.append(("LOOK", msg))   # needs a human judgment, not a deduction
    def check(self, good, pts, msg): self.ok(msg) if good else self.hit(pts, msg)

# --- script pass -----------------------------------------------------------------
def script_pass(L):
    total = L[-1]["end"]
    gaps = [b["start"] - a["end"] for a, b in zip(L, L[1:])]
    turns = [l["end"] - l["start"] for l in L]
    allw = " ".join(l["text"] for l in L)
    lenses = {}

    # ALGORITHM - the swipe decision, the finish, the replay, the comment
    a = Lens("ALGORITHM")
    parts, verdict, formula, _ = hookscore.score(L[0]["text"])
    a.score = clamp(verdict + 20)                          # 72+ hook -> ~92 here; a weak hook drags the lens
    a.check(verdict >= 55, 0, f"hook {verdict} ({hookscore.band(verdict)}, {formula}); weakest "
                                          f"{min(parts, key=parts.get)} - {hookscore.FIX[min(parts, key=parts.get)]}")
    if L[0]["start"] > 0.5:
        a.hit(15, f"first word at {L[0]['start']:.1f}s - the swipe decision is made before it; open on speech")
    lo, hi = SHORT_BEST
    if total > SHORT_MAX: a.hit(30, f"{total:.0f}s is over {SHORT_MAX}s - cut a beat, not the silences")
    elif total > hi: a.hit(10, f"{total:.0f}s - above the {lo}-{hi}s band; every extra second lowers % viewed")
    elif total < lo: a.hit(5, f"{total:.0f}s - short; fine if the payoff still lands")
    else: a.ok(f"{total:.0f}s - inside the {lo}-{hi}s band")
    first_q = next((i for i, l in enumerate(L) if "?" in l["text"]), None)
    if first_q is None or first_q > 1:
        a.hit(15, "no question in the first two lines - nothing is open for the viewer to wait on")
    if not COMMENT.search(L[-1]["text"]):
        a.hit(15, "the last line asks for no comment")
    shared = set(w.lower() for w in words(L[0]["text"])) & set(w.lower() for w in words(L[-1]["text"])) - {
        "i", "a", "the", "and", "to", "you", "it", "me", "my", "is", "of", "for"}
    (a.ok if shared else a.look)(f"loop: last line {'echoes' if shared else 'shares nothing with'} the hook"
                                 + (f" ({', '.join(sorted(shared))})" if shared else
                                    " - a replay seam is free watch time; consider an echo"))
    lenses["ALGORITHM"] = a

    # PSYCHOLOGY - open loops, tension and release, self-reference
    p = Lens("PSYCHOLOGY")
    longest = max(turns)
    if longest > 9: p.hit(20, f"longest single line {longest:.1f}s - attention resets every few seconds; split it")
    elif longest > 7: p.hit(8, f"longest single line {longest:.1f}s - near the edge")
    else: p.ok(f"longest single line {longest:.1f}s")
    switches = sum(1 for x, y in zip(L, L[1:]) if x["spk"] != y["spk"])
    rate = switches / max(total, 1) * 10
    p.check(rate >= 1.2, 15, f"{rate:.1f} speaker switches per 10s" + ("" if rate >= 1.2 else " - too few pattern breaks"))
    held = [g for g in gaps if g >= 1.0]
    if held: p.ok(f"{len(held)} held silence(s) ({', '.join(f'{g:.1f}s' for g in held)}) - tension the viewer feels")
    else: p.look("no silence over 1s - a drama with no held beat has no peak; is that intended?")
    youn = len(YOU.findall(allw)) / max(len(words(allw)), 1) * 100
    if youn < 2: p.hit(15, f"'you' is {youn:.1f}% of words - the viewer is watching, not being spoken to")
    else: p.ok(f"'you' is {youn:.1f}% of words")
    if first_q is not None:
        answer_at = L[min(first_q + 2, len(L) - 1)]["start"] / total
        p.look(f"the hook's question opens at line {first_q + 1}; check its answer arrives after "
               f"~{answer_at:.0%} of the runtime, not in the next breath")
    lenses["PSYCHOLOGY"] = p

    # MOTIVATION - one small action, concrete, after the low point, no shame
    m = Lens("MOTIVATION")
    acts = [l for l in L if any(ACTION.match(s.strip()) for s in re.split(r"[.!?]", l["text"]) if s.strip())]
    if not acts: m.hit(35, "no line tells the viewer to DO something - inspiration without an action fades by the next video")
    else:
        act = acts[-1]
        if not (NUM.search(act["text"]) or WHEN.search(act["text"])):
            m.hit(15, f"the action ('{act['text'][:50]}...') has no size or time - make it small and today")
        else: m.ok(f"action is concrete: '{act['text'][:70]}'")
        if act["start"] / total < 0.5: m.hit(10, "the action comes before the halfway point - earn it with the problem first")
    shame = [w for l in L for w in SHAME.findall(l["text"])]
    if shame: m.look(f"shame words ({', '.join(sorted(set(w.lower() for w in shame)))}) - fine said by the host about "
                     "himself, never aimed at the viewer; shame makes people swipe, hope makes them follow")
    lenses["MOTIVATION"] = m

    # SOCIAL - the comment, the quote, the share
    s = Lens("SOCIAL")
    if ANSWERABLE.search(L[-1]["text"]): s.ok("the comment prompt is answerable in a word or a number")
    else: s.hit(25, "the comment prompt needs thought to answer - ask for a number, a side, or one word")
    quotes = [x for l in L if l["spk"] != L[0]["spk"] for x in re.split(r"(?<=[.!?])\s+", l["text"])
              if 4 <= len(words(x)) <= 12 and CONTRAST.search(x)]
    if quotes: s.ok("quotable: " + " | ".join(f"'{q}'" for q in quotes[:3]))
    else: s.hit(15, "no short, standalone line worth screenshotting - the share is a sentence, not a video")
    if not any(CONFESS.search(l["text"]) for l in L if l["spk"] == L[0]["spk"]):
        s.hit(10, "the host admits nothing about himself - relatability is a confession")
    if not SHARE.search(allw): s.look("no share trigger ('send this to someone who...') - optional, often costs less than it earns")
    lenses["SOCIAL"] = s

    # CINEMATIC - rhythm (the script half; the cut pass sees the picture)
    c = Lens("CINEMATIC")
    cv = float(np.std(turns) / max(np.mean(turns), 0.1))
    if cv < 0.3: c.hit(15, f"line lengths are even (variation {cv:.2f}) - a monotone rhythm; mix a 1-second line with a long one")
    else: c.ok(f"rhythm varies (line-length variation {cv:.2f})")
    short = [l for l in L if l["end"] - l["start"] <= 2.0]
    c.check(bool(short), 10, f"{len(short)} punch line(s) of 2s or less" if short else
            "no punch line under 2s - drama needs a short hit")
    c.look("mark what is ON SCREEN for every line: a card, a number, a cut, a light change - a line with nothing new to see is a podcast")
    lenses["CINEMATIC"] = c

    # ATTACHMENT - the series, the host, the signature
    t = Lens("ATTACHMENT")
    if not BRAND.search(allw): t.hit(15, "the channel is never named")
    t.look("callback: does anything here point to an earlier episode, or set up the next one?")
    t.look("signature: the format line ('I asked AI'), the AI's look, the sign-off - all the same as last time?")
    lenses["ATTACHMENT"] = t

    # TRUST - every number checkable, the title paid off
    r = Lens("TRUST")
    nums = sorted(set(n.group(0).lower() for l in L for n in NUM.finditer(l["text"])))
    if nums: r.look(f"numbers said out loud: {', '.join(nums)} - show the arithmetic once before you publish")
    r.look("the hook's promise is paid in full and on screen, not implied")
    lenses["TRUST"] = r
    return lenses, dict(seconds=round(total, 1), lines=len(L), hook=verdict)

# --- cut pass --------------------------------------------------------------------
def ff(args): return subprocess.run(["ffmpeg", "-hide_banner", "-nostats"] + args, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace")

def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,codec_type",
                        "-of", "json", path], capture_output=True, text=True)
    j = json.loads(r.stdout); v = next(s for s in j["streams"] if s["codec_type"] == "video")
    return float(j["format"]["duration"]), v["width"], v["height"]

def loudness(path):
    err = ff(["-i", path, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
    I = re.findall(r"I:\s+(-?[\d.]+) LUFS", err); P = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", err)
    return (float(I[-1]) if I else None), (float(P[-1]) if P else None)

def first_sound(path):
    err = ff(["-i", path, "-vn", "-af", "silencedetect=noise=-35dB:d=0.15", "-f", "null", "-"]).stderr
    starts = re.findall(r"silence_start: (-?[\d.]+)", err); ends = re.findall(r"silence_end: ([\d.]+)", err)
    if starts and float(starts[0]) <= 0.05 and ends: return float(ends[0])
    return 0.0

def frames(path, fps=4, w=54, h=96):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", f"fps={fps},scale={w}:{h},format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)

def cut_pass(path, timeline=None, thumb=None, sheet=None, lead=0.4):
    """lead: seconds of the cut before the timeline's first word (the builds keep a 0.4 s breath)."""
    dur, W, H = probe(path)
    lenses = {k: Lens(k) for k in ("ALGORITHM", "PSYCHOLOGY", "CINEMATIC", "TRUST")}
    a, p, c, r = lenses["ALGORITHM"], lenses["PSYCHOLOGY"], lenses["CINEMATIC"], lenses["TRUST"]

    if (W, H) != (1080, 1920): a.hit(20, f"{W}x{H} - a Short is 1080x1920")
    lo, hi = SHORT_BEST
    if dur > SHORT_MAX: a.hit(30, f"{dur:.1f}s - over {SHORT_MAX}s")
    elif dur > hi: a.hit(10, f"{dur:.1f}s - above the {lo}-{hi}s band")
    else: a.ok(f"{dur:.1f}s")
    fs = first_sound(path)
    a.check(fs <= 1.0, 20, f"first sound at {fs:.2f}s" + ("" if fs <= 1.0 else " - a silent opening is a swipe"))
    if timeline:
        a.check(lead <= 1.0, 15, f"first word at {lead:.2f}s" + ("" if lead <= 1.0 else " - music is not a hook; open on the voice"))

    I, P = loudness(path)
    if I is not None:
        if abs(I + 14) > 1.5: c.hit(10, f"loudness {I:.1f} LUFS - aim for -14")
        else: c.ok(f"loudness {I:.1f} LUFS")
    if P is not None and P > -1.0: c.hit(10, f"true peak {P:.1f} dBFS - clips on some phones; keep it under -1")

    F = frames(path)
    d = np.abs(np.diff(F, axis=0)).mean(axis=(1, 2))        # mean pixel change per 0.25 s
    moving = d > 2.5
    still, run = 0, 0
    for mv in moving:
        run = 0 if mv else run + 1; still = max(still, run)
    still_s = still / 4
    if still_s > 4: c.hit(20, f"{still_s:.1f}s where the picture barely changes - add a card, a punch-in or a light change")
    elif still_s > 2.5: c.hit(8, f"{still_s:.1f}s of near-still picture")
    else: c.ok(f"longest near-still stretch {still_s:.1f}s")
    cuts = int((d > 18).sum())
    c.ok(f"{cuts} hard visual changes ({cuts / dur * 10:.1f} per 10s)")
    black = int((F.mean(axis=(1, 2)) < 8).sum()) / 4
    if black > 0.5: c.hit(15, f"{black:.1f}s of black frames")

    seam = float(np.abs(F[0] - F[-1]).mean())
    (a.ok if seam < 25 else a.look)(f"loop seam: last frame vs first differs by {seam:.0f}/255"
                                    + ("" if seam < 25 else " - a hard jump on replay; fine if the end card is the point"))
    if thumb and os.path.exists(thumb):
        t = subprocess.run(["ffmpeg", "-v", "error", "-i", thumb, "-vf", "scale=54:96,format=gray", "-f", "rawvideo", "-"],
                           capture_output=True, check=True).stdout
        tdiff = float(np.abs(np.frombuffer(t, np.uint8).reshape(96, 54).astype(np.float32) - F[0]).mean())
        r.check(tdiff < 20, 10, f"first frame vs thumbnail differs by {tdiff:.0f}/255"
                                        + ("" if tdiff < 20 else " - the feed's cover frame will not match the thumbnail"))

    if timeline:
        g = json.load(open(timeline, encoding="utf-8")); dropped = g["lines"][0]["start"] - lead
        silences = [(x["end"], y["start"]) for x, y in zip(g["lines"], g["lines"][1:]) if y["start"] - x["end"] >= 1.0]
        for s0, s1 in silences:
            i0, i1 = int((s0 - dropped) * 4), int((s1 - dropped) * 4)
            if 0 <= i0 < i1 <= len(d):
                p.check(d[i0:i1].mean() > 2.5, 10, f"silence {s0 - dropped:.1f}-{s1 - dropped:.1f}s " +
                    ("has something moving on screen" if d[i0:i1].mean() > 2.5 else "is also visually still - a dead beat, not a held one"))

    if sheet:
        contact_sheet(path, dur, timeline, sheet, lead)
        c.look(f"contact sheet {sheet}: Shorts UI zones are shaded red - nothing that matters may sit in them")
    return lenses, dict(seconds=round(dur, 1), size=f"{W}x{H}", lufs=I, peak=P)

def contact_sheet(path, dur, timeline, out, lead=0.4):
    """Frames at the beats, with the Shorts overlay zones shaded: right rail and bottom title/caption bar."""
    from PIL import Image, ImageDraw
    ts = [0.0, 0.5, 1.5, 3.0]
    if timeline:
        g = json.load(open(timeline, encoding="utf-8")); t0 = g["lines"][0]["start"] - lead
        ts += [l["start"] - t0 + 0.4 for l in g["lines"]]
    ts = sorted(set(round(min(t, dur - 0.1), 1) for t in ts + [dur - 0.5]))
    tw, th = 216, 384
    img = Image.new("RGB", (tw * min(len(ts), 6), th * ((len(ts) + 5) // 6) + 0), "black")
    for i, t in enumerate(ts):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1",
                              "-vf", f"scale={tw}:{th}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True).stdout
        if len(raw) != tw * th * 3: continue
        f = Image.frombytes("RGB", (tw, th), raw).convert("RGBA")
        z = Image.new("RGBA", (tw, th)); dz = ImageDraw.Draw(z)
        dz.rectangle([tw * 0.84, th * 0.42, tw, th * 0.86], fill=(255, 0, 0, 70))   # like/comment/share rail
        dz.rectangle([0, th * 0.86, tw, th], fill=(255, 0, 0, 70))                  # title, channel, sound
        f = Image.alpha_composite(f, z).convert("RGB")
        ImageDraw.Draw(f).text((6, 4), f"{t:.1f}s", fill=(255, 255, 0))
        img.paste(f, ((i % 6) * tw, (i // 6) * th))
    img.save(out, quality=88)

# --- report ----------------------------------------------------------------------
def verdict(lenses):
    v = [l.score for l in lenses.values()]
    return round(0.6 * sum(v) / len(v) + 0.4 * min(v))

def band(v): return "STRONG" if v >= 80 else "WORKABLE" if v >= 65 else "WEAK"

def report(kind, lenses, facts):
    print(f"\n  {kind.upper()} REVIEW  " + "  ".join(f"{k}={v}" for k, v in facts.items()))
    print("  " + "-" * 72)
    for l in lenses.values():
        l.score = clamp(l.score)
        print(f"  {l.name:<12} {l.score:3d}  {'#' * (l.score // 5)}")
        for tag, msg in l.notes:
            print(f"      {tag:<4} {msg}")
    v = verdict(lenses); low = min(lenses.values(), key=lambda l: l.score)
    print("  " + "-" * 72)
    print(f"  VERDICT      {v:3d}  {band(v)}   weakest: {low.name}\n")

def main():
    a = sys.argv[1:]
    if len(a) < 2 or a[0] not in ("script", "cut"):
        print(__doc__); sys.exit(1)
    opt = lambda k: a[a.index(k) + 1] if k in a else None
    if a[0] == "script":
        lenses, facts = script_pass(load_script(a[1]))
    else:
        lenses, facts = cut_pass(a[1], opt("--timeline"), opt("--thumb"), opt("--sheet"), float(opt("--lead") or 0.4))
    if "--json" in a:
        for l in lenses.values(): l.score = clamp(l.score)
        print(json.dumps({"facts": facts, "verdict": verdict(lenses),
                          "lenses": {k: {"score": l.score, "notes": l.notes} for k, l in lenses.items()}}, indent=1))
    else:
        report(a[0], lenses, facts)

if __name__ == "__main__":
    main()

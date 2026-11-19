#!/usr/bin/env python3
"""brand_splice.py - put the approved "Nepal" into a voiced line, keeping the line's length.

    python3 brand_splice.py line.mp3 --at 6.16 --end 6.83      # the bad word's span in the line, seconds
    python3 brand_splice.py line.mp3 --at 6.16 --end 6.83 --tempo 0.85

The reference is host.json -> voice.brand_clip ("PMST, Nepal" from ep02). Its "Nepal" is found as
everything after the longest pause in the clip. The line's span is found on its loudness envelope:
from the dip after "PMST" to the dip before the next word (SKILL.md -> The brand, out loud). The
reference word goes in where the old one started, matched to the old word's loudness, slowed by
--tempo if the line is slower than the clip, with silence after it up to --end. The line keeps its
length, so a clip already animated from it stays in sync. The original is kept as <stem>-orig.mp3.
"""
import json, os, shutil, subprocess, sys
import numpy as np

KIT = os.path.join(os.path.expanduser("~"), ".claude", "youtube", "host")
SR = 44100

def load(path, tempo=1.0):
    af = ["-af", f"atempo={tempo}"] if tempo != 1.0 else []
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path] + af + ["-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768

def envelope(x, win=0.01):
    n = int(win * SR)
    return np.sqrt(np.convolve(x ** 2, np.ones(n) / n, "same"))

def ref_word(clip):
    """The last word of the clip: everything after its longest pause."""
    quiet = envelope(clip) < 10 ** (-50 / 20)
    best, run, end = 0, 0, 0
    for i, q in enumerate(quiet):
        run = run + 1 if q else 0
        if run > best and i < len(quiet) - SR // 10:
            best, end = run, i
    word = clip[end:]
    loud = np.where(envelope(word) > 10 ** (-45 / 20))[0]
    return word[:loud[-1] + int(0.02 * SR)] if len(loud) else word

def main():
    a = sys.argv[1:]
    if not a or "--at" not in a or "--end" not in a:
        print(__doc__); sys.exit(1)
    line = a[0]; at = float(a[a.index("--at") + 1]); end = float(a[a.index("--end") + 1])
    tempo = float(a[a.index("--tempo") + 1]) if "--tempo" in a else 1.0
    host = json.load(open(os.path.join(KIT, "host.json")))
    clip = load(os.path.join(KIT, host["voice"]["brand_clip"]["file"]), tempo)
    word = ref_word(clip)

    stem, ext = os.path.splitext(line)
    orig = stem + "-orig" + ext
    if not os.path.exists(orig):
        shutil.copy2(line, orig)
    x = load(orig).copy()
    i0, i1 = int(at * SR), int(end * SR)
    old = x[i0:i1]
    rms = lambda v: np.sqrt(np.mean(v[np.abs(v) > 1e-3] ** 2)) if (np.abs(v) > 1e-3).any() else 1e-3
    word = word * (rms(old) / rms(word))
    if len(word) > i1 - i0:
        sys.exit(f"the reference word is {len(word) / SR:.2f}s, the span only {(i1 - i0) / SR:.2f}s - "
                 "widen the span or raise --tempo")
    fade = int(0.008 * SR)
    word[:fade] *= np.linspace(0, 1, fade); word[-fade:] *= np.linspace(1, 0, fade)
    x[i0:i1] = 0
    x[i0:i0 + len(word)] = word
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-",
                    "-b:a", "128k", line], input=pcm, check=True)
    print(f"{line}: 'Nepal' from the reference at {at:.2f}s ({len(word) / SR:.2f}s, tempo {tempo}), "
          f"silence to {end:.2f}s; original kept as {os.path.basename(orig)}")

if __name__ == "__main__":
    main()

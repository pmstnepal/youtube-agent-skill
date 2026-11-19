"""Photo -> talking video test: one portrait + one voiced line through sync-3.

    python avatar_test.py <run>    -> out/<run>/avatar-test.mp4 (+ portrait.jpg, the exact image sent)

Runs are listed in RUNS. The job id is saved before polling, so a re-run resumes instead of paying twice.
"""
import json, os, sys, time
import requests
from PIL import Image, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.join(os.path.expanduser("~"), ".claude", "youtube", "host")
AUDIO = os.path.join(HERE, "..", "ep02-discipline", "voice", "you1.mp3")
OUT = os.path.join(HERE, "out")
SYNC = "https://api.sync.so/v2"
# photo, tall crop around head and shoulders (outstretched arm left out), lipsync expressiveness 0..1
RUNS = {
    "a": ("PST03122.JPG", (1250, 0, 3750, 3400), 0.5),    # lips closed: the model invents teeth
    "b": ("PST03126.JPG", (1680, 0, 4180, 3400), 0.2),    # teeth showing, calmer
}
CALM = ("the same man talking calmly to the camera in a podcast, subtle natural expressions, minimal head "
        "movement, keep his exact face, beard and teeth from the photo, steady camera")
SIZE = (1100, 1496)                   # same 1000:1360 shape as the stage

def check(r, what):
    if not r.ok:
        sys.exit(f"{what} failed: HTTP {r.status_code} {r.text[:400]}")
    return r

if __name__ == "__main__":
    key = os.environ.get("SYNC_API_KEY") or sys.exit("SYNC_API_KEY is not set")
    run = sys.argv[1] if len(sys.argv) > 1 else "b"
    photo, crop, temp = RUNS[run]
    OUT = os.path.join(OUT, run); os.makedirs(OUT, exist_ok=True)
    img, idfile = os.path.join(OUT, "portrait.jpg"), os.path.join(OUT, "job.id")
    ImageOps.exif_transpose(Image.open(os.path.join(KIT, "portraits", photo))).crop(crop).resize(SIZE, Image.LANCZOS).save(img, quality=95)

    if os.path.exists(idfile):
        gid = open(idfile).read().strip(); print("resuming", gid)
    else:
        opts = {"i2v_prompt": CALM, "temperature": temp}
        with open(img, "rb") as i, open(AUDIO, "rb") as a:
            r = check(requests.post(f"{SYNC}/generate", headers={"x-api-key": key},
                                    data={"model": "sync-3", "options": json.dumps(opts)},
                                    files={"image": ("portrait.jpg", i, "image/jpeg"),
                                           "audio": ("you1.mp3", a, "audio/mpeg")}, timeout=600), "submit")
        gid = r.json()["id"]; open(idfile, "w").write(gid); print("submitted", gid)

    while True:
        time.sleep(10)
        g = check(requests.get(f"{SYNC}/generate/{gid}", headers={"x-api-key": key}, timeout=60), "status").json()
        print(" ", g["status"], flush=True)
        if g["status"] == "COMPLETED":
            open(os.path.join(OUT, "avatar-test.mp4"), "wb").write(check(requests.get(g["outputUrl"], timeout=600), "download").content)
            print(f"done: out/{run}/avatar-test.mp4"); break
        if g["status"] in ("FAILED", "REJECTED"):
            os.remove(idfile); sys.exit(f"{g['status']}: {g.get('errorCode')} {g.get('error')}")

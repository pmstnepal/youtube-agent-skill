"""Hand the five Tihar Shorts to the uploader in the automation repo.

    python enqueue.py            -> <queue>/tihar-short-N/{video.mp4, meta.json}

The uploader uploads them as PRIVATE; publish.py then makes Short 1 public and schedules the rest
one per day. No AI in these (a real music video), so containsSyntheticMedia is False.
"""
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
QUEUE = os.environ.get("UPLOAD_QUEUE_DIR", "D:/pmst-services/automation/upload_queue")
FULL = "https://youtu.be/g2PgoPJp3_s"

# n, title (post order is in publish.py)
TITLES = {
    1: "Tihar Song 🪔 Sing along this Tihar | तिहार गीत #shorts",
    2: "Deusi Bhailo Song 2083 🪔 देउसी भैलो #shorts",
    3: "Tihar Song 2083 🪔 तिहार आयो #shorts",
    4: "Tihar Dance Vibes 🪔 तिहार गीत #shorts",
    5: "Deusi Bhailo Song 🪔 तिहार गीत #shorts",
}

DESCRIPTION = "\n".join([
    f"Full song 👉 {FULL}",
    "Deusi Bhailo Song with Lyrics | तिहार गीत 🪔",
    "Artists: Noren & Nhyuwave · PMST US Nepal",
    "",
    "शुभ दीपावली तथा तिहारको शुभकामना! 🪔",
    "",
    "#tihar #deusibhailo #tiharsong #shorts",
])

TAGS = ["tihar song", "tihar song 2083", "deusi bhailo", "deusi bhailo 2083", "deusi bhailo song",
        "deusi song", "tihar song nepali", "तिहार गीत", "देउसी भैलो", "भैलो गीत", "nepali tihar song",
        "PMST US Nepal"]

if __name__ == "__main__":
    for n, title in TITLES.items():
        name = f"tihar-short-{n}"
        video = os.path.join(HERE, "out", f"{name}.mp4")
        if not os.path.exists(video):
            sys.exit(f"missing {video} - run build.py first")
        dest = os.path.join(QUEUE, name)
        if os.path.exists(os.path.join(dest, "result.json")) or os.path.exists(os.path.join(QUEUE, "_uploaded", name)):
            print(f"{name} was already uploaded - not queueing it twice")
            continue
        os.makedirs(dest, exist_ok=True)
        shutil.copy2(video, os.path.join(dest, "video.mp4"))
        meta = {
            "title": title,
            "description": DESCRIPTION,
            "tags": TAGS,
            "categoryId": "10",                 # Music
            "defaultLanguage": "ne",
            "containsSyntheticMedia": False,    # real footage, no AI
            "madeForKids": False,
            "privacyStatus": "private",
        }
        json.dump(meta, open(os.path.join(dest, "meta.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        print(f"queued: {dest}")

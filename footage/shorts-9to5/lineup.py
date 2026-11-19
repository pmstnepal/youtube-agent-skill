"""The Shorts line-up: which Short goes out when, queued and scheduled through the automation uploader.

    python lineup.py                 -> the calendar, nothing called
    python lineup.py queue s1 s2     -> <queue>/<name>/{video.mp4, meta.json, thumbnail.jpg}
    python lineup.py schedule s1 s2  -> after uploader.py: thumbnail + publishAt (private until then)

Slots: Wed / Sat / Sun at 13:00 UTC (18:45 NPT) - the channel's own data puts comment activity at
19:00-21:00 NPT with Wed and Sat strongest, and these Shorts are for that audience (Nepali music fans).
No two Shorts from the same song back to back. publish_s4.py did the first one by hand; this is the
same logic for the rest.
"""
import json, os, shutil, subprocess, sys

AUTOMATION = "D:/pmst-services/automation"
HERE = os.path.dirname(os.path.abspath(__file__))
QUEUE = os.environ.get("UPLOAD_QUEUE_DIR", f"{AUTOMATION}/upload_queue")
FULL = "https://www.youtube.com/watch?v=egFThJ_X2C8"
TAGS = ["9 to 5", "Pema Man Singh Tamang", "Nepali song", "Nepali music", "PMST Nepal", "Nepali music video"]
CREDIT = [f"Full song: 9 to 5 - Pema Man Singh Tamang (Official) ▶ {FULL}",
          "Vocals, music, lyrics: Pema Man Singh Tamang · Trumpet: Basanta Sunam"]

# key: (publishAt UTC, file in out/, thumbnail frame (s), title, first description line, extra tags, hashtags)
LINEUP = {
    "s4": ("2026-11-18T13:00:00Z", "s4.mp4", 17.5, "Office party at 5 PM… the cleaner at 9 AM 😂 | 9 to 5",
           "Every office has this one friend. 😂", ["office party", "office comedy", "guitar solo"],
           "#Shorts #NepaliSong #NepaliMusic #OfficeLife #9to5 #GuitarSolo #PMSTNepal"),
    "s1": ("2026-11-21T13:00:00Z", "s1.mp4", 27.5, "When the meeting could've been an email 😅 | 9 to 5",
           "Tag the coworker who's mentally somewhere else in every meeting. 😅", ["office meeting", "office life", "9 to 5 job"],
           "#Shorts #NepaliSong #NepaliMusic #OfficeLife #9to5 #Meeting #PMSTNepal"),
    "s2": ("2026-11-29T13:00:00Z", "s2.mp4", 0.6, "Guitar tapping on a Nepali song 🎸 | 9 to 5",
           "Acoustic guitar tapping - watch the right hand. 🎸", ["guitar tapping", "acoustic guitar", "fingerstyle guitar"],
           "#Shorts #GuitarTapping #AcousticGuitar #Fingerstyle #NepaliSong #9to5 #PMSTNepal"),
    "s3": ("2026-12-13T13:00:00Z", "s3.mp4", 0.6, "Acoustic guitar + trumpet 🎺 | 9 to 5",
           "Acoustic guitar and trumpet in one Nepali song. Does it work? 🎺", ["trumpet", "acoustic guitar", "live music"],
           "#Shorts #Trumpet #AcousticGuitar #NepaliSong #NepaliMusic #9to5 #PMSTNepal"),
}

def meta(key):
    _, _, _, title, line, extra, tags = LINEUP[key]
    return {"title": title, "description": "\n".join([line, "", *CREDIT, "", tags]),
            "tags": TAGS + extra, "categoryId": "10", "defaultLanguage": "ne",
            "containsSyntheticMedia": False, "madeForKids": False, "privacyStatus": "private"}

def name(key):
    return f"9to5-{key}"

if __name__ == "__main__":
    step, keys = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if not step:
        for k, (at, *_rest) in sorted(LINEUP.items(), key=lambda kv: kv[1][0]):
            print(f"{at}  {k}  {LINEUP[k][3]}")
        sys.exit(0)
    if step == "queue":
        for k in keys:
            done = os.path.join(QUEUE, "_uploaded", name(k))
            if os.path.exists(done):
                print(f"{k}: already uploaded - skipped"); continue
            at, f, thumb_at = LINEUP[k][:3]
            dest = os.path.join(QUEUE, name(k)); os.makedirs(dest, exist_ok=True)
            shutil.copy2(os.path.join(HERE, "out", f), os.path.join(dest, "video.mp4"))
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(thumb_at), "-i", os.path.join(HERE, "out", f),
                            "-frames:v", "1", "-q:v", "2", os.path.join(dest, "thumbnail.jpg")], check=True)
            json.dump(meta(k), open(os.path.join(dest, "meta.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
            print(f"{k}: queued for {at}")
    elif step == "schedule":
        sys.path.insert(0, AUTOMATION); os.chdir(AUTOMATION)
        from main import YouTubePlaylistManager                # noqa: E402
        from googleapiclient.http import MediaFileUpload       # noqa: E402
        m = YouTubePlaylistManager(); m.authenticate(); yt = m.youtube
        for k in keys:
            done = os.path.join(QUEUE, "_uploaded", name(k))
            res_path = os.path.join(done, "result.json"); res = json.load(open(res_path)); vid = res["videoId"]
            at = LINEUP[k][0]
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(os.path.join(done, "thumbnail.jpg"),
                                                                        mimetype="image/jpeg")).execute()
            r = yt.videos().update(part="status", body={"id": vid, "status": {
                "privacyStatus": "private", "publishAt": at, "selfDeclaredMadeForKids": False,
                "embeddable": True, "publicStatsViewable": True, "license": "youtube"}}).execute()
            res.update(privacyStatus="private (scheduled)", publishAt=at); json.dump(res, open(res_path, "w"), indent=2)
            print(f"{k}: {res['url']} -> public {r['status'].get('publishAt')}")

"""Queue, upload and schedule Short s4 (office party / the cleaner) from the "9 to 5" music video.

    python publish_s4.py --dry     -> prints what would happen, calls nothing
    python publish_s4.py queue     -> <queue>/9to5-s4/{video.mp4, meta.json, thumbnail.jpg}
    python publish_s4.py schedule  -> after uploader.py: thumbnail + publishAt (stays private until then)

Aimed at the channel's own audience (Nepali music fans), so the time comes from the channel's data:
comments peak 19:00-21:00 NPT and Wednesday is one of the two strongest days. PUBLISH_AT is 18:45 NPT,
just ahead of the peak. Real footage of the channel's own song - no AI label.
"""
import json, os, shutil, subprocess, sys

AUTOMATION = "D:/pmst-services/automation"
HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "9to5-s4"
QUEUE = os.environ.get("UPLOAD_QUEUE_DIR", f"{AUTOMATION}/upload_queue")
DONE = os.path.join(QUEUE, "_uploaded", NAME)
VIDEO = os.path.join(HERE, "out", "s4.mp4")
THUMB = os.path.join(HERE, "out", "s4-thumb.jpg")
THUMB_AT = 17.5                         # seconds into s4: the noodles close-up (source 3:22)
PUBLISH_AT = "2026-11-18T13:00:00Z"     # Wed 18:45 NPT
FULL = "https://www.youtube.com/watch?v=egFThJ_X2C8"

META = {
    "title": "Office party at 5 PM… the cleaner at 9 AM 😂 | 9 to 5",
    "description": "\n".join([
        "Every office has this one friend. 😂",
        "",
        f"Full song: 9 to 5 - Pema Man Singh Tamang (Official) ▶ {FULL}",
        "Vocals, music, lyrics: Pema Man Singh Tamang · Trumpet: Basanta Sunam",
        "",
        "#Shorts #NepaliSong #NepaliMusic #OfficeLife #9to5 #GuitarSolo #PMSTNepal",
    ]),
    "tags": ["9 to 5", "Pema Man Singh Tamang", "Nepali song", "Nepali music", "office party", "office life",
             "office comedy", "guitar solo", "acoustic guitar", "trumpet", "PMST Nepal", "Nepali music video"],
    "categoryId": "10",                 # Music
    "defaultLanguage": "ne",
    "containsSyntheticMedia": False,
    "madeForKids": False,
    "privacyStatus": "private",
}

if __name__ == "__main__":
    step = next((a for a in sys.argv[1:] if not a.startswith("--")), "")
    if "--dry" in sys.argv or not step:
        print(json.dumps(META, ensure_ascii=False, indent=1)); print("publishAt:", PUBLISH_AT); sys.exit(0)
    if step == "queue":
        if os.path.exists(DONE):
            sys.exit(f"{NAME} was already uploaded - not queueing it twice")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(THUMB_AT), "-i", VIDEO, "-frames:v", "1",
                        "-q:v", "2", THUMB], check=True)
        dest = os.path.join(QUEUE, NAME); os.makedirs(dest, exist_ok=True)
        shutil.copy2(VIDEO, os.path.join(dest, "video.mp4")); shutil.copy2(THUMB, os.path.join(dest, "thumbnail.jpg"))
        json.dump(META, open(os.path.join(dest, "meta.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        print(f"queued: {dest}")
    elif step == "schedule":
        sys.path.insert(0, AUTOMATION); os.chdir(AUTOMATION)
        from main import YouTubePlaylistManager                # noqa: E402
        from googleapiclient.http import MediaFileUpload       # noqa: E402
        res_path = os.path.join(DONE, "result.json"); res = json.load(open(res_path)); vid = res["videoId"]
        m = YouTubePlaylistManager(); m.authenticate(); yt = m.youtube
        yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(os.path.join(DONE, "thumbnail.jpg"),
                                                                    mimetype="image/jpeg")).execute()
        print("thumbnail set")
        r = yt.videos().update(part="status", body={"id": vid, "status": {
            "privacyStatus": "private", "publishAt": PUBLISH_AT, "selfDeclaredMadeForKids": False,
            "embeddable": True, "publicStatsViewable": True, "license": "youtube"}}).execute()
        print("status:", r["status"])
        res.update(privacyStatus="private (scheduled)", publishAt=PUBLISH_AT); json.dump(res, open(res_path, "w"), indent=2)
        print(f"scheduled: {res['url']} goes public {PUBLISH_AT}")

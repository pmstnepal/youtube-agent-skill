"""The catalogue Shorts line-up: which Short goes out when, queued and scheduled through the automation uploader.

    python lineup.py                 -> the calendar (with the 9 to 5 Shorts already scheduled), nothing called
    python lineup.py queue b1 k1     -> <queue>/cat-<id>/{video.mp4, meta.json, thumbnail.jpg}
    python lineup.py schedule b1 k1  -> after uploader.py: thumbnail + publishAt (private until then)

Slots: Wed / Sat / Sun at 13:00 UTC (18:45 NPT), ahead of the channel's 19:00-21:00 NPT comment peak.
No song twice in a row; the big songs (Baini, Garibi) come back every ~2 weeks.
"""
import json, os, shutil, subprocess, sys

AUTOMATION = "D:/pmst-services/automation"
HERE = os.path.dirname(os.path.abspath(__file__))
QUEUE = os.environ.get("UPLOAD_QUEUE_DIR", f"{AUTOMATION}/upload_queue")
BASE_TAGS = ["Pema Man Singh Tamang", "PMST Nepal", "Nepali song", "Nepali music"]

# source: (full video, credit lines, tags)
SOURCES = {
    "baini": ("https://www.youtube.com/watch?v=JKTUO-dBjZs",
              ["Baini (Selin) - VTEN ft. Pema Man Singh Tamang",
               "Lyrics: Samir Ghising (VTEN) · Music: Pema Man Singh Tamang · Direction: Uman Waiba"],
              ["Baini", "Baini Selin", "VTEN", "Nepali rap", "Nepali hip hop"]),
    "garibi": ("https://www.youtube.com/watch?v=Ieeewp40k3k",
               ["Garibi - Samir Ghising (VTEN)"],
               ["Garibi", "VTEN", "Samir Ghising", "Nepali rap", "Nepali hip hop"]),
    "mahasagar": ("https://www.youtube.com/watch?v=lBRCO5PaKM0",
                  ["Maha Sagar - Nima Rumba · celebrating 30+ years",
                   "Music & lyrics: Nima Rumba · Directed by Pema Man Singh Tamang"],
                  ["Maha Sagar", "Nima Rumba", "Nepali pop", "Rumba Records"]),
    "kancha": ("https://www.youtube.com/watch?v=3F-JMnOIe9Q",
               ["Hey Kancha (Live) - Sangita Shakya (Thapa) & Dharma Manandhar"],
               ["Hey Kancha", "Sangita Shakya", "Dharma Manandhar", "Nepali live music", "Nepali classic song"]),
    "prashant": ("https://www.youtube.com/watch?v=fEKCTxelbG0",
                 ["Full interview: Prashant Tamang (Indian Idol Season 3 winner) on The Tenzing's Show"],
                 ["Prashant Tamang", "Indian Idol", "Indian Idol 3", "The Tenzing's Show", "Nepali interview"]),
}

# id: (publishAt UTC, source, thumbnail frame (s), title, first description line, hashtags)
LINEUP = {
    "b1": ("2026-11-22T13:00:00Z", "baini", 15.5, "Baini (Selin) - 11 million views later 🎹 | VTEN x PMST",
           "Piano meets rap. Still one of our favourite moments. 🎹",
           "#Shorts #Baini #VTEN #NepaliSong #NepaliRap #PMSTNepal"),
    "k1": ("2026-11-25T13:00:00Z", "kancha", 2.0, "Hey Kancha - the classic duet, live 🎤",
           "A classic, sung live with harmonium and tabla. 🎤",
           "#Shorts #HeyKancha #NepaliClassic #LiveMusic #NepaliSong #PMSTNepal"),
    "g1": ("2026-11-28T13:00:00Z", "garibi", 2.0, "Garibi - VTEN in the streets of Kathmandu 🔥 | 5.7M views",
           "Filmed in the streets of Kathmandu. 🔥",
           "#Shorts #Garibi #VTEN #Kathmandu #NepaliRap #PMSTNepal"),
    "m1": ("2026-12-02T13:00:00Z", "mahasagar", 27.5, "Nima Rumba - Maha Sagar 🎸 | 30+ years of music",
           "Nima Rumba, a guitar and the mountains. 🎸",
           "#Shorts #NimaRumba #MahaSagar #NepaliSong #NepaliMusic #PMSTNepal"),
    "b2": ("2026-12-06T13:00:00Z", "baini", 1.5, "Baini (Selin) 💔 | VTEN x Pema Man Singh Tamang",
           "Some songs stay with you. 💔",
           "#Shorts #Baini #VTEN #NepaliSong #SadSong #PMSTNepal"),
    "k2": ("2026-12-09T13:00:00Z", "kancha", 18.0, "Hey Kancha - Dharma Manandhar, live 🎤",
           "Dharma Manandhar takes the verse. 🎤",
           "#Shorts #HeyKancha #NepaliClassic #LiveMusic #NepaliSong #PMSTNepal"),
    "g2": ("2026-12-12T13:00:00Z", "garibi", 21.5, "Garibi - the chorus 🎤 | VTEN",
           "म गरीब को छोरो हुँ… 🎤",
           "#Shorts #Garibi #VTEN #NepaliRap #NepaliHipHop #PMSTNepal"),
    "m2": ("2026-12-16T13:00:00Z", "mahasagar", 12.5, "Maha Sagar - Nima Rumba ❄️",
           "Snow, open sky and a Nima Rumba song. ❄️",
           "#Shorts #NimaRumba #MahaSagar #NepaliSong #NepaliMusic #PMSTNepal"),
    "b3": ("2026-12-20T13:00:00Z", "baini", 5.0, "VTEN - Baini (Selin) 🎤",
           "VTEN on Baini (Selin). 🎤",
           "#Shorts #Baini #VTEN #NepaliRap #NepaliHipHop #PMSTNepal"),
}
# rendered but NOT scheduled: the interview needs a listen first (Whisper cannot read it, and the frames
# show talk as much as singing) - pick the moments, then move them into LINEUP
ON_HOLD = {
    "p1": ("2026-12-05T13:00:00Z", "prashant", 3.0, "Prashant Tamang on The Tenzing's Show 🎤 | Indian Idol 3 winner",
           "Indian Idol Season 3 winner Prashant Tamang, live on The Tenzing's Show. 🎤",
           "#Shorts #PrashantTamang #IndianIdol #NepaliSong #TheTenzingsShow #PMSTNepal"),
    "p2": ("2026-12-19T13:00:00Z", "prashant", 3.0, "Prashant Tamang, live 🎤 | The Tenzing's Show",
           "Prashant Tamang (Indian Idol Season 3 winner), live on The Tenzing's Show. 🎤",
           "#Shorts #PrashantTamang #IndianIdol #NepaliSong #TheTenzingsShow #PMSTNepal"),
    "p3": ("2026-12-23T13:00:00Z", "prashant", 3.0, "Prashant Tamang - Indian Idol 3 winner 🎤 | The Tenzing's Show",
           "From our interview with Prashant Tamang on The Tenzing's Show. 🎤",
           "#Shorts #PrashantTamang #IndianIdol #NepaliMusic #TheTenzingsShow #PMSTNepal"),
}
# already scheduled by shorts-9to5/lineup.py - shown in the calendar only
NINE_TO_FIVE = {"s1": "2026-11-21T13:00:00Z", "s2": "2026-11-29T13:00:00Z", "s3": "2026-12-13T13:00:00Z"}

def meta(key):
    _, src, _, title, line, hashtags = LINEUP[key]
    full, credit, tags = SOURCES[src]
    return {"title": title, "description": "\n".join([line, "", f"Full video ▶ {full}", *credit, "", hashtags]),
            "tags": BASE_TAGS + tags, "categoryId": "10", "defaultLanguage": "ne",
            "containsSyntheticMedia": False, "madeForKids": False, "privacyStatus": "private"}

def name(key):
    return f"cat-{key}"

if __name__ == "__main__":
    step, keys = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if not step:
        cal = [(at, k, LINEUP[k][3]) for k, (at, *_r) in LINEUP.items()]
        cal += [(at, k, "9 to 5 (already scheduled)") for k, at in NINE_TO_FIVE.items()]
        cal += [("on hold             ", k, v[3]) for k, v in ON_HOLD.items()]
        for at, k, t in sorted(cal):
            print(f"{at}  {k:3s} {t}")
        sys.exit(0)
    if step == "queue":
        for k in keys:
            if os.path.exists(os.path.join(QUEUE, "_uploaded", name(k))):
                print(f"{k}: already uploaded - skipped"); continue
            at, _, thumb_at = LINEUP[k][:3]
            src = os.path.join(HERE, "out", f"{k}.mp4")
            dest = os.path.join(QUEUE, name(k)); os.makedirs(dest, exist_ok=True)
            shutil.copy2(src, os.path.join(dest, "video.mp4"))
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(thumb_at), "-i", src,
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

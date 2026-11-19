"""After the uploader: thumbnail, AI label, English captions, then public now.

    python publish.py --dry     -> prints what would be set, calls nothing
    python publish.py           -> sets it all and makes the video public

Same auth as ep04's schedule.py (the automation repo's token). The captions are cut from the
timeline at build time (captions/news.en.srt), offset like the video (count-in minus 0.4 s).
"""
import json, os, sys

AUTOMATION = "D:/pmst-services/automation"
HERE = os.path.dirname(os.path.abspath(__file__))
EPISODE = os.path.basename(HERE)
DONE = os.path.join(AUTOMATION, "upload_queue", "_uploaded", EPISODE)
CAPTIONS = os.path.join(HERE, "captions", "news.en.srt")

def srt():
    """One cue per caption chunk, timed like build.py's on-screen captions."""
    sys.path.insert(0, HERE)
    g = json.load(open(os.path.join(HERE, "guide", "timeline.json"))); start = g["count_in"] - 0.4
    stamp = lambda t: f"{int(t // 3600):02}:{int(t % 3600 // 60):02}:{int(t % 60):02},{int(round(t % 1 * 1000)) % 1000:03}"
    cues = []
    for l in g["lines"]:
        words, parts, cur = l["text"].split(), [], ""
        for w in words:
            if cur and len(cur) + 1 + len(w) > 42:
                parts.append(cur); cur = w
            else:
                cur = f"{cur} {w}".strip()
        parts.append(cur)
        s, e = l["start"] - start, l["end"] - start; tot = sum(len(p) for p in parts); t = s
        for p in parts:
            d = (e - s) * len(p) / tot; cues.append((t, t + d, p)); t += d
    return "\n".join(f"{i}\n{stamp(a)} --> {stamp(b)}\n{p}\n" for i, (a, b, p) in enumerate(cues, 1))

if __name__ == "__main__":
    dry = "--dry" in sys.argv
    os.makedirs(os.path.dirname(CAPTIONS), exist_ok=True)
    open(CAPTIONS, "w", encoding="utf-8").write(srt())
    if dry:
        from enqueue import META as meta
    else:
        meta = json.load(open(os.path.join(DONE, "meta.json"), encoding="utf-8"))
    snippet = {k: meta[k] for k in ("title", "description", "tags", "categoryId", "defaultLanguage")}
    snippet["defaultAudioLanguage"] = "en"
    status = {"privacyStatus": "public", "selfDeclaredMadeForKids": meta["madeForKids"],
              "containsSyntheticMedia": True, "embeddable": True, "publicStatsViewable": True, "license": "youtube"}
    if dry:
        print("title:", snippet["title"]); print("status:", status)
        print(open(CAPTIONS, encoding="utf-8").read()); sys.exit(0)

    sys.path.insert(0, AUTOMATION); os.chdir(AUTOMATION)
    from main import YouTubePlaylistManager                # noqa: E402
    from googleapiclient.http import MediaFileUpload       # noqa: E402
    res_path = os.path.join(DONE, "result.json")
    res = json.load(open(res_path)); vid = res["videoId"]
    m = YouTubePlaylistManager(); m.authenticate(); yt = m.youtube

    yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(os.path.join(DONE, "thumbnail.jpg"),
                                                                mimetype="image/jpeg")).execute()
    print("thumbnail set")
    yt.captions().insert(part="snippet", body={"snippet": {"videoId": vid, "language": "en", "name": "English",
                                                           "isDraft": False}},
                         media_body=MediaFileUpload(CAPTIONS, mimetype="application/octet-stream")).execute()
    print("captions: English uploaded")
    r = yt.videos().update(part="snippet,status", body={"id": vid, "snippet": snippet, "status": status}).execute()
    print("status:", r["status"])
    res.update(privacyStatus=r["status"]["privacyStatus"], thumbnail="thumbnail.jpg (custom)",
               containsSyntheticMedia=r["status"].get("containsSyntheticMedia"))
    json.dump(res, open(res_path, "w"), indent=2)
    print(f"public: {res['url']}")

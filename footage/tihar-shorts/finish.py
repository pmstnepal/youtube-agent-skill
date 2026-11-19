"""Metadata pass after publish.py: retitle the main song for search, fix the Shorts' titles and
descriptions, and comment the full-song link on every Short that is already public.

    python finish.py             -> safe to re-run; comments are posted once per Short

The main video is from 2018 and has no lyrics, so no "2083" and no "with Lyrics" anywhere.
Not in the Data API (set in Studio): Shorts "Related video", pinning a comment.
"""
import json, os, sys

AUTOMATION = "D:/pmst-services/automation"
DONE = os.path.join(AUTOMATION, "upload_queue", "_uploaded")
MAIN = "g2PgoPJp3_s"
FULL = f"https://youtu.be/{MAIN}"

MAIN_TITLE = "Deusi Bhailo Song | Tihar Song | तिहार गीत"
MAIN_HEADER = "\n".join([
    "Deusi Bhailo Song | Tihar Song | तिहार गीत 🪔",
    "शुभ दीपावली तथा तिहारको शुभकामना! Happy Tihar from PMST US Nepal.",
    "#tihar #deusibhailo #tiharsong",
    "",
])
NEW_TAGS = ["deusi bhailo", "deusi bhailo song", "tihar song nepali", "तिहार गीत", "देउसी भैलो",
            "भैलो गीत", "bhailo song", "nepali tihar song", "PMST US Nepal"]
DROP_TAGS = {"video", "song", "trending", "viral", "nepal"}     # too generic to help, cost tag space

SHORT_TITLES = {
    1: "Tihar Song 🪔 Sing along this Tihar | तिहार गीत #shorts",
    2: "Deusi Bhailo Song 🪔 देउसी भैलो #shorts",
    3: "Tihar Song 🪔 तिहार आयो #shorts",
    4: "Tihar Dance Vibes 🪔 तिहार गीत #shorts",
    5: "Deusi Bhailo Song 🪔 तिहार गीत #shorts",
}
SHORT_DESC = "\n".join([
    f"Full song 👉 {FULL}",
    "Deusi Bhailo Song | Tihar Song | तिहार गीत 🪔",
    "Artists: Noren & Nhyuwave · PMST US Nepal",
    "",
    "शुभ दीपावली तथा तिहारको शुभकामना! 🪔",
    "",
    "#tihar #deusibhailo #tiharsong #shorts",
])
COMMENT = f"पूरा गीत यहाँ 👉 {FULL}\nFull song here 👆 Happy Tihar! 🪔"

sys.path.insert(0, AUTOMATION)
os.chdir(AUTOMATION)                                    # config.py resolves token/credentials from here
from main import YouTubePlaylistManager                 # noqa: E402


def tag_len(tags):                                      # YouTube's 500-char limit counts quotes for spaced tags
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + len(tags) - 1


def retitle_main(yt):
    v = yt.videos().list(part="snippet", id=MAIN).execute()["items"][0]["snippet"]
    if v["title"] == MAIN_TITLE:
        print("main: already retitled")
        return
    tags = [t for t in v.get("tags", []) if t.lower() not in DROP_TAGS]
    for t in NEW_TAGS:
        if t.lower() not in {x.lower() for x in tags} and tag_len(tags + [t]) <= 500:
            tags.append(t)
    desc = v["description"] if v["description"].startswith(MAIN_HEADER) else MAIN_HEADER + v["description"]
    body = {"id": MAIN, "snippet": {"title": MAIN_TITLE, "description": desc, "tags": tags,
                                    "categoryId": v["categoryId"], "defaultLanguage": "ne",
                                    "defaultAudioLanguage": "ne"}}
    yt.videos().update(part="snippet", body=body).execute()
    print(f"main: {v['title']!r} -> {MAIN_TITLE!r} ({len(tags)} tags)")


def fix_short(yt, n, res):
    v = yt.videos().list(part="snippet,status", id=res["videoId"]).execute()["items"][0]
    s = v["snippet"]
    if s["title"] != SHORT_TITLES[n] or s["description"] != SHORT_DESC:
        yt.videos().update(part="snippet", body={"id": res["videoId"], "snippet": {
            "title": SHORT_TITLES[n], "description": SHORT_DESC, "tags": s.get("tags", []),
            "categoryId": s["categoryId"], "defaultLanguage": "ne", "defaultAudioLanguage": "ne"}}).execute()
        print(f"Short {n}: title/description updated")
    if res.get("commentId"):
        return
    if v["status"]["privacyStatus"] != "public":
        print(f"Short {n}: not public yet - re-run after {res.get('publishAt')} to comment")
        return
    c = yt.commentThreads().insert(part="snippet", body={"snippet": {
        "videoId": res["videoId"], "topLevelComment": {"snippet": {"textOriginal": COMMENT}}}}).execute()
    res["commentId"] = c["id"]
    print(f"Short {n}: link comment posted")


if __name__ == "__main__":
    m = YouTubePlaylistManager(); m.authenticate(); yt = m.youtube
    retitle_main(yt)
    for n in SHORT_TITLES:
        res_path = os.path.join(DONE, f"tihar-short-{n}", "result.json")
        if not os.path.exists(res_path):
            print(f"Short {n}: not uploaded, skipped")
            continue
        res = json.load(open(res_path))
        try:
            fix_short(yt, n, res)
        except Exception as e:
            print(f"Short {n}: FAILED {e}")
        json.dump(res, open(res_path, "w"), indent=2)

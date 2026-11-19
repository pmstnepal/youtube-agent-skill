"""Runs by itself just after YouTube flips EP04 public (Windows Task Scheduler, see register below).

    python after_publish.py            -> wait until public, post the prompt comment, snapshot stats
    python after_publish.py --stats    -> stats snapshot only (the +1 h and +24 h runs)
    python after_publish.py --dry      -> print what it would do, calls nothing that writes

Posting is idempotent: the comment id goes into result.json and is never posted twice. The API cannot
pin a comment - pin it by hand in Studio (Comments -> ... -> Pin). Everything is logged to
fx/after_publish.log so a run nobody watched can be read afterwards.
"""
import json, os, sys, time
from datetime import datetime, timezone

AUTOMATION = "D:/pmst-services/automation"
HERE = os.path.dirname(os.path.abspath(__file__))
EPISODE = os.path.basename(HERE)
RESULT = os.path.join(AUTOMATION, "upload_queue", "_uploaded", EPISODE, "result.json")
LOG = os.path.join(HERE, "fx", "after_publish.log")
COMMENT = "What's your screen time? Mine was 5 hours. Drop your number \U0001F447"
WAIT_MIN, POLL_S = 45, 60          # how long to wait for YouTube to flip it public

def log(msg):
    line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}Z  {msg}"
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def video(yt, vid):
    return yt.videos().list(part="status,statistics", id=vid).execute()["items"][0]

if __name__ == "__main__":
    dry, stats_only = "--dry" in sys.argv, "--stats" in sys.argv
    res = json.load(open(RESULT)); vid = res["videoId"]
    sys.path.insert(0, AUTOMATION); os.chdir(AUTOMATION)
    from main import YouTubePlaylistManager                 # noqa: E402
    m = YouTubePlaylistManager(); m.authenticate(); yt = m.youtube

    v = video(yt, vid)
    if not stats_only:
        deadline = time.time() + WAIT_MIN * 60
        while v["status"]["privacyStatus"] != "public" and time.time() < deadline and not dry:
            time.sleep(POLL_S); v = video(yt, vid)
        log(f"{vid} privacy: {v['status']['privacyStatus']}")
        if v["status"]["privacyStatus"] != "public" and not dry:
            log("not public yet - nothing posted; check Studio"); sys.exit(1)
        if res.get("promptCommentId"):
            log(f"prompt comment already posted ({res['promptCommentId']})")
        elif dry:
            log(f"[dry] would post: {COMMENT}")
        else:
            r = yt.commentThreads().insert(part="snippet", body={"snippet": {"videoId": vid,
                "topLevelComment": {"snippet": {"textOriginal": COMMENT}}}}).execute()
            res["promptCommentId"] = r["id"]
            log(f"posted prompt comment {r['id']} - pin it in Studio")

    s = v.get("statistics", {})
    snap = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **{k: int(s.get(k, 0)) for k in ("viewCount", "likeCount", "commentCount")}}
    log(f"stats {snap}")
    if not dry:
        res.setdefault("statsSnapshots", []).append(snap)
        json.dump(res, open(RESULT, "w"), indent=2)

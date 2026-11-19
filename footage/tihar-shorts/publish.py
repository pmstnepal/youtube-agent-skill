"""After the uploader: Short 1 goes public now, the rest are scheduled one per day.

    python publish.py            -> reads <queue>/_uploaded/tihar-short-N/result.json

Scheduled videos must stay private with status.publishAt set; YouTube flips them public at that time.
videos.update replaces the whole status part, so every field is sent again (AI label stays off).
"Related video" and pinned comments are not in the Data API - set those in Studio.
"""
import json, os, sys
from datetime import datetime, timezone

AUTOMATION = "D:/pmst-services/automation"
DONE = os.path.join(AUTOMATION, "upload_queue", "_uploaded")

# Short n -> publish time (UTC). None = public now. Tihar ends Nov 12, so the last one is Nov 11
# in both Nepal and US Eastern time.
SCHEDULE = {
    1: None,
    2: "2026-11-10T07:15:00Z",          # Nov 10  1:00 PM Nepal  |  2:15 AM ET
    4: "2026-11-10T13:15:00Z",          # Nov 10  7:00 PM Nepal  |  8:15 AM ET
    3: "2026-11-11T01:15:00Z",          # Nov 11  7:00 AM Nepal  |  Nov 10 8:15 PM ET
    5: "2026-11-11T13:15:00Z",          # Nov 11  7:00 PM Nepal  |  8:15 AM ET
}

sys.path.insert(0, AUTOMATION)
os.chdir(AUTOMATION)                                    # config.py resolves token/credentials from here
from main import YouTubePlaylistManager                 # noqa: E402

if __name__ == "__main__":
    m = YouTubePlaylistManager(); m.authenticate(); yt = m.youtube
    for n, when in SCHEDULE.items():
        res_path = os.path.join(DONE, f"tihar-short-{n}", "result.json")
        if not os.path.exists(res_path):
            print(f"Short {n}: not uploaded yet, skipped")
            continue
        res = json.load(open(res_path))
        status = {"selfDeclaredMadeForKids": False, "containsSyntheticMedia": False,
                  "embeddable": True, "publicStatsViewable": True, "license": "youtube"}
        if when:
            status.update(privacyStatus="private", publishAt=when)
        else:
            status.update(privacyStatus="public")
        r = yt.videos().update(part="status", body={"id": res["videoId"], "status": status}).execute()
        res.update(privacyStatus=r["status"]["privacyStatus"], publishAt=r["status"].get("publishAt"),
                   containsSyntheticMedia=r["status"].get("containsSyntheticMedia"))
        if not when:
            res["publishedAt"] = datetime.now(timezone.utc).isoformat()
        json.dump(res, open(res_path, "w"), indent=2)
        print(f"Short {n}: {res['url']}  ->  {'public now' if not when else 'scheduled ' + when}")

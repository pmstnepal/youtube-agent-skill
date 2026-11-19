"""After the uploader: custom thumbnail, the AI label, then public.

    python publish.py            -> reads <queue>/_uploaded/ep02-discipline/result.json

The insert call accepts containsSyntheticMedia but does not keep it, so it is set again here with
videos.update. Auth reuses the automation repo's token (browser login if it has expired).
"""
import json, os, sys
from datetime import datetime, timezone

AUTOMATION = "D:/pmst-services/automation"
HERE = os.path.dirname(os.path.abspath(__file__))
EPISODE = os.path.basename(HERE)
DONE = os.path.join(AUTOMATION, "upload_queue", "_uploaded", EPISODE)

sys.path.insert(0, AUTOMATION)
os.chdir(AUTOMATION)                                    # config.py resolves token/credentials from here
from main import YouTubePlaylistManager                 # noqa: E402
from googleapiclient.http import MediaFileUpload        # noqa: E402

if __name__ == "__main__":
    res_path = os.path.join(DONE, "result.json")
    res = json.load(open(res_path))
    vid = res["videoId"]
    meta = json.load(open(os.path.join(DONE, "meta.json"), encoding="utf-8"))
    m = YouTubePlaylistManager(); m.authenticate(); yt = m.youtube

    yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(os.path.join(DONE, "thumbnail.jpg"),
                                                                mimetype="image/jpeg")).execute()
    print("thumbnail set")
    r = yt.videos().update(part="status", body={"id": vid, "status": {
        "privacyStatus": "public", "selfDeclaredMadeForKids": meta["madeForKids"],
        "containsSyntheticMedia": True, "embeddable": True, "publicStatsViewable": True,
        "license": "youtube"}}).execute()
    print("status:", r["status"])

    res.update(privacyStatus=r["status"]["privacyStatus"], publishedAt=datetime.now(timezone.utc).isoformat(),
               thumbnail="thumbnail.jpg (custom)", containsSyntheticMedia=r["status"].get("containsSyntheticMedia"))
    json.dump(res, open(res_path, "w"), indent=2)
    print("live:", res["url"])

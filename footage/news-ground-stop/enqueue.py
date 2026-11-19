"""Hand the finished news Short to the uploader in the automation repo.

    python enqueue.py            -> <queue>/news-ground-stop/{video.mp4, meta.json, thumbnail.jpg}

The uploader uploads it as PRIVATE; publish.py then sets the thumbnail, the AI label and the
captions, and makes it public straight away (news does not wait).

Every claim in the description is from same-day reporting (NBC News live blog, Sec. Duffy at the
White House, DHS Sec. Mullin, FlightAware at 7:30 PM ET). Nothing about the cause beyond what
officials said; the AI air-traffic system is deliberately not mentioned - unconfirmed either way.
"""
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
EPISODE = os.path.basename(HERE)
VIDEO = os.path.join(HERE, "out", "news-final.mp4")
THUMB = os.path.join(HERE, "out", "thumb", "thumbnail.jpg")
QUEUE = os.environ.get("UPLOAD_QUEUE_DIR", "D:/pmst-services/automation/upload_queue")

DISCLOSURE = ("AI disclosure: my face animation and voice in this video are AI-generated from my own photo and "
              "voice recordings. The information is from news reports, listed above. Music is original.")

META = {
    "title": "FAA grounds US flights for nearly 5 hours: what we know",
    "description": "\n".join([
        "On Friday, November 13, 2026, the FAA ordered a nationwide ground stop across the United States.",
        "",
        "What we know so far:",
        "- The ground stop was ordered at 3:36 PM ET. The airspace reopened at 8:15 PM ET.",
        "- More than 3,500 planes were in the air when the order came (Transportation Secretary Sean Duffy).",
        "- Officials said switches and routers in air traffic control got overloaded with data. "
        "DHS says there is no sign of a cyberattack. The investigation is ongoing.",
        "- FlightAware counted more than 4,000 cancellations and 10,000 delays by the evening, "
        "and airlines expect more disruption this weekend.",
        "",
        "Flying soon? Check with your airline before you leave for the airport.",
        "I'm following this and will share the full story in my next video. Stay safe.",
        "",
        "Sources: NBC News, CNN, Flightradar24, Flying Magazine (Nov 13, 2026).",
        "",
        DISCLOSURE,
        "",
        "#Shorts #FAA #GroundStop #FlightCancellations #BreakingNews #Travel",
    ]),
    "tags": ["FAA ground stop", "US flights grounded", "nationwide ground stop", "flights cancelled",
             "flight delays", "FAA outage", "air traffic control outage", "airport news", "travel news",
             "breaking news", "PMST Nepal"],
    "categoryId": "25",                 # News & Politics
    "defaultLanguage": "en",
    "containsSyntheticMedia": True,
    "madeForKids": False,
    "privacyStatus": "private",
}

if __name__ == "__main__":
    for f in (VIDEO, THUMB):
        if not os.path.exists(f):
            sys.exit(f"missing {f} - run build.py / thumbnail.py first")
    dest = os.path.join(QUEUE, EPISODE)
    if os.path.exists(os.path.join(dest, "result.json")) or os.path.exists(os.path.join(QUEUE, "_uploaded", EPISODE)):
        sys.exit(f"{EPISODE} was already uploaded - not queueing it twice")
    os.makedirs(dest, exist_ok=True)
    shutil.copy2(VIDEO, os.path.join(dest, "video.mp4"))
    shutil.copy2(THUMB, os.path.join(dest, "thumbnail.jpg"))
    json.dump(META, open(os.path.join(dest, "meta.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"queued: {dest}")

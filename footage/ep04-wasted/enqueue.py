"""Hand the finished Short to the uploader in the automation repo.

    python enqueue.py            -> <queue>/ep04-wasted/{video.mp4, meta.json, thumbnail.jpg}

The queue defaults to D:/pmst-services/automation/upload_queue (override with UPLOAD_QUEUE_DIR).
The uploader there uploads it as PRIVATE; schedule.py then sets the thumbnail, the AI label, the
translations and captions, and schedules it public (publishAt) - YouTube flips it, not this machine.

SEO notes (yt-seo / yt-package), aimed at a global English audience, not the channel's Nepali-music
subscribers: queries "screen time", "phone addiction", "how to reduce screen time", "am I wasting my
life". Title scored 84 (title.py); it leads with the concrete figure and shares no words with the
thumbnail (I ASKED AI TO COUNT / 8 YEARS / GONE?).
"""
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
EPISODE = os.path.basename(HERE)
VIDEO = os.path.join(HERE, "out", "ep04-final.mp4")
THUMB = os.path.join(HERE, "out", "thumb", "thumbnail-portrait.jpg")
QUEUE = os.environ.get("UPLOAD_QUEUE_DIR", "D:/pmst-services/automation/upload_queue")

DISCLOSURE = ("AI disclosure: my face animation and voice in this video are AI-generated from my own photo and "
              "voice recordings. The AI's voice is synthetic (ElevenLabs). Music is original.")

META = {
    "title": "5 hours a day on your phone? Here's what it really costs",
    "description": "\n".join([
        "Five hours a day on your phone feels normal. I asked AI to do the math - and it went quiet.",
        "76 days a year. Over the next 40 years, that's 8 years. A third of every day you're awake, "
        "lost five hours at a time.",
        "Then it told me how to take it back: one hour today. That's 15 days a year.",
        "",
        "What's your screen time? Comment your number.",
        "Follow PMST Nepal for more conversations with AI about breaking out of your comfort zone.",
        "",
        "The math: 5 h x 365 days = 1,825 h = 76 days a year. x 40 years = 3,042 days = 8.3 years. "
        "5 of about 16 waking hours = 31%, a third. 1 h x 365 = 15 days.",
        "",
        DISCLOSURE,
        "",
        "#Shorts #ScreenTime #PhoneAddiction #SelfImprovement #Motivation #Productivity #AskAI",
    ]),
    "tags": ["screen time", "phone addiction", "how to reduce screen time", "am i wasting my life",
             "wasting my life", "digital detox", "stop scrolling", "time management", "productivity",
             "self improvement", "motivation", "ask ai", "ai conversation", "PMST Nepal"],
    "categoryId": "22",                 # People & Blogs, same as ep01-ep03
    "defaultLanguage": "en",
    "containsSyntheticMedia": True,     # YouTube's "altered or synthetic content" label
    "madeForKids": False,
    "privacyStatus": "private",
}

if __name__ == "__main__":
    for f in (VIDEO, THUMB):
        if not os.path.exists(f):
            sys.exit(f"missing {f} - run build.py / thumbnail_portrait.py first")
    dest = os.path.join(QUEUE, EPISODE)
    if os.path.exists(os.path.join(dest, "result.json")) or os.path.exists(os.path.join(QUEUE, "_uploaded", EPISODE)):
        sys.exit(f"{EPISODE} was already uploaded - not queueing it twice")
    os.makedirs(dest, exist_ok=True)
    shutil.copy2(VIDEO, os.path.join(dest, "video.mp4"))
    shutil.copy2(THUMB, os.path.join(dest, "thumbnail.jpg"))
    json.dump(META, open(os.path.join(dest, "meta.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"queued: {dest}")

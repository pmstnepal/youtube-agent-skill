"""Hand the finished Short to the uploader in the automation repo.

    python enqueue.py            -> <queue>/ep02-discipline/{video.mp4, meta.json, thumbnail.jpg}

The queue defaults to D:/pmst-services/automation/upload_queue (override with UPLOAD_QUEUE_DIR).
The uploader there uploads it as PRIVATE; publish.py then sets the thumbnail, the AI label and goes public.

SEO notes (yt-seo / yt-package):
  queries this should win: "motivation vs discipline", "motivation or discipline", "never miss twice"
  title leads with the query words so a mobile feed (~40 chars) still shows the subject; the series
  hook ("I asked AI") comes second. Thumbnail carries the question in big type, so the title is not
  a copy of it word for word.
"""
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
EPISODE = os.path.basename(HERE)
VIDEO = os.path.join(HERE, "out", "ep02-avatar.mp4")
THUMB = os.path.join(HERE, "out", "thumb", "thumbnail-portrait.jpg")
QUEUE = os.environ.get("UPLOAD_QUEUE_DIR", "D:/pmst-services/automation/upload_queue")

META = {
    "title": "Motivation or discipline? I asked AI #Shorts",
    "description": "\n".join([
        "Motivation vs discipline: which one actually lasts? I asked AI, and the answer is simpler than you think.",
        "Motivation is weather. Discipline is a decision you make once: same time, same place, same first step.",
        "",
        "And when you miss a day? Never miss twice.",
        "",
        "What will you start tomorrow? Tell me in the comments.",
        "Follow and subscribe to PMST Nepal for more conversations with AI about breaking out of your comfort zone.",
        "",
        "AI disclosure: my face animation and voice in this video are AI-generated from my own photo and voice "
        "recordings. The AI's voice is synthetic (ElevenLabs).",
        "",
        "#Shorts #Discipline #Motivation #SelfImprovement #Habits #AskAI #PMSTNepal",
    ]),
    "tags": ["motivation vs discipline", "motivation or discipline", "discipline", "self discipline",
             "how to be disciplined", "motivation", "never miss twice", "habits", "consistency",
             "self improvement", "comfort zone", "ask ai", "ai podcast", "PMST Nepal"],
    "categoryId": "22",                 # People & Blogs, same as ep01
    "defaultLanguage": "en",
    "containsSyntheticMedia": True,     # YouTube's "altered or synthetic content" label
    "madeForKids": False,
    "privacyStatus": "private",
}

if __name__ == "__main__":
    for f in (VIDEO, THUMB):
        if not os.path.exists(f):
            sys.exit(f"missing {f} - run build.py --avatar / thumbnail_portrait.py first")
    dest = os.path.join(QUEUE, EPISODE)
    if os.path.exists(os.path.join(dest, "result.json")) or os.path.exists(os.path.join(QUEUE, "_uploaded", EPISODE)):
        sys.exit(f"{EPISODE} was already uploaded - not queueing it twice")
    os.makedirs(dest, exist_ok=True)
    shutil.copy2(VIDEO, os.path.join(dest, "video.mp4"))
    shutil.copy2(THUMB, os.path.join(dest, "thumbnail.jpg"))
    json.dump(META, open(os.path.join(dest, "meta.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"queued: {dest}")

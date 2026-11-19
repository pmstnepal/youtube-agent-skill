"""Hand the finished Short to the uploader in the automation repo.

    python enqueue.py            -> <queue>/ep02-discipline/{video.mp4, meta.json, thumbnail.jpg}

The queue defaults to D:/pmst-services/automation/upload_queue (override with UPLOAD_QUEUE_DIR).
The uploader there uploads it as PRIVATE; publish.py then sets the thumbnail, the AI label and goes public.

SEO notes (yt-seo / yt-package):
  queries this should win: "waiting for the right time", "how to stop procrastinating", "am I lazy"
  title leads with the query words; the mobile cut ("Waiting for the right time? AI says...") keeps the
  subject. Thumbnail says JUST AGREE WITH ME! IT REFUSED. - the title shares none of its words.
"""
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
EPISODE = os.path.basename(HERE)
VIDEO = os.path.join(HERE, "out", "ep03.mp4")
THUMB = os.path.join(HERE, "out", "thumb", "thumbnail-portrait.jpg")
QUEUE = os.environ.get("UPLOAD_QUEUE_DIR", "D:/pmst-services/automation/upload_queue")

META = {
    "title": "Waiting for the right time? AI says that's the trap",
    "description": "\n".join([
        "Waiting for the right time feels safe, because it can't fail. That's exactly why it never ends.",
        "I asked AI to tell me I'm not lazy. It refused - and told me what to do instead: start badly, today, ten minutes.",
        "",
        "So who won, me or AI? Tell me in the comments.",
        "Follow and subscribe to PMST Nepal for more conversations with AI about breaking out of your comfort zone.",
        "",
        "AI disclosure: my face animation and voice in this video are AI-generated from my own photo and voice "
        "recordings. The AI's voice is synthetic (ElevenLabs). Music is original.",
        "",
        "#Shorts #Procrastination #Motivation #SelfImprovement #Discipline #AskAI #PMSTNepal",
    ]),
    "tags": ["waiting for the right time", "how to stop procrastinating", "procrastination", "am i lazy",
             "overthinking", "start now", "motivation", "discipline", "self improvement", "comfort zone",
             "ask ai", "ai podcast", "arguing with ai", "PMST Nepal"],
    "categoryId": "22",                 # People & Blogs, same as ep01 and ep02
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

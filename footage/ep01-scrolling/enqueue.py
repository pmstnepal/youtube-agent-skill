"""Hand the finished Short to the uploader in the automation repo.

    python enqueue.py            -> <queue>/ep01-scrolling/{video.mp4, meta.json}

The queue defaults to D:/pmst-services/automation/upload_queue (override with UPLOAD_QUEUE_DIR).
The uploader there uploads it as PRIVATE; you review it in YouTube Studio and publish.
"""
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
EPISODE = os.path.basename(HERE)
VIDEO = os.path.join(HERE, "out", "ep01-draft.mp4")
QUEUE = os.environ.get("UPLOAD_QUEUE_DIR", "D:/pmst-services/automation/upload_queue")

META = {
    "title": "I asked AI how to stop scrolling #Shorts",
    "description": "\n".join([
        "You're losing hours to a phone you never meant to pick up. So I asked AI why, and what actually stops it.",
        "",
        "The 2-minute rule: put the phone in another room and do two minutes of the thing you keep avoiding.",
        "What's your 2 minutes? Tell me in the comments.",
        "",
        "Follow and subscribe to PMST Nepal for more videos like this.",
        "",
        "AI disclosure: my voice and lip movements in this video are AI-generated from my own recordings. "
        "The AI's voice is synthetic (ElevenLabs).",
        "",
        "#Shorts #AskAI #Productivity #Motivation #PMSTNepal",
    ]),
    "tags": ["ask ai", "stop scrolling", "phone addiction", "productivity", "motivation",
             "2 minute rule", "comfort zone", "PMST Nepal"],
    "categoryId": "22",                 # People & Blogs
    "defaultLanguage": "en",
    "containsSyntheticMedia": True,     # YouTube's "altered or synthetic content" label
    "madeForKids": False,
    "privacyStatus": "private",
}

if __name__ == "__main__":
    if not os.path.exists(VIDEO):
        sys.exit(f"no video at {VIDEO} - run lipsync.py / build.py first")
    dest = os.path.join(QUEUE, EPISODE)
    if os.path.exists(os.path.join(dest, "result.json")) or os.path.exists(os.path.join(QUEUE, "_uploaded", EPISODE)):
        sys.exit(f"{EPISODE} was already uploaded - not queueing it twice")
    os.makedirs(dest, exist_ok=True)
    shutil.copy2(VIDEO, os.path.join(dest, "video.mp4"))
    json.dump(META, open(os.path.join(dest, "meta.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"queued: {dest}")

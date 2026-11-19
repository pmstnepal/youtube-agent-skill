"""Unattended batch: move held queue folders back, upload them, then set thumbnail + publishAt.

    python batch_upload.py m1 b2 k2     -> run by Task Scheduler after the API quota resets (00:00 PT)

The daily quota (10,000 units) fits ~5 uploads with their thumbnail and schedule calls, so the line-up
is uploaded in batches. Folders wait in <queue>/_hold/ (the uploader skips names starting with "_").
Log: fx/batch.log.
"""
import datetime, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
AUTOMATION = "D:/pmst-services/automation"
PY = f"{AUTOMATION}/venv/Scripts/python.exe"
QUEUE = os.environ.get("UPLOAD_QUEUE_DIR", f"{AUTOMATION}/upload_queue")
LOG = os.path.join(HERE, "fx", "batch.log")

def log(msg):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')}  {msg}\n")

if __name__ == "__main__":
    keys = sys.argv[1:]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    for k in keys:
        held = os.path.join(QUEUE, "_hold", f"cat-{k}")
        if os.path.isdir(held):
            shutil.move(held, os.path.join(QUEUE, f"cat-{k}"))
    log(f"batch {keys}: uploading")
    up = subprocess.run([PY, "uploader.py"], cwd=AUTOMATION, capture_output=True, text=True, encoding="utf-8", env=env)
    log("uploader exit %d\n%s" % (up.returncode, "\n".join(l for l in (up.stdout + up.stderr).splitlines()
                                                          if "Uploaded" in l or "ERROR" in l or "complete" in l)))
    done = [k for k in keys if os.path.exists(os.path.join(QUEUE, "_uploaded", f"cat-{k}", "result.json"))]
    if done:
        sc = subprocess.run([PY, "lineup.py", "schedule", *done], cwd=HERE, capture_output=True, text=True,
                            encoding="utf-8", env=env)
        log("schedule exit %d\n%s" % (sc.returncode, "\n".join(l for l in (sc.stdout + sc.stderr).splitlines()
                                                                 if "->" in l or "Error" in l)))
    missing = sorted(set(keys) - set(done))
    log(f"batch done: scheduled {done}" + (f", NOT uploaded {missing}" if missing else ""))

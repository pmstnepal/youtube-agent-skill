"""Post Automation tab backend: news job registry, argument building, schedules, run status, safe file serving.

Everything that reaches a command line is an enum or an int validated here; no free text is ever passed on.
Nothing in this module touches YouTube. insights.py wires in its own ps/register/load/save/log via configure().
"""
import base64, collections, datetime as dt, json, os, re, shutil, subprocess, tempfile, threading, time
import schedules

CATEGORIES = ("entertainment", "nepal-news", "sports")          # site slugs, canonical order
NEWS_MODES = ("dry", "live")
PER_CATEGORY_MIN, PER_CATEGORY_MAX = 1, 5
NEWS_JOBS = ("news-newsdesk", "news-review")
# The reviewer is always on (owner decision 2026-12-11): it is never disabled, never held by Pause-all, and always runs
# daily at exactly these 3 local times. ALWAYS_ON_TASKS must equal automations.json's task name (test_post_automation checks).
ALWAYS_ON_JOBS = ("news-review",)
ALWAYS_ON_TASKS = ("PMST News Review",)
REVIEW_TIMES = ("08:45", "12:45", "20:45")
LOG_LINES = 200
RUN_ID = re.compile(r"(?:review_)?\d{8}T\d{6}Z")
RUN_FILE = re.compile(r"preview_[A-Za-z0-9._-]{1,200}\.html|report\.md|review\.json|summary\.json")

_hooks = {}                    # ps, register, load, save, log - set by insights.configure
_procs = {}                    # job -> Popen; the no-concurrent-run lock
_lock = threading.Lock()
CONFIG_LOCK = threading.Lock()  # config.json read-modify-write (schedules, pause). Never nested: callers take it, release it, then call on.

def configure(**hooks):
    _hooks.update(hooks)

# ---------------------------------------------------------------- registry

def load_registry(path, subst):
    """Read automations.json; fill {HERE}/{ME}/{AUTOMATION} in the youtube jobs' strings."""
    with open(path, encoding="utf-8") as f:
        jobs = json.load(f)["jobs"]
    out = {}
    for key, j in jobs.items():
        j = dict(j)
        for field in ("args", "cwd"):
            if field in j:
                for k, v in subst.items():
                    j[field] = j[field].replace("{" + k + "}", v)
        out[key] = j
    return out

# ---------------------------------------------------------------- argument building (enums + ints only)

TOTAL_MAX = 15

def _count_int(v, cat):
    if isinstance(v, str) and v.isdigit():
        v = int(v)
    if isinstance(v, bool) or not isinstance(v, int) or not PER_CATEGORY_MIN <= v <= PER_CATEGORY_MAX:
        raise ValueError(f"{cat} count must be {PER_CATEGORY_MIN}..{PER_CATEGORY_MAX}")
    return v

def clean_counts(p):
    """{category: n} in canonical order. Accepts old {categories, per_category} (migration). Empty -> ValueError."""
    p = p or {}
    c = p.get("counts")
    if c is None and ("categories" in p or "per_category" in p):
        cats = p.get("categories", "all")
        if cats in (None, "", "all") or (isinstance(cats, list) and "all" in cats):
            cats = list(CATEGORIES)
        if isinstance(cats, str):
            cats = [cats]
        if not isinstance(cats, list) or any(x not in CATEGORIES for x in cats):
            raise ValueError("unknown category")
        n = p.get("per_category", 1)
        c = {x: n for x in cats}
    if not isinstance(c, dict) or not c:
        raise ValueError("select at least one category")
    if any(k not in CATEGORIES for k in c):
        raise ValueError("categories must be a subset of " + ", ".join(CATEGORIES))
    out = {k: _count_int(c[k], k) for k in CATEGORIES if k in c}
    if sum(out.values()) > TOTAL_MAX:
        raise ValueError(f"total posts must be at most {TOTAL_MAX}")
    return out

def clean_newsdesk(p, confirmed=False):
    """Validated params. Live needs confirm == 'LIVE' unless confirmed (an already-saved live schedule)."""
    p = p or {}
    mode = p.get("mode", "dry")
    if mode not in NEWS_MODES:
        raise ValueError("mode must be dry or live")
    if mode == "live" and not confirmed and p.get("confirm") != "LIVE":
        raise ValueError("live mode needs confirm: LIVE")
    return {"counts": clean_counts(p), "mode": mode}

def newsdesk_args(p, confirmed=False):
    c = clean_newsdesk(p, confirmed)
    mode = ["--dry-run"] if c["mode"] == "dry" else ["--set", "dry_run=false"]
    return ["--target", "prod", "--profile", "test", *mode,
            "--counts", ",".join(f"{k}={v}" for k, v in c["counts"].items())]

def clean_review(p, confirmed=False):
    """One flow, no modes. It can publish, so it needs confirm == 'REVIEW' unless confirmed (a saved schedule)."""
    p = p or {}
    if "mode" in p:
        raise ValueError("review has no mode any more (advisory/enforce removed); send confirm: REVIEW only")
    if not confirmed and p.get("confirm") != "REVIEW":
        raise ValueError("review needs confirm: REVIEW")
    return {}

def review_args(p, confirmed=False):
    clean_review(p, confirmed)
    return ["--target", "prod"]

BUILDERS = {"news-newsdesk": (newsdesk_args, clean_newsdesk), "news-review": (review_args, clean_review)}

# ---------------------------------------------------------------- running (with the lock)

def is_running(job):
    p = _procs.get(job)
    return p is not None and p.poll() is None

def start(registry, job, params):
    """Start one news job now. Returns (code, body). 409 while the same job still runs."""
    if job not in BUILDERS or job not in registry:
        return 404, {"error": "unknown job"}
    try:
        args = BUILDERS[job][0](params)
    except ValueError as e:
        return 400, {"error": str(e)}
    j = registry[job]
    exe = os.path.join(j["cwd"], j["command"])
    with _lock:
        if is_running(job):
            return 409, {"error": f"{job} is already running"}
        _procs[job] = subprocess.Popen([exe, *args], cwd=j["cwd"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    _hooks["log"](f"post automation: started {job} {' '.join(args)}")
    return 200, {"ok": True, "job": job, "args": args}

# ---------------------------------------------------------------- "My story" briefs (owner-written article input)

BRIEF_ID = re.compile(r"\d{8}T\d{6}Z")
BRIEF_IMG = re.compile(r"img[1-5]\.(?:jpg|png|webp)")
BASES = ("research", "original")
MAX_IMAGES, MAX_IMAGE_BYTES, MAX_BODY_BYTES = 5, 10 * 1024 * 1024, 60 * 1024 * 1024
TOPIC_MIN, TOPIC_MAX, DETAILS_MAX, LINKS_MAX, CAPTION_MAX, CREDIT_MAX = 5, 200, 8000, 10, 300, 200
_BRIEF_KEYS = {"category", "basis", "topic", "details", "links", "images", "mode", "confirm", "run"}
_IMG_KEYS = {"data", "caption", "credit", "rights_confirmed"}
_URL = re.compile(r"https?://[^\s<>\"']{1,2000}")
_brief_runs = {}              # brief id -> epoch seconds when its run was started here

def briefs_dir(registry):
    return os.path.join(registry["news-newsdesk"]["cwd"], "briefs")

def new_brief_id(now=None):
    return (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y%m%dT%H%M%SZ")

def sniff_image(data):
    """Extension from magic bytes only (never the client filename); None if not JPEG/PNG/WebP."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None

def _text(body, key, lo, hi, required=True):
    v = body.get(key, "" if not required else None)
    if not isinstance(v, str):
        raise ValueError(f"{key} must be text")
    if "\x00" in v:
        raise ValueError(f"{key} contains an invalid character")
    v = v.strip()
    if len(v) > hi or len(v) < lo:
        raise ValueError(f"{key} must be {lo}..{hi} characters" if lo else f"{key} must be at most {hi} characters")
    return v

ORIGINAL_NOTES_MIN = 40

def clean_brief(body):
    """Strict validation. Returns (brief dict without id/created_at, [(ext, bytes)], run options). Raises ValueError."""
    if not isinstance(body, dict):
        raise ValueError("bad body")
    extra = set(body) - _BRIEF_KEYS
    if extra:
        raise ValueError("unknown keys: " + ", ".join(sorted(map(str, extra))))
    if body.get("category") not in CATEGORIES:
        raise ValueError("category must be one of " + ", ".join(CATEGORIES))
    if body.get("basis") not in BASES:
        raise ValueError("basis must be research or original")
    topic = _text(body, "topic", TOPIC_MIN, TOPIC_MAX)
    details = _text(body, "details", 0, DETAILS_MAX, required=False)
    if body["basis"] == "original" and len(details) < ORIGINAL_NOTES_MIN:   # same rule as pipeline/brief.py
        raise ValueError(f"an original story needs notes of at least {ORIGINAL_NOTES_MIN} characters")
    links = body.get("links", [])
    if not isinstance(links, list) or len(links) > LINKS_MAX:
        raise ValueError(f"links must be a list of at most {LINKS_MAX} URLs")
    for u in links:
        if not isinstance(u, str) or not _URL.fullmatch(u):
            raise ValueError("every link must be an http or https URL")
    imgs = body.get("images", [])
    if not isinstance(imgs, list) or len(imgs) > MAX_IMAGES:
        raise ValueError(f"at most {MAX_IMAGES} photos")
    meta, blobs = [], []
    for i, im in enumerate(imgs, 1):
        if not isinstance(im, dict) or set(im) - _IMG_KEYS or "data" not in im:
            raise ValueError(f"photo {i}: bad fields")
        if im.get("rights_confirmed") is not True:
            raise ValueError(f"photo {i}: confirm you have the right to publish it")
        cap = _text(im, "caption", 0, CAPTION_MAX, required=False)
        cred = _text(im, "credit", 0, CREDIT_MAX, required=False)
        try:
            raw = base64.b64decode(im["data"], validate=True) if isinstance(im["data"], str) else None
        except ValueError:
            raw = None
        if not raw:
            raise ValueError(f"photo {i}: bad image data")
        if len(raw) > MAX_IMAGE_BYTES:
            raise ValueError(f"photo {i}: larger than 10 MB")
        ext = sniff_image(raw)
        if not ext:
            raise ValueError(f"photo {i}: only JPEG, PNG or WebP photos are accepted")
        meta.append({"file": f"img{i}.{ext}", "caption": cap, "credit": cred, "rights_confirmed": True})
        blobs.append(raw)
    run = {"run": bool(body.get("run")), "mode": body.get("mode", "dry"), "confirm": body.get("confirm")}
    if run["mode"] not in NEWS_MODES:
        raise ValueError("mode must be dry or live")
    if run["run"] and run["mode"] == "live" and run["confirm"] != "LIVE":
        raise ValueError("live mode needs confirm: LIVE")
    brief = {"category": body["category"], "basis": body["basis"], "topic": topic, "details": details,
             "links": links, "language": "en", "images": meta}
    return brief, blobs, run

def save_brief(registry, body, now=None):
    """Validate, then write briefs/<id>/ atomically (temp dir -> rename). Returns the brief dict (with id)."""
    brief, blobs, run = clean_brief(body)
    root = briefs_dir(registry)
    os.makedirs(root, exist_ok=True)
    for _ in range(3):
        bid = new_brief_id(now)
        final = os.path.join(root, bid)
        if not os.path.exists(final):
            break
        if now is not None:
            raise ValueError("brief id already exists")
        time.sleep(1.05)
    else:
        raise ValueError("could not allocate a brief id")
    tmp = tempfile.mkdtemp(prefix=".tmp_" + bid + "_", dir=root)   # unique per request: concurrent saves never share it
    os.makedirs(os.path.join(tmp, "images"))
    try:
        for m, raw in zip(brief["images"], blobs):
            with open(os.path.join(tmp, "images", m["file"]), "wb") as f:
                f.write(raw)
        out = {"id": bid, "created_at": (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"), **brief}
        with open(os.path.join(tmp, "brief.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        os.rename(tmp, final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return out, run

def brief_args(brief_id, p, confirmed=False):
    if not BRIEF_ID.fullmatch(brief_id or ""):
        raise ValueError("bad brief id")
    mode = (p or {}).get("mode", "dry")
    if mode not in NEWS_MODES:
        raise ValueError("mode must be dry or live")
    if mode == "live" and not confirmed and (p or {}).get("confirm") != "LIVE":
        raise ValueError("live mode needs confirm: LIVE")
    flag = ["--dry-run"] if mode == "dry" else ["--set", "dry_run=false"]
    return ["--target", "prod", "--profile", "test", *flag, "--brief", brief_id]

def start_brief(registry, brief_id, params):
    """Run the newsdesk for one brief through the same lock as Create posts."""
    job = "news-newsdesk"
    try:
        args = brief_args(brief_id, params)
    except ValueError as e:
        return 400, {"error": str(e)}
    if not os.path.isfile(os.path.join(briefs_dir(registry), brief_id, "brief.json")):
        return 404, {"error": "unknown brief"}
    j = registry[job]
    with _lock:
        if is_running(job):
            return 409, {"error": f"{job} is already running"}
        _procs[job] = subprocess.Popen([os.path.join(j["cwd"], j["command"]), *args], cwd=j["cwd"], stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _brief_runs[brief_id] = time.time()
    _hooks["log"](f"post automation: started {job} {' '.join(args)}")
    return 200, {"ok": True, "job": job, "args": args}

def _run_for_brief(runs, brief):
    """Run folder for a brief: summary.json naming it, else the first run started after we launched it."""
    started = _brief_runs.get(brief["id"])
    cand = None
    for r in sorted(runs, key=lambda r: r["time"]):
        if r.get("kind") != "newsdesk":
            continue
        s = _json(os.path.join(r["_dir"], "summary.json")) or {}
        if brief["id"] in (s.get("brief_id"), s.get("brief")):
            return r["run"]
        if cand is None and started and dt.datetime.fromisoformat(r["time"]).timestamp() >= started - 5:
            cand = r["run"]
    return cand

def list_briefs(registry, runs_dir, limit=10):
    root = briefs_dir(registry)
    if not os.path.isdir(root):
        return []
    names = sorted((n for n in os.listdir(root) if BRIEF_ID.fullmatch(n)), reverse=True)[:limit]
    runs = recent_runs(runs_dir, 50)
    for r in runs:
        r["_dir"] = os.path.join(runs_dir, r["run"])
    rows = []
    for n in names:
        b = _json(os.path.join(root, n, "brief.json"))
        if not isinstance(b, dict):
            continue
        run = _run_for_brief(runs, b)
        r = next((x for x in runs if x["run"] == run), None)
        status = "no run" if not run else ("dry run done" if r and r.get("mode") == "dry" else "published" if r and r.get("posted") else "run finished")
        if not run and _brief_runs.get(n) and is_running("news-newsdesk"):
            status = "running"
        rows.append({"id": n, "topic": b.get("topic"), "basis": b.get("basis"), "category": b.get("category"),
                     "status": status, "run": run, "files": r["files"] if r else [],
                     "images": [i.get("file") for i in b.get("images", []) if BRIEF_IMG.fullmatch(str(i.get("file")))]})
    return rows

def safe_brief_image(registry, brief_id, name):
    if not BRIEF_ID.fullmatch(brief_id or "") or not BRIEF_IMG.fullmatch(name or ""):
        return None
    root = os.path.realpath(briefs_dir(registry))
    p = os.path.realpath(os.path.join(root, brief_id, "images", name))
    if os.path.dirname(os.path.dirname(os.path.dirname(p))) != root or not os.path.isfile(p):
        return None
    return p

# ---------------------------------------------------------------- schedules (Task Scheduler, current user, only when logged on)

def trigger_ps(times=None, every_hours=None, days=None):
    """Old helper, kept for callers; the model and the PowerShell now live in schedules.py."""
    body = {"times": times if times is not None else [], "every_hours": every_hours}
    if days:
        body.update(freq="weekly", days=days)
    return schedules.trigger_ps(schedules.clean(body))

def _task_args(registry, job, saved):
    j = registry[job]
    flags = BUILDERS[job][0](saved, confirmed=True)       # confirm was checked when the schedule was saved
    return '/c ""' + os.path.join(j["cwd"], j["command"]).replace("/", "\\") + '" ' + " ".join(flags) + '"'

def always_on_body(job, body):
    """Schedule request for an always-on job (news-review): enabled is forced on, freq is daily, and it keeps exactly
    3 distinct daily times (default REVIEW_TIMES when none are sent). Anything else is rejected, never saved."""
    if not isinstance(body, dict):
        raise ValueError("expected a JSON object")
    if body.get("freq", "daily") != "daily" or body.get("every_hours") is not None or body.get("days"):
        raise ValueError("the review is always on and runs daily at 3 times; freq, days and every_hours cannot be changed")
    times = body.get("times")
    if times is None:
        times = list(REVIEW_TIMES)
    if not isinstance(times, list) or not all(isinstance(t, str) for t in times):
        raise ValueError("the review needs exactly 3 times like 08:45, 12:45, 20:45")
    if len(times) != 3 or len(set(times)) != 3:
        raise ValueError("the review runs at exactly 3 daily times (default 08:45, 12:45, 20:45); send 3 different times")
    return {**body, "enabled": True, "freq": "daily", "times": sorted(times), "days": [], "every_hours": None}

def always_on_form(spec):
    """Saved or live settings of an always-on job, shown as the review runs them: enabled, daily, 3 valid times.
    Old state (disabled, one time, 'every N hours') is migrated to the default 3 times and enabled."""
    try:
        s = always_on_body("news-review", {"times": (spec or {}).get("times") or list(REVIEW_TIMES)})
        s = schedules.clean(s)
        if s["freq"] != "daily" or len(s["times"]) != 3:
            raise ValueError("not 3 daily times")
    except ValueError:
        s = schedules.clean({"enabled": True, "freq": "daily", "times": list(REVIEW_TIMES)})
    return {"enabled": True, "freq": "daily", "times": s["times"], "days": [], "every_hours": None}

def set_task_enabled(name, want):
    """Enable or disable one task with the pause rule. While PMST tasks are paused (paused_tasks not empty), a task
    wanted enabled stays disabled and is remembered in paused_tasks, so Resume enables it; a task wanted disabled is
    forgotten there, so Resume never re-enables it. Returns the state applied (True = enabled).
    An always-on task (the news review) is always enabled, whatever is asked, and is never held by a pause."""
    with CONFIG_LOCK:
        cfg = _hooks["load"]("config.json", {})
        before = set(cfg.get("paused_tasks") or [])
        paused = set(before)
        if name in ALWAYS_ON_TASKS:
            eff = True
            paused.discard(name)
        elif want and paused:
            eff = False
            paused.add(name)
        else:
            eff = bool(want)
            paused.discard(name)
        _hooks["ps"](f"{'Enable' if eff else 'Disable'}-ScheduledTask -TaskName '{name}' "
                     f"{'' if eff else '-ErrorAction SilentlyContinue '}| Out-Null")
        if paused != before:                          # write config.json only when the pause list really changed
            cfg["paused_tasks"] = sorted(paused)
            _hooks["save"]("config.json", cfg)
    return eff

def paused_names():
    with CONFIG_LOCK:
        return set(_hooks["load"]("config.json", {}).get("paused_tasks") or [])

def save_schedule(registry, tasks, job, body):
    """Validate the schedule and the params, point the task at the dry-run/live command, register the trigger,
    enable or disable it, and keep the params. The trigger is always written (also when disabled) so the
    caller's read-back from Task Scheduler shows what was saved. Returns the saved dict."""
    if job not in BUILDERS or job not in registry:
        raise ValueError("unknown job")
    if job in ALWAYS_ON_JOBS:
        body = always_on_body(job, body)              # always enabled, daily, exactly 3 times
    spec = schedules.clean(body)
    raw = body.get("params") or {}
    # Saving still needs confirm: REVIEW in params (the save is what changes live behaviour). Only the task's own run is
    # confirmed=True, because the command line is built from the saved, already-confirmed settings.
    params = BUILDERS[job][1](raw, confirmed=False)
    name = registry[job]["task"]
    args, cwd = _task_args(registry, job, params), registry[job]["cwd"]
    _hooks["register"](job, schedules.trigger_ps(spec), exe="cmd.exe", limit="(New-TimeSpan -Hours 3)", args=args, wd=cwd)
    tasks[job] = (name, args, cwd)                # only after a successful register
    set_task_enabled(name, spec["enabled"])
    saved = {**spec, "params": params}
    with CONFIG_LOCK:
        cfg = _hooks["load"]("config.json", {})
        cfg.setdefault("news", {})[job] = saved
        _hooks["save"]("config.json", cfg)
    _hooks["log"](f"post automation: schedule {job} {'on' if spec['enabled'] else 'off'} mode={params.get('mode', '-')}")
    return saved

def saved_settings(job):
    s = _hooks["load"]("config.json", {}).get("news", {}).get(job)
    if job in ALWAYS_ON_JOBS:
        # migrate old saved state: enabled is always True, times are the 3 review times, old mode/confirm params are dropped
        params = {}
        if s and isinstance(s.get("params"), dict):
            params = {k: v for k, v in s["params"].items() if k not in ("mode", "confirm")}
        return {**always_on_form(s), "params": params}
    if s:
        return s
    default = {"counts": {"entertainment": 1, "nepal-news": 1, "sports": 1}, "mode": "dry"}
    return {"enabled": False, "params": default, "times": ["07:30"], "every_hours": None}

def pause_all(task_names, paused):
    """paused=True: disable every enabled PMST task and remember which; False: re-enable exactly those."""
    with CONFIG_LOCK:
        return _pause_all(task_names, paused)

def _pause_all(task_names, paused):
    cfg = _hooks["load"]("config.json", {})
    own = [n for n in task_names if n not in ALWAYS_ON_TASKS]     # the always-on review task is never paused or resumed
    held = set(cfg.get("paused_tasks") or [])
    for n in sorted(held & set(ALWAYS_ON_TASKS)):                 # an older build may have paused it: put it back on
        _hooks["ps"](f"Enable-ScheduledTask -TaskName '{n}' | Out-Null")
        held.discard(n)
    if paused:
        names = ",".join(f"'{n}'" for n in own)
        out = _hooks["ps"](f"""foreach ($n in @({names})) {{ $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
  if ($t -and [string]$t.State -ne 'Disabled') {{ Disable-ScheduledTask -TaskName $n | Out-Null; $n }} }}""")
        held |= {l.strip() for l in out.splitlines() if l.strip() in own}
    else:
        for n in sorted(held & set(own)):
            _hooks["ps"](f"Enable-ScheduledTask -TaskName '{n}' | Out-Null")
        held = set()
    cfg["paused_tasks"] = sorted(held)
    _hooks["save"]("config.json", cfg)
    _hooks["log"](f"post automation: all PMST tasks {'paused' if paused else 'resumed'} (review stays on)")
    return cfg["paused_tasks"]

# ---------------------------------------------------------------- status (read-only)

def _count(x):
    return len(x) if isinstance(x, (list, dict)) else (x if isinstance(x, int) else None)

def _json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None

def task_mode(task_name):
    """Mode of a registered review task from its action command line: legacy --advisory = report-only, else review."""
    try:
        out = _hooks["ps"](f"$t = Get-ScheduledTask -TaskName '{task_name}' -ErrorAction SilentlyContinue; "
                           "if ($t) {{ ($t.Actions | ForEach-Object {{ $_.Execute + ' ' + $_.Arguments }}) -join ' ' }}".replace("{{", "{").replace("}}", "}"))
    except Exception:
        return None
    if not out or not out.strip():
        return None
    return "report-only (legacy --advisory)" if "--advisory" in out else "review"

def _report_only(r):
    return "report" in str(r.get("mode", "")).lower() or r.get("report_only") is True

_DECISIONS = {"publish": "published", "fix_then_publish": "fixed+published", "flag_for_author": "flagged", "hold": "held"}

def _outcome(a, report_only=False):
    """Decision -> outcome, only if the run wrote it (PATCH 200 = published, PUT 200 = flagged); else 'would be ...' / 'failed'."""
    d = a.get("decision")
    if d not in _DECISIONS:
        return f"unknown ({d})"
    o = _DECISIONS[d]
    if o == "held":
        return o
    if report_only:
        return f"would be {o}"
    op = "PATCH" if o != "flagged" else "PUT"
    ok = any(isinstance(h, dict) and op in str(h.get("op", "")).upper() and h.get("http") == 200 for h in (a.get("actions") or a.get("http") or []))
    return o if ok else "failed"

def _requested(s):
    """Requested counts of a run: summary requested.counts, else legacy categories x per_category, else None."""
    c = (s.get("requested") or {}).get("counts") if isinstance(s.get("requested"), dict) else None
    if isinstance(c, dict):
        return {k: c[k] for k in CATEGORIES if k in c}
    cats, n = s.get("categories"), s.get("per_category")
    if isinstance(cats, list) and isinstance(n, int) and not isinstance(n, bool):
        return {k: n for k in CATEGORIES if k in cats}
    return None

def _s(v, n=300):
    """Plain short string for display (the page escapes it again)."""
    return str(v)[:n] if isinstance(v, (str, int, float)) else ""

def _why_nothing(d, s):
    """Plain-English reason a LIVE run posted nothing: the pipeline's own why_nothing_posted, else derived from gather.json."""
    if s.get("dry_run") or s.get("posted"):
        return ""
    if s.get("why_nothing_posted"):
        return _s(s["why_nothing_posted"], 600)
    g = _json(os.path.join(d, "gather.json")) or {}
    dropped = [x for x in (g.get("dropped") or []) if isinstance(x, dict)]
    if dropped:
        return f"No post: {len(dropped)} topic(s) dropped - " + "; ".join(f"{_s(x.get('topic'), 80)}: {_s(x.get('reason'), 120)}" for x in dropped[:5])
    if s.get("gate_refusals"):
        return "No post: every draft was refused by a publish gate (see gate_refusals in summary.json)."
    if not s.get("topics_scouted"):
        return "No post: the scout found no matching topic."
    return "No post: see summary.json."

def _reason_text(r):
    if not isinstance(r, dict):
        return r
    text = _s(r.get("detail"), 300) or _s(r.get("reason"), 300)
    return f"{_s(r.get('topic'), 80)}: {text}" if _s(r.get("topic"), 80) else text

def _shortfall(s):
    out = {}
    sf = s.get("shortfall")
    if isinstance(sf, dict):
        for cat, v in list(sf.items())[:6]:
            if not isinstance(v, dict):
                continue
            out[_s(cat, 40)] = {"requested": v.get("requested") if isinstance(v.get("requested"), int) else None,
                                "posted": v.get("posted") if isinstance(v.get("posted"), int) else None,
                                "reasons": [_s(_reason_text(r), 300) for r in (v.get("reasons") or [])[:5]]}
    return out

def _review_block(s):
    rv = s.get("review")
    if not isinstance(rv, dict):
        return None
    lst = lambda k: [_s(x.get("slug") or x.get("title") or x.get("id"), 120) if isinstance(x, dict) else _s(x, 120) for x in (rv.get(k) or [])[:20]]
    return {"chained": bool(rv.get("chained")), "deferred": bool(rv.get("deferred")), "note": _s(rv.get("note") or rv.get("reason"), 200),
            "published": lst("published"),
            "awaiting_owner": lst("awaiting_owner"), "not_recommended": lst("not_recommended")}

def awaiting_owner(runs_dir, limit=50):
    """Posts the reviewer left for the owner (runs/awaiting_owner.json, written by pipeline.review). Display only."""
    data = _json(os.path.join(runs_dir, "awaiting_owner.json"))
    items = data.get("articles", data.get("items")) if isinstance(data, dict) else data
    rows = []
    for a in (items if isinstance(items, list) else [])[:limit]:
        if not isinstance(a, dict):
            continue
        slug = _s(a.get("slug"), 300)
        rows.append({"id": _s(a.get("id") or a.get("article_id"), 64), "title": _s(a.get("title"), 300), "slug": slug,
                     "bucket": _s(a.get("bucket"), 40), "reason": _s(a.get("reason") or a.get("owner_reason"), 600),
                     "created": _s(a.get("created") or a.get("createdAt"), 40), "review_run": _s(a.get("review_run") or a.get("review_run_id"), 40),
                     "check": _s(a.get("check"), 400)})
    return rows

def recent_runs(runs_dir, limit=10):
    if not os.path.isdir(runs_dir):
        return []
    names = [n for n in os.listdir(runs_dir) if RUN_ID.fullmatch(n) and os.path.isdir(os.path.join(runs_dir, n))]
    names.sort(key=lambda n: n.replace("review_", ""), reverse=True)
    rows = []
    for n in names:
        d = os.path.join(runs_dir, n)
        files = [f for f in sorted(os.listdir(d)) if RUN_FILE.fullmatch(f) and f not in ("summary.json", "review.json")]
        stamp = n.replace("review_", "")
        row = {"run": n, "time": dt.datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc).isoformat(),
               "files": files}
        if n.startswith("review_"):
            r = _json(os.path.join(d, "review.json"))
            if r is None:
                continue
            arts = r.get("articles", [])
            row.update({"kind": "review", "mode": r.get("mode") or "review", "target": r.get("target"), "cost": r.get("spent_usd"),
                        "exit": r.get("exit_code"),
                        "decisions": dict(collections.Counter(a.get("decision") for a in arts)),
                        "buckets": dict(collections.Counter(a.get("bucket") for a in arts if a.get("bucket"))),
                        "articles": [{"id": a.get("id"), "slug": a.get("slug"), "decision": a.get("decision"),
                                 "outcome": _outcome(a, _report_only(r))} for a in arts]})
        else:
            s = _json(os.path.join(d, "summary.json"))
            if s is None:
                continue
            topics = s.get("topics_gathered")
            row.update({"kind": "newsdesk", "mode": "dry" if s.get("dry_run") else "live", "target": s.get("target"),
                        "cost": s.get("spent_usd"), "exit": s.get("exit_code"),
                        "requested": _requested(s), "topics": _count(topics), "topic_titles": [i.get("topic") for i in s.get("images", []) if i.get("topic")],
                        "written": _count(s.get("articles_written")),
                        "posted": [{"id": x.get("id"), "slug": x.get("slug"), "status": x.get("status")} for x in s.get("posted", [])],
                        "gate_refusals": _count(s.get("gate_refusals")),
                        "why": _why_nothing(d, s), "shortfall": _shortfall(s), "review": _review_block(s)})
        if os.path.isfile(os.path.join(d, "report.md")):
            row["files"].append("report.md")
        rows.append(row)
        if len(rows) >= limit:
            break
    return rows

def safe_run_file(runs_dir, run, name):
    """Absolute path of runs/<run>/<name> only if both parts match the allowed shapes and it resolves inside runs/."""
    if not RUN_ID.fullmatch(run or "") or not RUN_FILE.fullmatch(name or ""):
        return None
    root = os.path.realpath(runs_dir)
    p = os.path.realpath(os.path.join(root, run, name))
    if os.path.dirname(os.path.dirname(p)) != root or not os.path.isfile(p):
        return None
    return p

def log_tail(runs_dir, job, lines=LOG_LINES):
    prefix = "review_" if job == "news-review" else "pipeline_"
    d = os.path.join(runs_dir, "logs")
    try:
        names = sorted(n for n in os.listdir(d) if re.fullmatch(prefix + r"\d{8}\.log", n))
        with open(os.path.join(d, names[-1]), encoding="utf-8", errors="replace") as f:
            return [l.rstrip() for l in f.readlines()[-lines:]]
    except (OSError, IndexError):
        return []

def state(registry, runs_dir, task_status):
    cfg = _hooks["load"]("config.json", {})
    return {"jobs": {j: {"running": is_running(j), "saved": saved_settings(j), "task": task_status.get(j) if task_status else None,
                         "log": log_tail(runs_dir, j)} for j in NEWS_JOBS if j in registry},
            "runs": recent_runs(runs_dir), "awaiting": awaiting_owner(runs_dir), "paused": bool(cfg.get("paused_tasks")),
            "briefs": list_briefs(registry, runs_dir), "categories": list(CATEGORIES), "per_category": [PER_CATEGORY_MIN, PER_CATEGORY_MAX]}

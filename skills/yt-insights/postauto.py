"""Post Automation tab backend: news job registry, argument building, schedules, run status, safe file serving.

Everything that reaches a command line is an enum or an int validated here; no free text is ever passed on.
Nothing in this module touches YouTube. insights.py wires in its own ps/register/load/save/log via configure().
"""
import collections, datetime as dt, json, os, re, subprocess, threading

CATEGORIES = ("entertainment", "nepal-news", "sports")          # site slugs, canonical order
NEWS_MODES = ("dry", "live")
PER_CATEGORY_MIN, PER_CATEGORY_MAX = 1, 5
NEWS_JOBS = ("news-newsdesk", "news-review")
LOG_LINES = 200
RUN_ID = re.compile(r"(?:review_)?\d{8}T\d{6}Z")
RUN_FILE = re.compile(r"preview_[A-Za-z0-9._-]{1,200}\.html|report\.md|review\.json|summary\.json")
_TIME = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")

_hooks = {}                    # ps, register, load, save, log - set by insights.configure
_procs = {}                    # job -> Popen; the no-concurrent-run lock
_lock = threading.Lock()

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

def _categories(value):
    if value in (None, "", "all") or (isinstance(value, list) and "all" in value):
        return list(CATEGORIES)
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not value or any(c not in CATEGORIES for c in value):
        raise ValueError("categories must be all, or a subset of " + ", ".join(CATEGORIES))
    return [c for c in CATEGORIES if c in value]

def _per_category(value):
    if isinstance(value, bool) or not isinstance(value, int):
        if isinstance(value, str) and value.isdigit():
            value = int(value)
        else:
            raise ValueError("per_category must be an integer")
    if not PER_CATEGORY_MIN <= value <= PER_CATEGORY_MAX:
        raise ValueError(f"per_category must be {PER_CATEGORY_MIN}..{PER_CATEGORY_MAX}")
    return value

def clean_newsdesk(p, confirmed=False):
    """Validated params. Live needs confirm == 'LIVE' unless confirmed (an already-saved live schedule)."""
    p = p or {}
    mode = p.get("mode", "dry")
    if mode not in NEWS_MODES:
        raise ValueError("mode must be dry or live")
    if mode == "live" and not confirmed and p.get("confirm") != "LIVE":
        raise ValueError("live mode needs confirm: LIVE")
    return {"categories": _categories(p.get("categories", "all")), "per_category": _per_category(p.get("per_category", 1)),
            "mode": mode}

def newsdesk_args(p, confirmed=False):
    c = clean_newsdesk(p, confirmed)
    mode = ["--dry-run"] if c["mode"] == "dry" else ["--set", "dry_run=false"]
    return ["--target", "prod", "--profile", "test", *mode,
            "--categories", ",".join(c["categories"]), "--per-category", str(c["per_category"])]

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

# ---------------------------------------------------------------- schedules (Task Scheduler, current user, only when logged on)

def trigger_ps(times=None, every_hours=None):
    if every_hours is not None:
        if isinstance(every_hours, bool) or not isinstance(every_hours, int) or not 1 <= every_hours <= 24:
            raise ValueError("every_hours must be 1..24")
        return (f"(New-ScheduledTaskTrigger -Once -At '00:00' -RepetitionInterval (New-TimeSpan -Hours {every_hours}) "
                f"-RepetitionDuration (New-TimeSpan -Days 3650))")
    if not isinstance(times, list) or not 1 <= len(times) <= 6 or any(not isinstance(t, str) or not _TIME.fullmatch(t) for t in times):
        raise ValueError("times must be 1-6 values like 07:30")
    return "@(" + ", ".join(f"New-ScheduledTaskTrigger -Daily -At '{t}'" for t in sorted(set(times))) + ")"

def _task_args(registry, job, saved):
    j = registry[job]
    flags = BUILDERS[job][0](saved, confirmed=True)       # confirm was checked when the schedule was saved
    return '/c ""' + os.path.join(j["cwd"], j["command"]).replace("/", "\\") + '" ' + " ".join(flags) + '"'

def save_schedule(registry, tasks, job, body):
    """body: enabled, times | every_hours, params{categories, per_category, mode, confirm}. Returns the saved dict."""
    if job not in BUILDERS or job not in registry:
        raise ValueError("unknown job")
    raw = body.get("params") or {}
    params = BUILDERS[job][1](raw, confirmed=(job == "news-review" and not body.get("enabled")))
    saved = {"enabled": bool(body.get("enabled")), "params": params,
             "times": body.get("times") if body.get("every_hours") is None else None,
             "every_hours": body.get("every_hours")}
    name = registry[job]["task"]
    if saved["enabled"]:
        trig = trigger_ps(saved["times"], saved["every_hours"])
        tasks[job] = (name, _task_args(registry, job, params), registry[job]["cwd"])
        _hooks["register"](job, trig, exe="cmd.exe", limit="(New-TimeSpan -Hours 3)")
        _hooks["ps"](f"Enable-ScheduledTask -TaskName '{name}' | Out-Null")
    else:
        _hooks["ps"](f"Disable-ScheduledTask -TaskName '{name}' -ErrorAction SilentlyContinue | Out-Null")
    cfg = _hooks["load"]("config.json", {})
    cfg.setdefault("news", {})[job] = saved
    _hooks["save"]("config.json", cfg)
    _hooks["log"](f"post automation: schedule {job} {'on' if saved['enabled'] else 'off'} mode={params.get('mode', '-')}")
    return saved

def saved_settings(job):
    s = _hooks["load"]("config.json", {}).get("news", {}).get(job)
    if s:
        if job == "news-review" and isinstance(s.get("params"), dict):
            s = {**s, "params": {k: v for k, v in s["params"].items() if k not in ("mode", "confirm")}}   # migrate: drop old advisory/enforce
        return s
    default = {} if job == "news-review" else {"categories": list(CATEGORIES), "per_category": 1, "mode": "dry"}
    return {"enabled": False, "params": default, "times": ["07:30"], "every_hours": None}

def pause_all(task_names, paused):
    """paused=True: disable every enabled PMST task and remember which; False: re-enable exactly those."""
    cfg = _hooks["load"]("config.json", {})
    if paused:
        names = ",".join(f"'{n}'" for n in task_names)
        out = _hooks["ps"](f"""foreach ($n in @({names})) {{ $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
  if ($t -and [string]$t.State -ne 'Disabled') {{ Disable-ScheduledTask -TaskName $n | Out-Null; $n }} }}""")
        was = [l.strip() for l in out.splitlines() if l.strip() in task_names]
        cfg["paused_tasks"] = sorted(set(cfg.get("paused_tasks", [])) | set(was))
    else:
        for n in cfg.get("paused_tasks", []):
            if n in task_names:
                _hooks["ps"](f"Enable-ScheduledTask -TaskName '{n}' | Out-Null")
        cfg["paused_tasks"] = []
    _hooks["save"]("config.json", cfg)
    _hooks["log"](f"post automation: all PMST tasks {'paused' if paused else 'resumed'}")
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
                        "articles": [{"id": a.get("id"), "slug": a.get("slug"), "decision": a.get("decision"),
                                 "outcome": _outcome(a, _report_only(r))} for a in arts]})
        else:
            s = _json(os.path.join(d, "summary.json"))
            if s is None:
                continue
            topics = s.get("topics_gathered")
            row.update({"kind": "newsdesk", "mode": "dry" if s.get("dry_run") else "live", "target": s.get("target"),
                        "cost": s.get("spent_usd"), "exit": s.get("exit_code"),
                        "topics": _count(topics), "topic_titles": [i.get("topic") for i in s.get("images", []) if i.get("topic")],
                        "written": _count(s.get("articles_written")),
                        "posted": [{"id": x.get("id"), "slug": x.get("slug"), "status": x.get("status")} for x in s.get("posted", [])],
                        "gate_refusals": _count(s.get("gate_refusals"))})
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
            "runs": recent_runs(runs_dir), "paused": bool(cfg.get("paused_tasks")),
            "categories": list(CATEGORIES), "per_category": [PER_CATEGORY_MIN, PER_CATEGORY_MAX]}

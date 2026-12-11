"""Audience insights + publish-time planner for PMST Nepal.

    python insights.py auth        -> one-time browser sign-in (YouTube + YouTube Analytics, read + schedule)
    python insights.py collect     -> daily: our videos, our analytics, peer channels, comment times; purge > 30 days
    python insights.py track       -> view snapshots of Shorts in their first 72 h (ours + peers); part of collect
    python insights.py plan        -> score slots, write proposals for the next HORIZON days
    python insights.py apply       -> move approved proposals on YouTube (videos.update publishAt)
    python insights.py report      -> weekly report (reports/<year>-W<week>.json) + plan
    python insights.py daily       -> collect + apply (what the 04:00 task runs)
    python insights.py install-tasks -> register the track / daily / weekly Windows tasks
    python insights.py open        -> (re)start the dashboard without a window and open it - what the desktop icon runs
    python insights.py shortcut    -> create the "PMST Insights" desktop icon
    python insights.py serve       -> the dashboard server itself, http://127.0.0.1:8765 (exits after 30 idle minutes)
    python insights.py status      -> one screen: data age, slots, proposals

Data lives in data/insights/ (JSON, editable; config.json and channels.json are meant to be hand-edited too).
Raw API data (snapshots, peer videos, comment times) is deleted after 30 days, as the privacy policy promises;
what stays longer is derived: per-slot scores, per-video early-view scores, weekly reports.

The model, in one paragraph: a Short's "score" is ln(its first-48-hour views / the channel's median for
Shorts), minus a shrunk average for its song (Baini always beats 9 to 5 - that is not the slot's doing).
Each publish slot (weekday + Nepal time) has a prior from when the audience comments (ours + peers) and is
updated by the scores of the Shorts published in it. The planner keeps the order of the scheduled Shorts
(the rotation rules are already in it), and moves them onto the best slots, one per day, only when the gain
beats a threshold - with a share of moves spent exploring slots that have little evidence (Thompson sampling).
"""
import datetime as dt, hmac, json, math, os, random, re, secrets, statistics, sys, threading, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DATA = os.environ.get("PMST_INSIGHTS_DIR", os.path.join(REPO, "data", "insights"))
AUTOMATION = "D:/pmst-services/automation"
CLIENT_SECRET = os.environ.get("CREDENTIALS_FILE", f"{AUTOMATION}/client_secret.json")   # path only, never read here
TOKEN = os.path.join(os.path.expanduser("~"), ".claude", "youtube", "insights", "token.json")
QUEUE_DONE = f"{AUTOMATION}/upload_queue/_uploaded"
SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl",
          "https://www.googleapis.com/auth/yt-analytics.readonly"]
NPT = dt.timezone(dt.timedelta(hours=5, minutes=45))
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
RETENTION_DAYS = 30

DEFAULT_CONFIG = {
    "auto_approve": False,
    "explore_rate": 0.2,            # share of moves that test a less-proven slot
    "horizon_days": 21,             # how far ahead the planner may move things
    "min_hours_ahead": 24,          # never touch a Short going public sooner than this
    "min_gain": 0.10,               # ln-units a move must win (0.10 ~ +10 % expected early views)
    "max_moves_per_week": 4,
    "min_evidence": 2,              # Shorts a slot needs before the planner moves anything onto it (tests excepted)
    "exclude_from_timing": ["tihar", "dashain", "festival", "news"],   # event-driven groups: their spike is the event, not the day
    "prior_strength": 2.0,          # how many Shorts' worth the activity prior counts for
    "obs_sd": 0.6,                  # spread of a single Short's score
    "slots": [                      # candidate publish times, Nepal time
        {"id": "wed-1845", "day": "Wed", "npt": "18:45"}, {"id": "sat-1845", "day": "Sat", "npt": "18:45"},
        {"id": "sun-1845", "day": "Sun", "npt": "18:45"}, {"id": "fri-1845", "day": "Fri", "npt": "18:45"},
        {"id": "thu-2015", "day": "Thu", "npt": "20:15"},
        {"id": "sat-1245", "day": "Sat", "npt": "12:45"}, {"id": "sun-0745", "day": "Sun", "npt": "07:45"},
    ],
    "groups": {                     # title regex -> song/series, so a song's strength is not credited to a slot
        "baini": "baini|selin", "garibi": "garibi", "mahasagar": "maha ?sagar|nima rumba",
        "kancha": "kancha", "9to5": "9 to 5", "prashant": "prashant", "askai": "asked ai|i asked",
        "tihar": "tihar|deusi|bhailo", "dashain": "dashain|dasain|vijaya dashami",
        "festival": "losar|holi|teej|chhath|new year|naya barsha|lhosar", "news": "ground stop|grounded|grounds|faa|news update",
    },
}

# ---------------------------------------------------------------- storage

def path(name):
    return os.path.join(DATA, name)

def load(name, default):
    try:
        with open(path(name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default

def save(name, obj):
    os.makedirs(os.path.dirname(path(name)), exist_ok=True)
    tmp = path(name) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path(name))

def append_rows(name, rows):
    with open(path(name), "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

def read_rows(name):
    try:
        with open(path(name), encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]
    except OSError:
        return []

def config():
    c = dict(DEFAULT_CONFIG); c.update(load("config.json", {}))
    return c

def log(msg):
    line = f"{now().isoformat(timespec='seconds')}  {msg}"
    print(line, flush=True)
    with open(path("jobs.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")

def now():
    return dt.datetime.now(dt.timezone.utc)

def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))

def iso(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def seconds(duration):
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", duration or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s

# ---------------------------------------------------------------- auth

def services():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    if not os.path.exists(TOKEN):
        raise RuntimeError("not signed in - run: insights.py auth (or the Sign in button on the dashboard)")
    creds = Credentials.from_authorized_user_file(TOKEN, SCOPES)
    if not creds.valid:
        creds.refresh(Request())
        with open(TOKEN, "w") as f:
            f.write(creds.to_json())
    return (build("youtube", "v3", credentials=creds, cache_discovery=False),
            build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False))

def auth():
    from google_auth_oauthlib.flow import InstalledAppFlow
    os.makedirs(os.path.dirname(TOKEN), exist_ok=True)
    creds = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRET, SCOPES).run_local_server(port=0)
    with open(TOKEN, "w") as f:
        f.write(creds.to_json())
    log("auth: signed in")

# ---------------------------------------------------------------- collection

def chunks(xs, n=50):
    for i in range(0, len(xs), n):
        yield xs[i:i + n]

def video_rows(yt, ids):
    out = []
    for part in chunks(ids):
        r = yt.videos().list(part="snippet,statistics,contentDetails,status", id=",".join(part)).execute()
        out += r.get("items", [])
    return out

def uploads(yt, playlist, limit):
    ids, token = [], None
    while len(ids) < limit:
        r = yt.playlistItems().list(part="contentDetails", playlistId=playlist, maxResults=50, pageToken=token).execute()
        ids += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
        token = r.get("nextPageToken")
        if not token:
            break
    return ids[:limit]

def group_of(title, cfg):
    t = title.lower()
    for g, rx in cfg["groups"].items():
        if re.search(rx, t):
            return g
    return "other"

def collect_own(yt, cfg):
    ch = yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()["items"][0]
    ids = uploads(yt, ch["contentDetails"]["relatedPlaylists"]["uploads"], 400)
    vids = {}
    for v in video_rows(yt, ids):
        sn, st, s = v["snippet"], v.get("statistics", {}), v["status"]
        sec = seconds(v["contentDetails"].get("duration"))
        vids[v["id"]] = {
            "id": v["id"], "title": sn["title"], "publishedAt": sn["publishedAt"],
            "publishAt": s.get("publishAt"), "privacy": s["privacyStatus"], "sec": sec, "short": 0 < sec <= 180,
            "group": group_of(sn["title"], cfg), "views": int(st.get("viewCount", 0)),
            "likes": int(st.get("likeCount", 0)), "comments": int(st.get("commentCount", 0)),
        }
    save("channel.json", {"id": ch["id"], "title": ch["snippet"]["title"], "subs": int(ch["statistics"].get("subscriberCount", 0)),
                          "views": int(ch["statistics"].get("viewCount", 0)), "videos": int(ch["statistics"].get("videoCount", 0)),
                          "at": iso(now())})
    save("videos.json", vids)
    return ch["id"], vids

def collect_analytics(ya, vids):
    end = now().date(); start28 = end - dt.timedelta(days=28); start56 = end - dt.timedelta(days=56)

    def q(**kw):
        r = ya.reports().query(ids="channel==MINE", **kw).execute()
        cols = [h["name"] for h in r.get("columnHeaders", [])]
        return [dict(zip(cols, row)) for row in r.get("rows", []) or []]

    out = {"at": iso(now())}
    out["daily"] = q(startDate=str(start56), endDate=str(end), metrics="views,estimatedMinutesWatched,subscribersGained,subscribersLost",
                     dimensions="day", sort="day")
    out["countries"] = q(startDate=str(start28), endDate=str(end), metrics="views", dimensions="country", sort="-views", maxResults=10)
    try:
        out["content_type"] = q(startDate=str(start28), endDate=str(end), metrics="views", dimensions="creatorContentType")
    except Exception as e:                      # older API projects may not expose this dimension
        out["content_type"] = []; log(f"analytics: content type unavailable ({e.__class__.__name__})")
    out["per_video"] = q(startDate=str(end - dt.timedelta(days=90)), endDate=str(end),
                         metrics="views,averageViewPercentage,subscribersGained,likes,shares", dimensions="video",
                         sort="-views", maxResults=200)
    # first-two-days views per Short published in the last 120 days (the backfill for the slot model)
    first2 = load("first2.json", {})
    cutoff = now() - dt.timedelta(days=120)
    for v in vids.values():
        if not v["short"] or v["privacy"] != "public" or ts(v["publishedAt"]) < cutoff or v["id"] in first2:
            continue
        if now() - ts(v["publishedAt"]) < dt.timedelta(days=3):
            continue                            # not settled yet - track.py snapshots cover it
        d0 = ts(v["publishedAt"]).date()
        rows = q(startDate=str(d0), endDate=str(d0 + dt.timedelta(days=1)), metrics="views", dimensions="day",
                 filters=f"video=={v['id']}")
        first2[v["id"]] = {"views": sum(int(r["views"]) for r in rows), "at": iso(now())}
    save("first2.json", first2)
    save("analytics.json", out)

def collect_peers(yt, cfg):
    chans = load("channels.json", [])
    rows, t = [], iso(now())
    for c in chans:
        if not c.get("enabled", True):
            continue
        try:
            pl = c.get("uploads") or "UU" + c["id"][2:]
            ids = uploads(yt, pl, 10)
            for v in video_rows(yt, ids):
                st = v.get("statistics", {}); sec = seconds(v["contentDetails"].get("duration"))
                rows.append({"t": t, "ch": c["id"], "vid": v["id"], "title": v["snippet"]["title"][:120],
                             "pub": v["snippet"]["publishedAt"], "sec": sec, "short": 0 < sec <= 180,
                             "views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)),
                             "comments": int(st.get("commentCount", 0))})
        except Exception as e:
            log(f"peers: {c.get('title', c['id'])} failed: {e}")
    append_rows("peer_snapshots.jsonl", rows)
    return rows

def collect_comments(yt, own_vids, peer_rows):
    """Times of recent public comments - the audience-activity signal. Stores time + source only."""
    seen = {r["cid"] for r in read_rows("comments.jsonl")}
    since = now() - dt.timedelta(days=RETENTION_DAYS)
    targets = [("own", v["id"]) for v in sorted(own_vids.values(), key=lambda v: v["publishedAt"], reverse=True)
               if v["privacy"] == "public"][:15]
    latest = {}
    for r in peer_rows:
        latest.setdefault(r["ch"], []).append(r)
    for ch, rs in latest.items():
        targets += [("peer", r["vid"]) for r in sorted(rs, key=lambda r: r["pub"], reverse=True)[:5] if r["comments"] > 0]
    new = []
    for src, vid in targets:
        try:
            r = yt.commentThreads().list(part="snippet", videoId=vid, order="time", maxResults=100, textFormat="plainText").execute()
        except Exception:
            continue                            # comments disabled
        for it in r.get("items", []):
            when = it["snippet"]["topLevelComment"]["snippet"]["publishedAt"]
            if it["id"] not in seen and ts(when) >= since:
                new.append({"cid": it["id"], "t": when, "src": src}); seen.add(it["id"])
    append_rows("comments.jsonl", new)
    return len(new)

def purge():
    cut = now() - dt.timedelta(days=RETENTION_DAYS)
    for name, key in (("snapshots.jsonl", "t"), ("peer_snapshots.jsonl", "t"), ("comments.jsonl", "t")):
        rows = read_rows(name)
        keep = [r for r in rows if ts(r[key]) >= cut]
        if len(keep) != len(rows):
            with open(path(name), "w", encoding="utf-8") as f:
                for r in keep:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
    # analytics-derived first-2-day views are refreshed by re-querying after 30 days
    first2 = load("first2.json", {})
    save("first2.json", {k: v for k, v in first2.items() if ts(v["at"]) >= cut})

def collect():
    cfg = config()
    yt, ya = services()
    _, vids = collect_own(yt, cfg); log(f"collect: {len(vids)} of our videos")
    try:
        collect_analytics(ya, vids); log("collect: analytics refreshed")
    except Exception as e:
        log(f"collect: analytics failed: {e}")
    peers = collect_peers(yt, cfg); log(f"collect: {len(peers)} peer video snapshots")
    log(f"collect: {collect_comments(yt, vids, peers)} new comment times")
    purge()
    save("state.json", {**load("state.json", {}), "collected": iso(now())})
    track()                                     # daily points at ~1/2/3 days; Analytics day 0 + 1 is the main 48 h measure

def track():
    """Snapshot views of Shorts (ours + peers) in their first 72 h - the early-velocity curve."""
    yt, _ = services()
    vids = load("videos.json", {})
    win = now() - dt.timedelta(hours=72)
    ours = [v["id"] for v in vids.values() if v["privacy"] == "public" and ts(v["publishedAt"]) >= win]
    # scheduled Shorts that went public since the last collect are still "private" in videos.json
    ours += [v["id"] for v in vids.values() if v.get("publishAt") and win <= ts(v["publishAt"]) <= now()]
    peer_ids = sorted({r["vid"] for r in read_rows("peer_snapshots.jsonl") if ts(r["pub"]) >= win})
    rows, t = [], iso(now())
    for v in video_rows(yt, sorted(set(ours)) + peer_ids):
        st = v.get("statistics", {})
        rows.append({"t": t, "vid": v["id"], "pub": v["snippet"]["publishedAt"], "own": v["id"] in ours,
                     "views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0))})
    append_rows("snapshots.jsonl", rows)
    save("state.json", {**load("state.json", {}), "tracked": iso(now())})
    log(f"track: {len(rows)} snapshots ({len(set(ours))} ours)")

# ---------------------------------------------------------------- model

def npt_slot(t, cfg):
    """The configured slot a publish time belongs to (same weekday, within 90 min), else None."""
    loc = t.astimezone(NPT)
    for s in cfg["slots"]:
        if DAYS[loc.weekday()] != s["day"]:
            continue
        h, m = map(int, s["npt"].split(":"))
        if abs((loc.hour * 60 + loc.minute) - (h * 60 + m)) <= 90:
            return s["id"]
    return None

def views_at_48h(vid, pub):
    """Interpolated from snapshots when they bracket 48 h, else None."""
    pts = sorted(((ts(r["t"]) - pub).total_seconds() / 3600, r["views"]) for r in read_rows("snapshots.jsonl") if r["vid"] == vid)
    before = [p for p in pts if p[0] <= 48]; after = [p for p in pts if p[0] >= 48]
    if before and after:
        (h0, v0), (h1, v1) = before[-1], after[0]
        return v0 if h1 == h0 else v0 + (v1 - v0) * (48 - h0) / (h1 - h0)
    return None

def scores(cfg):
    """Per-Short early score, adjusted for its song."""
    vids, first2 = load("videos.json", {}), load("first2.json", {})
    rows = []
    for v in vids.values():
        if not v["short"] or v["privacy"] != "public" or v["group"] in cfg.get("exclude_from_timing", []):
            continue
        pub = ts(v["publishedAt"])
        if now() - pub < dt.timedelta(hours=48):
            continue
        early = views_at_48h(v["id"], pub)
        src = "snapshots"
        if early is None and v["id"] in first2:
            early, src = first2[v["id"]]["views"], "analytics"
        if early is None:
            continue
        rows.append({"id": v["id"], "title": v["title"], "pub": v["publishedAt"], "group": v["group"],
                     "slot": npt_slot(pub, cfg), "early": round(early), "src": src})
    if not rows:
        return []
    base = statistics.median(r["early"] for r in rows)
    for r in rows:
        r["raw"] = math.log((r["early"] + 10) / (base + 10))
    for r in rows:                              # leave-one-out song effect, shrunk toward 0
        same = [o["raw"] for o in rows if o["group"] == r["group"] and o is not r and r["group"] != "other"]
        effect = (sum(same) / len(same)) * len(same) / (len(same) + 2) if same else 0.0
        r["score"] = round(r["raw"] - effect, 3); r["raw"] = round(r["raw"], 3); r["base"] = base
    return sorted(rows, key=lambda r: r["pub"], reverse=True)

def heatmap():
    """Comment counts per Nepal weekday x hour (168 cells), ours and peers', last 30 days."""
    own, peer = [0] * 168, [0] * 168
    for r in read_rows("comments.jsonl"):
        loc = ts(r["t"]).astimezone(NPT)
        (own if r["src"] == "own" else peer)[loc.weekday() * 24 + loc.hour] += 1
    return {"own": own, "peer": peer}

def activity_prior(cfg, hm):
    """ln(activity in the 3 h after a slot / average 3 h activity), halved - a weak prior per slot."""
    both = [a + 2 * b for a, b in zip(hm["own"], hm["peer"])]   # our own audience counts double
    total = sum(both)
    if total < 50:
        return {s["id"]: 0.0 for s in cfg["slots"]}
    avg3 = total / 168 * 3
    out = {}
    for s in cfg["slots"]:
        d = DAYS.index(s["day"]); h = int(s["npt"].split(":")[0])
        win = sum(both[(d * 24 + h + k) % 168] for k in range(3))
        out[s["id"]] = round(0.5 * math.log((win + 1) / (avg3 + 1)), 3)
    return out

def slot_table(cfg, sc=None, hm=None):
    sc = scores(cfg) if sc is None else sc
    hm = heatmap() if hm is None else hm
    prior = activity_prior(cfg, hm)
    k0, sd = cfg["prior_strength"], cfg["obs_sd"]
    out = []
    for s in cfg["slots"]:
        obs = [r["score"] for r in sc if r["slot"] == s["id"]]
        n = len(obs)
        mean = (k0 * prior[s["id"]] + sum(obs)) / (k0 + n)
        out.append({**s, "n": n, "prior": prior[s["id"]], "mean": round(mean, 3), "sd": round(sd / math.sqrt(k0 + n), 3),
                    "obs_mean": round(sum(obs) / n, 3) if n else None})
    return sorted(out, key=lambda s: -s["mean"])

# ---------------------------------------------------------------- planning

def occurrences(cfg, start, end):
    occ = []
    day = start.astimezone(NPT).date()
    while dt.datetime.combine(day, dt.time(0), NPT) <= end:
        for s in cfg["slots"]:
            if DAYS[day.weekday()] == s["day"]:
                h, m = map(int, s["npt"].split(":"))
                t = dt.datetime.combine(day, dt.time(h, m), NPT).astimezone(dt.timezone.utc)
                if start <= t <= end:
                    occ.append({"slot": s["id"], "t": t})
        day += dt.timedelta(days=1)
    return sorted(occ, key=lambda o: o["t"])

def plan(reason="manual"):
    cfg = config()
    vids = load("videos.json", {})
    lo = now() + dt.timedelta(hours=cfg["min_hours_ahead"]); hi = now() + dt.timedelta(days=cfg["horizon_days"])
    upcoming = sorted((v for v in vids.values() if v.get("publishAt") and v["privacy"] == "private"
                       and lo <= ts(v["publishAt"]) <= hi), key=lambda v: v["publishAt"])
    table = {s["id"]: s for s in slot_table(cfg)}
    occ = occurrences(cfg, lo, hi)
    # Shorts going public before `lo` or after `hi` are fixed - their days are taken
    fixed_days = {ts(v["publishAt"]).astimezone(NPT).date() for v in vids.values()
                  if v.get("publishAt") and v["privacy"] == "private" and v not in upcoming}
    occ = [o for o in occ if o["t"].astimezone(NPT).date() not in fixed_days]
    week = now().isocalendar()
    rng = random.Random(week[0] * 100 + week[1])
    explore = {s for s in sorted(table) if rng.random() < cfg["explore_rate"]}
    # a slot with too little evidence is worth no more than "average" unless it is this week's test
    value = {s: (rng.gauss(t["mean"], t["sd"]) if s in explore
                 else t["mean"] if t["n"] >= cfg["min_evidence"] else min(t["mean"], 0.0)) for s, t in table.items()}

    def solve(penalty):
        """Order-preserving assignment, one Short per day, maximising slot value minus a cost per move."""
        n, m = len(upcoming), len(occ)
        cur = [ts(v["publishAt"]) for v in upcoming]
        NEG = -1e9
        best = [[NEG] * m for _ in range(n)]; back = [[-1] * m for _ in range(n)]
        for i in range(n):
            for j in range(m):
                gain = value[occ[j]["slot"]] - (0 if abs((occ[j]["t"] - cur[i]).total_seconds()) < 60 else penalty)
                if i == 0:
                    best[i][j] = gain; continue
                for k in range(j):
                    if occ[k]["t"].astimezone(NPT).date() < occ[j]["t"].astimezone(NPT).date() and best[i - 1][k] > NEG:
                        if best[i - 1][k] + gain > best[i][j]:
                            best[i][j], back[i][j] = best[i - 1][k] + gain, k
        if n == 0 or n > m or max(best[n - 1]) <= NEG:
            return None
        j = max(range(m), key=lambda j: best[n - 1][j]); pick = []
        for i in range(n - 1, -1, -1):
            pick.append(j); j = back[i][j]
        return pick[::-1]

    penalty, pick = cfg["min_gain"], None
    for _ in range(12):                         # raise the move cost until the weekly cap holds
        pick = solve(penalty)
        if pick is None:
            break
        moves = sum(1 for i, j in enumerate(pick) if abs((occ[j]["t"] - ts(upcoming[i]["publishAt"])).total_seconds()) >= 60)
        if moves <= cfg["max_moves_per_week"]:
            break
        penalty *= 1.5
    old = load("proposals.json", [])
    keep = [p for p in old if p["status"] in ("applied", "rejected", "failed")]
    props = []
    if pick:
        for i, j in enumerate(pick):
            v, o = upcoming[i], occ[j]
            if abs((o["t"] - ts(v["publishAt"])).total_seconds()) < 60:
                continue
            cur_slot = npt_slot(ts(v["publishAt"]), cfg)
            gain = table[o["slot"]]["mean"] - (table[cur_slot]["mean"] if cur_slot in table else 0.0)
            props.append({
                "id": f"{v['id']}-{iso(o['t'])}", "videoId": v["id"], "title": v["title"], "group": v["group"],
                "from": v["publishAt"], "to": iso(o["t"]), "from_slot": cur_slot, "to_slot": o["slot"],
                "gain": round(gain, 3), "kind": "explore" if o["slot"] in explore else "exploit",
                "status": "approved" if cfg["auto_approve"] else "pending", "created": iso(now()), "reason": reason,
            })
    rejected = {p["id"] for p in keep if p["status"] == "rejected"}
    props = [p for p in props if p["id"] not in rejected]
    save("proposals.json", keep + props)
    log(f"plan ({reason}): {len(upcoming)} upcoming, {len(props)} proposed"
        + (" (auto-approved)" if cfg["auto_approve"] and props else ""))
    return props

def apply():
    cfg = config()
    props = load("proposals.json", [])
    todo = [p for p in props if p["status"] == "approved"]
    if not todo:
        log("apply: nothing approved"); return 0
    yt, _ = services()
    lo = now() + dt.timedelta(hours=cfg["min_hours_ahead"])
    done = 0
    for p in todo:
        try:
            v = yt.videos().list(part="status", id=p["videoId"]).execute()["items"][0]
            st = v["status"]
            if st["privacyStatus"] != "private" or not st.get("publishAt") or ts(st["publishAt"]) < lo or ts(p["to"]) < lo:
                p["status"], p["note"] = "failed", "no longer a scheduled Short far enough ahead"; continue
            body = {"privacyStatus": "private", "publishAt": p["to"], "selfDeclaredMadeForKids": st.get("selfDeclaredMadeForKids", False),
                    "embeddable": st.get("embeddable", True), "publicStatsViewable": st.get("publicStatsViewable", True),
                    "license": st.get("license", "youtube")}
            r = yt.videos().update(part="status", body={"id": p["videoId"], "status": body}).execute()
            p["status"], p["applied"] = "applied", iso(now()); done += 1
            log(f"apply: {p['title'][:50]} {p['from']} -> {r['status'].get('publishAt')}")
            sync_result_json(p["videoId"], p["to"])
        except Exception as e:
            p["status"], p["note"] = "failed", str(e)[:200]; log(f"apply: {p['videoId']} failed: {e}")
    save("proposals.json", props)
    return done

def sync_result_json(video_id, publish_at):
    """Keep the uploader's record (upload_queue/_uploaded/*/result.json) in step with YouTube."""
    if not os.path.isdir(QUEUE_DONE):
        return
    for name in os.listdir(QUEUE_DONE):
        p = os.path.join(QUEUE_DONE, name, "result.json")
        try:
            r = json.load(open(p))
        except (OSError, ValueError):
            continue
        if r.get("videoId") == video_id:
            r["publishAt"] = publish_at; json.dump(r, open(p, "w"), indent=2)

# ---------------------------------------------------------------- report

def peer_summary():
    rows = read_rows("peer_snapshots.jsonl")
    latest = {}
    for r in rows:
        if r["vid"] not in latest or r["t"] > latest[r["vid"]]["t"]:
            latest[r["vid"]] = r
    chans = {c["id"]: c for c in load("channels.json", [])}
    per = {}
    cut = now() - dt.timedelta(days=30)
    for r in latest.values():
        if ts(r["pub"]) < cut:
            continue
        hours = max(1.0, (ts(r["t"]) - ts(r["pub"])).total_seconds() / 3600)
        r = {**r, "vph": round(r["views"] / hours, 1), "pub_npt": ts(r["pub"]).astimezone(NPT).strftime("%a %H:%M")}
        per.setdefault(r["ch"], []).append(r)
    out = []
    for ch, rs in per.items():
        rs.sort(key=lambda r: -r["vph"])
        out.append({"id": ch, "title": chans.get(ch, {}).get("title", ch), "uploads30": len(rs),
                    "shorts30": sum(1 for r in rs if r["short"]),
                    "median_vph": statistics.median(r["vph"] for r in rs), "top": rs[:3]})
    pubs = [0] * 168
    for rs in per.values():
        for r in rs:
            loc = ts(r["pub"]).astimezone(NPT); pubs[loc.weekday() * 24 + loc.hour] += 1
    return sorted(out, key=lambda c: -c["median_vph"]), pubs

def recommendations(cfg, table, sc, hm, peers):
    rec = []
    need = cfg.get("min_evidence", 2)
    solid = [s for s in table if s["n"] >= need]
    if solid:
        top = solid[0]
        rec.append(f"Best-scoring slot: {top['day']} {top['npt']} NPT (score {top['mean']:+.2f}, "
                   f"{top['n']} Shorts of evidence).")
    elif table:
        top = table[0]
        rec.append(f"No slot has {need}+ Shorts of evidence yet - keep the base cadence. Leading on thin data: "
                   f"{top['day']} {top['npt']} NPT ({top['mean']:+.2f}, {top['n']} Short{'s' if top['n'] != 1 else ''}).")
    thin = [s for s in table if s["n"] < need]
    if thin:
        rec.append("Little evidence yet for: " + ", ".join(f"{s['day']} {s['npt']}" for s in thin)
                   + " - the planner spends part of its moves testing these.")
    both = [a + 2 * b for a, b in zip(hm["own"], hm["peer"])]
    if sum(both) >= 50:
        best = sorted(range(168), key=lambda i: -sum(both[(i + k) % 168] for k in range(3)))[:3]
        rec.append("Most active 3-hour windows (comments, Nepal time): "
                   + ", ".join(f"{DAYS[i // 24]} {i % 24:02d}:00" for i in best) + ".")
    if sc:
        g = {}
        for r in sc:
            g.setdefault(r["group"], []).append(r["raw"])
        strong = sorted(((sum(v) / len(v), k, len(v)) for k, v in g.items() if len(v) >= 2), reverse=True)
        if strong:
            rec.append("Strongest series so far: " + ", ".join(f"{k} ({m:+.2f}, n={n})" for m, k, n in strong[:3]) + ".")
    if peers:
        p = peers[0]
        rec.append(f"Fastest peer this month: {p['title']} (median {p['median_vph']:.0f} views/hour, {p['shorts30']} Shorts in 30 days).")
    return rec

def report():
    cfg = config()
    sc, hm = scores(cfg), heatmap()
    table = slot_table(cfg, sc, hm)
    peers, peer_pubs = peer_summary()
    an = load("analytics.json", {})
    daily = an.get("daily", [])
    last7 = daily[-7:]; prev7 = daily[-14:-7]
    s = lambda rows, k: sum(int(r.get(k, 0)) for r in rows)
    props = plan("weekly report")
    y, w, _ = now().isocalendar()
    rep = {
        "week": f"{y}-W{w:02d}", "at": iso(now()),
        "kpi": {"views7": s(last7, "views"), "views_prev7": s(prev7, "views"),
                "subs7": s(last7, "subscribersGained") - s(last7, "subscribersLost"),
                "subs_prev7": s(prev7, "subscribersGained") - s(prev7, "subscribersLost"),
                "minutes7": s(last7, "estimatedMinutesWatched")},
        "slots": table, "shorts": sc[:30], "peers": peers, "peer_publish": peer_pubs,
        "recommendations": recommendations(cfg, table, sc, hm, peers),
        "proposals": props,
    }
    save(f"reports/{rep['week']}.json", rep)
    log(f"report: {rep['week']} written, {len(props)} proposals")
    return rep

# ---------------------------------------------------------------- scheduled jobs (Windows Task Scheduler)

PY = f"{AUTOMATION}/venv/Scripts/python.exe"
PYW = f"{AUTOMATION}/venv/Scripts/pythonw.exe"     # no console window: scheduled jobs and the dashboard
ME = os.path.join(HERE, "insights.py")
# name: (task name, command line, working dir) - every schedule goes through apply_schedule (schedules.py model).
# The jobs come from automations.json (YouTube jobs, the post-automation news jobs, and report placeholders).
sys.path.insert(0, HERE)
import postauto, schedules
REGISTRY = postauto.load_registry(os.path.join(HERE, "automations.json"), {"HERE": HERE, "ME": ME, "AUTOMATION": AUTOMATION})
TASKS = {k: (j["task"], j["args"], j["cwd"]) for k, j in REGISTRY.items() if j["kind"] == "youtube"}
for _k, _j in REGISTRY.items():
    if _j["kind"] == "news":             # news tasks: the real command line is built at save time from validated params
        TASKS[_k] = (_j["task"], "", _j["cwd"])
    elif _j["kind"] == "report":         # report tasks: a .bat with no arguments
        TASKS[_k] = (_j["task"], '/c ""' + os.path.join(_j["cwd"], _j["command"]).replace("/", "\\") + '"', _j["cwd"])
NEWS_RUNS = os.path.join(REGISTRY["news-newsdesk"]["cwd"], "runs")

def ps(script):
    import subprocess
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[:300])
    return r.stdout

def register(key, trigger_ps, exe=None, limit=None, args=None, wd=None):
    """Register (or replace) a job's task. The action comes from TASKS unless args/wd are given (news jobs pass
    the command they just validated). Battery flags: on a laptop Windows otherwise skips tasks on battery and
    kills them on unplug."""
    name, targs, twd = TASKS[key]
    args, wd = targs if args is None else args, twd if wd is None else wd
    exe = exe or (PYW if REGISTRY[key]["kind"] == "youtube" else "cmd.exe")
    limit = limit or ("(New-TimeSpan -Hours 1)" if exe == PYW else "(New-TimeSpan -Hours 3)")
    ps(f"""$a = New-ScheduledTaskAction -Execute '{exe}' -Argument '{args.replace("'", "''")}' -WorkingDirectory '{wd}'
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -ExecutionTimeLimit {limit} -MultipleInstances IgnoreNew `
  -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName '{name}' -Action $a -Trigger {trigger_ps} -Settings $s -Force | Out-Null""")

postauto.configure(ps=lambda s: ps(s), register=lambda *a, **k: register(*a, **k), load=lambda *a: load(*a),
                   save=lambda *a: save(*a), log=lambda m: log(m))

def install_tasks():
    """The insights jobs (daily, weekly) with their default schedules, run without a window (pythonw)."""
    ps("Unregister-ScheduledTask -TaskName 'PMST insights track' -Confirm:$false -ErrorAction SilentlyContinue")  # retired: folded into collect
    for job in ("daily", "weekly"):
        r = apply_schedule(job, REGISTRY[job]["default"])
        if not r["ok"]:
            raise RuntimeError(f"{REGISTRY[job]['task']}: {r['reason']}")
    log("tasks: insights daily / weekly installed")

# ---------------------------------------------------------------- dashboard launcher (desktop icon)

PORT = 8765
IDLE_MINUTES = 30                                    # the open page polls every minute; closed tab -> server exits

def _up():
    import urllib.request
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ping", timeout=2); return True
    except Exception:
        return False

def open_dashboard():
    """What the desktop icon runs: stop any running server, start a fresh one (no window), open the browser."""
    import subprocess, urllib.request, webbrowser, time
    if _up():
        try:
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/api/shutdown", data=b"{}",
                                                          headers={"X-PMST": "1"}), timeout=3)
        except Exception:
            pass
        for _ in range(20):
            if not _up():
                break
            time.sleep(0.25)
    if _up():                                   # hung server: stop it the hard way
        ps("Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*insights.py*serve*' } "
           "| ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
        time.sleep(1)
    flags = 0x00000008 | 0x00000200 | 0x08000000    # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    subprocess.Popen([PYW, ME, "serve"], cwd=HERE, creationflags=flags, close_fds=True)
    for _ in range(40):
        if _up():
            break
        time.sleep(0.25)
    webbrowser.open(f"http://127.0.0.1:{PORT}/")

def make_icon():
    """dashboard.ico: the PMST red dot with a small bar chart."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    d.ellipse((8, 8, 248, 248), fill=(254, 82, 82, 255))
    for i, h in enumerate((70, 120, 95, 160)):
        x = 58 + i * 38
        d.rounded_rectangle((x, 196 - h, x + 26, 196), radius=6, fill=(255, 255, 255, 255))
    out = os.path.join(HERE, "dashboard.ico")
    img.save(out, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return out

def shortcut():
    """'PMST Insights' on the desktop: starts (or restarts) the dashboard and opens it."""
    icon = os.path.join(HERE, "dashboard.ico")
    if not os.path.exists(icon):
        icon = make_icon()                      # needs Pillow (system Python has it; the automation venv does not)
    ps(f"""$d = [Environment]::GetFolderPath('Desktop')
$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'PMST Insights.lnk'))
$s.TargetPath = '{PYW}'; $s.Arguments = '"{ME}" open'; $s.WorkingDirectory = '{HERE}'
$s.IconLocation = '{icon},0'; $s.Description = 'Start (or restart) the PMST Insights dashboard and open it'
$s.Save()""")
    log("shortcut: 'PMST Insights' created on the desktop")

def daily():
    collect()
    apply()

# ---- one generic schedule path for every job (Task Scheduler is always read back after a change)

READ_TASKS = """$r = foreach ($n in @({names})) {{
  $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
  if (-not $t) {{ [pscustomobject]@{{ name = $n; registered = $false }} }}
  else {{
    $i = $t | Get-ScheduledTaskInfo -ErrorAction SilentlyContinue
    [pscustomobject]@{{ name = $n; registered = $true; state = [string]$t.State;
      next = if ($i -and $i.NextRunTime -and $i.NextRunTime.Year -gt 2000) {{ $i.NextRunTime.ToString('o') }} else {{ $null }};
      last = if ($i -and $i.LastRunTime -and $i.LastRunTime.Year -gt 2000) {{ $i.LastRunTime.ToString('o') }} else {{ $null }};
      result = if ($i) {{ $i.LastTaskResult }} else {{ $null }};
      triggers = @($t.Triggers | ForEach-Object {{ [pscustomobject]@{{ cls = [string]$_.CimClass.CimClassName; at = [string]$_.StartBoundary;
        days = [int]$_.DaysOfWeek; every = [string]$_.Repetition.Interval; ivl = [int]$_.DaysInterval; wk = [int]$_.WeeksInterval }} }}) }}
  }}
}}
ConvertTo-Json -InputObject @($r) -Depth 5 -Compress"""

def read_tasks(names):
    """Live state of the named tasks from Task Scheduler: {name: view}. A task that is not registered is a view
    with registered=False, never an error. Raises RuntimeError only if PowerShell itself fails."""
    if not names:
        return {}
    rows = json.loads(ps(READ_TASKS.format(names=",".join(f"'{n}'" for n in names))) or "[]")
    by = {r.get("name"): r for r in rows}
    return {n: _view(by.get(n)) for n in names}

def _view(row):
    if not row or not row.get("registered"):
        return {"registered": False, "enabled": False, "state": None, "next": None, "last": None, "result": None,
                "text": "not registered", "spec": None}
    spec = schedules.from_triggers(row.get("triggers") or [])
    return {"registered": True, "enabled": row.get("state") != "Disabled", "state": row.get("state"),
            "next": row.get("next"), "last": row.get("last"), "result": row.get("result"),
            "text": schedules.describe(spec), "spec": spec}

def _brief(v):
    return {k: v.get(k) for k in ("registered", "enabled", "text", "next", "last", "result")}

def task_info():
    """Live view of every job: {job: view}, or {"error": why} when Task Scheduler cannot be read (one PowerShell call)."""
    try:
        by = read_tasks([t[0] for t in TASKS.values()])
    except Exception as e:
        return {"error": str(e)}
    return {k: by[t[0]] for k, t in TASKS.items()}

def missing_files(job):
    """Files a job needs before its task may exist. A job whose files are missing is 'not installed yet'."""
    j = REGISTRY[job]
    return [f for f in j.get("requires", []) if not os.path.isfile(os.path.join(j["cwd"], f))]

def apply_schedule(job, body):
    """Save one job's schedule: register the trigger (and the job's action), enable or disable the task (a task wanted
    enabled while PMST tasks are paused stays disabled and in paused_tasks), then read the task back from Task
    Scheduler and compare. Returns {ok, reason, paused, before, after}. ok=False means Task Scheduler does not show what
    was asked. Raises ValueError for bad input or a job that is not installed yet."""
    if job not in REGISTRY:
        raise ValueError("unknown job")
    if job in postauto.ALWAYS_ON_JOBS:
        body = postauto.always_on_body(job, body)     # the review is always on: enabled, daily, exactly 3 times
    spec = schedules.clean(body)
    missing = missing_files(job)
    if missing:
        raise ValueError("not installed yet: " + ", ".join(missing) + " missing")
    name = TASKS[job][0]
    before = read_tasks([name])[name]
    if REGISTRY[job]["kind"] == "news":
        postauto.save_schedule(REGISTRY, TASKS, job, body)          # validates params, registers, enables or pauses
    else:
        register(job, schedules.trigger_ps(spec))
        postauto.set_task_enabled(name, spec["enabled"])
    paused = spec["enabled"] and name in postauto.paused_names()
    after = read_tasks([name])[name]
    ok, reason = schedules.check(spec, after, expect_enabled=spec["enabled"] and not paused)
    if ok:
        with postauto.CONFIG_LOCK:
            cfg = load("config.json", {}); cfg.setdefault("schedules", {})[job] = spec; save("config.json", cfg)
    log(f"schedule {job}: {'saved' if ok else 'NOT applied (' + reason + ')'}{' (paused)' if paused else ''} - {schedules.describe(spec)}")
    return {"ok": ok, "job": job, "reason": reason, "paused": paused, "before": _brief(before), "after": _brief(after)}

def legacy_schedule(job, body):
    """Old callers (POST /api/playlist/schedule, POST /api/news/schedule/<job>). {enabled:false} only disables the task.
    Enabling takes the old defaults: playlist = weekly on Wed + Sat at 01:15, a missing freq means weekly."""
    if not isinstance(body, dict):
        raise ValueError("expected a JSON object")
    if job in postauto.ALWAYS_ON_JOBS and not body.get("enabled"):
        raise ValueError("the news review is always on and cannot be disabled")
    if not body.get("enabled"):
        postauto.set_task_enabled(TASKS[job][0], False)
        return {"ok": True, "job": job, "paused": False, "saved": {"enabled": False}}
    full = dict(body)
    if job == "playlist":
        full.setdefault("freq", "weekly")
        full.setdefault("days", ["Wednesday", "Saturday"])
        if "at" in full and "times" not in full:
            full["times"] = [full["at"]]
        full.setdefault("times", ["01:15"])
    res = apply_schedule(job, full)
    return {**res, "saved": schedules.clean(full)}

def run_now(job):
    """Start the job's own Task Scheduler action (same command a scheduled run uses). Needs a registered, enabled task."""
    if job not in REGISTRY:
        raise ValueError("unknown job")
    missing = missing_files(job)
    if missing:
        raise ValueError("not installed yet: " + ", ".join(missing) + " missing")
    name = TASKS[job][0]
    view = read_tasks([name])[name]
    if not view["registered"]:
        raise ValueError("not registered yet - save a schedule first")
    if not view["enabled"]:
        raise ValueError("The task is disabled. Enable it first, or use the direct run button.")
    ps(f"Start-ScheduledTask -TaskName '{name}'")
    log(f"schedule {job}: started now from the dashboard")
    return {"ok": True, "message": f"Started '{name}' in Task Scheduler (same action as a scheduled run)."}

def schedule_view(job, t, err=None):
    """What a job card shows: the live Task Scheduler values (t) and the form values to pre-fill."""
    j = REGISTRY[job]
    t = t or {}
    missing = missing_files(job)
    saved_all = config().get("schedules")
    saved = saved_all.get(job) if isinstance(saved_all, dict) else None
    base = saved or j.get("default") or {"enabled": False, "freq": "daily", "times": ["07:00"]}
    always_on = job in postauto.ALWAYS_ON_JOBS
    registered = bool(t.get("registered"))
    paused = bool(registered and not t.get("enabled") and job_name_paused(j["task"]) and not always_on)
    src = t["spec"] if registered and t.get("spec") and t["spec"]["freq"] != "custom" else base
    if always_on:
        src = postauto.always_on_form(src)               # shows 3 daily times, migrating old or live values
    form = {"enabled": True if always_on else ((bool(t.get("enabled")) or paused) if registered else bool(base.get("enabled"))),
            "freq": src.get("freq") or "daily", "times": list(src.get("times") or ["07:00"]),
            "days": list(src.get("days") or []), "every_hours": src.get("every_hours") or 6}
    text = t.get("text") if registered else ("unknown: Task Scheduler could not be read" if err else "not registered")
    return {"job": job, "label": j.get("label") or j["task"], "task": j["task"], "kind": j["kind"],
            "note": j.get("note", ""), "installed": not missing, "missing": missing, "registered": registered,
            "enabled": bool(registered and t.get("enabled")), "paused": paused, "text": text, "next": t.get("next"),
            "last": t.get("last"), "result": t.get("result"), "form": form, "always_on": always_on,
            "params": postauto.saved_settings(job).get("params") if j["kind"] == "news" else None}

def job_name_paused(task_name):
    return task_name in postauto.paused_names()

def sched_list(tasks):
    err = tasks.get("error") if isinstance(tasks, dict) else "no data"
    return [schedule_view(job, None if err else (tasks or {}).get(job), err) for job in REGISTRY]

def _run_main(args, timeout, label):
    """Run automation/main.py with an argv list (no shell). Returns stdout; raises RuntimeError with the
    reason when it exits non-zero. Every caller passes a flag set that never opens a browser login."""
    import subprocess
    r = subprocess.run([PY, "main.py", *args], cwd=AUTOMATION, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    log(f"playlist automation: {label} exit {r.returncode}")
    if r.returncode:
        # main.py logs "... - ERROR - <reason>" to stderr and a "[ERROR] ..." line to stdout; show the reason, not the raw log tail.
        errs = [l for l in (r.stderr or "").splitlines() if " - ERROR - " in l]
        outs = [l for l in (r.stdout or "").splitlines() if l.startswith("[ERROR]")]
        if errs:
            reason = errs[-1].split(" - ERROR - ", 1)[1]
        elif outs:
            reason = outs[-1][len("[ERROR] "):]
        else:
            reason = "no error line; see the automation log"
        raise RuntimeError(f"main.py exited {r.returncode}: {reason}"[:300])
    return r.stdout or ""

def run_playlist():
    """Sync both playlists (writes). Non-interactive: an expired token fails with a readable message."""
    _run_main(["--no-interactive"], 1800, "sync run")

def playlist_dry_run():
    """Read-only: search and filter, report what a sync would change. Never writes a playlist."""
    _run_main(["--dry-run"], 900, "dry run")

def playlist_audit():
    """Read-only: filter and dedupe the items currently in both playlists. No search, never writes a playlist."""
    _run_main(["--audit"], 900, "audit")

def playlist_state():
    try:
        last = json.load(open(f"{AUTOMATION}/last_update.json", encoding="utf-8"))
    except (OSError, ValueError):
        last = None
    try:
        with open(f"{AUTOMATION}/logs/youtube_automation.log", encoding="utf-8", errors="replace") as f:
            tail = f.readlines()[-25:]
    except OSError:
        tail = []
    return {"last": last, "log": [l.rstrip() for l in tail],
            "settings": config().get("playlist", {"enabled": False, "freq": "weekly", "at": "01:15", "days": ["Wednesday", "Saturday"]}),
            "filter": playlist_report()}

PLAYLIST_KINDS = ("video", "channel", "keyword")
PLAYLIST_SCOPES = ("all", "music", "movies")
PLAYLIST_RULE_ACTIONS = ("ignore", "unignore", "allow", "unallow")
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")

def playlist_report():
    """Read-only view of last_filter_report.json and filter_rules.json. Reads the files directly; no subprocess."""
    out = {"report": None, "rules": None, "errors": []}
    for key, name in (("report", "last_filter_report.json"), ("rules", "filter_rules.json")):
        try:
            with open(f"{AUTOMATION}/{name}", encoding="utf-8") as f:
                out[key] = json.load(f)
        except FileNotFoundError:
            out["errors"].append(f"{name} not found" + (" (run Audit or Dry run first)" if key == "report" else ""))
        except (OSError, ValueError) as e:
            out["errors"].append(f"{name} unreadable: {e}")
    return out

def playlist_rule_flags(action, body):
    """Validate an ignore / unignore / allow / unallow request. Returns the main.py flags (argv items, no shell).
    Raises ValueError with the reason. Video ids are 11 characters; values and reasons are one line, at most 200."""
    def text(field):
        s = str(body.get(field) or "").strip()
        if not s or len(s) > 200 or "\n" in s or "\r" in s:
            raise ValueError(f"{field} is required (one line, at most 200 characters)")
        return s
    value = text("value")
    if action == "unignore":
        return [f"--unignore={value}"]
    if action == "unallow":
        if not _VIDEO_ID.fullmatch(value):
            raise ValueError("a video id is 11 characters: letters, digits, - or _")
        return [f"--unallow={value}"]
    reason = text("reason")
    if action == "allow":
        if not _VIDEO_ID.fullmatch(value):
            raise ValueError("only a video id can be approved (11 characters); channels and keywords cannot")
        return [f"--allow={value}", f"--reason={reason}"]
    kind = body.get("type")
    scope = body.get("scope") or "all"
    if kind not in PLAYLIST_KINDS:
        raise ValueError(f"type must be one of {PLAYLIST_KINDS}")
    if scope not in PLAYLIST_SCOPES:
        raise ValueError(f"scope must be one of {PLAYLIST_SCOPES}")
    if kind == "video" and not _VIDEO_ID.fullmatch(value):
        raise ValueError("a video id is 11 characters: letters, digits, - or _")
    return [f"--ignore={value}", f"--type={kind}", f"--scope={scope}", f"--reason={reason}"]

def playlist_rule_run(action, body):
    """ignore / unignore / allow / unallow: a short synchronous main.py call that writes only filter_rules.json.
    Refused while a playlist job runs. Returns (http status, json body)."""
    if not isinstance(body, dict):
        return 400, {"error": "expected a JSON object"}
    if JOBS["running"]:
        return 409, {"error": f"a playlist job is running ({JOBS['running']}); try again when it finishes"}
    try:
        flags = playlist_rule_flags(action, body)
    except ValueError as e:
        return 400, {"error": str(e)}
    try:
        message = _run_main(flags, 120, f"rules {action}")
    except RuntimeError as e:
        return 400, {"error": str(e)}
    return 200, {"ok": True, "message": message.strip()[:500]}

# ---------------------------------------------------------------- dashboard server

JOBS = {"running": None, "last": None}
PAGE_TOKEN = secrets.token_urlsafe(32)        # per process; injected into the served HTML, required on every non-GET (X-PMST-Token)

def run_job(name, fn):
    if JOBS["running"]:
        return False
    def go():
        JOBS["running"] = name
        try:
            fn(); JOBS["last"] = {"job": name, "ok": True, "at": iso(now())}
        except Exception as e:
            JOBS["last"] = {"job": name, "ok": False, "at": iso(now()), "error": str(e)[:300]}
            log(f"{name} failed: {e}\n{traceback.format_exc()}")
        finally:
            JOBS["running"] = None
    threading.Thread(target=go, daemon=True).start()
    return True

def state():
    cfg = config()
    tasks = task_info()
    sc, hm = scores(cfg), heatmap()
    vids = load("videos.json", {})
    upcoming = sorted((v for v in vids.values() if v.get("publishAt") and v["privacy"] == "private"
                       and ts(v["publishAt"]) > now()), key=lambda v: v["publishAt"])
    reports = sorted(f[:-5] for f in os.listdir(path("reports")) if f.endswith(".json")) if os.path.isdir(path("reports")) else []
    peers, peer_pubs = peer_summary()
    try:
        logtail = open(path("jobs.log"), encoding="utf-8").read().splitlines()[-40:]
    except OSError:
        logtail = []
    return {
        "now": iso(now()), "config": cfg, "channels": load("channels.json", []), "channel": load("channel.json", {}),
        "signed_in": os.path.exists(TOKEN), "state": load("state.json", {}), "jobs": JOBS,
        "slots": slot_table(cfg, sc, hm), "shorts": sc[:40], "heatmap": hm, "upcoming": upcoming,
        "proposals": load("proposals.json", []), "analytics": load("analytics.json", {}),
        "peers": peers, "peer_publish": peer_pubs, "reports": reports,
        "report": load(f"reports/{reports[-1]}.json", None) if reports else None, "log": logtail,
        "tasks": tasks, "schedules": sched_list(tasks), "playlist": playlist_state(),
    }

def news_state():
    tasks = task_info()
    status = {k: (tasks.get(k) if isinstance(tasks, dict) else None) for k in postauto.NEWS_JOBS}
    out = postauto.state(REGISTRY, NEWS_RUNS, status)
    out["schedules"] = sched_list(tasks)
    return out

def serve(port=PORT):
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    seen = {"t": time.time()}
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            seen["t"] = time.time()                   # every request counts as "someone is looking"

        def send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code); self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(data)

        def _guard(self):
            """Host check, run first by every method (anti DNS-rebinding). Sends 403 and returns False if it fails."""
            if self.headers.get("Host") not in allowed_hosts:
                self.send(403, {"error": "forbidden host"})
                return False
            return True

        def do_OPTIONS(self):
            if not self._guard():
                return
            self.send(404, {"error": "not found"})

        def _guard_write(self):
            """Every non-GET: exact Origin (or Referer), the per-process token, JSON content type. 403 otherwise."""
            origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
            origin, referer = self.headers.get("Origin"), self.headers.get("Referer")
            if origin is not None:
                ok = origin in origins
            else:
                ok = referer is not None and any(referer == o or referer.startswith(o + "/") for o in origins)
            if not ok:
                self.send(403, {"error": "forbidden origin"}); return False
            if not hmac.compare_digest((self.headers.get("X-PMST-Token") or "").encode(), PAGE_TOKEN.encode()):
                self.send(403, {"error": "forbidden token"}); return False
            if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
                self.send(403, {"error": "forbidden content type"}); return False
            return True

        def do_GET(self):
            if not self._guard():
                return
            if self.path == "/api/ping":
                return self.send(200, {"ok": True})
            if self.path in ("/", "/index.html"):
                html = open(os.path.join(HERE, "dashboard.html"), "rb").read().replace(b"__PMST_TOKEN__", PAGE_TOKEN.encode())
                return self.send(200, html, "text/html")
            if self.path == "/api/news/state":
                return self.send(200, news_state())
            m = re.fullmatch(r"/api/news/file/([^/?]+)/([^/?]+)", self.path)
            if m:
                p = postauto.safe_run_file(NEWS_RUNS, m.group(1), m.group(2))
                if not p:
                    return self.send(404, {"error": "not found"})
                data = open(p, "rb").read()
                if p.endswith(".html"):          # article previews: no scripts, no outside requests except images
                    self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; img-src https: data:; style-src 'unsafe-inline'")
                    self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(data); return
                return self.send(200, data, "application/json" if p.endswith(".json") else "text/plain")
            m = re.fullmatch(r"/api/news/brief-image/(\d{8}T\d{6}Z)/(img[1-5]\.(?:jpg|png|webp))", self.path)
            if m:
                p = postauto.safe_brief_image(REGISTRY, m.group(1), m.group(2))
                if not p:
                    return self.send(404, {"error": "not found"})
                ct = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[p.rsplit(".", 1)[1]]
                return self.send(200, open(p, "rb").read(), ct)
            if self.path == "/api/news/briefs":
                return self.send(200, postauto.list_briefs(REGISTRY, NEWS_RUNS))
            if self.path == "/api/state":
                return self.send(200, state())
            m = re.fullmatch(r"/api/report/(\d{4}-W\d{2})", self.path)
            if m:
                return self.send(200, load(f"reports/{m.group(1)}.json", {}))
            self.send(404, {"error": "not found"})

        def news_post(self, job, body):
            code, res = postauto.start(REGISTRY, job, body)
            return self.send(code, res)

        def legacy_post(self, job, body):
            try:
                res = legacy_schedule(job, body)
            except Exception as e:
                return self.send(400, {"error": str(e)[:300]})
            self.send(200, res)

        def schedule_post(self, job, body, run):
            """Save (or Run now) one job's schedule. Save answers 200 with ok true/false (false = Task Scheduler does not
            match after the change); bad input, a job not installed yet, or an unreadable task is 400."""
            try:
                res = run_now(job) if run else apply_schedule(job, body)
            except Exception as e:
                return self.send(400, {"error": str(e)[:300]})
            self.send(200, res)

        def do_POST(self):
            try:
                n = max(0, int(self.headers.get("Content-Length") or 0))
            except ValueError:
                return self.send(400, {"error": "bad Content-Length"})
            if n <= 1048576:
                self._pre = self.rfile.read(n)       # read small bodies first so a 403 never leaves unread data (connection reset)
            if not self._guard():
                return
            if not self._guard_write():
                return
            if n > postauto.MAX_BODY_BYTES:
                return self.send(413, {"error": "request too large (60 MB max)"})
            try:
                body = json.loads((self._pre if n <= 1048576 else self.rfile.read(n)) or b"{}")
            except ValueError:
                return self.send(400, {"error": "bad json"})
            if not isinstance(body, dict):
                return self.send(400, {"error": "bad json"})
            m = re.fullmatch(r"/api/news/run/(news-newsdesk|news-review)", self.path)
            if m:
                return self.news_post(m.group(1), body)
            m = re.fullmatch(r"/api/schedule/([a-z0-9-]+)(/run)?", self.path)
            if m:
                if m.group(1) not in REGISTRY:
                    return self.send(404, {"error": "unknown job"})
                return self.schedule_post(m.group(1), body, bool(m.group(2)))
            m = re.fullmatch(r"/api/news/schedule/(news-newsdesk|news-review)", self.path)   # legacy callers
            if m:
                return self.legacy_post(m.group(1), body)
            if self.path == "/api/news/brief":
                try:
                    brief, run = postauto.save_brief(REGISTRY, body)
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                res = {"ok": True, "brief": brief, "started": None}
                if run["run"]:
                    code, r = postauto.start_brief(REGISTRY, brief["id"], run)
                    res["started"] = r if code == 200 else None
                    if code != 200:
                        res["run_error"] = r.get("error")
                return self.send(200, res)
            if self.path == "/api/news/pause":
                try:
                    postauto.pause_all([t[0] for t in TASKS.values()], bool(body.get("paused")))
                except Exception as e:
                    return self.send(400, {"error": str(e)})
                return self.send(200, {"ok": True})
            if self.path == "/api/shutdown":
                self.send(200, {"ok": True})
                threading.Thread(target=srv.shutdown, daemon=True).start()
                return
            if self.path == "/api/config":
                cfg = load("config.json", {})
                for k in ("auto_approve", "explore_rate", "horizon_days", "min_hours_ahead", "min_gain", "max_moves_per_week", "slots", "groups"):
                    if k in body:
                        cfg[k] = body[k]
                save("config.json", cfg); log(f"config: {', '.join(body)} changed from the dashboard")
                if body.get("auto_approve"):
                    props = load("proposals.json", [])
                    for p in props:
                        if p["status"] == "pending":
                            p["status"] = "approved"
                    save("proposals.json", props)
                return self.send(200, {"ok": True})
            m = re.fullmatch(r"/api/proposals/(.+)", self.path)
            if m:
                props = load("proposals.json", [])
                for p in props:
                    if p["id"] == m.group(1) and p["status"] in ("pending", "approved"):
                        p["status"] = {"approve": "approved", "reject": "rejected", "reset": "pending"}[body["action"]]
                save("proposals.json", props); log(f"proposal {m.group(1)}: {body['action']}")
                return self.send(200, {"ok": True})
            if self.path == "/api/channels":
                chans = load("channels.json", [])
                act = body.get("action")
                if act == "toggle":
                    for c in chans:
                        if c["id"] == body["id"]:
                            c["enabled"] = not c.get("enabled", True)
                elif act == "remove":
                    chans = [c for c in chans if c["id"] != body["id"]]
                elif act == "add":
                    try:
                        yt, _ = services()
                        h = body["handle"].strip()
                        kw = {"id": h} if h.startswith("UC") else {"forHandle": h if h.startswith("@") else "@" + h}
                        it = yt.channels().list(part="snippet,statistics,contentDetails", **kw).execute()["items"][0]
                    except Exception as e:
                        return self.send(400, {"error": f"channel not found: {e}"})
                    if all(c["id"] != it["id"] for c in chans):
                        chans.append({"id": it["id"], "title": it["snippet"]["title"], "handle": it["snippet"].get("customUrl", ""),
                                      "subs": int(it["statistics"].get("subscriberCount", 0)), "group": body.get("group", "peer"),
                                      "why": body.get("why", "added from dashboard"), "enabled": True,
                                      "uploads": it["contentDetails"]["relatedPlaylists"]["uploads"]})
                save("channels.json", chans)
                return self.send(200, {"ok": True})
            if self.path == "/api/playlist/schedule":          # legacy callers: {enabled, freq, at, days}
                return self.legacy_post("playlist", body)
            if self.path == "/api/tasks/install":
                try:
                    install_tasks()
                except Exception as e:
                    return self.send(400, {"error": str(e)})
                return self.send(200, {"ok": True})
            if self.path.startswith("/api/playlist/") and self.path.rsplit("/", 1)[1] in PLAYLIST_RULE_ACTIONS:
                code, res = playlist_rule_run(self.path.rsplit("/", 1)[1], body)
                return self.send(code, res)
            jobs = {"/api/collect": ("collect", collect), "/api/plan": ("plan", lambda: plan("dashboard")),
                    "/api/apply": ("apply", apply), "/api/report": ("report", report), "/api/auth": ("auth", auth),
                    "/api/playlist/run": ("playlist", run_playlist),
                    "/api/playlist/dry-run": ("playlist dry run", playlist_dry_run),
                    "/api/playlist/audit": ("playlist audit", playlist_audit)}
            if self.path in jobs:
                name, fn = jobs[self.path]
                return self.send(200 if run_job(name, fn) else 409, {"ok": True, "job": name})
            self.send(404, {"error": "not found"})

    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    except OSError:
        return                                  # already running - nothing to do

    def idle_watch():
        """Exit once nobody has looked for IDLE_MINUTES (the open page polls every minute) and no job runs."""
        while True:
            time.sleep(60)
            if not JOBS["running"] and time.time() - seen["t"] > IDLE_MINUTES * 60:
                log(f"dashboard: idle {IDLE_MINUTES} min, stopping"); srv.shutdown(); return
    threading.Thread(target=idle_watch, daemon=True).start()
    log(f"dashboard: serving on http://127.0.0.1:{port}")
    print(f"dashboard: http://127.0.0.1:{port}", flush=True)
    srv.serve_forever()

def status():
    cfg = config(); st = load("state.json", {})
    print(f"signed in: {os.path.exists(TOKEN)}   collected: {st.get('collected')}   tracked: {st.get('tracked')}")
    print(f"auto-approve: {cfg['auto_approve']}   explore: {cfg['explore_rate']}")
    for s in slot_table(cfg):
        print(f"  {s['day']} {s['npt']}  mean {s['mean']:+.2f} +-{s['sd']:.2f}  n={s['n']}  prior {s['prior']:+.2f}")
    for p in load("proposals.json", []):
        if p["status"] in ("pending", "approved"):
            print(f"  [{p['status']}] {p['title'][:40]}  {p['from']} -> {p['to']}  ({p['kind']}, {p['gain']:+.2f})")

if __name__ == "__main__":
    os.makedirs(path("reports"), exist_ok=True)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    try:
        {"auth": auth, "collect": collect, "track": track, "plan": plan, "apply": apply, "report": report,
         "daily": daily, "install-tasks": install_tasks, "serve": serve, "open": open_dashboard, "shortcut": shortcut,
         "status": status, "purge": purge}[cmd]()
    except KeyError:
        sys.exit(__doc__)
    except Exception as e:
        log(f"{cmd} failed: {e}"); raise

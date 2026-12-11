---
name: yt-insights
description: >-
  Audience analytics and publish-time planning for PMST Nepal: when our audience and similar Nepali
  music channels are active, how each Short did in its first 48 hours, which weekday/time slots work,
  and proposals to move scheduled Shorts onto better slots (approve by hand or auto-approve). Also
  runs and schedules the playlist automation. Use for "when should I publish", "best time", "schedule
  the next Shorts", "how did the Shorts do", "audience activity", "weekly report", "competitors",
  "similar channels", "playlist automation", or before picking publishAt dates for any new upload.
---

# yt-insights

The channel's own memory of what timing works. A collector runs on a schedule, a small model scores
publish slots, and a local dashboard shows the evidence and lets the owner approve schedule changes.

**Before choosing a publish date for anything new, read the current slot table** (`insights.py status`
or the dashboard) and use the top slots, keeping the rotation rules below. Do not re-derive "best time"
from memory or one-off API calls.

## Run it

All commands use the automation venv (it has the Google client libraries):

```bash
PY=D:/pmst-services/automation/venv/Scripts/python.exe
$PY insights.py open            # dashboard: (re)start the server, no window, open the browser
                                #   = the "PMST Insights" desktop icon (insights.py shortcut) or dashboard.cmd
                                #   the server is started on demand only and exits after 30 idle minutes
$PY insights.py status          # slot table + open proposals, no network
$PY insights.py collect         # refresh everything now
$PY insights.py plan            # re-plan proposals
$PY insights.py apply           # push approved proposals to YouTube
$PY insights.py report          # weekly report (also re-plans)
$PY insights.py install-tasks   # (re)register the Windows tasks
$PY insights.py auth            # one-time browser sign-in (token: ~/.claude/youtube/insights/token.json)
```

## Post Automation tab (news bots, local only)

Open the dashboard with `dashboard.cmd` (or the "PMST Insights" icon), then the **Post Automation** tab. It starts and
schedules the news bots in `D:/pmst-services/postautomation`; no GitHub or AWS runner is involved. The job list is
`automations.json` (YouTube jobs unchanged, plus `news-newsdesk` = task "PMST News Newsdesk" and `news-review` = "PMST News Review"); the code is `postauto.py`.

- Create posts: per category (Entertainment / News / Sports) a checkbox plus a 1-5 quantity (at least one category, total at most 15; none -> 400), mode Dry run (default) or Live (pending posts).
  Sends `run_pipeline.bat --target prod --profile test [--dry-run | --set dry_run=false] --counts entertainment=2,nepal-news=1` (fixed order, checked categories only). Old saved `{categories, per_category}` schedules migrate to counts; run rows show the requested counts (`summary.json` `requested.counts`, else legacy fields).``.
- My story: form (category, basis research/original, topic, details, links, up to 5 photos each with caption, credit and a required "I have the right to publish" box, Dry run default | Live). `POST /api/news/brief` (same guard; images base64 in JSON, 10 MB each, 60 MB body cap -> 413, magic-byte JPEG/PNG/WebP only, strict schema, rights required) writes `postautomation/briefs/<UTC id>/brief.json` + `images/img1..5` atomically, then optionally runs `run_pipeline.bat --target prod --profile test (--dry-run | --set dry_run=false) --brief <id>` through the newsdesk lock (live needs confirm `LIVE`). `GET /api/news/briefs` lists recent briefs; thumbnails via `/api/news/brief-image/<id>/img[1-5].<ext>`.
- Review: one "Run review" button, no modes. Bot posts are fixed and published; user posts are published if qualified, else flagged (never edited). Sends `run_review.bat --target prod`; confirm dialog plus server-side `confirm: REVIEW`; `mode=advisory|enforce` is rejected with 400. Status lists per-article outcomes (published / fixed+published / flagged / held).
- Schedules: enable/disable, daily times or every N hours, saved parameters used by the scheduled run (default dry run). The review is always on (owner decision 2026-12-11): no enable switch, daily at exactly 3 times (default 08:45, 12:45, 20:45), no mode; saving needs `confirm: REVIEW`, a disabled review task is re-enabled on save, and "Pause all PMST tasks" never pauses it. Runs as the current user only when logged on. "Pause all PMST tasks" disables every other task and remembers which, resume re-enables those.
- Status: running/idle, last 10 runs (from `postautomation/runs`, read-only), links to preview HTML / report.md, live log tail (200 lines).

Safety rules: Dry run is the default. Live and Run review need a confirm dialog and a server-side `confirm` field
(`LIVE` / `REVIEW`); saving a live newsdesk schedule needs the same, and saving the review schedule needs `confirm: REVIEW` every time. Arguments are an argv list built only from validated enums and ints (no shell, no free text).
A job cannot be started while the same job runs. The server binds 127.0.0.1 only and rejects (403) any Host other than
127.0.0.1/localhost:8765, and any non-GET without an exact local Origin (or Referer), the per-process `X-PMST-Token` (injected into the served page) and `Content-Type: application/json`.
Tests: `python -W ignore -m unittest test_post_automation test_playlist_routes test_schedules` (offline, nothing is launched; Task Scheduler is faked).

## Scheduled jobs (Windows Task Scheduler, PC local time)

| Task | When | Does |
|---|---|---|
| PMST insights daily | 04:00 | collect (videos, analytics, peers, comment times, snapshots of Shorts < 72 h old) + apply approved proposals |
| PMST insights weekly | Mon 07:00 | weekly report + new proposals |
| PMST playlist automation | Wed + Sat 01:15 (= 12:00 NPT), changeable on the dashboard | `automation/main.py` playlist rebuild, ~2,700 units a run; runs before the 00:00 PT quota reset so it never squeezes upload batches |
| PMST News Newsdesk / PMST News Review | set on the Post Automation tab | post-automation runs (see postautomation) |
| PMST Search Console weekly | not installed yet (placeholder, Mon 08:00) | postautomation `tools/search_console_report.py`; not registered until that file and `run_search_console.bat` exist |

Every job has one card on the dashboard with the same controls. "Current" is read back from Task Scheduler on every load (state,
trigger in words, next run, last result). Save registers the trigger, enables or disables the task, reads it back and says
"Saved" only when Task Scheduler shows what was asked; otherwise it shows the mismatch in red. Run now starts the task's own action
(`Start-ScheduledTask`). The model is `schedules.py`; the job list and defaults are `automations.json`.

All tasks run without a window (`pythonw`), are registered with "start on battery / don't stop on battery" (this is a laptop) and wake the
PC from sleep; they do not run while it is shut down. `install-tasks` re-registers the insights daily and weekly tasks with their defaults.

## Data - `data/insights/` (gitignored, JSON, hand-editable)

| File | What | Edit by hand? |
|---|---|---|
| `config.json` | auto_approve, explore_rate, min_gain, max_moves_per_week, min_evidence, horizon_days, candidate `slots`, song `groups` regexes, playlist schedule | yes |
| `channels.json` | similar channels tracked (id, title, group peer/reference, why, enabled) | yes, or dashboard |
| `videos.json` | our videos: title, publishedAt / publishAt, privacy, Short?, song group, stats | no (refreshed daily) |
| `analytics.json` | our channel: daily views/subs/watch time (56 d), countries, format split, per-video | no (refreshed daily) |
| `first2.json` | first-two-days views per Short from Analytics (the backfill) | no |
| `snapshots.jsonl` | daily view snapshots of Shorts in their first 72 h | no |
| `peer_snapshots.jsonl` | peer uploads with stats | no |
| `comments.jsonl` | comment id + time + own/peer - the activity signal (no text, no author) | no |
| `proposals.json` | schedule moves: pending / approved / applied / rejected / failed | dashboard |
| `reports/<year>-W<nn>.json` | weekly reports | no |
| `jobs.log` | every job run | no |

**30-day retention is a promise in the public privacy policy** (pmstusnepal.com/privacy): raw API data
(snapshots, peer snapshots, comment times, first2) is purged after 30 days by every `collect`; analytics
are re-fetched daily. Keep it that way - add new raw data only with the same purge.

## The model

- **Score of a Short** = ln((first-48h views + 10) / (channel median + 10)), minus a leave-one-out,
  shrunk average for its song group (Baini always outdraws 9 to 5; that is the song, not the slot).
  First-48h views come from snapshots when they bracket 48 h, else Analytics day 0 + day 1.
- **Slot** = weekday + Nepal time from `config.slots` (a publish time within 90 min counts). Tuesday is not a
  candidate: its one data point was a Tihar Short.
- **Event Shorts are left out of timing** (`exclude_from_timing`: tihar, dashain, festival, news) - their
  spike is the festival or the news, not the day. They still show in the dashboard tables.
- **Prior** per slot = 0.5 · ln(comment activity in the 3 h after the slot / average 3 h), ours + 2 × peers,
  weight `prior_strength` Shorts. Posterior mean = (k·prior + Σ scores) / (k + n), sd = obs_sd / √(k + n).
- **Planner**: the scheduled Shorts in (now + min_hours_ahead, now + horizon_days] keep their order
  (the song rotation is already in it) and are re-assigned to slot occurrences, at most one per day,
  maximising Σ slot value − min_gain per move (raised until ≤ max_moves_per_week). A share
  `explore_rate` of slots is valued by a Thompson sample instead of the mean, so slots with little
  evidence get tested. A slot with fewer than `min_evidence` (2) Shorts is valued at no more than
  average unless it is the week's test - one festival Short must not move the schedule.
  Rejected proposals are never re-proposed.
- **Apply** re-checks each Short is still private, scheduled and > min_hours_ahead away, then
  `videos.update` publishAt, and updates the uploader's `result.json`.

## Rules the planner does not know - keep them when scheduling by hand

- Never two Shorts of the same song back to back; big songs (Baini, Garibi) every ~2 weeks.
- At most one Short a day; Wed / Sat / Sun 18:45 NPT is the base cadence until the data says otherwise.
- Uploads cost 1,600 quota units each (~5 per day with thumbnails + schedule); collect is ~150 units,
  the playlist rebuild ~2,000. Plan big upload batches on days the playlist job does not run.
- New API scopes or new kinds of stored data -> tell the session working on D:/pmstmigrate so the
  privacy page stays true.

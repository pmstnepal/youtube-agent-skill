"""One schedule model for every PMST Task Scheduler job (YouTube insights, playlist, post automation, reports).

Pure functions, no PowerShell and no file access: insights.py runs Task Scheduler and feeds the results in.
  clean(body)        validate a request -> {enabled, freq, times, days, every_hours}   (ValueError on bad input)
  trigger_ps(spec)   the PowerShell expression for New-ScheduledTaskTrigger(s)
  from_triggers(ts)  the spec a registered task really has, read back from its triggers
  describe(spec)     plain words: "Daily 04:00", "Wed, Sat 01:15", "Every 6 h from 07:30"
  check(spec, view)  did Task Scheduler end up with what was asked? -> (ok, reason)
"""
import re

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
SHORT = {d: d[:3] for d in DAYS}
DAY_BIT = {"Sunday": 1, "Monday": 2, "Tuesday": 4, "Wednesday": 8, "Thursday": 16, "Friday": 32, "Saturday": 64}   # CIM DaysOfWeek mask
FREQS = ("daily", "weekly", "every")
TIME = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
MAX_TIMES = 6


def clean(body):
    """Validate a schedule request. Times and days are checked against fixed patterns and lists, so they are safe
    to put on a PowerShell command line. A body with every_hours and no freq is an 'every N hours' schedule."""
    if not isinstance(body, dict):
        raise ValueError("expected a JSON object")
    freq = body.get("freq") or ("every" if body.get("every_hours") is not None else "daily")
    if freq not in FREQS:
        raise ValueError("freq must be daily, weekly or every")
    enabled = bool(body.get("enabled"))
    times = body.get("times") or []
    if not isinstance(times, list):
        raise ValueError('times must be a list like ["07:30"]')
    if freq == "every":
        n = body.get("every_hours")
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 24:
            raise ValueError("every_hours must be a whole number 1..24")
        if len(times) > 1 or any(not isinstance(t, str) or not TIME.fullmatch(t) for t in times):
            raise ValueError("for every N hours give one start time, like 07:30 (or leave it empty for 00:00)")
        return {"enabled": enabled, "freq": "every", "times": [times[0] if times else "00:00"], "days": [], "every_hours": n}
    if not 1 <= len(times) <= MAX_TIMES or any(not isinstance(t, str) or not TIME.fullmatch(t) for t in times):
        raise ValueError("times must be 1-6 values like 07:30")
    days = []
    if freq == "weekly":
        raw = body.get("days") or []
        if not isinstance(raw, list) or not raw or any(d not in DAYS for d in raw):
            raise ValueError("pick at least one day (Monday..Sunday)")
        days = [d for d in DAYS if d in raw]
    return {"enabled": enabled, "freq": freq, "times": sorted(set(times)), "days": days, "every_hours": None}


def trigger_ps(spec):
    """PowerShell expression for the trigger(s). Daily keeps the exact text the older helper produced."""
    if spec["freq"] == "every":
        return (f"(New-ScheduledTaskTrigger -Once -At '{spec['times'][0]}' -RepetitionInterval (New-TimeSpan -Hours {spec['every_hours']}) "
                f"-RepetitionDuration (New-TimeSpan -Days 3650))")
    if spec["freq"] == "weekly":
        days = ",".join(spec["days"])
        parts = [f"(New-ScheduledTaskTrigger -Weekly -DaysOfWeek {days} -At '{t}')" for t in spec["times"]]
    else:
        parts = [f"(New-ScheduledTaskTrigger -Daily -At '{t}')" for t in spec["times"]]
    return "@(" + ", ".join(parts) + ")"


def _hhmm(at):
    """'2026-12-10T04:00:00' or '...T04:00:00-05:00' (a zone offset may follow) -> '04:00', else ''."""
    m = re.search(r"T(\d{2}:\d{2})", str(at or ""))
    return m.group(1) if m else ""

def _every_hours(interval):
    """Repetition.Interval as Task Scheduler writes it (PT6H, PT24H, P1D, PT1440M) -> whole hours, or None."""
    text = str(interval or "")
    m = re.fullmatch(r"PT(\d+)H", text)
    if m:
        return int(m.group(1))
    m = re.fullmatch(r"P(\d+)D", text)
    if m:
        return 24 * int(m.group(1))
    m = re.fullmatch(r"PT(\d+)M", text)
    if m and int(m.group(1)) % 60 == 0:
        return int(m.group(1)) // 60
    return None

def from_triggers(trigs):
    """Spec (freq, times, days, every_hours) that a registered task's triggers describe. 'custom' whenever we cannot be
    sure: mixed trigger kinds, a day or week interval other than 1, or a repetition we do not model."""
    if not trigs:
        return None
    classes = {t.get("cls") for t in trigs}
    times = sorted({_hhmm(t.get("at")) for t in trigs} - {""})
    if classes == {"MSFT_TaskDailyTrigger"} and all(int(t.get("ivl") or 0) in (0, 1) for t in trigs):
        return {"freq": "daily", "times": times, "days": [], "every_hours": None}
    if classes == {"MSFT_TaskWeeklyTrigger"} and all(int(t.get("wk") or 0) in (0, 1) for t in trigs):
        mask = 0
        for t in trigs:
            mask |= int(t.get("days") or 0)
        return {"freq": "weekly", "times": times, "days": [d for d in DAYS if mask & DAY_BIT[d]], "every_hours": None}
    if classes == {"MSFT_TaskTimeTrigger"} and len(trigs) == 1:
        hours = _every_hours(trigs[0].get("every"))
        if hours is not None:
            return {"freq": "every", "times": times, "days": [], "every_hours": hours}
    return {"freq": "custom", "times": times, "days": [], "every_hours": None}


def describe(spec):
    if not spec:
        return "no trigger"
    f, t = spec["freq"], ", ".join(spec["times"])
    if f == "daily":
        return f"Daily {t}"
    if f == "weekly":
        return f"{', '.join(SHORT[d] for d in spec['days'])} {t}"
    if f == "every":
        return f"Every {spec['every_hours']} h from {spec['times'][0]}"
    return "custom trigger (change it in Task Scheduler)"


def _same(spec, got):
    if not got or got["freq"] != spec["freq"] or got["times"] != spec["times"]:
        return False
    if spec["freq"] == "weekly" and got["days"] != spec["days"]:
        return False
    if spec["freq"] == "every" and got["every_hours"] != spec["every_hours"]:
        return False
    return True


def check(spec, view, expect_enabled=None):
    """view = a read-back task view (insights.read_tasks). (True, '') when Task Scheduler matches the request.
    expect_enabled overrides spec['enabled'] (a task saved while PMST tasks are paused is expected disabled)."""
    want = spec["enabled"] if expect_enabled is None else expect_enabled
    if not view or not view.get("registered"):
        return False, "the task is not registered in Task Scheduler"
    if bool(view.get("enabled")) != want:
        return False, f"Task Scheduler shows it {'enabled' if view.get('enabled') else 'disabled'}"
    if not _same(spec, view.get("spec")):
        return False, f"Task Scheduler shows {view.get('text')}"
    return True, ""

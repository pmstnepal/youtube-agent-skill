"""Offline tests for the generic schedule model (schedules.py) and the save / read-back / run-now path in insights.py.
Task Scheduler is replaced by FakeTS: it understands only the PowerShell this code generates and never touches
the real scheduler. Nothing is written: save/load are stubbed.

Run: python -m unittest test_schedules -v   (from skills/yt-insights)
"""
import importlib.util, json, os, re, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("insights", os.path.join(HERE, "insights.py"))
ins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ins)
S = ins.schedules


class FakeTS:
    """Minimal Task Scheduler: registers triggers from the generated PowerShell, enables/disables, reads back."""

    def __init__(self, registered=(), disabled=(), ignore_enable=False):
        self.tasks = {}
        for n in registered:
            self.tasks[n] = {"state": "Disabled" if n in disabled else "Ready", "triggers": [], "next": "2026-12-11T04:00:00+05:45"}
        self.ignore_enable = ignore_enable
        self.scripts = []

    def __call__(self, script):
        self.scripts.append(script)
        if "Register-ScheduledTask" in script:
            name = re.search(r"-TaskName '([^']+)'", script).group(1)
            trig = script.split("-Trigger ", 1)[1].split(" -Settings", 1)[0]
            trigs = []
            for at in re.findall(r"-Daily -At '(\d\d:\d\d)'", trig):
                trigs.append({"cls": "MSFT_TaskDailyTrigger", "at": f"2026-12-10T{at}:00", "days": 0, "every": ""})
            for days, at in re.findall(r"-Weekly -DaysOfWeek ([A-Za-z,]+) -At '(\d\d:\d\d)'", trig):
                mask = sum(ins.schedules.DAY_BIT[d] for d in days.split(","))
                trigs.append({"cls": "MSFT_TaskWeeklyTrigger", "at": f"2026-12-10T{at}:00", "days": mask, "every": ""})
            m = re.search(r"-Once -At '(\d\d:\d\d)' -RepetitionInterval \(New-TimeSpan -Hours (\d+)\)", trig)
            if m:
                trigs.append({"cls": "MSFT_TaskTimeTrigger", "at": f"2026-12-10T{m.group(1)}:00", "days": 0, "every": f"PT{m.group(2)}H"})
            prev = self.tasks.get(name, {})
            self.tasks[name] = {"state": prev.get("state", "Ready"), "triggers": trigs, "next": "2026-12-11T04:00:00+05:45"}
            return ""
        if "Enable-ScheduledTask" in script or "Disable-ScheduledTask" in script:
            name = re.search(r"-TaskName '([^']+)'", script).group(1)
            if name in self.tasks and not (self.ignore_enable and "Enable-" in script):
                self.tasks[name]["state"] = "Disabled" if "Disable-" in script else "Ready"
            return ""
        if "Start-ScheduledTask" in script:
            if self.tasks.get(re.search(r"-TaskName '([^']+)'", script).group(1)) is None:
                raise RuntimeError("No MSFT_ScheduledTask objects found")
            return ""
        if "Get-ScheduledTask" in script:
            names = re.findall(r"'([^']+)'", script.split("@(", 1)[1].split(")", 1)[0])
            rows = []
            for n in names:
                t = self.tasks.get(n)
                if not t:
                    rows.append({"name": n, "registered": False})
                    continue
                rows.append({"name": n, "registered": True, "state": t["state"], "next": t["next"], "last": None,
                             "result": 267011, "triggers": t["triggers"]})
            return json.dumps(rows)
        raise AssertionError("unexpected PowerShell: " + script[:120])


def patched(fake):
    return [mock.patch.object(ins, "ps", fake), mock.patch.object(ins, "save", lambda *a: None),
            mock.patch.object(ins, "load", lambda name, default=None: {}), mock.patch.object(ins, "log", lambda m: None)]


def run_patches(ps_list):
    for p in ps_list:
        p.start()
    return ps_list


def stop_patches(ps_list):
    for p in ps_list:
        p.stop()


class CleanTests(unittest.TestCase):
    def test_daily_weekly_every(self):
        self.assertEqual(S.clean({"enabled": True, "freq": "daily", "times": ["13:30", "07:30", "07:30"]}),
                         {"enabled": True, "freq": "daily", "times": ["07:30", "13:30"], "days": [], "every_hours": None})
        w = S.clean({"freq": "weekly", "days": ["Saturday", "Wednesday"], "times": ["01:15"]})
        self.assertEqual((w["freq"], w["days"], w["enabled"]), ("weekly", ["Wednesday", "Saturday"], False))
        e = S.clean({"enabled": True, "every_hours": 6, "times": ["07:30"]})
        self.assertEqual((e["freq"], e["times"], e["every_hours"]), ("every", ["07:30"], 6))

    def test_bad_input_is_refused(self):
        bad = [
            {"freq": "monthly", "times": ["07:00"]},
            {"times": ["7:00"]},
            {"times": ["07:00'; calc"]},
            {"times": "07:00"},
            {"times": []},
            {"freq": "weekly", "times": ["07:00"], "days": []},
            {"freq": "weekly", "times": ["07:00"], "days": ["Funday"]},
            {"every_hours": "6"},
            {"every_hours": True},
            {"every_hours": 25},
            {"every_hours": 6, "times": ["07:00", "08:00"]},
            "not a dict",
        ]
        for b in bad:
            with self.subTest(b=b), self.assertRaises(ValueError):
                S.clean(b)


class TriggerTests(unittest.TestCase):
    def test_trigger_text(self):
        self.assertEqual(S.trigger_ps({"freq": "daily", "times": ["04:00"], "days": [], "every_hours": None}),
                         "@((New-ScheduledTaskTrigger -Daily -At '04:00'))")
        self.assertEqual(S.trigger_ps({"freq": "weekly", "times": ["01:15"], "days": ["Wednesday", "Saturday"], "every_hours": None}),
                         "@((New-ScheduledTaskTrigger -Weekly -DaysOfWeek Wednesday,Saturday -At '01:15'))")
        self.assertIn("-RepetitionInterval (New-TimeSpan -Hours 6)", S.trigger_ps({"freq": "every", "times": ["07:30"], "days": [], "every_hours": 6}))

    def test_read_back_matches_what_was_written(self):
        for body in ({"freq": "daily", "times": ["04:00"]},
                     {"freq": "weekly", "days": ["Wednesday", "Saturday"], "times": ["01:15"]},
                     {"freq": "every", "every_hours": 6, "times": ["07:30"]}):
            spec = S.clean(body)
            fake = FakeTS()
            ps_list = run_patches(patched(fake))
            try:
                ins.register("daily", S.trigger_ps(spec))
            finally:
                stop_patches(ps_list)
            got = S.from_triggers(fake.tasks["PMST insights daily"]["triggers"])
            self.assertEqual(got, {"freq": spec["freq"], "times": spec["times"], "days": spec["days"], "every_hours": spec["every_hours"]})

    def test_describe_plain_words(self):
        self.assertEqual(S.describe({"freq": "daily", "times": ["04:00"], "days": [], "every_hours": None}), "Daily 04:00")
        self.assertEqual(S.describe({"freq": "weekly", "times": ["01:15"], "days": ["Wednesday", "Saturday"], "every_hours": None}), "Wed, Sat 01:15")
        self.assertEqual(S.describe({"freq": "every", "times": ["07:30"], "days": [], "every_hours": 6}), "Every 6 h from 07:30")
        self.assertEqual(S.describe(None), "no trigger")

    def test_custom_triggers_are_not_guessed(self):
        mixed = [{"cls": "MSFT_TaskDailyTrigger", "at": "2026-12-10T04:00:00"}, {"cls": "MSFT_TaskWeeklyTrigger", "at": "2026-12-10T04:00:00", "days": 2}]
        self.assertEqual(S.from_triggers(mixed)["freq"], "custom")
        self.assertIsNone(S.from_triggers([]))


class CheckTests(unittest.TestCase):
    def view(self, **kw):
        base = {"registered": True, "enabled": True, "text": "Daily 04:00",
                "spec": {"freq": "daily", "times": ["04:00"], "days": [], "every_hours": None}}
        base.update(kw)
        return base

    def test_match_and_mismatches(self):
        spec = S.clean({"enabled": True, "freq": "daily", "times": ["04:00"]})
        self.assertEqual(S.check(spec, self.view()), (True, ""))
        ok, why = S.check(spec, self.view(enabled=False))
        self.assertFalse(ok); self.assertIn("disabled", why)
        ok, why = S.check(S.clean({"enabled": True, "freq": "daily", "times": ["05:00"]}), self.view())
        self.assertFalse(ok); self.assertIn("Daily 04:00", why)
        ok, why = S.check(spec, {"registered": False})
        self.assertFalse(ok); self.assertIn("not registered", why)


class ApplyTests(unittest.TestCase):
    def setUp(self):
        # test_post_automation replaces the postauto hooks and never restores them: point them back at this module
        ins.postauto.configure(ps=lambda s: ins.ps(s), register=lambda *a, **k: ins.register(*a, **k),
                               load=lambda *a: ins.load(*a), save=lambda *a: ins.save(*a), log=lambda m: ins.log(m))

    def test_save_is_read_back_and_confirmed(self):
        fake = FakeTS(registered=["PMST insights weekly"])
        ps_list = run_patches(patched(fake))
        try:
            r = ins.apply_schedule("weekly", {"enabled": True, "freq": "weekly", "days": ["Monday"], "times": ["07:00"]})
        finally:
            stop_patches(ps_list)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["after"]["text"], "Mon 07:00")
        self.assertEqual(r["before"]["text"], "no trigger")     # registered, but with no triggers yet

    def test_disabled_save_keeps_trigger_and_reports_disabled(self):
        fake = FakeTS(registered=["PMST playlist automation"])
        ps_list = run_patches(patched(fake))
        try:
            r = ins.apply_schedule("playlist", {"enabled": False, "freq": "weekly", "days": ["Wednesday", "Saturday"], "times": ["01:15"]})
        finally:
            stop_patches(ps_list)
        self.assertTrue(r["ok"])
        self.assertFalse(r["after"]["enabled"])
        self.assertEqual(r["after"]["text"], "Wed, Sat 01:15")

    def test_enable_that_does_not_stick_is_reported_not_saved(self):
        fake = FakeTS(registered=["PMST insights daily"], disabled=["PMST insights daily"], ignore_enable=True)
        saved = []
        ps_list = run_patches([mock.patch.object(ins, "ps", fake), mock.patch.object(ins, "save", lambda name, obj: saved.append(name)),
                               mock.patch.object(ins, "load", lambda name, default=None: {}), mock.patch.object(ins, "log", lambda m: None)])
        try:
            r = ins.apply_schedule("daily", {"enabled": True, "freq": "daily", "times": ["04:00"]})
        finally:
            stop_patches(ps_list)
        self.assertFalse(r["ok"])
        self.assertIn("disabled", r["reason"])
        self.assertEqual(saved, [])

    def test_not_installed_job_is_never_registered(self):
        fake = FakeTS()
        ps_list = run_patches(patched(fake))
        try:
            with self.assertRaises(ValueError) as cm:
                ins.apply_schedule("search-console", {"enabled": True, "freq": "weekly", "days": ["Monday"], "times": ["08:00"]})
            self.assertIn("not installed yet", str(cm.exception))
            with self.assertRaises(ValueError):
                ins.run_now("search-console")
        finally:
            stop_patches(ps_list)
        self.assertFalse(any("Register-ScheduledTask" in s or "Start-ScheduledTask" in s for s in fake.scripts))

    def test_run_now_needs_a_registered_task(self):
        fake = FakeTS()
        ps_list = run_patches(patched(fake))
        try:
            with self.assertRaises(ValueError):
                ins.run_now("daily")
            fake.tasks["PMST insights daily"] = {"state": "Ready", "triggers": [], "next": None}
            r = ins.run_now("daily")
        finally:
            stop_patches(ps_list)
        self.assertTrue(r["ok"])
        self.assertTrue(any("Start-ScheduledTask -TaskName 'PMST insights daily'" in s for s in fake.scripts))

    def test_unknown_and_bad_bodies_raise_before_touching_the_scheduler(self):
        fake = FakeTS()
        ps_list = run_patches(patched(fake))
        try:
            with self.assertRaises(ValueError):
                ins.apply_schedule("nope", {})
            with self.assertRaises(ValueError):
                ins.apply_schedule("daily", {"freq": "daily", "times": ["4:00"]})
        finally:
            stop_patches(ps_list)
        self.assertEqual(fake.scripts, [])

    def test_news_job_goes_through_the_same_read_back(self):
        fake = FakeTS()
        ps_list = run_patches(patched(fake))
        try:
            r = ins.apply_schedule("news-newsdesk", {"enabled": True, "freq": "daily", "times": ["07:30"],
                                                     "params": {"counts": {"sports": 1}, "mode": "dry"}})
        finally:
            stop_patches(ps_list)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["after"]["text"], "Daily 07:30")
        self.assertTrue(any("Register-ScheduledTask -TaskName 'PMST News Newsdesk'" in s for s in fake.scripts))


class ViewTests(unittest.TestCase):
    def test_unregistered_jobs_show_defaults_and_missing_files(self):
        with mock.patch.object(ins, "config", lambda: {}), mock.patch.object(ins.postauto, "saved_settings", lambda j: {"params": {}}):
            views = {v["job"]: v for v in ins.sched_list({})}
        self.assertEqual(set(views), set(ins.REGISTRY))
        self.assertEqual(views["daily"]["form"]["times"], ["04:00"])
        self.assertFalse(views["search-console"]["installed"])
        self.assertIn("tools/search_console_report.py", views["search-console"]["missing"])
        self.assertFalse(views["search-console"]["registered"])
        self.assertEqual(views["daily"]["text"], "not registered")

    def test_unreadable_task_scheduler_is_shown_not_raised(self):
        with mock.patch.object(ins, "config", lambda: {}), mock.patch.object(ins.postauto, "saved_settings", lambda j: {"params": {}}):
            views = ins.sched_list({"error": "powershell missing"})
        self.assertTrue(all(v["text"].startswith("unknown") for v in views if v["job"] == "daily"))

    def test_task_info_survives_powershell_failure(self):
        with mock.patch.object(ins, "ps", mock.Mock(side_effect=RuntimeError("boom"))):
            self.assertEqual(ins.task_info(), {"error": "boom"})


if __name__ == "__main__":
    unittest.main()

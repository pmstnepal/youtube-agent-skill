"""Offline tests for the generic schedule model (schedules.py) and the save / read-back / run-now / pause / legacy paths
in insights.py. Task Scheduler is replaced by FakeTS (it understands only the PowerShell this code generates). Config is
an in-memory store. Every test runs in Isolated: postauto hooks are restored afterwards, and any call to the real
PowerShell runner or a real config.json write fails the test.

Run: python -m unittest test_schedules -v   (from skills/yt-insights)
"""
import copy, importlib.util, json, os, re, subprocess, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("insights", os.path.join(HERE, "insights.py"))
ins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ins)
S = ins.schedules
PA = ins.postauto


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
                trigs.append({"cls": "MSFT_TaskDailyTrigger", "at": f"2026-12-10T{at}:00", "days": 0, "every": "", "ivl": 1, "wk": 0})
            for days, at in re.findall(r"-Weekly -DaysOfWeek ([A-Za-z,]+) -At '(\d\d:\d\d)'", trig):
                mask = sum(S.DAY_BIT[d] for d in days.split(","))
                trigs.append({"cls": "MSFT_TaskWeeklyTrigger", "at": f"2026-12-10T{at}:00", "days": mask, "every": "", "ivl": 0, "wk": 1})
            m = re.search(r"-Once -At '(\d\d:\d\d)' -RepetitionInterval \(New-TimeSpan -Hours (\d+)\)", trig)
            if m:
                trigs.append({"cls": "MSFT_TaskTimeTrigger", "at": f"2026-12-10T{m.group(1)}:00", "days": 0, "every": f"PT{m.group(2)}H", "ivl": 0, "wk": 0})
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


class Isolated(unittest.TestCase):
    """Every test: hooks restored on exit, config in memory, PowerShell only through the FakeTS the test installs."""

    def setUp(self):
        saved_hooks = dict(PA._hooks)
        self.addCleanup(lambda: (PA._hooks.clear(), PA._hooks.update(saved_hooks)))
        self.store = {}
        self.writes = []
        self.patch(subprocess, "run", mock.Mock(side_effect=AssertionError("real subprocess (PowerShell) call in a test")))
        self.patch(ins, "ps", mock.Mock(side_effect=AssertionError("ps used without a FakeTS in this test")))
        self.patch(ins, "load", lambda name, default=None: copy.deepcopy(self.store[name]) if name in self.store else default)
        self.patch(ins, "save", self._save)
        self.patch(ins, "log", lambda m: None)
        # test_post_automation replaces the postauto hooks: point them at this module's functions for every test
        PA.configure(ps=lambda s: ins.ps(s), register=lambda *a, **k: ins.register(*a, **k),
                     load=lambda *a: ins.load(*a), save=lambda *a: ins.save(*a), log=lambda m: ins.log(m))

    def _save(self, name, obj):
        self.writes.append(name)
        self.store[name] = copy.deepcopy(obj)

    def patch(self, target, attr, value):
        p = mock.patch.object(target, attr, value)
        p.start()
        self.addCleanup(p.stop)

    def use(self, fake):
        self.patch(ins, "ps", fake)
        return fake


class CleanTests(unittest.TestCase):
    def test_daily_weekly_every(self):
        self.assertEqual(S.clean({"enabled": True, "freq": "daily", "times": ["13:30", "07:30", "07:30"]}),
                         {"enabled": True, "freq": "daily", "times": ["07:30", "13:30"], "days": [], "every_hours": None})
        w = S.clean({"freq": "weekly", "days": ["Saturday", "Wednesday"], "times": ["01:15"]})
        self.assertEqual((w["freq"], w["days"], w["enabled"]), ("weekly", ["Wednesday", "Saturday"], False))
        e = S.clean({"enabled": True, "every_hours": 6, "times": ["07:30"]})
        self.assertEqual((e["freq"], e["times"], e["every_hours"]), ("every", ["07:30"], 6))
        self.assertEqual(S.clean({"enabled": True, "every_hours": 24})["every_hours"], 24)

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


class TriggerTests(Isolated):
    def test_trigger_text(self):
        self.assertEqual(S.trigger_ps({"freq": "daily", "times": ["04:00"], "days": [], "every_hours": None}),
                         "@((New-ScheduledTaskTrigger -Daily -At '04:00'))")
        self.assertEqual(S.trigger_ps({"freq": "weekly", "times": ["01:15"], "days": ["Wednesday", "Saturday"], "every_hours": None}),
                         "@((New-ScheduledTaskTrigger -Weekly -DaysOfWeek Wednesday,Saturday -At '01:15'))")
        self.assertIn("-RepetitionInterval (New-TimeSpan -Hours 6)", S.trigger_ps({"freq": "every", "times": ["07:30"], "days": [], "every_hours": 6}))

    def test_read_back_matches_what_was_written(self):
        for body in ({"freq": "daily", "times": ["04:00"]},
                     {"freq": "weekly", "days": ["Wednesday", "Saturday"], "times": ["01:15"]},
                     {"freq": "every", "every_hours": 6, "times": ["07:30"]},
                     {"freq": "every", "every_hours": 24, "times": ["00:00"]}):
            spec = S.clean(body)
            fake = self.use(FakeTS())
            ins.register("daily", S.trigger_ps(spec))
            got = S.from_triggers(fake.tasks["PMST insights daily"]["triggers"])
            self.assertEqual(got, {"freq": spec["freq"], "times": spec["times"], "days": spec["days"], "every_hours": spec["every_hours"]})

    def test_describe_plain_words(self):
        self.assertEqual(S.describe({"freq": "daily", "times": ["04:00"], "days": [], "every_hours": None}), "Daily 04:00")
        self.assertEqual(S.describe({"freq": "weekly", "times": ["01:15"], "days": ["Wednesday", "Saturday"], "every_hours": None}), "Wed, Sat 01:15")
        self.assertEqual(S.describe({"freq": "every", "times": ["07:30"], "days": [], "every_hours": 6}), "Every 6 h from 07:30")
        self.assertEqual(S.describe({"freq": "every", "times": ["00:00"], "days": [], "every_hours": 24}), "Every 24 h from 00:00")
        self.assertEqual(S.describe(None), "no trigger")


class FromTriggersTests(unittest.TestCase):
    def test_every_24_hours_in_every_spelling_is_every_not_custom(self):
        for rep in ("PT24H", "P1D", "PT1440M"):
            t = [{"cls": "MSFT_TaskTimeTrigger", "at": "2026-12-10T00:00:00", "every": rep}]
            self.assertEqual(S.from_triggers(t), {"freq": "every", "times": ["00:00"], "days": [], "every_hours": 24}, rep)

    def test_unmodelled_repetitions_are_custom(self):
        for rep in ("PT90M", "PT0S", ""):
            t = [{"cls": "MSFT_TaskTimeTrigger", "at": "2026-12-10T00:00:00", "every": rep}]
            self.assertEqual(S.from_triggers(t)["freq"], "custom", rep)

    def test_longer_intervals_read_true_and_never_match_a_saved_spec(self):
        t = [{"cls": "MSFT_TaskTimeTrigger", "at": "2026-12-10T00:00:00", "every": "P2D"}]
        got = S.from_triggers(t)
        self.assertEqual((got["freq"], got["every_hours"]), ("every", 48))
        self.assertFalse(S._same(S.clean({"freq": "every", "every_hours": 24, "times": ["00:00"]}), got))

    def test_day_or_week_interval_other_than_one_is_custom(self):
        self.assertEqual(S.from_triggers([{"cls": "MSFT_TaskDailyTrigger", "at": "2026-12-10T04:00:00", "ivl": 2}])["freq"], "custom")
        self.assertEqual(S.from_triggers([{"cls": "MSFT_TaskWeeklyTrigger", "at": "2026-12-10T04:00:00", "days": 2, "wk": 2}])["freq"], "custom")
        self.assertEqual(S.from_triggers([{"cls": "MSFT_TaskDailyTrigger", "at": "2026-12-10T04:00:00", "ivl": 1}])["freq"], "daily")

    def test_start_boundary_with_zone_offset(self):
        t = [{"cls": "MSFT_TaskDailyTrigger", "at": "2026-12-10T04:00:00-05:00", "ivl": 1}]
        self.assertEqual(S.from_triggers(t)["times"], ["04:00"])
        t = [{"cls": "MSFT_TaskTimeTrigger", "at": "2026-12-10T07:30:00+05:45", "every": "PT6H"}]
        self.assertEqual(S.from_triggers(t), {"freq": "every", "times": ["07:30"], "days": [], "every_hours": 6})

    def test_mixed_and_empty(self):
        mixed = [{"cls": "MSFT_TaskDailyTrigger", "at": "2026-12-10T04:00:00", "ivl": 1},
                 {"cls": "MSFT_TaskWeeklyTrigger", "at": "2026-12-10T04:00:00", "days": 2, "wk": 1}]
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

    def test_custom_trigger_is_never_green(self):
        spec = S.clean({"enabled": True, "freq": "daily", "times": ["04:00"]})
        ok, _ = S.check(spec, self.view(spec={"freq": "custom", "times": ["04:00"], "days": [], "every_hours": None}))
        self.assertFalse(ok)

    def test_expect_enabled_overrides_for_paused_saves(self):
        spec = S.clean({"enabled": True, "freq": "daily", "times": ["04:00"]})
        self.assertEqual(S.check(spec, self.view(enabled=False), expect_enabled=False), (True, ""))
        self.assertFalse(S.check(spec, self.view(enabled=False))[0])


class ApplyTests(Isolated):
    def test_save_is_read_back_and_confirmed(self):
        self.use(FakeTS(registered=["PMST insights weekly"]))
        r = ins.apply_schedule("weekly", {"enabled": True, "freq": "weekly", "days": ["Monday"], "times": ["07:00"]})
        self.assertTrue(r["ok"], r)
        self.assertFalse(r["paused"])
        self.assertEqual(r["after"]["text"], "Mon 07:00")
        self.assertEqual(r["before"]["text"], "no trigger")
        self.assertIn("weekly", self.store["config.json"]["schedules"])

    def test_disabled_save_keeps_trigger_and_reports_disabled(self):
        self.use(FakeTS(registered=["PMST playlist automation"]))
        r = ins.apply_schedule("playlist", {"enabled": False, "freq": "weekly", "days": ["Wednesday", "Saturday"], "times": ["01:15"]})
        self.assertTrue(r["ok"])
        self.assertFalse(r["after"]["enabled"])
        self.assertEqual(r["after"]["text"], "Wed, Sat 01:15")

    def test_enable_that_does_not_stick_is_reported_not_saved(self):
        self.use(FakeTS(registered=["PMST insights daily"], disabled=["PMST insights daily"], ignore_enable=True))
        r = ins.apply_schedule("daily", {"enabled": True, "freq": "daily", "times": ["04:00"]})
        self.assertFalse(r["ok"])
        self.assertIn("disabled", r["reason"])
        self.assertNotIn("config.json", self.writes)

    def test_not_installed_job_is_never_registered(self):
        fake = self.use(FakeTS())
        with self.assertRaises(ValueError) as cm:
            ins.apply_schedule("search-console", {"enabled": True, "freq": "weekly", "days": ["Monday"], "times": ["08:00"]})
        self.assertIn("not installed yet", str(cm.exception))
        with self.assertRaises(ValueError):
            ins.run_now("search-console")
        self.assertFalse(any("Register-ScheduledTask" in s or "Start-ScheduledTask" in s for s in fake.scripts))

    def test_run_now_needs_a_registered_and_enabled_task(self):
        fake = self.use(FakeTS())
        with self.assertRaises(ValueError) as cm:
            ins.run_now("daily")
        self.assertIn("not registered", str(cm.exception))
        fake.tasks["PMST insights daily"] = {"state": "Disabled", "triggers": [], "next": None}
        with self.assertRaises(ValueError) as cm:
            ins.run_now("daily")
        self.assertEqual(str(cm.exception), "The task is disabled. Enable it first, or use the direct run button.")
        self.assertFalse(any("Start-ScheduledTask" in s for s in fake.scripts))
        fake.tasks["PMST insights daily"]["state"] = "Ready"
        self.assertTrue(ins.run_now("daily")["ok"])
        self.assertTrue(any("Start-ScheduledTask -TaskName 'PMST insights daily'" in s for s in fake.scripts))

    def test_unknown_and_bad_bodies_raise_before_touching_the_scheduler(self):
        fake = self.use(FakeTS())
        with self.assertRaises(ValueError):
            ins.apply_schedule("nope", {})
        with self.assertRaises(ValueError):
            ins.apply_schedule("daily", {"freq": "daily", "times": ["4:00"]})
        self.assertEqual(fake.scripts, [])

    def test_news_job_goes_through_the_same_read_back(self):
        self.use(FakeTS())
        r = ins.apply_schedule("news-newsdesk", {"enabled": True, "freq": "daily", "times": ["07:30"],
                                                 "params": {"counts": {"sports": 1}, "mode": "dry"}})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["after"]["text"], "Daily 07:30")

    def test_news_bad_params_register_nothing_and_assign_no_action(self):
        fake = self.use(FakeTS())
        tasks = dict(ins.TASKS)
        before = dict(tasks)
        with self.assertRaises(ValueError):
            PA.save_schedule(ins.REGISTRY, tasks, "news-newsdesk",
                             {"enabled": True, "times": ["07:30"], "params": {"counts": {"sports": 1}, "mode": "live"}})
        self.assertEqual(tasks, before)
        self.assertEqual(fake.scripts, [])


class PauseTests(Isolated):
    PAUSED = {"paused_tasks": ["PMST insights daily"]}

    def test_save_while_paused_registers_but_stays_disabled_and_paused(self):
        self.store["config.json"] = copy.deepcopy(self.PAUSED)
        fake = self.use(FakeTS(registered=["PMST insights daily"]))
        r = ins.apply_schedule("daily", {"enabled": True, "freq": "daily", "times": ["05:30"]})
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["paused"])
        self.assertFalse(r["after"]["enabled"])
        self.assertEqual(r["after"]["text"], "Daily 05:30")
        self.assertTrue(any("Register-ScheduledTask" in s for s in fake.scripts))
        self.assertIn("PMST insights daily", self.store["config.json"]["paused_tasks"])
        raw = {"registered": True, "name": "PMST insights daily", "state": "Disabled",
               "triggers": fake.tasks["PMST insights daily"]["triggers"]}
        card = ins.schedule_view("daily", ins._view(raw))
        self.assertTrue(card["paused"])
        self.assertTrue(card["form"]["enabled"])                # the owner's intent is kept on the form

    def test_disabling_while_paused_forgets_the_task(self):
        self.store["config.json"] = copy.deepcopy(self.PAUSED)
        self.use(FakeTS(registered=["PMST insights daily"]))
        r = ins.apply_schedule("daily", {"enabled": False, "freq": "daily", "times": ["04:00"]})
        self.assertTrue(r["ok"])
        self.assertFalse(r["paused"])
        self.assertEqual(self.store["config.json"]["paused_tasks"], [])

    def test_resume_enables_only_what_is_still_paused(self):
        self.store["config.json"] = {"paused_tasks": ["PMST insights daily", "PMST playlist automation"]}
        fake = self.use(FakeTS(registered=["PMST insights daily", "PMST playlist automation"]))
        ins.apply_schedule("daily", {"enabled": False, "freq": "daily", "times": ["04:00"]})     # owner disables it while paused
        PA.pause_all(["PMST insights daily", "PMST playlist automation"], False)                 # Resume
        self.assertEqual(fake.tasks["PMST playlist automation"]["state"], "Ready")
        self.assertEqual(fake.tasks["PMST insights daily"]["state"], "Disabled")
        self.assertEqual(self.store["config.json"]["paused_tasks"], [])

    def test_set_task_enabled_writes_config_only_when_the_pause_list_changes(self):
        self.use(FakeTS(registered=["PMST insights daily"]))
        PA.set_task_enabled("PMST insights daily", True)
        self.assertEqual(self.writes, [])


class LegacyTests(Isolated):
    def test_playlist_disable_only_disables(self):
        fake = self.use(FakeTS(registered=["PMST playlist automation"]))
        r = ins.legacy_schedule("playlist", {"enabled": False})
        self.assertTrue(r["ok"])
        self.assertEqual(r["saved"], {"enabled": False})
        self.assertFalse(any("Register-ScheduledTask" in s for s in fake.scripts))
        self.assertEqual(fake.tasks["PMST playlist automation"]["state"], "Disabled")

    def test_playlist_enable_defaults_to_weekly_wed_sat_0115(self):
        self.use(FakeTS(registered=["PMST playlist automation"]))
        r = ins.legacy_schedule("playlist", {"enabled": True})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["after"]["text"], "Wed, Sat 01:15")
        self.assertEqual(r["saved"]["freq"], "weekly")
        self.assertEqual(r["saved"]["days"], ["Wednesday", "Saturday"])
        self.assertEqual(r["saved"]["times"], ["01:15"])
        self.assertTrue(r["saved"]["enabled"])

    def test_playlist_legacy_at_and_daily(self):
        self.use(FakeTS(registered=["PMST playlist automation"]))
        r = ins.legacy_schedule("playlist", {"enabled": True, "freq": "daily", "at": "07:00"})
        self.assertEqual(r["after"]["text"], "Daily 07:00")
        self.assertEqual(r["saved"]["times"], ["07:00"])

    def test_playlist_legacy_bad_time_raises(self):
        self.use(FakeTS(registered=["PMST playlist automation"]))
        with self.assertRaises(ValueError):
            ins.legacy_schedule("playlist", {"enabled": True, "at": "25:00"})

    def test_news_legacy_disable_only(self):
        fake = self.use(FakeTS(registered=["PMST News Newsdesk"]))
        r = ins.legacy_schedule("news-newsdesk", {"enabled": False})
        self.assertEqual(r["saved"], {"enabled": False})
        self.assertFalse(any("Register-ScheduledTask" in s for s in fake.scripts))

    def test_legacy_enable_while_paused_stays_disabled(self):
        self.store["config.json"] = {"paused_tasks": ["PMST playlist automation"]}
        self.use(FakeTS(registered=["PMST playlist automation"]))
        r = ins.legacy_schedule("playlist", {"enabled": True})
        self.assertTrue(r["paused"])
        self.assertFalse(r["after"]["enabled"])


class ViewTests(Isolated):
    def test_unregistered_jobs_show_defaults_and_missing_files(self):
        views = {v["job"]: v for v in ins.sched_list({})}
        self.assertEqual(set(views), set(ins.REGISTRY))
        self.assertEqual(views["daily"]["form"]["times"], ["04:00"])
        self.assertFalse(views["search-console"]["installed"])
        self.assertIn("tools/search_console_report.py", views["search-console"]["missing"])
        self.assertFalse(views["search-console"]["registered"])
        self.assertEqual(views["daily"]["text"], "not registered")

    def test_unreadable_task_scheduler_is_shown_not_raised(self):
        views = ins.sched_list({"error": "powershell missing"})
        self.assertTrue([v for v in views if v["job"] == "daily"][0]["text"].startswith("unknown"))

    def test_task_info_survives_powershell_failure(self):
        self.patch(ins, "ps", mock.Mock(side_effect=RuntimeError("boom")))
        self.assertEqual(ins.task_info(), {"error": "boom"})


if __name__ == "__main__":
    unittest.main()

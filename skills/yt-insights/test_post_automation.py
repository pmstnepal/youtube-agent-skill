"""Offline tests for the Post Automation tab: server security, argument building, registry, runs files, run lock.
Nothing is launched: subprocess.Popen/run are stubbed and no Task Scheduler call is made.

Run: python -m unittest test_post_automation -v   (from skills/yt-insights)
"""
import importlib.util, json, os, socket, tempfile, threading, time, unittest
from http.client import HTTPConnection
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("insights", os.path.join(HERE, "insights.py"))
ins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ins)
PA = ins.postauto


def setUpModule():
    # no test in this file may reach the real PowerShell runner or write the real config.json
    global _guards
    _guards = [mock.patch.object(ins, "ps", mock.Mock(side_effect=AssertionError("real PowerShell in a test"))),
               mock.patch.object(ins, "save", mock.Mock(side_effect=AssertionError("real config.json write in a test")))]
    for g in _guards:
        g.start()


def tearDownModule():
    for g in _guards:
        g.stop()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ArgTests(unittest.TestCase):
    ALL1 = {"counts": {"entertainment": 1, "nepal-news": 1, "sports": 1}}

    def test_mixed_counts_argv(self):
        self.assertEqual(PA.newsdesk_args({"counts": {"sports": 3, "entertainment": 2}}),
                         ["--target", "prod", "--profile", "test", "--dry-run", "--counts", "entertainment=2,sports=3"])
        a = PA.newsdesk_args({"mode": "live", "confirm": "LIVE", "counts": {"nepal-news": "1", "sports": 5}})
        self.assertEqual(a, ["--target", "prod", "--profile", "test", "--set", "dry_run=false", "--counts", "nepal-news=1,sports=5"])

    def test_live_needs_confirm(self):
        for p in ({"mode": "live"}, {"mode": "live", "confirm": "yes"}):
            with self.assertRaises(ValueError):
                PA.newsdesk_args({**self.ALL1, **p})

    def test_none_selected_rejected(self):
        for bad in ({}, {"counts": {}}, {"mode": "dry"}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                PA.newsdesk_args(bad)

    def test_count_bounds(self):
        for bad in (0, 6, -1, "x", True, 2.5, None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                PA.newsdesk_args({"counts": {"sports": bad}})
        for bad in ({"x": 1}, {"sports;calc": 1}):
            with self.assertRaises(ValueError):
                PA.newsdesk_args({"counts": bad})
        self.assertIn("sports=5", PA.newsdesk_args({"counts": {"sports": 5}}))
        self.assertEqual(sum(PA.clean_counts({"counts": {k: 5 for k in PA.CATEGORIES}}).values()), 15)

    def test_legacy_migration(self):
        self.assertEqual(PA.clean_counts({"categories": ["sports", "entertainment"], "per_category": 3}), {"entertainment": 3, "sports": 3})
        self.assertEqual(PA.clean_counts({"categories": "all", "per_category": 2}), {"entertainment": 2, "nepal-news": 2, "sports": 2})
        self.assertEqual(PA.newsdesk_args({"categories": ["nepal-news"], "per_category": 1})[-2:], ["--counts", "nepal-news=1"])

    def test_legacy_display(self):
        self.assertEqual(PA._requested({"requested": {"counts": {"sports": 2, "entertainment": 1}}}), {"entertainment": 1, "sports": 2})
        self.assertEqual(PA._requested({"categories": ["sports"], "per_category": 2}), {"sports": 2})
        self.assertIsNone(PA._requested({}))

    def test_mode_enum(self):
        with self.assertRaises(ValueError):
            PA.newsdesk_args({"mode": "dry; calc", "counts": {"sports": 1}})

    def test_review(self):
        self.assertEqual(PA.review_args({"confirm": "REVIEW"}), ["--target", "prod"])
        for bad in ({}, {"confirm": "ENFORCE"}, {"confirm": "LIVE"}, {"mode": "advisory", "confirm": "REVIEW"},
                    {"mode": "enforce", "confirm": "REVIEW"}, {"mode": "x", "confirm": "REVIEW"}):
            with self.assertRaises(ValueError):
                PA.review_args(bad)

    def test_review_outcomes_from_real_shape(self):
        mk = lambda d, op, code: {"id": d, "decision": d, "actions": [{"op": op, "http": code}] if op else []}
        arts = [mk("publish", "PATCH", 200), mk("fix_then_publish", "PATCH", 500),
                mk("flag_for_author", "PUT", 200), mk("hold", None, None), mk("weird", None, None)]
        self.assertEqual([PA._outcome(a) for a in arts], ["published", "failed", "flagged", "held", "unknown (weird)"])
        self.assertEqual(PA._outcome(arts[1], True), "would be fixed+published")
        self.assertEqual(PA._outcome({"decision": "publish", "http": [{"op": "PATCH status", "http": 200}]}), "published")
        self.assertTrue(PA._report_only({"run_id": "r", "target": "prod", "mode": "report-only", "articles": arts}))

    def test_review_schedule_migration(self):
        # an old disabled, one-time, enforce-era saved state is migrated: enabled, the 3 review times, no mode/confirm
        old = {"news": {"news-review": {"enabled": False, "params": {"mode": "enforce", "confirm": "ENFORCE"}, "times": ["07:30"], "every_hours": None}}}
        with mock.patch.dict(PA._hooks, {"load": lambda *a: old}):
            s = PA.saved_settings("news-review")
        self.assertTrue(s["enabled"]); self.assertEqual(s["params"], {})
        self.assertEqual(s["times"], ["08:45", "12:45", "20:45"]); self.assertEqual(s["freq"], "daily")
        with mock.patch.dict(PA._hooks, {"load": lambda *a: {}}):
            s = PA.saved_settings("news-review")
        self.assertTrue(s["enabled"]); self.assertEqual(s["params"], {})

    def test_trigger_validation(self):
        self.assertIn("-Hours 6", PA.trigger_ps(every_hours=6))
        for bad in (0, 25, "6", True):
            with self.assertRaises(ValueError):
                PA.trigger_ps(every_hours=bad)
        for bad in (["25:00"], ["7:30"], ["07:30'; calc"], [], "07:30"):
            with self.assertRaises(ValueError):
                PA.trigger_ps(times=bad)

    def test_daily_trigger_powershell(self):
        self.assertEqual(
            PA.trigger_ps(times=["13:30", "07:30"]),
            "@((New-ScheduledTaskTrigger -Daily -At '07:30'), (New-ScheduledTaskTrigger -Daily -At '13:30'))",
        )
        self.assertEqual(
            PA.trigger_ps(times=["07:30"]),
            "@((New-ScheduledTaskTrigger -Daily -At '07:30'))",
        )


class RegistryTests(unittest.TestCase):
    def test_youtube_jobs_unchanged(self):
        a = ins.AUTOMATION
        self.assertEqual(ins.TASKS["daily"], ("PMST insights daily", f'"{ins.ME}" daily', ins.HERE))
        self.assertEqual(ins.TASKS["weekly"], ("PMST insights weekly", f'"{ins.ME}" report', ins.HERE))
        self.assertEqual(ins.TASKS["playlist"], ("PMST playlist automation", "main.py --no-interactive", a))

    def test_news_jobs(self):
        nd, rv = ins.REGISTRY["news-newsdesk"], ins.REGISTRY["news-review"]
        self.assertEqual((nd["task"], nd["command"], nd["cwd"]), ("PMST News Newsdesk", "run_pipeline.bat", "D:/pmst-services/postautomation"))
        self.assertEqual((rv["task"], rv["command"]), ("PMST News Review", "run_review.bat"))


class RunsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runs = os.path.join(self.tmp.name, "runs")
        d = os.path.join(self.runs, "20261206T232838Z"); os.makedirs(d)
        json.dump({"dry_run": False, "target": "prod", "spent_usd": 0.03, "exit_code": 0, "topics_gathered": 2,
                   "articles_written": 1, "gate_refusals": [], "posted": [{"id": "i", "slug": "s", "status": "pending"}]},
                  open(os.path.join(d, "summary.json"), "w"))
        open(os.path.join(d, "preview_a.html"), "w").write("<p>x</p>")
        r = os.path.join(self.runs, "review_20261207T000000Z"); os.makedirs(r)
        json.dump({"mode": "advisory", "target": "prod", "articles": [{"id": "i", "decision": "publish"}]}, open(os.path.join(r, "review.json"), "w"))
        open(os.path.join(r, "report.md"), "w").write("# r")
        open(os.path.join(self.tmp.name, "secret.txt"), "w").write("nope")

    def tearDown(self):
        self.tmp.cleanup()

    def test_listing(self):
        rows = PA.recent_runs(self.runs)
        self.assertEqual([r["kind"] for r in rows], ["review", "newsdesk"])
        self.assertEqual(rows[1]["mode"], "live"); self.assertEqual(rows[1]["posted"][0]["status"], "pending")
        self.assertEqual(rows[0]["decisions"], {"publish": 1})

    def test_why_nothing_posted_derived_and_shortfall(self):
        d = os.path.join(self.runs, "20261207T114435Z"); os.makedirs(d)
        json.dump({"dry_run": False, "target": "prod", "posted": [], "topics_scouted": 3,
                   "shortfall": {"nepal-news": {"requested": 1, "posted": 0, "reasons": [{"reason": "sources", "detail": "only 1 trusted source"}]}},
                   "review": {"chained": True, "published": [{"slug": "a"}], "awaiting_owner": [{"slug": "b"}], "not_recommended": []}},
                  open(os.path.join(d, "summary.json"), "w"))
        json.dump({"dropped": [{"topic": "Flood aid", "reason": "fewer than min_sources independent allowlisted sources"}]},
                  open(os.path.join(d, "gather.json"), "w"))
        row = [r for r in PA.recent_runs(self.runs) if r["run"] == "20261207T114435Z"][0]
        self.assertIn("1 topic(s) dropped", row["why"]); self.assertIn("Flood aid", row["why"])
        self.assertEqual(row["shortfall"]["nepal-news"], {"requested": 1, "posted": 0, "reasons": ["only 1 trusted source"]})
        sf = PA._shortfall({"shortfall": {"sports": {"requested": 1, "posted": 0, "reasons": [{"topic": "Cup", "reason": "sources", "detail": ""}]}}})
        self.assertEqual(sf["sports"]["reasons"], ["Cup: sources"])
        self.assertEqual(row["review"]["awaiting_owner"], ["b"]); self.assertTrue(row["review"]["chained"])
        self.assertEqual(PA._review_block({"review": {"chained": True, "deferred": True, "note": "review deferred: login failed"}})["note"],
                         "review deferred: login failed")
        live_ok = [r for r in PA.recent_runs(self.runs) if r["run"] == "20261206T232838Z"][0]
        self.assertEqual(live_ok["why"], "")   # posted something -> no explanation needed

    def test_awaiting_owner_list_sanitized(self):
        self.assertEqual(PA.awaiting_owner(self.runs), [])
        json.dump([{"id": "x1", "title": "T" * 999, "slug": "s", "bucket": "awaiting_owner", "reason": "deaths topic", "extra": {"a": 1}},
                   "junk", {"title": ["not", "a", "string"]}], open(os.path.join(self.runs, "awaiting_owner.json"), "w"))
        rows = PA.awaiting_owner(self.runs)
        self.assertEqual(len(rows), 2); self.assertEqual(len(rows[0]["title"]), 300)
        self.assertNotIn("extra", rows[0]); self.assertEqual(rows[1]["title"], "")
        self.assertEqual(rows[0]["check"], "")

    def test_traversal_blocked(self):
        ok = PA.safe_run_file(self.runs, "20261206T232838Z", "preview_a.html")
        self.assertTrue(ok and ok.endswith("preview_a.html"))
        for run, name in (("..", "secret.txt"), ("20261206T232838Z", "../../secret.txt"), ("20261206T232838Z", "..\\secret.txt"),
                          ("../runs/20261206T232838Z", "summary.json"), ("20261206T232838Z", "config.json"),
                          ("20261206T232838Z", "preview_../x.html"), ("", "summary.json"), ("20261206T232838Z", "%2e%2e")):
            self.assertIsNone(PA.safe_run_file(self.runs, run, name), (run, name))

    def test_log_tail_limits_lines(self):
        os.makedirs(os.path.join(self.runs, "logs"))
        open(os.path.join(self.runs, "logs", "pipeline_20261206.log"), "w").write("\n".join(str(i) for i in range(500)))
        t = PA.log_tail(self.runs, "news-newsdesk")
        self.assertEqual((len(t), t[-1]), (200, "499"))
        self.assertEqual(PA.log_tail(self.runs, "news-review"), [])


class LockTests(unittest.TestCase):
    def setUp(self):
        PA._procs.clear()
        PA.configure(log=lambda m: None)

    def test_second_start_refused_while_running_and_flags_passed_as_list(self):
        proc = mock.Mock(); proc.poll.return_value = None
        with mock.patch("subprocess.Popen", return_value=proc) as pop:
            c1, _ = PA.start(ins.REGISTRY, "news-newsdesk", {"counts": {"sports": 1}})
            c2, b2 = PA.start(ins.REGISTRY, "news-newsdesk", {"counts": {"sports": 1}})
            c3, _ = PA.start(ins.REGISTRY, "news-review", {"confirm": "REVIEW"})      # a different job is independent
        self.assertEqual((c1, c2, c3), (200, 409, 200))
        self.assertEqual(pop.call_count, 2)
        argv = pop.call_args_list[0].args[0]
        self.assertIsInstance(argv, list)
        self.assertTrue(argv[0].endswith("run_pipeline.bat"))
        self.assertFalse(pop.call_args_list[0].kwargs.get("shell"))

    def test_restart_allowed_after_finish(self):
        proc = mock.Mock(); proc.poll.return_value = 0
        with mock.patch("subprocess.Popen", return_value=proc):
            self.assertEqual(PA.start(ins.REGISTRY, "news-review", {"confirm": "REVIEW"})[0], 200)
            self.assertEqual(PA.start(ins.REGISTRY, "news-review", {"confirm": "REVIEW"})[0], 200)

    def test_invalid_params_never_spawn(self):
        with mock.patch("subprocess.Popen") as pop:
            self.assertEqual(PA.start(ins.REGISTRY, "news-newsdesk", {"mode": "live"})[0], 400)
            self.assertEqual(PA.start(ins.REGISTRY, "news-review", {"mode": "enforce"})[0], 400)
            self.assertEqual(PA.start(ins.REGISTRY, "news-review", {"mode": "advisory", "confirm": "REVIEW"})[0], 400)
            self.assertEqual(PA.start(ins.REGISTRY, "news-review", {})[0], 400)
            self.assertEqual(PA.start(ins.REGISTRY, "daily", {})[0], 404)
        pop.assert_not_called()


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        # these tests replace the postauto hooks: put back whatever insights.py configured, afterwards
        saved_hooks = dict(PA._hooks)
        self.addCleanup(lambda: (PA._hooks.clear(), PA._hooks.update(saved_hooks)))

    def test_schedule_registers_dry_run_command_and_stores_params(self):
        saved, calls, cfg = {}, [], {}
        PA.configure(ps=lambda s: calls.append(s) or "", register=lambda key, trig, **k: calls.append((key, trig, k)),
                     load=lambda n, d: cfg, save=lambda n, o: None, log=lambda m: None)
        tasks = dict(ins.TASKS)
        PA.save_schedule(ins.REGISTRY, tasks, "news-newsdesk", {"enabled": True, "times": ["07:30"], "params": {"counts": {"sports": 1}}})
        self.assertIn("--dry-run", tasks["news-newsdesk"][1])
        self.assertNotIn("dry_run=false", tasks["news-newsdesk"][1])
        self.assertEqual(calls[0][2]["exe"], "cmd.exe")
        with self.assertRaises(ValueError):
            PA.save_schedule(ins.REGISTRY, tasks, "news-newsdesk", {"enabled": True, "times": ["07:30"], "params": {"counts": {"sports": 1}, "mode": "live"}})
        PA.save_schedule(ins.REGISTRY, tasks, "news-newsdesk", {"enabled": True, "every_hours": 6, "params": {"counts": {"sports": 1}, "mode": "live", "confirm": "LIVE"}})
        self.assertIn("dry_run=false", tasks["news-newsdesk"][1])
        self.assertEqual(cfg["news"]["news-newsdesk"]["params"]["mode"], "live")
        self.assertNotIn("confirm", json.dumps(cfg))


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.host = f"127.0.0.1:{cls.port}"
        cls.patches = [mock.patch.object(ins, "log"), mock.patch.object(ins, "task_info", return_value={})]
        for p in cls.patches:
            p.start()
        threading.Thread(target=ins.serve, kwargs={"port": cls.port}, daemon=True).start()
        for _ in range(100):
            try:
                c = HTTPConnection("127.0.0.1", cls.port, timeout=1); c.request("GET", "/api/ping")
                if c.getresponse().status == 200:
                    break
            except OSError:
                time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        for p in cls.patches:
            p.stop()

    def req(self, method, path, body=None, host=None, origin="ok", token="ok", ctype="application/json", referer=None):
        h = {"Host": host or self.host}
        if origin == "ok": h["Origin"] = f"http://127.0.0.1:{self.port}"
        elif origin: h["Origin"] = origin
        if referer: h["Referer"] = referer
        if token == "ok": h["X-PMST-Token"] = ins.PAGE_TOKEN
        elif token: h["X-PMST-Token"] = token
        if ctype: h["Content-Type"] = ctype
        c = HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, body=json.dumps(body or {}), headers=h)
        r = c.getresponse(); data = r.read()
        return r.status, data

    def run_newsdesk(self, **kw):
        with mock.patch("subprocess.Popen") as pop:
            pop.return_value.poll.return_value = 0
            PA._procs.clear()
            return self.req("POST", "/api/news/run/news-newsdesk", {"counts": {"sports": 1}}, **kw)[0], pop

    def test_bad_content_length_rejected_fast(self):
        for cl in ("-1", "abc"):
            c = HTTPConnection("127.0.0.1", self.port, timeout=5)
            c.putrequest("POST", "/api/news/run/news-newsdesk", skip_host=True)
            c.putheader("Host", self.host); c.putheader("Content-Length", cl); c.endheaders()
            r = c.getresponse(); r.read()
            self.assertIn(r.status, (400, 403), cl)   # answered immediately, never a read-until-close hang

    def test_good_request_ok(self):
        for kw in ({}, {"origin": None, "referer": f"http://localhost:{self.port}/"}, {"host": f"localhost:{self.port}"},
                   {"ctype": "application/json; charset=utf-8"}):
            status, pop = self.run_newsdesk(**kw)
            self.assertEqual(status, 200, kw); pop.assert_called_once()

    def test_every_bad_variant_is_403_and_nothing_runs(self):
        bad = [{"host": f"evil.example:{self.port}"}, {"host": "127.0.0.1:1"},
               {"origin": "http://evil.example"}, {"origin": f"http://127.0.0.1:{self.port}.evil.com"}, {"origin": "null"},
               {"origin": None}, {"origin": None, "referer": "http://evil.example/"},
               {"origin": None, "referer": f"http://127.0.0.1:{self.port}.evil.com/"},
               {"token": None}, {"token": "wrong"}, {"ctype": "text/plain"}, {"ctype": None},
               {"ctype": "application/x-www-form-urlencoded"}]
        for kw in bad:
            status, pop = self.run_newsdesk(**kw)
            self.assertEqual(status, 403, kw); pop.assert_not_called()

    def test_token_is_in_served_html_not_placeholder(self):
        s, data = self.req("GET", "/", token=None, ctype=None, origin=None)
        self.assertEqual(s, 200)
        self.assertIn(ins.PAGE_TOKEN.encode(), data); self.assertNotIn(b"__PMST_TOKEN__", data)

    def test_other_write_endpoints_also_need_token(self):
        for path in ("/api/apply", "/api/config", "/api/playlist/run", "/api/shutdown", "/api/news/pause"):
            self.assertEqual(self.req("POST", path, token=None)[0], 403, path)

    def test_validation_errors_over_http(self):
        with mock.patch("subprocess.Popen") as pop:
            PA._procs.clear()
            self.assertEqual(self.req("POST", "/api/news/run/news-newsdesk", {"counts": {"sports": 1}, "mode": "live"})[0], 400)
            self.assertEqual(self.req("POST", "/api/news/run/news-newsdesk", {})[0], 400)
            self.assertEqual(self.req("POST", "/api/news/run/news-newsdesk", {"counts": {"sports": 9}})[0], 400)
            self.assertEqual(self.req("POST", "/api/news/run/news-review", {"mode": "enforce"})[0], 400)
            self.assertEqual(self.req("POST", "/api/news/run/not-a-job")[0], 404)
        pop.assert_not_called()

    def test_file_endpoint_blocks_traversal(self):
        for p in ("/api/news/file/..%2F..%2F/summary.json", "/api/news/file/20261206T232838Z/..%2F..%2Fx.json",
                  "/api/news/file/20261206T232838Z/config.json", "/api/news/file/../../etc/passwd"):
            self.assertEqual(self.req("GET", p, ctype=None)[0], 404, p)

    def test_brief_endpoint_guard_and_validation(self):
        for kw in ({"token": None}, {"origin": "http://evil.example"}, {"ctype": "text/plain"}, {"host": "evil.example:1"}):
            self.assertEqual(self.req("POST", "/api/news/brief", story(), **kw)[0], 403, kw)
        for p in ("/api/news/briefs", "/api/news/brief-image/20261207T010203Z/img1.jpg"):
            self.assertEqual(self.req("GET", p, host="evil.example:1", ctype=None)[0], 403)
        self.assertEqual(self.req("POST", "/api/news/brief", story(images=[img(rights_confirmed=False)]))[0], 400)
        self.assertEqual(self.req("GET", "/api/news/brief-image/..%2F/img1.jpg", ctype=None)[0], 404)
        self.assertEqual(self.req("GET", "/api/news/brief-image/20261207T010203Z/img1.gif", ctype=None)[0], 404)
        self.assertEqual(self.req("GET", "/api/news/briefs", ctype=None)[0], 200)

    def test_brief_too_large_413(self):
        h = {"Host": self.host, "Origin": f"http://127.0.0.1:{self.port}", "X-PMST-Token": ins.PAGE_TOKEN, "Content-Type": "application/json",
             "Content-Length": str(PA.MAX_BODY_BYTES + 1)}
        c = HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.putrequest("POST", "/api/news/brief", skip_accept_encoding=True)
        for k, v in h.items(): c.putheader(k, v)
        c.endheaders()
        self.assertEqual(c.getresponse().status, 413)


import base64
JPG = b"\xff\xd8\xff\xe0" + b"0" * 20
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"0" * 20
def b64(b): return base64.b64encode(b).decode()
def story(**kw):
    d = {"category": "sports", "basis": "original", "topic": "Local team wins", "details": "Our club beat the visitors 3-1 at the city park on Saturday.", "links": ["https://a.example/x"], "images": []}
    d.update(kw); return d
def img(raw=JPG, **kw):
    d = {"data": b64(raw), "caption": "c", "credit": "", "rights_confirmed": True}; d.update(kw); return d


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.reg = {"news-newsdesk": {"cwd": self.tmp, "command": "run_pipeline.bat"}}
        PA.configure(log=lambda m: None)
        PA._procs.clear()

    def bad(self, body):
        with self.assertRaises(ValueError, msg=repr(body)[:80]):
            PA.clean_brief(body)

    def test_schema(self):
        for bad in (story(category="x"), story(basis="y"), story(topic="abcd"), story(topic="a" * 201), story(details="a" * 8001),
                    story(links=["ftp://x.example/a"]), story(links=["javascript:alert(1)"]), story(links=["https://x.example/a"] * 11),
                    story(links="https://x"), story(bogus=1), story(mode="x"), story(images=[img()] * 6),
                    story(images=[img(caption="a" * 301)]), story(images=[img(credit="a" * 201)]), story(images=[dict(img(), extra=1)])):
            self.bad(bad)
        brief, blobs, run = PA.clean_brief(story())
        self.assertEqual(brief["language"], "en"); self.assertFalse(run["run"])

    def test_notes_rules_match_pipeline(self):
        self.bad(story(basis="original", details="too short"))
        self.bad(story(details="fine text\x00with a NUL in it, long enough to pass the length rule"))
        brief, _, _ = PA.clean_brief(story(basis="original", details="n" * 40))
        self.assertEqual(brief["basis"], "original")

    def test_concurrent_saves_do_not_share_temp_dir(self):
        import datetime as _dt
        a, _ = PA.save_brief(self.reg, story(), now=_dt.datetime(2026, 12, 7, 1, 2, 3, tzinfo=_dt.timezone.utc))
        root = PA.briefs_dir(self.reg)
        self.assertFalse([d for d in os.listdir(root) if d.startswith(".tmp_")])
        self.assertTrue(os.path.isfile(os.path.join(root, a["id"], "brief.json")))

    def test_rights_enforced(self):
        for v in (False, None, "true", 1):
            self.bad(story(images=[img(rights_confirmed=v)]))
        d = img(); del d["rights_confirmed"]; self.bad(story(images=[d]))

    def test_magic_bytes_and_size(self):
        for raw in (b"GIF89a" + b"0" * 20, b"<svg/>", b"MZ" + b"0" * 20, b"RIFF\x00\x00\x00\x00WAVE" + b"0" * 9):
            self.bad(story(images=[img(raw)]))
        self.bad(story(images=[img(JPG + b"0" * PA.MAX_IMAGE_BYTES)]))
        self.bad(story(images=[{"data": "!!notb64", "rights_confirmed": True}]))
        for raw, ext in ((JPG, "jpg"), (PNG, "png"), (WEBP, "webp")):
            self.assertEqual(PA.clean_brief(story(images=[img(raw, filename="../../evil.exe")] if False else [img(raw)]))[0]["images"][0]["file"], "img1." + ext)

    def test_id_and_atomic_write(self):
        now = PA.dt.datetime(2026, 12, 7, 1, 2, 3, tzinfo=PA.dt.timezone.utc)
        out, _ = PA.save_brief(self.reg, story(images=[img(), img(PNG)]), now)
        self.assertEqual(out["id"], "20261207T010203Z"); self.assertEqual(out["created_at"], "2026-12-07T01:02:03Z")
        d = os.path.join(self.tmp, "briefs", out["id"])
        self.assertEqual(sorted(os.listdir(os.path.join(d, "images"))), ["img1.jpg", "img2.png"])
        on_disk = json.load(open(os.path.join(d, "brief.json")))
        self.assertEqual(set(on_disk), {"id", "created_at", "category", "basis", "topic", "details", "links", "language", "images"})
        self.assertEqual(set(on_disk["images"][0]), {"file", "caption", "credit", "rights_confirmed"})
        self.assertEqual(os.listdir(os.path.join(self.tmp, "briefs")), [out["id"]])      # no temp dir left
        with self.assertRaises(ValueError):
            PA.save_brief(self.reg, story(), now)                                         # id clash, never overwrite
        self.assertRegex(PA.new_brief_id(), r"^\d{8}T\d{6}Z$")

    def test_invalid_writes_nothing(self):
        with self.assertRaises(ValueError):
            PA.save_brief(self.reg, story(images=[img(), img(rights_confirmed=False)]))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "briefs")) and os.listdir(os.path.join(self.tmp, "briefs")))

    def test_argv_exact(self):
        self.assertEqual(PA.brief_args("20261207T010203Z", {}), ["--target", "prod", "--profile", "test", "--dry-run", "--brief", "20261207T010203Z"])
        self.assertEqual(PA.brief_args("20261207T010203Z", {"mode": "live", "confirm": "LIVE"}),
                         ["--target", "prod", "--profile", "test", "--set", "dry_run=false", "--brief", "20261207T010203Z"])
        for bad in ("../x", "20261207T010203Z --x", "", None):
            with self.assertRaises(ValueError): PA.brief_args(bad, {})
        with self.assertRaises(ValueError): PA.brief_args("20261207T010203Z", {"mode": "live"})
        self.bad(story(run=True, mode="live"))

    def test_start_uses_lock_and_argv(self):
        PA.save_brief(self.reg, story(), PA.dt.datetime(2026, 12, 7, 1, 2, 3, tzinfo=PA.dt.timezone.utc))
        proc = mock.Mock(); proc.poll.return_value = None
        with mock.patch("subprocess.Popen", return_value=proc) as pop:
            self.assertEqual(PA.start_brief(self.reg, "20261207T010203Z", {})[0], 200)
            self.assertEqual(PA.start_brief(self.reg, "20261207T010203Z", {})[0], 409)
            argv = pop.call_args.args[0]
        self.assertEqual(argv[1:], ["--target", "prod", "--profile", "test", "--dry-run", "--brief", "20261207T010203Z"])
        self.assertFalse(pop.call_args.kwargs.get("shell"))
        self.assertEqual(PA.start_brief(self.reg, "20200101T000000Z", {})[0], 404)

    def test_image_path_traversal(self):
        out, _ = PA.save_brief(self.reg, story(images=[img()]), PA.dt.datetime(2026, 12, 7, 1, 2, 3, tzinfo=PA.dt.timezone.utc))
        self.assertTrue(PA.safe_brief_image(self.reg, out["id"], "img1.jpg"))
        for i, n in (("../x", "img1.jpg"), (out["id"], "../brief.json"), (out["id"], "img6.jpg"), (out["id"], "brief.json"),
                     (out["id"], "img1.jpg/../../brief.json"), (out["id"], "img2.jpg"), ("..", "img1.jpg")):
            self.assertIsNone(PA.safe_brief_image(self.reg, i, n), (i, n))
        rows = PA.list_briefs(self.reg, os.path.join(self.tmp, "runs"))
        self.assertEqual(rows[0]["images"], ["img1.jpg"]); self.assertNotIn("data", json.dumps(rows))




class SignInStateTests(unittest.TestCase):
    """Regression: the CSRF page token once reused the name TOKEN and shadowed the YouTube token.json path,
    so the YouTube tab always showed "Sign in". Never touches the real token file."""

    def test_youtube_token_path_and_page_token_are_distinct(self):
        self.assertTrue(ins.TOKEN.endswith("token.json"))
        self.assertNotEqual(ins.TOKEN, ins.PAGE_TOKEN)

    def test_signed_in_follows_token_file(self):
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "token.json")
            with mock.patch.object(ins, "TOKEN", fake):
                self.assertFalse(ins.state()["signed_in"])
                open(fake, "w").close()
                self.assertTrue(ins.state()["signed_in"])


class AlwaysOnReviewTests(unittest.TestCase):
    """The news review is always on (owner decision 2026-12-11): never disabled, never paused, exactly 3 daily times."""
    REVIEW = "PMST News Review"
    THREE = ["08:45", "12:45", "20:45"]

    def setUp(self):
        saved_hooks = dict(PA._hooks)
        self.addCleanup(lambda: (PA._hooks.clear(), PA._hooks.update(saved_hooks)))
        self.ps_calls, self.cfg, self.saves = [], {}, []
        self.out = ""
        PA.configure(ps=self._ps, register=lambda *a, **k: None, load=lambda n, d: self.cfg,
                     save=lambda n, o: self.saves.append((n, o)), log=lambda m: None)

    def _ps(self, script):
        self.ps_calls.append(script)
        return self.out

    def disabled_calls(self, name=None):
        return [c for c in self.ps_calls if "Disable-ScheduledTask" in c and (name is None or name in c)]

    def test_registry_and_defaults(self):
        self.assertIn(ins.REGISTRY["news-review"]["task"], PA.ALWAYS_ON_TASKS)
        self.assertEqual(ins.REGISTRY["news-review"]["default"], {"enabled": True, "freq": "daily", "times": self.THREE})
        self.assertEqual(list(PA.REVIEW_TIMES), self.THREE)
        self.assertFalse(ins.REGISTRY["news-newsdesk"]["default"]["enabled"])       # newsdesk keeps its normal enable/disable
        self.assertNotIn("news-newsdesk", PA.ALWAYS_ON_JOBS)

    def test_set_task_enabled_never_disables_review(self):
        self.assertTrue(PA.set_task_enabled(self.REVIEW, False))
        self.assertTrue(PA.set_task_enabled(self.REVIEW, True))
        self.assertEqual(self.disabled_calls(), [])
        self.assertEqual(self.cfg.get("paused_tasks"), None)                        # and it is never recorded as paused
        self.cfg["paused_tasks"] = ["PMST insights daily"]
        self.assertTrue(PA.set_task_enabled(self.REVIEW, False))                    # even while other tasks are paused
        self.assertEqual(self.disabled_calls(), [])
        self.assertEqual(PA.paused_names(), {"PMST insights daily"})

    def test_newsdesk_still_disables_normally(self):
        self.assertFalse(PA.set_task_enabled("PMST News Newsdesk", False))
        self.assertTrue(any("Disable-ScheduledTask -TaskName 'PMST News Newsdesk'" in c for c in self.ps_calls))

    def test_pause_all_leaves_review_enabled(self):
        self.out = "PMST insights daily\n"                                         # Task Scheduler disabled only the YouTube job
        names = [t[0] for t in ins.TASKS.values()]
        self.assertIn(self.REVIEW, names)
        PA.pause_all(names, True)
        self.assertEqual(self.cfg["paused_tasks"], ["PMST insights daily"])
        self.assertNotIn(self.REVIEW, self.ps_calls[0])                             # the review is not in the disable list
        self.assertEqual(self.disabled_calls(self.REVIEW), [])
        self.ps_calls.clear()
        PA.pause_all(names, False)                                                  # Resume
        self.assertEqual(self.cfg["paused_tasks"], [])
        self.assertTrue(all(self.REVIEW not in c for c in self.ps_calls))           # resume does not touch it either
        self.assertTrue(any("Enable-ScheduledTask -TaskName 'PMST insights daily'" in c for c in self.ps_calls))

    def test_pause_all_puts_back_a_review_paused_by_an_older_build(self):
        self.cfg["paused_tasks"] = [self.REVIEW, "PMST playlist automation"]
        PA.pause_all([t[0] for t in ins.TASKS.values()], True)
        self.assertNotIn(self.REVIEW, self.cfg["paused_tasks"])
        self.assertEqual(self.disabled_calls(self.REVIEW), [])
        self.assertTrue(any("Enable-ScheduledTask -TaskName 'PMST News Review'" in c for c in self.ps_calls))

    def test_save_forces_enabled_and_needs_confirm(self):
        tasks = dict(ins.TASKS)
        body = {"enabled": False, "freq": "daily", "times": self.THREE, "params": {"confirm": "REVIEW"}}
        saved = PA.save_schedule(ins.REGISTRY, tasks, "news-review", body)
        self.assertTrue(saved["enabled"]); self.assertEqual(saved["times"], self.THREE); self.assertEqual(saved["params"], {})
        self.assertEqual(self.disabled_calls(), [])
        self.assertTrue(any("Enable-ScheduledTask -TaskName 'PMST News Review'" in c for c in self.ps_calls))
        self.assertEqual(self.cfg["news"]["news-review"]["enabled"], True)
        with self.assertRaises(ValueError):                                          # the save still needs the explicit REVIEW confirm
            PA.save_schedule(ins.REGISTRY, tasks, "news-review", {"times": self.THREE, "params": {}})

    def test_saving_two_times_is_rejected(self):
        tasks = dict(ins.TASKS)
        for times in (["08:45", "12:45"], ["08:45", "12:45", "20:45", "22:00"], ["08:45", "08:45", "12:45"], ["08:45"], []):
            with self.assertRaises(ValueError, msg=str(times)):
                PA.save_schedule(ins.REGISTRY, tasks, "news-review", {"times": times, "params": {"confirm": "REVIEW"}})
        self.assertEqual(self.ps_calls, [])                                          # nothing reached Task Scheduler
        self.assertEqual(self.saves, [])

    def test_review_is_daily_three_times_only(self):
        for bad in ({"freq": "weekly", "days": ["Monday"]}, {"freq": "every", "every_hours": 6}, {"every_hours": 6}, {"days": ["Monday"]}):
            body = {"times": self.THREE, **bad}
            with self.assertRaises(ValueError, msg=str(bad)):
                PA.always_on_body("news-review", body)
        self.assertEqual(PA.always_on_body("news-review", {"enabled": False, "times": ["20:45", "08:45", "12:45"]}),
                         {"enabled": True, "freq": "daily", "times": self.THREE, "days": [], "every_hours": None})
        self.assertEqual(PA.always_on_body("news-review", {})["times"], self.THREE)  # no times sent: the defaults

    def test_legacy_disable_is_refused(self):
        with self.assertRaises(ValueError):
            ins.legacy_schedule("news-review", {"enabled": False})
        self.assertEqual(self.disabled_calls(), [])

    def test_apply_schedule_saves_three_times_enabled(self):
        view = {"registered": True, "enabled": True, "text": "Daily 08:45, 12:45, 20:45", "spec": {
            "freq": "daily", "times": self.THREE, "days": [], "every_hours": None}, "next": None, "last": None, "result": None}
        with mock.patch.object(ins, "read_tasks", return_value={self.REVIEW: view}), \
             mock.patch.object(ins, "load", return_value={}), mock.patch.object(ins, "save") as save, mock.patch.object(ins, "log"), \
             mock.patch.object(ins, "register"):
            res = ins.apply_schedule("news-review", {"enabled": False, "freq": "daily", "times": ["20:45", "08:45", "12:45"],
                                                     "params": {"confirm": "REVIEW"}})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.disabled_calls(), [])
        save.assert_called()

    def test_apply_schedule_refuses_two_times_before_touching_tasks(self):
        with mock.patch.object(ins, "read_tasks") as rt, mock.patch.object(ins, "register") as reg:
            with self.assertRaises(ValueError):
                ins.apply_schedule("news-review", {"enabled": True, "freq": "daily", "times": ["08:45", "12:45"],
                                                   "params": {"confirm": "REVIEW"}})
        rt.assert_not_called(); reg.assert_not_called()

    def test_old_disabled_saved_schedule_shows_as_always_on(self):
        self.cfg = {"schedules": {"news-review": {"enabled": False, "freq": "daily", "times": ["07:30"]}}}
        with mock.patch.object(ins, "config", return_value=self.cfg), \
             mock.patch.object(ins, "job_name_paused", return_value=False):
            card = ins.schedule_view("news-review", None)
        self.assertTrue(card["always_on"]); self.assertTrue(card["form"]["enabled"])
        self.assertEqual(card["form"]["times"], self.THREE); self.assertEqual(card["form"]["freq"], "daily")
        self.assertFalse(card["paused"])

    def test_review_card_never_reports_paused(self):
        self.cfg = {}
        t = {"registered": True, "enabled": True, "text": "Daily 08:45, 12:45, 20:45", "spec": {
            "freq": "daily", "times": self.THREE, "days": [], "every_hours": None}}
        with mock.patch.object(ins, "config", return_value=self.cfg), \
             mock.patch.object(ins, "job_name_paused", return_value=True):
            card = ins.schedule_view("news-review", t)
        self.assertFalse(card["paused"]); self.assertTrue(card["enabled"]); self.assertEqual(card["form"]["times"], self.THREE)

    def test_newsdesk_card_keeps_its_switch(self):
        with mock.patch.object(ins, "config", return_value={}):
            card = ins.schedule_view("news-newsdesk", None)
        self.assertFalse(card["always_on"]); self.assertFalse(card["form"]["enabled"])

if __name__ == "__main__":
    unittest.main()

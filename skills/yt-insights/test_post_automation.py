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


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ArgTests(unittest.TestCase):
    def test_default_is_dry_all_one(self):
        self.assertEqual(PA.newsdesk_args({}), ["--target", "prod", "--profile", "test", "--dry-run",
                                                "--categories", "entertainment,nepal-news,sports", "--per-category", "1"])

    def test_live_needs_confirm(self):
        with self.assertRaises(ValueError):
            PA.newsdesk_args({"mode": "live"})
        with self.assertRaises(ValueError):
            PA.newsdesk_args({"mode": "live", "confirm": "yes"})
        a = PA.newsdesk_args({"mode": "live", "confirm": "LIVE", "categories": ["sports", "entertainment"], "per_category": 3})
        self.assertEqual(a, ["--target", "prod", "--profile", "test", "--set", "dry_run=false",
                             "--categories", "entertainment,sports", "--per-category", "3"])
        self.assertNotIn("--dry-run", a)

    def test_per_category_bounds(self):
        for bad in (0, 6, -1, "x", True, 2.5, None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                PA.newsdesk_args({"per_category": bad})
        for ok in (1, 5, "2"):
            PA.newsdesk_args({"per_category": ok})

    def test_only_known_categories(self):
        for bad in (["sports", "x"], ["--set"], [], "a,b", ["sports;calc"]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                PA.newsdesk_args({"categories": bad})
        self.assertIn("nepal-news", PA.newsdesk_args({"categories": "nepal-news"}))
        self.assertIn("entertainment,nepal-news,sports", PA.newsdesk_args({"categories": ["all"]}))

    def test_mode_enum(self):
        with self.assertRaises(ValueError):
            PA.newsdesk_args({"mode": "dry; calc"})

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
        old = {"news": {"news-review": {"enabled": False, "params": {"mode": "enforce", "confirm": "ENFORCE"}, "times": ["07:30"], "every_hours": None}}}
        with mock.patch.dict(PA._hooks, {"load": lambda *a: old}):
            self.assertEqual(PA.saved_settings("news-review")["params"], {})
        with mock.patch.dict(PA._hooks, {"load": lambda *a: {}}):
            s = PA.saved_settings("news-review")
        self.assertFalse(s["enabled"]); self.assertEqual(s["params"], {})

    def test_trigger_validation(self):
        self.assertIn("-Hours 6", PA.trigger_ps(every_hours=6))
        for bad in (0, 25, "6", True):
            with self.assertRaises(ValueError):
                PA.trigger_ps(every_hours=bad)
        for bad in (["25:00"], ["7:30"], ["07:30'; calc"], [], "07:30"):
            with self.assertRaises(ValueError):
                PA.trigger_ps(times=bad)
        self.assertIn("'07:30'", PA.trigger_ps(times=["07:30", "19:00"]))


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
            c1, _ = PA.start(ins.REGISTRY, "news-newsdesk", {})
            c2, b2 = PA.start(ins.REGISTRY, "news-newsdesk", {})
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
    def test_schedule_registers_dry_run_command_and_stores_params(self):
        saved, calls, cfg = {}, [], {}
        PA.configure(ps=lambda s: calls.append(s) or "", register=lambda key, trig, **k: calls.append((key, trig, k)),
                     load=lambda n, d: cfg, save=lambda n, o: None, log=lambda m: None)
        tasks = dict(ins.TASKS)
        PA.save_schedule(ins.REGISTRY, tasks, "news-newsdesk", {"enabled": True, "times": ["07:30"], "params": {}})
        self.assertIn("--dry-run", tasks["news-newsdesk"][1])
        self.assertNotIn("dry_run=false", tasks["news-newsdesk"][1])
        self.assertEqual(calls[0][2]["exe"], "cmd.exe")
        with self.assertRaises(ValueError):
            PA.save_schedule(ins.REGISTRY, tasks, "news-newsdesk", {"enabled": True, "times": ["07:30"], "params": {"mode": "live"}})
        PA.save_schedule(ins.REGISTRY, tasks, "news-newsdesk", {"enabled": True, "every_hours": 6, "params": {"mode": "live", "confirm": "LIVE"}})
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
        if token == "ok": h["X-PMST-Token"] = ins.TOKEN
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
            return self.req("POST", "/api/news/run/news-newsdesk", {}, **kw)[0], pop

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
        self.assertIn(ins.TOKEN.encode(), data); self.assertNotIn(b"__PMST_TOKEN__", data)

    def test_other_write_endpoints_also_need_token(self):
        for path in ("/api/apply", "/api/config", "/api/playlist/run", "/api/shutdown", "/api/news/pause"):
            self.assertEqual(self.req("POST", path, token=None)[0], 403, path)

    def test_validation_errors_over_http(self):
        with mock.patch("subprocess.Popen") as pop:
            PA._procs.clear()
            self.assertEqual(self.req("POST", "/api/news/run/news-newsdesk", {"mode": "live"})[0], 400)
            self.assertEqual(self.req("POST", "/api/news/run/news-newsdesk", {"per_category": 9})[0], 400)
            self.assertEqual(self.req("POST", "/api/news/run/news-review", {"mode": "enforce"})[0], 400)
            self.assertEqual(self.req("POST", "/api/news/run/not-a-job")[0], 404)
        pop.assert_not_called()

    def test_file_endpoint_blocks_traversal(self):
        for p in ("/api/news/file/..%2F..%2F/summary.json", "/api/news/file/20261206T232838Z/..%2F..%2Fx.json",
                  "/api/news/file/20261206T232838Z/config.json", "/api/news/file/../../etc/passwd"):
            self.assertEqual(self.req("GET", p, ctype=None)[0], 404, p)


if __name__ == "__main__":
    unittest.main()

"""Stubbed tests for the playlist routes in insights.py. No YouTube calls, no real automation run:
subprocess.run is replaced by a recorder, AUTOMATION points at a temp dir, and the HTTP server
listens on a free local port.

Run: python -m unittest test_playlist_routes -v   (from skills/yt-insights)
"""

import importlib.util
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("insights", os.path.join(HERE, "insights.py"))
ins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ins)


class Recorder:
    """Replaces subprocess.run. Records argv and returns a canned result (or blocks until released)."""

    def __init__(self, returncode=0, stdout="ok", stderr="", block=None):
        self.calls = []
        self.returncode, self.stdout, self.stderr, self.block = returncode, stdout, stderr, block

    def __call__(self, argv, **kwargs):
        self.calls.append({"argv": list(argv), "shell": kwargs.get("shell", False)})
        if self.block is not None:
            self.block.wait(5)
        return mock.Mock(returncode=self.returncode, stdout=self.stdout, stderr=self.stderr)


def wait_calls(rec, timeout=5):
    """Wait until the job thread has called the subprocess and finished (running cleared)."""
    end = time.time() + timeout
    while time.time() < end:
        if rec.calls and not ins.JOBS["running"]:
            return
        time.sleep(0.02)


class ConfigTests(unittest.TestCase):
    def test_scheduled_task_runs_non_interactive(self):
        self.assertEqual(ins.TASKS["playlist"][1], "main.py --no-interactive")


class RunMainTests(unittest.TestCase):
    def test_argv_is_a_list_without_shell(self):
        rec = Recorder()
        with mock.patch("subprocess.run", rec), mock.patch.object(ins, "log"):
            ins.playlist_dry_run()
        self.assertEqual(rec.calls[0]["argv"][1:], ["main.py", "--dry-run"])
        self.assertFalse(rec.calls[0]["shell"])

    def test_sync_passes_no_interactive_and_never_dry_run(self):
        rec = Recorder()
        with mock.patch("subprocess.run", rec), mock.patch.object(ins, "log"):
            ins.run_playlist()
        argv = rec.calls[0]["argv"]
        self.assertIn("--no-interactive", argv)
        self.assertNotIn("--dry-run", argv)
        self.assertNotIn("--audit", argv)

    def test_audit_is_read_only_flag_only(self):
        rec = Recorder()
        with mock.patch("subprocess.run", rec), mock.patch.object(ins, "log"):
            ins.playlist_audit()
        self.assertEqual(rec.calls[0]["argv"][1:], ["main.py", "--audit"])

    def test_nonzero_exit_reports_the_reason(self):
        rec = Recorder(returncode=1, stdout="[ERROR] another playlist job holds x", stderr="")
        with mock.patch("subprocess.run", rec), mock.patch.object(ins, "log"):
            with self.assertRaises(RuntimeError) as cm:
                ins.run_playlist()
        self.assertIn("another playlist job holds", str(cm.exception))

    def test_log_error_line_is_preferred(self):
        err = "2026 - ERROR - re-auth needed: run `python main.py --interactive` once"
        rec = Recorder(returncode=1, stdout="", stderr=err)
        with mock.patch("subprocess.run", rec), mock.patch.object(ins, "log"):
            with self.assertRaises(RuntimeError) as cm:
                ins.run_playlist()
        self.assertIn("re-auth needed", str(cm.exception))


class FlagValidationTests(unittest.TestCase):
    VID = "dQw4w9WgXcQ"

    def test_ignore_video_channel_and_keyword(self):
        self.assertEqual(ins.playlist_rule_flags("ignore", {"value": self.VID, "type": "video",
                                                            "reason": "bad", "scope": "all"}),
                         [f"--ignore={self.VID}", "--type=video", "--scope=all", "--reason=bad"])
        flags = ins.playlist_rule_flags("ignore", {"value": "UC" + "a" * 22, "type": "channel", "reason": "label"})
        self.assertIn("--type=channel", flags)
        flags = ins.playlist_rule_flags("ignore", {"value": "hindi", "type": "keyword", "reason": "x", "scope": "music"})
        self.assertIn("--scope=music", flags)

    def test_bad_type_scope_and_video_id_rejected(self):
        with self.assertRaises(ValueError):
            ins.playlist_rule_flags("ignore", {"value": "x", "type": "playlist", "reason": "r"})
        with self.assertRaises(ValueError):
            ins.playlist_rule_flags("ignore", {"value": "x", "type": "keyword", "reason": "r", "scope": "tv"})
        with self.assertRaises(ValueError):
            ins.playlist_rule_flags("ignore", {"value": "short", "type": "video", "reason": "r"})

    def test_value_and_reason_one_line_and_at_most_200(self):
        with self.assertRaises(ValueError):
            ins.playlist_rule_flags("ignore", {"value": "hindi", "type": "keyword", "reason": "two\nlines"})
        with self.assertRaises(ValueError):
            ins.playlist_rule_flags("ignore", {"value": "h" * 201, "type": "keyword", "reason": "r"})
        with self.assertRaises(ValueError):
            ins.playlist_rule_flags("ignore", {"value": "hindi", "type": "keyword", "reason": "   "})

    def test_allow_takes_only_a_video_id(self):
        self.assertEqual(ins.playlist_rule_flags("allow", {"value": self.VID, "reason": "checked"}),
                         [f"--allow={self.VID}", "--reason=checked"])
        with self.assertRaises(ValueError):
            ins.playlist_rule_flags("allow", {"value": "UC" + "a" * 22, "reason": "channel"})
        with self.assertRaises(ValueError):
            ins.playlist_rule_flags("allow", {"value": "hindi", "reason": "keyword"})

    def test_unallow_and_unignore(self):
        self.assertEqual(ins.playlist_rule_flags("unignore", {"value": "hindi"}), ["--unignore=hindi"])
        self.assertEqual(ins.playlist_rule_flags("unallow", {"value": self.VID}), [f"--unallow={self.VID}"])
        with self.assertRaises(ValueError):
            ins.playlist_rule_flags("unallow", {"value": "nope"})

    def test_values_starting_with_dash_stay_inside_their_flag(self):
        flags = ins.playlist_rule_flags("ignore", {"value": "--force", "type": "keyword", "reason": "r"})
        self.assertEqual(flags[0], "--ignore=--force")


class RuleRunTests(unittest.TestCase):
    def test_refused_while_a_job_runs(self):
        gate = threading.Event()
        ins.JOBS["running"] = "playlist"
        try:
            rec = Recorder()
            with mock.patch("subprocess.run", rec):
                code, res = ins.playlist_rule_run("ignore", {"value": "hindi", "type": "keyword", "reason": "r"})
        finally:
            ins.JOBS["running"] = None
            gate.set()
        self.assertEqual(code, 409)
        self.assertEqual(rec.calls, [])

    def test_bad_body_is_400_and_runs_nothing(self):
        rec = Recorder()
        with mock.patch("subprocess.run", rec):
            code, _ = ins.playlist_rule_run("ignore", ["not", "an", "object"])
            code2, _ = ins.playlist_rule_run("ignore", {"value": "", "type": "keyword", "reason": "r"})
        self.assertEqual((code, code2), (400, 400))
        self.assertEqual(rec.calls, [])

    def test_success_calls_main_with_argv_list(self):
        rec = Recorder(stdout="added: keyword hindi\n")
        with mock.patch("subprocess.run", rec), mock.patch.object(ins, "log"):
            code, res = ins.playlist_rule_run("ignore", {"value": "hindi", "type": "keyword", "reason": "r"})
        self.assertEqual(code, 200)
        self.assertEqual(res["message"], "added: keyword hindi")
        self.assertEqual(rec.calls[0]["argv"][1:], ["main.py", "--ignore=hindi", "--type=keyword",
                                                    "--scope=all", "--reason=r"])


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.patch = mock.patch.object(ins, "AUTOMATION", self.dir)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_missing_files_are_reported_not_raised(self):
        out = ins.playlist_report()
        self.assertIsNone(out["report"])
        self.assertIsNone(out["rules"])
        self.assertEqual(len(out["errors"]), 2)

    def test_reads_report_and_rules_without_subprocess(self):
        with open(os.path.join(self.dir, "last_filter_report.json"), "w", encoding="utf-8") as f:
            json.dump({"mode": "audit", "playlists": {}, "suggest_ignore": []}, f)
        with open(os.path.join(self.dir, "filter_rules.json"), "w", encoding="utf-8") as f:
            json.dump({"allow_videos": [{"id": "dQw4w9WgXcQ", "reason": "ok"}]}, f)
        with mock.patch("subprocess.run") as run:
            out = ins.playlist_report()
        run.assert_not_called()
        self.assertEqual(out["report"]["mode"], "audit")
        self.assertEqual(out["rules"]["allow_videos"][0]["id"], "dQw4w9WgXcQ")
        self.assertEqual(out["errors"], [])

    def test_corrupt_rules_show_an_error(self):
        with open(os.path.join(self.dir, "filter_rules.json"), "w", encoding="utf-8") as f:
            f.write("{broken")
        out = ins.playlist_report()
        self.assertIsNone(out["rules"])
        self.assertTrue(any("unreadable" in e for e in out["errors"]))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class HttpTests(unittest.TestCase):
    """Real HTTP against serve() on a free port, with subprocess stubbed."""

    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.good_host = f"127.0.0.1:{cls.port}"
        cls.log_patch = mock.patch.object(ins, "log")
        cls.log_patch.start()
        threading.Thread(target=ins.serve, kwargs={"port": cls.port}, daemon=True).start()
        for _ in range(100):
            try:
                c = HTTPConnection("127.0.0.1", cls.port, timeout=1)
                c.request("GET", "/api/ping")
                if c.getresponse().status == 200:
                    break
            except OSError:
                time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.log_patch.stop()

    def post(self, path, body, host=None, pmst=True):
        headers = {"Content-Type": "application/json", "Host": host or self.good_host}
        if pmst:
            headers["X-PMST-Token"] = ins.PAGE_TOKEN
            headers["Origin"] = f"http://127.0.0.1:{self.port}"
        c = HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("POST", path, body=json.dumps(body), headers=headers)
        r = c.getresponse()
        data = json.loads(r.read() or b"{}")
        return r.status, data

    def test_foreign_host_is_refused_even_with_the_header(self):
        rec = Recorder()
        with mock.patch("subprocess.run", rec):
            status, _ = self.post("/api/playlist/ignore", {"value": "hindi", "type": "keyword", "reason": "r"},
                                  host=f"evil.example:{self.port}")
        self.assertEqual(status, 403)
        self.assertEqual(rec.calls, [])

    def test_host_is_checked_before_the_pmst_header(self):
        status, data = self.post("/api/playlist/ignore", {"value": "hindi", "type": "keyword", "reason": "r"},
                                 host=f"evil.example:{self.port}", pmst=False)
        self.assertEqual(status, 403)
        self.assertEqual(data.get("error"), "forbidden host")

    def test_get_with_bad_host_is_refused(self):
        c = HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/api/state", headers={"Host": f"evil.example:{self.port}"})
        r = c.getresponse()
        self.assertEqual(r.status, 403)
        r.read()

    def test_get_with_good_host_still_served(self):
        c = HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/api/ping", headers={"Host": self.good_host})
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        r.read()

    def test_options_with_bad_host_is_refused(self):
        c = HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("OPTIONS", "/api/playlist/ignore", headers={"Host": f"evil.example:{self.port}"})
        r = c.getresponse()
        self.assertEqual(r.status, 403)
        r.read()

    def test_missing_pmst_header_is_refused(self):
        rec = Recorder()
        with mock.patch("subprocess.run", rec):
            status, _ = self.post("/api/playlist/ignore", {"value": "hindi", "type": "keyword", "reason": "r"},
                                  pmst=False)
        self.assertEqual(status, 403)
        self.assertEqual(rec.calls, [])

    def test_localhost_host_is_accepted(self):
        rec = Recorder()
        with mock.patch("subprocess.run", rec), mock.patch.object(ins, "log"):
            status, _ = self.post("/api/playlist/unignore", {"value": "hindi"},
                                  host=f"localhost:{self.port}")
        self.assertEqual(status, 200)
        self.assertEqual(rec.calls[0]["argv"][1:], ["main.py", "--unignore=hindi"])

    def test_dry_run_and_audit_routes_start_read_only_jobs(self):
        for route, flag in (("/api/playlist/dry-run", "--dry-run"), ("/api/playlist/audit", "--audit")):
            rec = Recorder()
            with mock.patch("subprocess.run", rec), mock.patch.object(ins, "log"):
                status, _ = self.post(route, {})
                wait_calls(rec)
            self.assertEqual(status, 200, route)
            self.assertEqual(rec.calls[0]["argv"][1:], ["main.py", flag])

    def test_sync_route_is_non_interactive(self):
        rec = Recorder()
        with mock.patch("subprocess.run", rec), mock.patch.object(ins, "log"):
            status, _ = self.post("/api/playlist/run", {})
            wait_calls(rec)
        self.assertEqual(status, 200)
        self.assertEqual(rec.calls[0]["argv"][1:], ["main.py", "--no-interactive"])

    def test_second_job_is_refused_while_one_runs(self):
        gate = threading.Event()
        rec = Recorder(block=gate)
        with mock.patch("subprocess.run", rec), mock.patch.object(ins, "log"):
            status, _ = self.post("/api/playlist/dry-run", {})
            self.assertEqual(status, 200)
            time.sleep(0.1)
            status2, res2 = self.post("/api/playlist/ignore",
                                      {"value": "hindi", "type": "keyword", "reason": "r"})
            status3, _ = self.post("/api/playlist/audit", {})
            gate.set()
            wait_calls(rec)
        self.assertEqual(status2, 409)
        self.assertEqual(status3, 409)
        self.assertEqual(len(rec.calls), 1)  # only the dry run ever started


if __name__ == "__main__":
    unittest.main()

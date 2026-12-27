import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import missed_schedules as ms  # noqa: E402

SCRIPT = ROOT / "missed_schedules.py"
LIST = "## [Morning report]\n- cron: `57 8 * * *`\n- prompt: Write it.\n\n## [Link check]\n- cron: `41 * * * *`\n"


def job(label, cron, recurring=True, job_id="aaaaaaaa", **extra):
    return {"id": job_id, "cron": cron, "prompt": f"[{label}] do it",
            **({"recurring": True} if recurring else {}), **extra}


class CronTest(unittest.TestCase):
    def test_equal_forms(self):
        for a, b in (("0 9 * * 7", "00 09 * * SUN"), ("*/15 * * * *", "0,15,30,45 * * * *"),
                     ("0 9 * * 1-5", "0 9 * * MON-FRI"), ("0 9 1 JAN *", "0 9 1 1 *")):
            self.assertTrue(ms.same_cron(a, b), (a, b))

    def test_different(self):
        self.assertFalse(ms.same_cron("0 9 * * *", "0 21 * * *"))
        # "every weekday value" and "*" differ once a day of month is set
        self.assertFalse(ms.same_cron("0 9 1 * *", "0 9 1 * 0-6"))

    def test_bad(self):
        for text in ("* * * *", "60 * * * *", "0 24 * * *", "*/0 * * * *", "0 9 L * *", "5-1 * * * *", "0 9 * * 8", ""):
            with self.assertRaises(ValueError, msg=text):
                ms.parse_cron(text)

    def test_words(self):
        self.assertEqual(ms.cron_from_words("Every day at 12:05 AM"), "5 0 * * *")
        self.assertEqual(ms.cron_from_words("Every Monday at 12:17 PM"), "17 12 * * 1")
        self.assertIsNone(ms.cron_from_words("Every other Tuesday"))


class Case(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "한글 폴더"  # non-ASCII and a space on purpose
        self.root.mkdir()
        self.listed = self.root / "schedules.md"
        self.write(LIST)

    def write(self, text, age=60):
        self.listed.write_text(text, encoding="utf-8")
        old = self.listed.stat().st_mtime - age
        os.utime(self.listed, (old, old))

    def run_cli(self, *args, stdin=b""):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("MISSED_", "CLAUDE_PROJECT"))}
        done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root, env=env,
                              input=stdin, capture_output=True, timeout=60)
        return done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8")

    def hook(self, name, session="s1", **event):
        event.update(hook_event_name=name, session_id=session, cwd=str(self.root))
        return self.run_cli("hook", stdin=json.dumps(event, ensure_ascii=False).encode("utf-8"))

    def cron_list(self, *jobs, session="s1"):
        return self.hook("PostToolUse", session, tool_name="CronList", tool_input={}, tool_response={"jobs": list(jobs)})

    def check(self, *args):
        code, out, _ = self.run_cli("check", "--json", *args)
        return code, json.loads(out)


class ListTest(Case):
    def test_reads_example(self):
        items, problems = ms.read_expected(ROOT / "examples" / "schedules.md")
        self.assertEqual([i["label"] for i in items], ["Morning report", "Weekly cleanup", "Link check"])
        self.assertEqual(problems, [])

    def test_problems_are_reported_not_skipped(self):
        self.write("## [A]\n- cron: `61 * * * *`\n## [B]\n## [C]\n- cron: `1 * * * *`\n## [C]\n- cron: `2 * * * *`\n"
                   "## [D]\n- cron: `3 * * * *`\n- status: paused\n")
        code, report = self.check()
        self.assertEqual(code, ms.BAD_INPUT)
        self.assertEqual(len(report["problems"]), 4)

    def test_code_block_is_ignored(self):
        self.write(LIST + "\n```\n## [Example only]\n- cron: `1 1 * * *`\n```\n")
        self.assertEqual(len(ms.read_expected(self.listed)[0]), 2)

    def test_empty_or_absent_list_is_an_error(self):
        self.write("# nothing here\n")
        self.assertEqual(self.run_cli("check")[0], ms.BAD_INPUT)
        self.listed.unlink()
        self.assertEqual(self.run_cli("check")[0], ms.BAD_INPUT)


class HookTest(Case):
    def test_all_registered_is_silent(self):
        code, out, err = self.cron_list(job("Morning report", "57 8 * * *"), job("Link check", "41 * * * *", job_id="b"))
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertEqual(self.check()[0], ms.OK)

    def test_missing_is_reported_to_claude(self):
        _, out, _ = self.cron_list(job("Link check", "41 * * * *"))
        context = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(context["hookEventName"], "PostToolUse")
        self.assertIn('CronCreate cron="57 8 * * *" prompt="[Morning report] Write it."', context["additionalContext"])
        self.assertEqual(self.check()[0], ms.PROBLEM)

    def test_one_shot_does_not_count(self):
        self.cron_list(job("Morning report", "57 8 * * *", recurring=False), job("Link check", "41 * * * *", job_id="b"))
        self.assertEqual([s["label"] for s in self.check()[1]["missing"]], ["Morning report"])

    def test_changed_time(self):
        self.cron_list(job("Morning report", "57 9 * * *"), job("Link check", "41 * * * *", job_id="b"))
        code, report = self.check()
        self.assertEqual((code, report["changed"][0]["registered_cron"], report["missing"]), (ms.PROBLEM, "57 9 * * *", []))

    def test_create_and_delete_update_the_snapshot(self):
        self.cron_list(job("Link check", "41 * * * *"))
        self.hook("PostToolUse", tool_name="CronCreate", tool_input={"cron": "57 8 * * *", "prompt": "[Morning report] x"},
                  tool_response={"id": "bbbbbbbb", "recurring": True, "maxAgeMs": 2 * 86400000})
        code, report = self.check()
        self.assertEqual((code, report["expiring"][0]["label"]), (ms.OK, "Morning report"))
        # a later list keeps the known expiry
        self.cron_list(job("Link check", "41 * * * *"), job("Morning report", "57 8 * * *", job_id="bbbbbbbb"))
        self.assertEqual(len(self.check()[1]["expiring"]), 1)
        self.hook("PostToolUse", tool_name="CronDelete", tool_input={"id": "bbbbbbbb"}, tool_response={"id": "bbbbbbbb"})
        self.assertEqual(self.check()[0], ms.PROBLEM)

    def test_failed_calls_change_nothing(self):
        self.cron_list(job("Morning report", "57 8 * * *"), job("Link check", "41 * * * *", job_id="b"))
        for tool in ("CronCreate", "CronDelete", "CronList"):
            self.hook("PostToolUse", tool_name=tool, tool_input={"id": "b"}, tool_response="Error: refused")
        self.assertEqual(self.check()[0], ms.OK)

    def test_create_alone_is_not_a_full_list(self):
        self.hook("PostToolUse", tool_name="CronCreate", tool_input={"cron": "57 8 * * *", "prompt": "[Morning report] x"},
                  tool_response={"id": "bbbbbbbb", "recurring": True})
        self.assertEqual(self.check()[0], ms.UNKNOWN)

    def test_ended_session_is_not_trusted(self):
        self.cron_list(job("Morning report", "57 8 * * *"), job("Link check", "41 * * * *", job_id="b"))
        self.hook("SessionEnd", reason="other")
        self.assertEqual(self.check()[0], ms.UNKNOWN)

    def test_two_sessions_share_the_list(self):
        self.cron_list(job("Morning report", "57 8 * * *"))
        self.cron_list(job("Link check", "41 * * * *"), session="s2")
        self.assertEqual(self.check()[0], ms.OK)

    def test_prompt_body_is_not_stored(self):
        self.cron_list({**job("Link check", "41 * * * *"), "prompt": "[Link check] secret-body"})
        text = "".join(p.read_text(encoding="utf-8") for p in (self.root / ".claude").rglob("*.json"))
        self.assertIn("Link check", text)
        self.assertNotIn("secret-body", text)

    def test_session_start(self):
        code, out, _ = self.hook("SessionStart", source="startup")
        self.assertEqual(code, 0)
        self.assertIn("lists 2 recurring", out)
        self.listed.unlink()
        self.assertEqual(self.hook("SessionStart", source="startup")[1], "")

    def test_broken_input_never_blocks(self):
        code, out, err = self.run_cli("hook", stdin=b"not json")
        self.assertEqual((code, out), (1, ""))  # 2 would be treated as blocking
        self.assertIn("missed-schedules", err)

    def test_parallel_creates_are_all_kept(self):
        self.cron_list()
        event = lambda n: json.dumps({  # noqa: E731
            "hook_event_name": "PostToolUse", "session_id": "s1", "cwd": str(self.root), "tool_name": "CronCreate",
            "tool_input": {"cron": f"{n} 1 * * *", "prompt": f"[Job {n}] x"},
            "tool_response": {"id": f"id{n}", "recurring": True}}).encode()
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        running = []
        for n in range(8):
            p = subprocess.Popen([sys.executable, str(SCRIPT), "hook"], stdin=subprocess.PIPE, env=env)
            p.stdin.write(event(n))
            p.stdin.close()
            running.append(p)
        self.assertEqual([p.wait(60) for p in running], [0] * 8)
        self.assertEqual(len(ms.Store(self.root / ".claude" / "missed-schedules").load("s1")["jobs"]), 8)


class UnknownTest(Case):
    def test_nothing_observed(self):
        self.assertEqual(self.check()[0], ms.UNKNOWN)

    def test_old_snapshot(self):
        self.cron_list(job("Morning report", "57 8 * * *"), job("Link check", "41 * * * *", job_id="b"))
        store = ms.Store(self.root / ".claude" / "missed-schedules")
        def age(data):
            data["listed_at"] = (ms.now_utc() - timedelta(hours=25)).isoformat()
            return data
        store.update("s1", age)
        self.assertEqual(self.check()[0], ms.UNKNOWN)
        self.assertEqual(self.check("--max-age", "48")[0], ms.OK)

    def test_list_edited_after_observation(self):
        self.cron_list(job("Morning report", "57 8 * * *"), job("Link check", "41 * * * *", job_id="b"))
        self.write(LIST + "## [Added later]\n- cron: `5 5 * * *`\n", age=-60)
        code, report = self.check()
        self.assertEqual((code, report["missing"], len(report["unconfirmed"])), (ms.UNKNOWN, [], 1))


class ObserveTest(Case):
    def test_example_text(self):
        self.write((ROOT / "examples" / "schedules.md").read_text(encoding="utf-8"))
        code, _, err = self.run_cli("observe", str(ROOT / "examples" / "cronlist.txt"))
        self.assertEqual(code, 0, err)
        code, report = self.check()
        self.assertEqual(code, ms.PROBLEM)
        self.assertEqual([s["label"] for s in report["missing"]], ["Weekly cleanup"])
        self.assertEqual([s["label"] for s in report["changed"]], ["Morning report"])

    def test_cut_label(self):
        self.write("## [A very long label that the printed list cuts]\n- cron: `41 * * * *`\n")
        text = "a1b2c3d4 — Every hour at :41 (recurring) [session-only], next run Jan 5 9:41am: [A very long label that…"
        self.run_cli("observe", "-", stdin=text.encode("utf-8"))
        self.assertEqual(self.check()[0], ms.OK)

    def test_wrong_file_keeps_old_snapshot(self):
        self.run_cli("observe", "-", stdin=json.dumps({"jobs": [job("Morning report", "57 8 * * *"), job("Link check", "41 * * * *")]}).encode())
        self.assertEqual(self.run_cli("observe", "-", stdin=b"hello")[0], ms.BAD_INPUT)
        self.assertEqual(self.check()[0], ms.OK)

    def test_empty_list_means_missing(self):
        self.run_cli("observe", "-", stdin=b"No scheduled jobs.")
        self.assertEqual(self.check()[0], ms.PROBLEM)

    def test_hooks_prints_valid_settings(self):
        code, out, _ = self.run_cli("hooks")
        hooks = json.loads(out)["hooks"]
        self.assertEqual((code, set(hooks)), (0, {"SessionStart", "SessionEnd", "PostToolUse"}))


if __name__ == "__main__":
    unittest.main()

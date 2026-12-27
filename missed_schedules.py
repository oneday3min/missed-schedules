#!/usr/bin/env python3
"""missed-schedules: find schedules you wrote down that are not registered in Claude Code.

Compares a Markdown list of schedules (what should exist) with the jobs that
CronCreate / CronList report (what exists). Python standard library only,
no network access, no model calls. It never creates or deletes a job.

  check     compare the list with what was observed
  observe   store a CronList result you saved by hand (if you do not use hooks)
  hooks     print the hook settings for this machine (prints only)
  hook      entry point for Claude Code hooks (reads JSON on stdin)

Exit codes of check: 0 all registered, 1 missing or changed,
2 bad input, 3 unknown (nothing recent enough to compare with).
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

VERSION = "0.1.0"
OK, PROBLEM, BAD_INPUT, UNKNOWN = 0, 1, 2, 3
UTC = timezone.utc
FIELDS = (("minute", 0, 59), ("hour", 0, 23), ("day of month", 1, 31),
          ("month", 1, 12), ("day of week", 0, 7))
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
DAYS = "SUN MON TUE WED THU FRI SAT".split()
WEEKDAYS = "Sunday Monday Tuesday Wednesday Thursday Friday Saturday".split()


class InputError(Exception):
    """The user's file or arguments cannot be used."""


# ---------------------------------------------------------------- cron

def parse_cron(text):
    """Return a comparable value for a 5-field cron expression, or raise ValueError.

    `0 9 * * 7`, `00 09 * * SUN` and `0 9 * * 0` all give the same value.
    """
    parts = text.split()
    if len(parts) != 5:
        raise ValueError(f"needs 5 fields, has {len(parts)}")
    result = []
    for index, (part, (name, low, high)) in enumerate(zip(parts, FIELDS)):
        names = MONTHS if index == 3 else DAYS if index == 4 else []
        offset = 1 if index == 3 else 0
        values = set()
        for piece in part.split(","):
            body, slash, step = piece.partition("/")
            if slash and (not step.isdecimal() or int(step) == 0):
                raise ValueError(f"{name}: bad step in '{part}'")
            if body == "*":
                first, last = low, 6 if index == 4 else high
            else:
                ends = []
                for end in body.split("-"):
                    if end.upper() in names:
                        ends.append(names.index(end.upper()) + offset)
                    elif end.isdecimal():
                        ends.append(int(end))
                    else:
                        raise ValueError(f"{name}: cannot read '{part}'")
                if len(ends) > 2 or any(not low <= e <= high for e in ends):
                    raise ValueError(f"{name}: '{part}' is outside {low}-{high}")
                first, last = ends[0], ends[-1]
                if slash and len(ends) == 1:
                    last = high
                if first > last:
                    raise ValueError(f"{name}: range '{part}' runs backwards")
            values.update(range(first, last + 1, int(step) if slash else 1))
        if index == 4:
            values = {v % 7 for v in values}
        result.append(tuple(sorted(values)))
    # Cron treats "day of month" and "day of week" differently when one of them is *.
    return tuple(result), parts[2].startswith("*"), parts[4].startswith("*")


def same_cron(a, b):
    try:
        return parse_cron(a) == parse_cron(b)
    except ValueError:
        return False


def cron_from_words(text):
    """Turn the wording CronList prints into cron. None if the wording is not known."""
    text = text.strip()
    try:
        parse_cron(text)
        return text
    except ValueError:
        pass
    m = re.fullmatch(r"Every hour at :(\d{1,2})", text)
    if m:
        return f"{int(m[1])} * * * *"
    m = re.fullmatch(r"Every (day|\w+day) at (\d{1,2}):(\d{2}) (AM|PM)", text)
    if m and (m[1] == "day" or m[1] in WEEKDAYS):
        hour = int(m[2]) % 12 + (12 if m[4] == "PM" else 0)
        day = "*" if m[1] == "day" else WEEKDAYS.index(m[1])
        return f"{int(m[3])} {hour} * * {day}"
    return None


# ------------------------------------------------------- the written list

def label_of(prompt):
    """'[Morning report] Read the ...' -> 'Morning report'. None if there is no label."""
    m = re.match(r"\s*\[([^\]\n]+)\]", prompt or "")
    return " ".join(m[1].split()) if m else None


def read_expected(path):
    """Read the schedule list. Returns (schedules, problems)."""
    try:
        lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise InputError(f"cannot read the schedule list {path}: {error}") from error
    schedules, problems, current, fenced = [], [], None, False

    for number, line in enumerate(lines, 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        if re.match(r"#{1,6} ", line):
            label = label_of(line.lstrip("# "))
            current = None
            if label:
                current = {"label": label, "line": number}
                schedules.append(current)
            continue
        m = re.match(r"\s*[-*] (cron|prompt|owner|status):\s*(.*)$", line, re.I)
        if m and current is not None:
            value = m[2].strip()
            if m[1].lower() != "prompt" and len(value) > 1 and value[0] == value[-1] == "`":
                value = value[1:-1].strip()
            current[m[1].lower()] = value

    kept, seen = [], set()
    for item in schedules:
        where = f"line {item['line']} [{item['label']}]"
        status = item.get("status", "on").lower()
        if status == "off":
            continue
        if status != "on":
            problems.append(f"{where}: status must be on or off, not '{status}'")
            continue
        if not item.get("cron"):
            problems.append(f"{where}: no '- cron:' line")
            continue
        try:
            parse_cron(item["cron"])
        except ValueError as error:
            problems.append(f"{where}: cron `{item['cron']}`: {error}")
            continue
        if item["label"] in seen:
            problems.append(f"{where}: this label is used twice, give each schedule its own")
            continue
        seen.add(item["label"])
        kept.append(item)
    return kept, problems


# ------------------------------------------------------- what was observed

def now_utc():
    return datetime.now(UTC)


def parse_time(text):
    value = datetime.fromisoformat(text)
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def make_job(raw):
    """Keep only what is needed to compare. The prompt body is not stored."""
    prompt = raw.get("prompt") or ""
    label = label_of(prompt)
    job = {"id": str(raw.get("id", "")), "label": label,
           "cron": raw.get("cron") or cron_from_words(raw.get("humanSchedule") or ""),
           "recurring": raw.get("recurring") is True}
    if label is None and prompt.lstrip().startswith("["):
        # Printed lists cut long prompts, so the closing bracket can be lost.
        cut = " ".join(prompt.split("\n")[0].split()).lstrip("[").rstrip("….").strip()
        job["label_start"] = cut[:80]
    return job


LIST_LINE = re.compile(r"\s*([0-9a-f]{6,}) (?:—|-) (.*?) ?\((recurring|one-shot)\).*?:\s+(\S.*)$")


def parse_list_text(text):
    """Read the text CronList prints. Returns jobs, or None if this is not such a list."""
    jobs = []
    for line in text.splitlines():
        m = LIST_LINE.match(line)
        if m:
            jobs.append(make_job({"id": m[1], "humanSchedule": m[2], "prompt": m[4],
                                  "recurring": m[3] == "recurring"}))
    if jobs or re.search(r"no scheduled (jobs|tasks)", text, re.I):
        return jobs
    return None


def parse_list(value):
    """CronList result (object, JSON text or printed text) -> jobs, or None."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return parse_list_text(value)
    if isinstance(value, dict) and isinstance(value.get("jobs"), list):
        value = value["jobs"]
    if isinstance(value, list) and all(isinstance(j, dict) and j.get("id") for j in value):
        return [make_job(j) for j in value]
    return None


class Store:
    """One small JSON file per Claude Code session."""

    def __init__(self, folder):
        self.folder = Path(folder)

    def path(self, session):
        return self.folder / (re.sub(r"[^A-Za-z0-9_-]", "_", session)[:80] + ".json")

    def load(self, session):
        try:
            data = json.loads(self.path(session).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            raise InputError(f"cannot read {self.path(session)}: {error}") from error
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise InputError(f"{self.path(session)} is not a snapshot file")
        return data

    def all(self):
        if not self.folder.is_dir():
            return []
        found = (self.load(p.stem) for p in sorted(self.folder.glob("*.json")))
        return [data for data in found if data]

    def update(self, session, change):
        """Read, change, write under a lock: hooks for parallel tool calls overlap."""
        self.folder.mkdir(parents=True, exist_ok=True)
        ignore = self.folder / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
        target = self.path(session)
        lock = target.with_suffix(".lock")
        deadline = time.monotonic() + 5
        while True:
            try:
                os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                break
            except (FileExistsError, PermissionError):
                try:
                    if time.time() - lock.stat().st_mtime > 30:
                        lock.unlink()  # left behind by a killed process
                        continue
                except OSError:
                    pass
                if time.monotonic() > deadline:
                    raise InputError(f"{lock} is still locked")
                time.sleep(0.02)
        try:
            data = change(self.load(session) or
                          {"session": session, "listed_at": None, "jobs": []})
            temporary = target.with_suffix(".tmp")
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temporary, target)
            return data
        finally:
            lock.unlink(missing_ok=True)

    def record_list(self, session, jobs):
        def change(data):
            expiry = {j["id"]: j["expires_at"] for j in data["jobs"] if j.get("expires_at")}
            for job in jobs:
                if job["id"] in expiry:
                    job["expires_at"] = expiry[job["id"]]
            data.update(jobs=jobs, listed_at=now_utc().isoformat(), changed_at=now_utc().isoformat())
            return data
        return self.update(session, change)

    def record_create(self, session, job):
        def change(data):
            data["jobs"] = [j for j in data["jobs"] if j["id"] != job["id"]] + [job]
            data["changed_at"] = now_utc().isoformat()
            return data
        return self.update(session, change)

    def record_delete(self, session, job_id):
        def change(data):
            data["jobs"] = [j for j in data["jobs"] if j["id"] != job_id]
            data["changed_at"] = now_utc().isoformat()
            return data
        return self.update(session, change)

    def forget(self, session):
        self.path(session).unlink(missing_ok=True)


# --------------------------------------------------------------- compare

def label_matches(schedule, job):
    if job.get("label"):
        return job["label"] == schedule["label"]
    start = job.get("label_start") or ""
    return len(start) >= 10 and schedule["label"].startswith(start)


def compare(expected, snapshots, now=None, max_age=24, warn_days=3, list_changed=None):
    """Compare the list with every usable snapshot.

    A snapshot counts only if a full CronList was seen in that session within
    max_age hours. Otherwise a gap means "not known", never "missing".
    """
    now = now or now_utc()
    usable = [s for s in snapshots if s.get("listed_at")
              and now - parse_time(s["listed_at"]) <= timedelta(hours=max_age)]
    pool = [(s, j) for s in usable for j in s["jobs"] if j.get("recurring")]
    report = {"ok": [], "missing": [], "changed": [], "unlisted": [], "expiring": [],
              "sessions": len(usable), "unknown": None}

    def take(test):
        for pair in pool:
            if test(pair[1]):
                pool.remove(pair)
                return pair
        return None

    left = []
    for schedule in expected:  # exact matches first, so a duplicate cannot steal one
        pair = take(lambda j: label_matches(schedule, j) and same_cron(j.get("cron") or "", schedule["cron"]))
        if not pair:
            left.append(schedule)
            continue
        snapshot, job = pair
        report["ok"].append({**schedule, "session": snapshot["session"], "listed_at": snapshot["listed_at"]})
        if job.get("expires_at"):
            days = (parse_time(job["expires_at"]) - now).total_seconds() / 86400
            if days <= warn_days:
                report["expiring"].append({**schedule, "days_left": round(days, 1)})
    for schedule in left:
        pair = take(lambda j: label_matches(schedule, j))
        if not pair:
            report["missing"].append(schedule)
        elif pair[1].get("cron") is None:  # wording not understood: registered, time not compared
            report["ok"].append({**schedule, "session": pair[0]["session"],
                                 "listed_at": pair[0]["listed_at"], "time_not_compared": True})
        else:
            report["changed"].append({**schedule, "registered_cron": pair[1]["cron"]})
    report["unlisted"] = [{"id": j["id"], "label": j.get("label") or j.get("label_start"),
                           "cron": j.get("cron")} for _, j in pool]

    if expected and not usable:
        report["unknown"] = f"no CronList result from the last {max_age:g} hours"
    elif list_changed and (report["missing"] or report["changed"]):
        latest = max(parse_time(s.get("changed_at") or s["listed_at"]) for s in usable)
        if list_changed > latest:
            report["unknown"] = "the schedule list was edited after the last observation"
    if report["unknown"]:
        report["unconfirmed"] = report["missing"] + report["changed"]
        report["missing"], report["changed"] = [], []
    return report


def exit_code(report, problems):
    if problems:
        return BAD_INPUT
    if report["unknown"]:
        return UNKNOWN
    return PROBLEM if report["missing"] or report["changed"] else OK


def create_call(schedule):
    prompt = f"[{schedule['label']}] {schedule.get('prompt', '')}".strip()
    return (f"CronCreate cron={json.dumps(schedule['cron'])} "
            f"prompt={json.dumps(prompt, ensure_ascii=False)}")


def render(report, problems, total):
    out = []
    for problem in problems:
        out.append(f"BAD ENTRY  {problem}")
    if report["unknown"]:
        out.append(f"UNKNOWN    {report['unknown']}. Call CronList in the session that owns the jobs.")
        for s in report["unconfirmed"]:
            out.append(f"  not confirmed: [{s['label']}] {s['cron']}")
    for s in report["missing"]:
        owner = f" (owner: {s['owner']})" if s.get("owner") else ""
        out += [f"MISSING    [{s['label']}] {s['cron']}{owner}", f"  to register: {create_call(s)}"]
    for s in report["changed"]:
        out.append(f"CHANGED    [{s['label']}] list says {s['cron']}, registered as {s['registered_cron']}")
    for s in report["expiring"]:
        out.append(f"EXPIRING   [{s['label']}] {max(s['days_left'], 0)} days left")
    for s in report["ok"]:
        if s.get("time_not_compared"):
            out.append(f"NOTE       [{s['label']}] is registered, but its time could not be read")
    for j in report["unlisted"]:
        out.append(f"NOT LISTED [{j['label'] or 'no label'}] {j['cron'] or '?'} (id {j['id']})")
    out.append(f"{len(report['ok'])} of {total} schedules confirmed in {report['sessions']} session(s)")
    return "\n".join(out)


# --------------------------------------------------------------- hooks

def locations(root):
    listed = os.environ.get("MISSED_SCHEDULES_FILE")
    state = os.environ.get("MISSED_SCHEDULES_STATE")
    root = Path(root)
    return (root / listed if listed else root / "schedules.md",
            root / state if state else root / ".claude" / "missed-schedules")


def modified(path):
    return datetime.fromtimestamp(Path(path).stat().st_mtime, UTC)


def handle_hook(event):
    """Return the text to print for one hook event, or None."""
    root = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or "."
    listed, folder = locations(root)
    if not listed.is_file():
        return None
    session, name = event.get("session_id"), event.get("hook_event_name")
    if not session:
        return None
    store = Store(folder)

    if name == "SessionEnd":
        store.forget(session)  # its jobs stop with it; a resumed session is listed again
        return None

    if name == "SessionStart":
        expected, problems = read_expected(listed)
        if not expected and not problems:
            return None
        lines = [f"[missed-schedules] {listed.name} lists {len(expected)} recurring schedule(s). "
                 "Jobs live inside one session, so a new session starts with none of them.",
                 "Call CronList once now. Its result is compared with the list automatically."]
        return "\n".join(lines + [f"Bad entry: {p}" for p in problems])

    if name != "PostToolUse":
        return None
    tool, answer = event.get("tool_name"), event.get("tool_response")
    given = event.get("tool_input") or {}
    if tool == "CronCreate" and isinstance(answer, dict) and answer.get("id"):
        job = make_job({**answer, "cron": given.get("cron"), "prompt": given.get("prompt")})
        if job["recurring"] and isinstance(answer.get("maxAgeMs"), (int, float)):
            job["expires_at"] = (now_utc() + timedelta(milliseconds=answer["maxAgeMs"])).isoformat()
        store.record_create(session, job)
        return None
    if tool == "CronDelete" and isinstance(answer, dict) and given.get("id"):
        store.record_delete(session, str(given["id"]))
        return None
    if tool != "CronList":
        return None
    jobs = parse_list(answer)
    if jobs is None:
        return None
    store.record_list(session, jobs)
    expected, problems = read_expected(listed)
    report = compare(expected, store.all())
    if not (problems or report["missing"] or report["changed"] or report["expiring"]):
        return None
    text = ("[missed-schedules] Comparison with " + listed.name + ":\n"
            + render(report, problems, len(expected))
            + "\nTell the user what is missing or changed. Register a job only if the user wants it.")
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                              "additionalContext": text}}, ensure_ascii=False)


def hook_settings():
    entry = {"type": "command", "command": sys.executable,
             "args": [str(Path(__file__).resolve()), "hook"]}
    plain = [{"hooks": [entry]}]
    return {"hooks": {"SessionStart": plain, "SessionEnd": plain,
                      "PostToolUse": [{"matcher": "CronCreate|CronDelete|CronList", "hooks": [entry]}]}}


# --------------------------------------------------------------- command line

def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="missed_schedules.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=VERSION)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="compare the list with what was observed")
    check.add_argument("--max-age", type=float, default=24, metavar="HOURS",
                       help="how old a CronList result may be (default 24)")
    check.add_argument("--warn-days", type=float, default=3, metavar="DAYS",
                       help="report jobs that expire within this many days (default 3)")
    check.add_argument("--json", action="store_true", help="print JSON")
    observe = commands.add_parser("observe", help="store a saved CronList result")
    observe.add_argument("file", help="file with the CronList output, or - for stdin")
    observe.add_argument("--session", default="manual", help="name for this session (default manual)")
    for command in (check, observe):
        command.add_argument("--expected", metavar="FILE", help="schedule list (default schedules.md)")
        command.add_argument("--state", metavar="DIR", help="snapshots (default .claude/missed-schedules)")
    commands.add_parser("hooks", help="print the hook settings for this machine")
    commands.add_parser("hook", help="called by Claude Code")
    args = parser.parse_args(argv)

    if args.command == "hooks":
        print(json.dumps(hook_settings(), indent=2, ensure_ascii=False))
        return OK

    if args.command == "hook":
        try:  # a broken check must never stop the session
            text = handle_hook(json.loads(sys.stdin.buffer.read().decode("utf-8")))
            if text:
                print(text)
        except Exception as error:
            print(f"missed-schedules: {type(error).__name__}: {error}", file=sys.stderr)
            return PROBLEM  # shown as a non-blocking hook error
        return OK

    try:
        listed, folder = locations(".")
        listed, folder = args.expected or listed, args.state or folder
        store = Store(folder)
        if args.command == "observe":
            try:
                raw = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
                jobs = parse_list(raw.decode("utf-8-sig"))
            except (OSError, UnicodeDecodeError) as error:
                raise InputError(f"cannot read {args.file}: {error}") from error
            if jobs is None:
                raise InputError("no CronList lines found, the old snapshot was kept")
            store.record_list(args.session, jobs)
            print(f"stored {len(jobs)} job(s) for session '{args.session}'")
            return OK
        expected, problems = read_expected(listed)
        if not expected and not problems:
            raise InputError(f"no schedules found in {listed}")
        report = compare(expected, store.all(), max_age=args.max_age,
                         warn_days=args.warn_days, list_changed=modified(listed))
    except InputError as error:
        print(f"error: {error}", file=sys.stderr)
        return BAD_INPUT
    code = exit_code(report, problems)
    if args.json:
        print(json.dumps({**report, "problems": problems, "exit_code": code}, ensure_ascii=False, indent=2))
    else:
        print(render(report, problems, len(expected)))
    return code


if __name__ == "__main__":
    sys.exit(main())

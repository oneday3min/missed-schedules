# missed-schedules

**English** · [简体中文](README.zh-CN.md) · [한국어](README.ko.md)

Finds recurring jobs that you wrote down but that are not registered in your Claude Code session.

Jobs made with `CronCreate` belong to one session. Start a new session and they are gone, with no error. A job that was agreed on in chat but never created looks the same: nothing happens. This tool compares a Markdown list of the jobs you expect with the jobs `CronList` reports.

```
MISSING    [Weekly cleanup] 23 17 * * FRI
  to register: CronCreate cron="23 17 * * FRI" prompt="[Weekly cleanup] List merged branches that can be deleted. Do not delete them."
CHANGED    [Morning report] list says 57 8 * * 1-5, registered as 57 9 * * 1-5
1 of 3 schedules confirmed in 1 session(s)
```

This is the output for the files in [`examples/`](examples).

- One Python file, standard library only. No network access and no model calls. The hook messages do add a few lines to Claude's context.
- It never creates or deletes a job. It prints the call, and you decide.
- "Missing" and "not known" are separate results.

## Install

You need Python 3.9 or newer. In your project folder:

```bash
git clone https://github.com/oneday3min/missed-schedules .claude/skills/missed-schedules
```

Write `schedules.md` in the project root:

```markdown
## [Morning report]
- cron: `57 8 * * 1-5`
- owner: docs session
- prompt: Read the new issues and write a short summary.
```

The prompt of the registered job must start with the same label, here `[Morning report]`. `owner` is optional. `- status: off` keeps an entry without checking it.

### With hooks (recommended)

```bash
python .claude/skills/missed-schedules/missed_schedules.py hooks
```

This prints settings with the paths of your machine and changes nothing. Merge them into `.claude/settings.local.json` yourself, then start a new session.

| When | What happens |
|---|---|
| A session starts | Claude is told how many jobs the list has and is asked to call `CronList` |
| `CronList` runs | The result is stored and compared. Claude sees a message only if something is missing, changed or about to expire |
| `CronCreate` or `CronDelete` runs | The stored result is updated |
| The session ends | Its stored result is deleted, because its jobs stopped |

### Without hooks

Save the output of `CronList` to a file, then:

```bash
python .claude/skills/missed-schedules/missed_schedules.py observe cronlist.txt
python .claude/skills/missed-schedules/missed_schedules.py check
```

## Exit codes of `check`

| Code | Meaning |
|---|---|
| 0 | Every job in the list is registered |
| 1 | A job is missing or has a different time |
| 2 | The list or a file cannot be read |
| 3 | Not known: no `CronList` result from the last 24 hours, or the list was edited after it |

`--max-age HOURS` changes the 24 hours, `--warn-days DAYS` changes the expiry warning (3 days), and `--json` prints JSON.

## Checking from outside Claude Code

If every session stops, for example at a usage limit, a check that runs inside a session stops too. Run `check` from cron or Windows Task Scheduler, with the project folder as the working directory, and alert on any code other than 0:

```
0 10 * * * cd /path/to/project && python3 .claude/skills/missed-schedules/missed_schedules.py check || your-alert-command
```

The 24 hours are counted from the last `CronList` call. Add one daily job to your list whose prompt is "Call CronList". When that job stops, `check` changes to code 3 within a day.

## Similar tools

On 27 December 2026 we read the documentation of 19 public repositories, and the code of the closest ones. None of these 19 compared a written list with the jobs registered in a Claude Code session. We may have missed others.

| Tool | What it does | Difference |
|---|---|---|
| [agent-schedule-guard](https://github.com/Konoyo-014/agent-schedule-guard) | Stops a turn that says "I'll check in 60 seconds" without setting a timer | Works within a turn and has no list of expected jobs. Use it for promises made in chat |
| [clock-out](https://github.com/nias2734-wq/clock-out) | Records `CronCreate` jobs, renews them, and wakes closed sessions (Windows) | Better at keeping jobs alive. Has no list, so it cannot know about a job that was never created |
| [claude-code-scheduler](https://github.com/jshchnz/claude-code-scheduler) | Runs Claude jobs from launchd, crontab or Task Scheduler. Its status command compares its own task file with that scheduler | Same idea for its own jobs. Those run without an open session. Does not look at `CronCreate` jobs |
| [cronproof](https://github.com/tomlen045/cronproof), [cronix](https://github.com/awbx/cronix) | Compare a baseline or manifest with the actual jobs | Same idea for crontab and other schedulers, not for session jobs |
| [ai-agent-fleet-monitor](https://github.com/waltermitas/ai-agent-fleet-monitor) | Finds runs that never started or never finished | Checks runs. This tool checks registration |

## What has been tested

- 29 automated tests on Windows 11 with Python 3.9, 3.12 and 3.14. macOS and Linux have not been tested.
- The hooks ran in one non-interactive session (`claude -p`, Claude Code 2.1.358, Windows): the missing job was reported and the stored result was removed at the end. They have not been tested in an interactive session.
- An earlier internal version, without hooks, was in use for one week and ran on 6 of 7 days. It found 0 really missing jobs and raised 6 false alarms: 4 from job titles cut short in the printed list, 1 from a one-shot job read as recurring, 1 from an old list. This version reads the full tool result and reports old data as "not known", which is meant to prevent these. It has no long-term use yet.

## Limits

- Only recurring jobs are checked, not one-shot reminders.
- It does not check that a job ran or did its work.
- If a session crashes, the end hook may not run. Its last result then counts until it is 24 hours old.
- Labels must match exactly. Text output that is worded in an unknown way is matched by label, and the time is reported as not compared.
- Stored files hold job ids, labels, times and expiry dates, not prompts. They are in `.claude/missed-schedules/`, which ignores itself in git.
- `schedules.md` is shown to Claude. In a repository you do not trust, read it before you turn on the hooks.

## Tests

```bash
python tests/test_missed_schedules.py
```

## License

[MIT](LICENSE)

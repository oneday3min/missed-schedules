# missed-schedules

[English](README.md) · **简体中文** · [한국어](README.ko.md)

找出你写在清单里、但没有在 Claude Code 会话中注册的周期任务。

用 `CronCreate` 创建的任务只属于一个会话。新开一个会话，这些任务就没有了，也不会报错。聊天里说好要建、实际却没有创建的任务也一样：什么都不会发生。本工具把一份 Markdown 任务清单与 `CronList` 返回的任务逐一对比。

```
MISSING    [Weekly cleanup] 23 17 * * FRI
  to register: CronCreate cron="23 17 * * FRI" prompt="[Weekly cleanup] List merged branches that can be deleted. Do not delete them."
CHANGED    [Morning report] list says 57 8 * * 1-5, registered as 57 9 * * 1-5
1 of 3 schedules confirmed in 1 session(s)
```

以上是用 [`examples/`](examples) 里的文件得到的输出：`MISSING` 表示没有注册，`CHANGED` 表示时间与清单不同。程序输出只有英文。

- 只有一个 Python 文件，只用标准库。不联网，不调用模型。钩子消息会在 Claude 的上下文里增加几行文字。
- 不会创建或删除任何任务，只打印出命令，由你决定。
- “缺失”和“无法确定”是两种不同的结果。

## 安装

需要 Python 3.9 或更高版本。在项目目录中运行：

```bash
git clone https://github.com/oneday3min/missed-schedules .claude/skills/missed-schedules
```

在项目根目录编写 `schedules.md`：

```markdown
## [Morning report]
- cron: `57 8 * * 1-5`
- owner: docs session
- prompt: Read the new issues and write a short summary.
```

注册任务时，提示词必须以相同的标签开头，这里是 `[Morning report]`。标签可以用中文。`owner`（负责人）可以省略。写上 `- status: off` 的条目会保留，但不检查。

### 使用钩子（推荐）

```bash
python .claude/skills/missed-schedules/missed_schedules.py hooks
```

该命令会打印带有本机路径的配置，不修改任何文件。请自行合并到 `.claude/settings.local.json`，然后新开一个会话。

| 时机 | 动作 |
|---|---|
| 会话开始 | 告诉 Claude 清单里有几个任务，并让它调用 `CronList` |
| 运行 `CronList` | 保存结果并对比。只有出现缺失、时间不同或即将过期时，Claude 才会看到消息 |
| 运行 `CronCreate` 或 `CronDelete` | 更新已保存的结果 |
| 会话结束 | 删除该会话的结果，因为它的任务已经停止 |

### 不使用钩子

把 `CronList` 的输出保存为文件，然后运行：

```bash
python .claude/skills/missed-schedules/missed_schedules.py observe cronlist.txt
python .claude/skills/missed-schedules/missed_schedules.py check
```

## `check` 的退出码

| 代码 | 含义 |
|---|---|
| 0 | 清单里的任务都已注册 |
| 1 | 有任务缺失，或时间不同 |
| 2 | 清单或文件无法读取 |
| 3 | 无法确定：最近 24 小时内没有 `CronList` 结果，或清单在那之后被修改过 |

`--max-age HOURS` 修改 24 小时这个期限，`--warn-days DAYS` 修改过期提醒的天数（默认 3 天），`--json` 输出 JSON。

## 在 Claude Code 之外检查

如果所有会话都停了，例如达到用量上限，在会话里运行的检查也会一起停。可以用 cron 或 Windows 任务计划程序运行 `check`，工作目录设为项目目录，退出码不是 0 就发出提醒：

```
0 10 * * * cd /path/to/project && python3 .claude/skills/missed-schedules/missed_schedules.py check || your-alert-command
```

24 小时从最近一次调用 `CronList` 算起。建议在清单里加一个每天运行的任务，提示词写“调用 CronList”。这个任务一旦停止，`check` 会在一天内变为退出码 3。

## 类似工具

2026 年 12 月 27 日，我们阅读了 19 个公开仓库的文档，并查看了其中最接近的几个的代码。在这 19 个里，没有一个会把书面清单与 Claude Code 会话中已注册的任务进行对比。可能还有我们没找到的工具。

| 工具 | 作用 | 区别 |
|---|---|---|
| [agent-schedule-guard](https://github.com/Konoyo-014/agent-schedule-guard) | 当 Claude 说“60 秒后再看”却没有设置定时器时，拦下这一轮 | 只看单轮对话，没有预期任务清单。要检查聊天中的口头承诺，请用它 |
| [clock-out](https://github.com/nias2734-wq/clock-out) | 记录 `CronCreate` 任务、自动续期，并唤醒已关闭的会话（Windows） | 更擅长让任务持续运行。它没有清单，因此不知道从未创建过的任务 |
| [claude-code-scheduler](https://github.com/jshchnz/claude-code-scheduler) | 通过 launchd、crontab 或任务计划程序运行 Claude 任务。它的状态命令会把自己的任务文件与调度器对比 | 思路相同，但只针对它自己的任务。这些任务不需要打开会话。它不检查 `CronCreate` 任务 |
| [cronproof](https://github.com/tomlen045/cronproof)、[cronix](https://github.com/awbx/cronix) | 把基线或清单与实际任务对比 | 思路相同，但对象是 crontab 等调度器，不是会话任务 |
| [ai-agent-fleet-monitor](https://github.com/waltermitas/ai-agent-fleet-monitor) | 找出没有启动或没有结束的运行 | 它检查运行情况，本工具检查是否注册 |

## 测试情况

- 29 项自动测试，环境为 Windows 11、Python 3.9、3.12 和 3.14。未在 macOS 和 Linux 上测试。
- 钩子在一个非交互会话中运行过（`claude -p`，Claude Code 2.1.358，Windows）：报告了缺失的任务，会话结束时删除了保存的结果。尚未在交互式会话中测试。
- 早期的内部版本没有钩子，使用了一周，7 天中运行了 6 天。真正缺失的任务为 0 个，误报 6 次：4 次是因为打印的列表截断了标题，1 次是把一次性任务当成周期任务，1 次是因为列表过旧。当前版本读取完整的工具结果，并把过旧的数据报告为“无法确定”，目的就是避免这些误报。当前版本还没有经过长期使用。

## 局限

- 只检查周期任务，不检查一次性提醒。
- 不检查任务是否运行过，也不检查是否完成了工作。
- 会话崩溃时，结束钩子可能不会运行。它最后的结果在满 24 小时之前仍然有效。
- 标签必须完全一致。如果文字输出里的时间写法无法识别，则只按标签匹配，并说明时间没有对比。
- 保存的文件包含任务 ID、标签、时间和过期日期，不包含提示词。文件位于 `.claude/missed-schedules/`，该目录会让 git 忽略自己。
- `schedules.md` 的内容会显示给 Claude。对于不信任的仓库，请先阅读该文件再启用钩子。

## 运行测试

```bash
python tests/test_missed_schedules.py
```

## 许可证

[MIT](LICENSE)

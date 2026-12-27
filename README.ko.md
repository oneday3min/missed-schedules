# missed-schedules

[English](README.md) · [简体中文](README.zh-CN.md) · **한국어**

적어 두었지만 Claude Code 세션에 걸려 있지 않은 반복 예약을 찾습니다.

`CronCreate`로 만든 예약은 세션 하나에만 속합니다. 새 세션을 열면 오류 없이 사라집니다. 대화에서 하기로 했지만 실제로 만들지 않은 예약도 겉으로는 똑같습니다. 아무 일도 일어나지 않습니다. 이 도구는 마크다운에 적은 예약 목록과 `CronList`가 알려 주는 예약을 맞대어 봅니다.

```
MISSING    [Weekly cleanup] 23 17 * * FRI
  to register: CronCreate cron="23 17 * * FRI" prompt="[Weekly cleanup] List merged branches that can be deleted. Do not delete them."
CHANGED    [Morning report] list says 57 8 * * 1-5, registered as 57 9 * * 1-5
1 of 3 schedules confirmed in 1 session(s)
```

[`examples/`](examples) 파일로 돌린 출력입니다. `MISSING`은 안 걸린 것, `CHANGED`는 시각이 목록과 다른 것입니다. 프로그램 출력은 영어만 나옵니다.

- 파이썬 파일 하나이고 표준 라이브러리만 씁니다. 인터넷에 접속하지 않고 모델도 부르지 않습니다. 훅이 보내는 글 몇 줄은 Claude의 대화에 들어갑니다.
- 예약을 만들거나 지우지 않습니다. 명령만 보여 주고 결정은 사람이 합니다.
- 「빠짐」과 「모름」을 나눠서 알립니다.

## 설치

파이썬 3.9 이상이 필요합니다. 프로젝트 폴더에서 실행합니다.

```bash
git clone https://github.com/oneday3min/missed-schedules .claude/skills/missed-schedules
```

프로젝트 맨 위 폴더에 `schedules.md`를 적습니다.

```markdown
## [Morning report]
- cron: `57 8 * * 1-5`
- owner: docs session
- prompt: Read the new issues and write a short summary.
```

예약을 걸 때 프롬프트는 같은 이름표(여기서는 `[Morning report]`)로 시작해야 합니다. 이름표는 한국어로 적어도 됩니다. `owner`(담당)는 빼도 됩니다. `- status: off`를 적은 항목은 남겨 두되 검사하지 않습니다.

### 훅으로 쓰기(추천)

```bash
python .claude/skills/missed-schedules/missed_schedules.py hooks
```

내 컴퓨터 경로가 들어간 설정을 출력만 하고 아무것도 바꾸지 않습니다. 직접 `.claude/settings.local.json`에 합친 뒤 새 세션을 엽니다.

| 언제 | 하는 일 |
|---|---|
| 세션 시작 | 목록에 예약이 몇 개인지 Claude에게 알리고 `CronList`를 부르게 함 |
| `CronList` 실행 | 결과를 저장하고 비교함. 빠짐·시각 다름·만료 임박이 있을 때만 Claude에게 보임 |
| `CronCreate`·`CronDelete` 실행 | 저장한 결과를 고침 |
| 세션 끝 | 예약도 멈췄으므로 그 세션의 결과를 지움 |

### 훅 없이 쓰기

`CronList` 출력을 파일로 저장한 뒤 실행합니다.

```bash
python .claude/skills/missed-schedules/missed_schedules.py observe cronlist.txt
python .claude/skills/missed-schedules/missed_schedules.py check
```

## `check` 종료 코드

| 코드 | 뜻 |
|---|---|
| 0 | 목록의 예약이 모두 걸려 있음 |
| 1 | 빠졌거나 시각이 다른 예약이 있음 |
| 2 | 목록이나 파일을 읽을 수 없음 |
| 3 | 모름: 최근 24시간 안의 `CronList` 결과가 없거나 그 뒤에 목록을 고침 |

`--max-age HOURS`는 24시간 기준을, `--warn-days DAYS`는 만료 알림 기준(3일)을 바꿉니다. `--json`은 JSON으로 출력합니다.

## Claude Code 밖에서 점검하기

사용 한도 등으로 세션이 모두 멈추면 세션 안에서 도는 점검도 같이 멈춥니다. cron이나 Windows 작업 스케줄러에서 프로젝트 폴더를 작업 폴더로 두고 `check`를 돌립니다. 코드가 0이 아니면 알리게 하세요.

```
0 10 * * * cd /path/to/project && python3 .claude/skills/missed-schedules/missed_schedules.py check || your-alert-command
```

24시간은 마지막으로 `CronList`를 부른 때부터 셉니다. 「CronList를 부른다」는 하루 한 번짜리 예약을 목록에 넣어 두세요. 그 예약이 멈추면 하루 안에 `check`가 코드 3으로 바뀝니다.

## 비슷한 도구

2026년 12월 27일에 공개 저장소 19개의 설명서를 읽고 가장 가까운 것들은 코드도 확인했습니다. 이 19개 중에는 적어 둔 목록과 Claude Code 세션에 걸린 예약을 맞대는 것이 없었습니다. 우리가 못 찾은 도구가 있을 수 있습니다.

| 도구 | 하는 일 | 다른 점 |
|---|---|---|
| [agent-schedule-guard](https://github.com/Konoyo-014/agent-schedule-guard) | 타이머를 걸지 않고 「60초 뒤에 볼게요」라고만 하면 그 턴을 막음 | 한 턴 안에서만 봄. 있어야 할 예약 목록이 없음. 말로만 한 약속은 이 도구로 잡으세요 |
| [clock-out](https://github.com/nias2734-wq/clock-out) | `CronCreate` 예약을 기록·갱신하고 닫힌 세션을 깨움(Windows) | 예약을 살려 두는 일은 더 잘함. 목록이 없어 처음부터 만들지 않은 예약은 알 수 없음 |
| [claude-code-scheduler](https://github.com/jshchnz/claude-code-scheduler) | launchd·crontab·작업 스케줄러로 Claude 작업을 돌림. 상태 명령이 자기 작업 파일과 그 스케줄러를 비교함 | 같은 발상이지만 자기 작업만 봄. 그 작업은 세션을 열어 두지 않아도 돎. `CronCreate` 예약은 보지 않음 |
| [cronproof](https://github.com/tomlen045/cronproof), [cronix](https://github.com/awbx/cronix) | 기준 목록과 실제 예약을 비교 | 같은 발상이지만 세션 예약이 아니라 crontab 같은 스케줄러가 대상 |
| [ai-agent-fleet-monitor](https://github.com/waltermitas/ai-agent-fleet-monitor) | 시작하지 않았거나 끝나지 않은 실행을 찾음 | 실행을 봄. 이 도구는 걸려 있는지를 봄 |

## 시험한 것

- 자동 시험 29개를 Windows 11, 파이썬 3.9·3.12·3.14에서 돌렸습니다. macOS와 Linux에서는 시험하지 않았습니다.
- 훅은 비대화형 세션 하나(`claude -p`, Claude Code 2.1.358, Windows)에서 돌려 봤습니다. 대화형 창에서는 아직 시험하지 않았습니다. 빠진 예약을 알렸고 세션이 끝날 때 저장한 결과가 지워졌습니다.
- 훅이 없던 이전 내부판은 1주 동안 썼고 7일 중 6일 돌았습니다. 진짜 빠진 예약은 0건, 잘못 울린 것은 6건입니다. 4건은 출력된 목록에서 제목이 잘려서, 1건은 한 번짜리 예약을 반복으로 읽어서, 1건은 목록이 오래돼서 생겼습니다. 지금 판은 이를 막으려고 도구 결과 전체를 읽고 오래된 자료는 「모름」으로 알립니다. 지금 판을 오래 써 본 기록은 아직 없습니다.

## 한계

- 반복 예약만 봅니다. 한 번짜리 알림은 보지 않습니다.
- 예약이 실제로 돌았는지, 일을 제대로 했는지는 보지 않습니다.
- 세션이 비정상으로 꺼지면 종료 훅이 안 돌 수 있습니다. 그때는 마지막 결과가 24시간이 될 때까지 유효한 것으로 셉니다.
- 이름표는 정확히 같아야 합니다. 글로 된 출력에서 시각 표현을 읽지 못하면 이름표만 맞대고 시각은 비교하지 못했다고 알립니다.
- 저장 파일에는 예약 id·이름표·시각·만료일이 들어가고 프롬프트는 들어가지 않습니다. 위치는 `.claude/missed-schedules/`이고 git에 올라가지 않게 되어 있습니다.
- `schedules.md` 내용은 Claude에게 보입니다. 믿을 수 없는 저장소라면 훅을 켜기 전에 그 파일을 먼저 읽으세요.

## 시험 돌리기

```bash
python tests/test_missed_schedules.py
```

## 라이선스

[MIT](LICENSE)

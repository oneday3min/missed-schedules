# Schedules

Each heading in square brackets is one schedule. The job's prompt must start with the same label.

## [Morning report]
- cron: `57 8 * * 1-5`
- owner: docs session
- prompt: Read the new issues and write a short summary to reports/today.md.

## [Weekly cleanup]
- cron: `23 17 * * FRI`
- prompt: List merged branches that can be deleted. Do not delete them.

## [Link check]
- cron: `41 * * * *`
- prompt: Check the links in docs/ and report the broken ones.

## [Old newsletter]
- cron: `0 7 * * *`
- status: off

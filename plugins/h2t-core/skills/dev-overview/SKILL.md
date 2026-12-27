---
name: dev-overview
description: "Cross-project dev dashboard: progress toward goals, activity status, open issues. Weekly review and planning tool. Triggers: 'dev overview', 'project overview', 'all projects', 'weekly review', 'где я нахожусь по проектам', 'h2t:dev-overview'."
compatibility: "Claude Code"
metadata:
  author: lichtpfad
  version: 1.1.0
---

# Dev Overview

Cross-project dashboard showing progress toward goals and movement across all active repos.
**Not a session tool** — use `h2t-core:session-start` for that. This is a weekly/on-demand review.

<!-- version-check:begin -->
## Version check

Run this before any other command of this skill:

```bash
h2t-ops version --expect 4.1.3 --json
```

Act on the result, in this order:

1. JSON with `"ok": true` — continue.
2. JSON with `"ok": false` — show the user `error.hint` as it is and stop this skill until
   it is resolved. Do not run anything the hint names unless the user asks you to: on
   `reason: path` it is a command for the user to decide on. `error.details.reason` names the
   case: `not_installed`, `version` or `path`.
3. `command not found` — read `~/.h2t/run/install.env`
   (`grep -E '^(STATE|H2T_HOOK)=' ~/.h2t/run/install.env`). With `STATE=ready` the install
   is fine and PATH does not reach it: show the directory of the `H2T_HOOK=` path, ask the
   user to restart the harness, and offer `uv tool update-shell` for them to run. Without
   it there is no install: give the user `uvx --isolated --python 3.12.11 --managed-python -c "https://github.com/lichtpfad/h2t-skills/releases/download/v4.1.3/constraints.txt" --from "h2t-ops @ https://github.com/lichtpfad/h2t-skills/releases/download/v4.1.3/h2t_ops-4.1.3-py3-none-any.whl" h2t-setup sync`.
4. Anything else (a non-zero exit without JSON, the usage text of an older CLI) — give the
   user `uvx --isolated --python 3.12.11 --managed-python -c "https://github.com/lichtpfad/h2t-skills/releases/download/v4.1.3/constraints.txt" --from "h2t-ops @ https://github.com/lichtpfad/h2t-skills/releases/download/v4.1.3/h2t_ops-4.1.3-py3-none-any.whl" h2t-setup sync`.
<!-- version-check:end -->

## Collect

One command builds the whole dashboard: the repository list, GitHub state per repository,
the last session per project and the activity class.

```bash
h2t-ops sessions overview --json
```

`result` holds:

| field | what it is |
|-------|------------|
| `source` | where the repository list came from: `domains` (domains.yaml `github:` and `github_repos:`), `sessions` (the `origin` remote of repositories sessions ran in), `gh` (the signed-in account's repositories, quiet ones dropped) |
| `repos[]` | one row per repository, already sorted: active, slow, stalled; within a class most open issues first |
| `repos[].milestone` | the open milestone with the most open issues: `title`, `closed`, `total`; `null` when there is none |
| `repos[].open_issues`, `top_issues` | open issue count and the three newest open issues |
| `repos[].last_session`, `days_since_session`, `activity` | newest session record of the project on any machine, and its class: `active` 3 days or less, `slow` 4 to 14, `stalled` older or never |
| `repos[].label`, `listed_as` | project label, and `github_repos` when the repository came from that list |
| `repos[].error` | why gh could not read this repository; the other fields are `null` then |
| `summary` | `open_issues`, `repos`, `errors`, `most_progress` (`repo`, `percent`), `discovery_error` (why gh could not list the account's repositories, when no other source named any; `null` otherwise) |

Without `--json` the command prints the same dashboard as a table, grouped by class, with
a ten-cell progress bar per milestone. Show that table to the user when no further
judgement is needed.

## Present

Show the dashboard grouped as the command groups it: Active, Slow, Stalled, then a
summary. Your judgement goes on top of the command's numbers:

- If this session works on one of the listed repositories, show it as active today,
  whatever its last record says.
- Show at most 3 open issues per repository inline; the full list is available on request.
- A repository without an open milestone shows its open issue count instead of a bar.
- A repository listed as `github_repos` shows its project label in parentheses.
- A row with `error` stays in the dashboard with the error text; do not drop it.
- If `summary.discovery_error` is set, say that first: the dashboard is empty because gh
  could not list repositories, not because there are none.
- In the summary, name the repository that needs attention most: a stalled one with many
  open issues, and say how long it has been stalled.

## Offer Next Action

After presenting the dashboard, ask:

```
Хочешь:
1. Развернуть полный список issues по {repo}?
2. Запустить /h2t-core:session-start для {most-active-repo}?
3. Посмотреть последний handoff по {stalled-repo}?
```

## Common Mistakes

| Mistake | Fix |
|---------|-----|
| Show handoff "What Remains" as tasks | Use the command's open issues only |
| Recompute classes or progress by hand | Take `activity` and `milestone` from the command |
| Drop a repository whose row has `error` | Show it with the error text |

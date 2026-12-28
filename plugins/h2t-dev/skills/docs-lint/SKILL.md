---
name: docs-lint
description: >-
  Audit and maintain documentation/structure health in h2t-stack repos.
  Full pipeline: sniff → gate → analyze → plan → issues → fixes → validate.
  Scoped to repos using Claude Code + h2t standards.
compatibility: "Claude Code"
metadata:
  author: lichtpfad
  version: 2.0.0
---

# docs-lint v2

Scope: h2t-stack repos (Claude Code, `.claude/rules/`, `docs/superpowers/`, h2t standards).

<!-- version-check:begin -->
## Version check

Run this before any other command of this skill:

```bash
h2t-ops version --expect 4.2.0 --json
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
   it there is no install: give the user `uvx --isolated --python 3.12.11 --managed-python -c "https://github.com/lichtpfad/h2t-skills/releases/download/v4.2.0/constraints.txt" --from "h2t-ops @ https://github.com/lichtpfad/h2t-skills/releases/download/v4.2.0/h2t_ops-4.2.0-py3-none-any.whl" h2t-setup sync`.
4. Anything else (a non-zero exit without JSON, the usage text of an older CLI) — give the
   user `uvx --isolated --python 3.12.11 --managed-python -c "https://github.com/lichtpfad/h2t-skills/releases/download/v4.2.0/constraints.txt" --from "h2t-ops @ https://github.com/lichtpfad/h2t-skills/releases/download/v4.2.0/h2t_ops-4.2.0-py3-none-any.whl" h2t-setup sync`.
<!-- version-check:end -->

## Variables

The linter is the `h2t-docs-lint` command; no interpreter or script path is involved.

```bash
ROOT="${1:-.}"
DRY_RUN="${2:-}"   # pass "--dry-run" to skip issue creation and commits
```

## Phase 1: Sniff (automatic)

Run in parallel:

```bash
git -C "$ROOT" ls-files --cached --others --exclude-standard 2>/dev/null | head -500
h2t-docs-lint doctor --json --root "$ROOT" 2>/dev/null
cat "$ROOT/CLAUDE.md" 2>/dev/null | head -80
cat "$ROOT/.h2t/docs-lint.yaml" 2>/dev/null
ls "$ROOT/.claude/rules/" 2>/dev/null
```

Also read first 30 lines of `pyproject.toml` or `package.json` if present.

If a reference is missing from `references/`, skip that dimension and log:
`[dim-N] reference missing — skipped`.

**Autodetect project_type** (first match):
1. `.h2t/docs-lint.yaml` → `project_type`
2. `CLAUDE.md` first 50 lines — keyword scan
3. `pyproject.toml` + `plugins/` → `plugin-pack`
4. `pyproject.toml` only → `standalone-tool`
5. `package.json` → `frontend-tool`
6. Default → `unknown`

Output exactly 3 lines:
```
Тип: <project_type>, <organic-grow|structured|greenfield>
Состояние: <1-line summary>
Сигнал: <порядок|хаос|зрелый> → рекомендую (<stage>)
```

## Phase 2: Gate — ONE question

```
Стадия проекта:
(1) cleanup   — organic-grow, нужен полный аудит
(2) mature    — стабильная структура, maintenance lint
(3) greenfield — новый репо, setup-ориентированный аудит
(4) archived  — read-only, только анализ
```

---

## Branch: Maintenance (stage 2)

`doctor` keeps the run history in `.h2t/lint-state.jsonl` itself: `--since-last` adds a
`delta` field (finding ids `fixed`, `remaining` and `new` against the last recorded run),
and `--record` appends this run. Do not read or write that file by hand.

1. Compare with the last recorded run:

   ```bash
   h2t-docs-lint doctor --json --root "$ROOT" --since-last
   ```

   `delta` is `null`: there is no recorded run. Say "No previous state, running full audit
   instead." and continue as stage (1) cleanup. Otherwise show each id of `delta.new` as
   `  [NEW] <id>`, and the counts of `delta.fixed` and `delta.remaining`. With
   `delta.complete` false, add "comparison incomplete" and `delta.incomplete_reasons`.

2. Apply safe fixes and record the state after them:

   ```bash
   h2t-docs-lint fix-safe --root "$ROOT"
   h2t-docs-lint doctor --json --root "$ROOT" --record
   ```

---

## Branch: Full Audit (stages 1, 3, 4)

### Step A: Pre-flight

```bash
# Dirty worktree — warn on ANY uncommitted changes
DIRTY=$(git -C "$ROOT" status --porcelain 2>/dev/null | grep -v '^??' | head -1)
if [ -n "$DIRTY" ]; then
  BRANCH=$(git -C "$ROOT" branch --show-current 2>/dev/null)
  echo "WARNING: uncommitted changes on branch '$BRANCH'. Continue? (y/n)"
  # Wait for user input — do not proceed if 'n'
fi

# gh auth (skip issue creation if fails)
GH_AUTH_OK=0
gh auth status 2>/dev/null && GH_AUTH_OK=1 || echo "gh auth failed — issues will be skipped"

# Duplicate issue check
[ "$GH_AUTH_OK" = "1" ] && \
  gh issue list --label "type:docs-lint" --json number,title --limit 20 2>/dev/null || true
```

Dry-run mode (`$DRY_RUN` = `--dry-run`): skip commits and issue creation throughout.

### Step B: Capture before-state

```bash
h2t-docs-lint doctor --json --root "$ROOT" --record
```

`--record` appends this run to the history, so Step H compares against it. Keep the number
of `findings` as `findings_before`.

### Step C: Multi-angle analysis

Load references on demand (skip with log if missing):
- `$(h2t-dev root)/references/standards/documentation-structure.md` — dims 1,2,6
- `$(h2t-dev root)/references/standards/code-organization.md` — dims 3,4
- `$(h2t-dev root)/skills/docs-lint/references/non-standard-resolution.md` — dim 8

| # | Dimension | Source |
|---|---|---|
| 1 | Docs structure | doctor --json type=orphan,structure + documentation-structure.md |
| 2 | Naming | type=naming + naming-conventions.md |
| 3 | Code organization | git ls-files + code-organization.md |
| 4 | Data storage | git ls-files root dirs |
| 5 | Agent accessibility | CLAUDE.md + .claude/rules/ |
| 6 | Frontmatter | type=frontmatter |
| 7 | Root hygiene | type=structure (root count) |
| 8 | Non-standard dirs | git ls-files vs template + non-standard-resolution.md |

Stage 4 (archived): collect findings, mark all destructive suggestions `[ANALYSIS ONLY]`.

### Step D: Report

```
## docs-lint audit — {project} — {date}

### Critical
- [dim-N] <path>: <message>

### Important
- [dim-N] <path>: <message>

### Low
- [dim-N] <path>: <message>

### Config warnings
- [stale-exception] ...
- [orphan-exception] ...
```

### Step E: Write plan file + commit

```bash
PLAN_FILE="$ROOT/docs/superpowers/plans/$(date +%Y-%m-%d)-docs-audit.md"
# Write findings to $PLAN_FILE

if [ "$DRY_RUN" != "--dry-run" ]; then
  git -C "$ROOT" add "$PLAN_FILE"
  git -C "$ROOT" commit -m "docs: docs-lint audit $(date +%Y-%m-%d)"
fi
```

### Step F: Create GitHub issues

Only if GH_AUTH_OK=1 AND stage ≠ 4 AND DRY_RUN is empty.

Check for an existing issue first:

```bash
gh issue list --label "type:docs-lint" --search "$ISSUE_TITLE" --json number,title
```

If the list is not empty, ask "Existing issue #<number>. Update or create new? (u/n)".
Otherwise create the labels if missing and the issue:

```bash
# Create labels if missing
gh label create "type:docs-lint" --color "0075ca" \
  --description "docs-lint audit finding" 2>/dev/null || true
gh label create "priority:p0" --color "b60205" 2>/dev/null || true
gh label create "priority:p1" --color "d93f0b" 2>/dev/null || true

# One issue per dimension with findings
gh issue create \
  --title "$ISSUE_TITLE" \
  --body "$ISSUE_BODY" \
  --label "type:docs-lint" \
  --label "$PRIORITY_LABEL"
```

Dry-run: print issue titles/bodies to stdout instead.

### Step G: Apply fixes

Safe (automatic):
```bash
h2t-docs-lint fix-safe --root "$ROOT"
h2t-docs-lint fix-index --root "$ROOT" --apply
```

Destructive (confirm each before running):
- rename: show `git mv <old> <new>` and wait for "y"
- move: run MOVE pre-checks from non-standard-resolution.md, then confirm
- delete: show `git rm <path>` and wait for "y"

Stage 4: skip all fixes.

### Step H: Validation gate

```bash
h2t-docs-lint doctor --json --root "$ROOT" --since-last --record
```

`delta` compares with the run Step B recorded, and `--record` appends this one. Print:

```
findings_before: <Step B count>  findings_after: <findings count>  fixed: <len delta.fixed>  new: <delta.new>  PASS|FAIL|comparison incomplete
```

PASS needs both `delta.new` empty and `delta.complete` true. `delta.new` not empty: FAIL.
`delta.complete` false: print "comparison incomplete" with `delta.incomplete_reasons`
(`ids_collide`: findings without a path share one id; `truncated`: a dimension was capped),
because an empty `delta.new` does not prove that nothing is new.

---

## Creating plan/spec/adr files — `new`

Generate a correctly-named file with required frontmatter (fields sourced from
`FRONTMATTER_RULES`, so the output never drifts from the validator). Prefer this
over hand-writing — hand-written files trigger frontmatter findings.

```bash
h2t-docs-lint new plan <slug> --root . [--milestone M3] [--title "..."]
h2t-docs-lint new spec <slug> --root . [--milestone M3]
h2t-docs-lint new adr  <slug> --root .
```

- `plan`/`spec` → `docs/superpowers/{plans,specs}/YYYY-MM-DD-<slug>.md` (date = today)
- `adr` → `docs/adr/NNNN-<slug>.md` (next 4-digit number, `status: proposed`)
- Never overwrites an existing file (exit 1). Reactive backfill for legacy files:
  `fix-safe --only=frontmatter`.

## Retiring stale documents — `retire`

The only sub-command that lowers the debt count. Lists open plans/specs older
than `--older-than` days (60 by default) with their evidence: age, how many
commits touched the file, and how many of those also touched code.

Read the second number. The raw count does not discriminate — on h2t-skills the
modal value was 2, and for dozens of files the second commit was one bulk
`docs-lint --fix-frontmatter` sweep. `с кодом = 0` means no commit ever changed
the document and something outside `docs/` together: the plan was written and
nothing shipped under it (69 of 111 here).

```bash
h2t-docs-lint retire --root . --json             # list candidates
h2t-docs-lint retire --root . --older-than 90 --json  # a stricter cut
h2t-docs-lint retire --root . --apply --json     # git mv into docs/archive/
h2t-docs-lint retire --root . --never-shipped --json  # only `с кодом = 0`
```

`--never-shipped` narrows the list to that second number being zero. It selects,
it does not conclude: "nothing shipped alongside" is what was measured, and a
single code-touching commit is far too weak to write `status: done` into a file.
The 2026-08-26 migration used it to move 69 of 111 by command and leave the
other 42 to be read one at a time.

`--apply` stages the moves; it never commits and never overwrites an existing
archive entry. Run `fix-index --apply` afterwards — `docs/README.md` still links
the old paths. Deliberately manual: no automatic signal separates "done and
never updated" from "abandoned" (a plan slug appears in 7 of 60 merged PR bodies
on h2t-skills), so the judgement is a person's and this only makes it cheap.

## Legacy sub-commands (still work)

```bash
h2t-docs-lint audit --root .
h2t-docs-lint plan --root . --json
h2t-docs-lint fix-safe --root .
h2t-docs-lint fix-index --root .
h2t-docs-lint doctor --json --root .
h2t-docs-lint retire --root . --json
```

## References

Load on demand:
- `$(h2t-dev root)/references/standards/documentation-structure.md`
- `$(h2t-dev root)/references/standards/naming-conventions.md`
- `$(h2t-dev root)/references/standards/code-organization.md`
- `$(h2t-dev root)/skills/docs-lint/references/non-standard-resolution.md`

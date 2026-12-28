---
name: pre-merge-check
description: This skill should be used before merging a feature branch to main or creating a PR. Triggers on "pre-merge", "ready to merge", "готов к мерджу", or when superpowers finishing-a-development-branch is about to run. Runs security, test, and build gates.
compatibility: "Requires git, gh (authenticated) for the base branch, gitleaks for the secret
  scan, and npx (ships with Node) for the build gate. Runs against a feature branch, not the
  default branch."
metadata:
  author: lichtpfad
  version: 1.0.0
---

# Pre-Merge Check

Quality gate before merge to main. Runs security audit, tests, build, and validates against plan.

## When to Use

- Before `git merge` to main
- Before creating a PR
- When `superpowers:finishing-a-development-branch` is invoked

## Procedure

```dot
digraph pre_merge {
  "Trigger" [shape=doublecircle];
  "1. Detect stack" [shape=box];
  "2. Security gate" [shape=box];
  "3. Test gate" [shape=box];
  "4. Build gate" [shape=box];
  "5. Plan compliance" [shape=box];
  "All pass?" [shape=diamond];
  "Report + proceed" [shape=box];
  "Fix issues" [shape=box];

  "Trigger" -> "1. Detect stack";
  "1. Detect stack" -> "2. Security gate";
  "2. Security gate" -> "3. Test gate";
  "3. Test gate" -> "4. Build gate";
  "4. Build gate" -> "5. Plan compliance";
  "5. Plan compliance" -> "All pass?";
  "All pass?" -> "Report + proceed" [label="yes"];
  "All pass?" -> "Fix issues" [label="no"];
  "Fix issues" -> "2. Security gate" [label="re-run"];
}
```

### Step 1: Detect Stack

Detect the stack from project files (`package.json`, `pyproject.toml`, `Cargo.toml`).
Check CLAUDE.md for a `## Stack Config` override; it wins over detection.

Determine commands:
- **JS/TS:** `npm audit`, `npx playwright test` or `npm test`, `npm run build`
- **Python:** `pip-audit`, `pytest`, `ruff check`, build command from pyproject.toml
- **Rust:** `cargo audit`, `cargo test`, `cargo clippy`, `cargo build --release`

### Step 2: Security Gate

```bash
{audit_command}  # npm audit / pip-audit / cargo audit
```

Check project `.claude/rules/security.md` if it exists — run through ESSENTIAL items:
- [ ] No hardcoded secrets in diff
- [ ] Path parameters validated in new routes
- [ ] Input validation on new endpoints
- [ ] CORS not widened

Scan the branch's commits for secrets with gitleaks. Commit first: the scan reads commits,
not the working tree. The base branch comes from GitHub, and the scan starts from what the
fetch just returned (`FETCH_HEAD`), not from a local or remote-tracking ref that may be
stale or absent.

```bash
if ! command -v gitleaks >/dev/null 2>&1; then
  echo "secrets not checked: gitleaks missing"
else
  BASE="$(gh repo view --json defaultBranchRef --jq .defaultBranchRef.name 2>/dev/null)"
  if [ -z "$BASE" ]; then
    echo "secrets not checked: no default branch from gh repo view"
  elif ! git fetch -q origin "$BASE"; then
    echo "secrets not checked: git fetch origin $BASE failed"
  else
    gitleaks git --log-opts="FETCH_HEAD..HEAD" --redact --no-banner .
    rc=$?
    if [ "$rc" -eq 0 ]; then
      echo "secrets: no leaks in FETCH_HEAD..HEAD"
    elif [ "$rc" -eq 1 ]; then
      echo "secrets: leaks found"
    else
      echo "secrets not checked: gitleaks exited $rc"
    fi
  fi
fi
```

Read the last line:

- `secrets: no leaks in FETCH_HEAD..HEAD`: the Security row may PASS on secrets.
- `secrets: leaks found`: FAIL. Report the rule, file and commit from the gitleaks output;
  never print the secret value itself (`--redact` hides it).
- `secrets not checked: <reason>`: the Security row is NOT CHECKED, never PASS. Show the
  reason (gitleaks missing, no default branch, failed fetch, gitleaks error), fix it, and
  run the step again.

**FAIL if:** critical/high vulnerabilities in audit, or gitleaks reports a leak.

### Step 3: Test Gate

```bash
{test_command}  # npx playwright test / pytest / cargo test
```

**FAIL if:** any test fails. Zero tolerance for flaky — investigate, don't retry blindly.

### Step 4: Build Gate

```bash
{build_command}  # npm run build / cargo build --release
```

**FAIL if:** build errors or warnings treated as errors.

### Step 5: Plan Compliance

If a plan file exists for this work (check `docs/superpowers/plans/`, where
`h2t-docs-lint new plan` writes plans):
1. Read the plan
2. Verify each task is implemented
3. Flag any skipped tasks

If no plan exists, skip this step.

### Report

Present results as a table:

```markdown
## Pre-Merge Check Results

| Gate | Status | Details |
|------|--------|---------|
| Security | PASS/FAIL/NOT CHECKED | {audit output summary}; {gitleaks result} |
| Tests | PASS/FAIL | {N passed, M failed} |
| Build | PASS/FAIL | {clean / errors} |
| Plan | PASS/SKIP | {N/M tasks complete} |

**Verdict:** READY TO MERGE / BLOCKED
```

If all pass → proceed with merge/PR.
If any fail → list specific failures, suggest fixes.

## Common Mistakes

| Mistake | Fix |
|---------|-----|
| Skipping audit for "small changes" | Every merge gets full check. No exceptions. |
| Retrying flaky tests | Investigate root cause, don't retry. |
| Ignoring build warnings | Warnings may become errors. Fix them. |
| Running wrong test command | Auto-detect stack first, check Stack Config. |

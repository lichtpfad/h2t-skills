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
not the working tree. The base branch comes from GitHub, not from a name in this skill.

```bash
if command -v gitleaks >/dev/null 2>&1; then
  BASE="$(gh repo view --json defaultBranchRef --jq .defaultBranchRef.name)"
  git fetch -q origin "$BASE"
  gitleaks git --log-opts="origin/$BASE..HEAD" --redact --no-banner .
else
  echo "secrets not checked: gitleaks missing"
fi
```

- Exit 0 from gitleaks: no leaks in the branch's commits.
- Exit 1: leaks found. Report the rule, file and commit from its output; never print the
  secret value itself (`--redact` hides it).
- gitleaks missing: the Security row says `secrets not checked: gitleaks missing`. That is
  not a pass; tell the user to install gitleaks and run the step again.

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

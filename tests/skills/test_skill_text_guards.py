"""Skill text that must not come back: hand-built flows and dead promises (#619, #623, #630).

test_skill_commands_exist.py checks that every h2t command a skill names exists. These
checks cover what it cannot see: a flow the skill rebuilds by hand next to a command that
does it, a step that names a tool or skill that is not there, and files in a skill folder
that are not the skill.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGINS = ROOT / "plugins"
CONNECTORS = PLUGINS / "h2t-ops" / "skills" / "connectors" / "references"
PRE_MERGE = PLUGINS / "h2t-dev" / "skills" / "pre-merge-check" / "SKILL.md"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --- #619: meetgeek upload is one command --------------------------------------------

def test_meetgeek_reference_teaches_upload_from_file():
    text = _text(CONNECTORS / "meetgeek.md")
    assert "h2t-ops meetgeek upload --from-file" in text
    assert "--dry-run" in text


def test_meetgeek_reference_does_not_rebuild_the_upload_by_hand():
    text = _text(CONNECTORS / "meetgeek.md")
    assert "share" not in re.findall(r"h2t-ops drive (\w+)", text), "manual drive share step"
    assert "--anyone" not in text
    assert "usercontent" not in text, "hand-built download URL"
    assert "recovery script" not in text


# --- #623: no smoke recipes, no planned commands, no foreign files in skill folders --

def test_connector_references_carry_no_python_smoke_recipes():
    offenders = [p.name for p in sorted(CONNECTORS.glob("*.md"))
                 if "subprocess" in _text(p) or "Smoke Recipe" in _text(p)]
    assert not offenders, offenders


def test_no_dated_plan_files_inside_skill_folders():
    found = sorted(p.relative_to(ROOT).as_posix()
                   for p in PLUGINS.glob("*/skills/**/20*-*.md"))
    assert not found, found


def test_drawio_skill_promises_no_planned_subcommands():
    text = _text(PLUGINS / "h2t-arch" / "skills" / "drawio" / "SKILL.md")
    assert "Planned" not in text
    assert not re.search(r"/drawio (validate|update|convert)\b", text)
    assert "Node for the validators" not in text


def test_research_reference_names_no_retired_endpoint_as_current():
    text = _text(PLUGINS / "h2t-ops" / "skills" / "research" / "reference.md")
    for line in text.splitlines():
        if "/research/v1" in line:
            assert "retired" in line, line
    assert "x-api-key" not in text, "raw HTTP auth: run the subcommand instead"


def test_scaffold_runs_the_label_sync_command():
    text = _text(PLUGINS / "h2t-core" / "skills" / "scaffold-project" / "SKILL.md")
    assert "~/.h2t/config/labels.json" not in text
    assert "h2t-docs-sync-labels --apply" in text


def test_setup_reads_uv_from_doctor():
    text = _text(PLUGINS / "h2t-core" / "skills" / "setup" / "SKILL.md")
    assert "command -v uv" not in text
    assert "uv.hint" in text


def test_snap_installs_the_release_binary_first():
    text = _text(PLUGINS / "h2t-core" / "skills" / "snap" / "SKILL.md")
    assert "swift build" not in text
    # Both builds from the latest release of the public repo, no login: v0.2.1 is the first
    # release that carries both (2026-12-27); the Windows one used to sit in v0.1.0 only.
    for name in ("h2t-snap-macos-arm64", "h2t-snap.exe"):
        assert f"releases/latest/download/{name}" in text
    assert "v0.1.0" not in text


def test_agent_profile_has_no_catalog_editor():
    text = _text(PLUGINS / "h2t-core" / "skills" / "agent-profile" / "SKILL.md")
    assert not re.search(r"catalog (add|edit)-(profile|overlay)", text)


def test_milestone_closure_passes_no_shell_substitution():
    text = _text(PLUGINS / "h2t-dev" / "skills" / "milestone-closure" / "SKILL.md")
    assert '"$(pwd)"' not in text


# --- #630: pre-merge-check scans for secrets with gitleaks ---------------------------

def test_pre_merge_check_scans_secrets_with_gitleaks():
    text = _text(PRE_MERGE)
    front = text.split("\n---\n", 1)[0]
    assert "gitleaks" in front.split("compatibility:", 1)[1], "not declared in compatibility"
    assert "command -v gitleaks" in text
    assert "secrets not checked: gitleaks missing" in text
    assert "gitleaks git" in text
    # Against origin's branch: a clone of only the feature branch has no local main, and
    # `main..HEAD` then scans 0 bytes and prints "no leaks found" (measured 2026-12-28).
    # The fetch result itself, not a ref that may be stale or absent.
    assert 'FETCH_HEAD..HEAD' in text and 'git fetch -q origin "$BASE"' in text
    assert 'origin/$BASE..HEAD' not in text


def _secret_scan_block(text: str) -> str:
    blocks = [b for b in re.findall(r"```bash\n(.*?)```", text, re.S) if "gitleaks git" in b]
    assert len(blocks) == 1, blocks
    return blocks[0]


def test_pre_merge_check_secret_scan_stops_on_every_failed_precondition():
    """An empty BASE, a failed fetch, or a gitleaks error never reach a PASS (Codex P1)."""
    block = _secret_scan_block(_text(PRE_MERGE))
    assert '[ -z "$BASE" ]' in block or '-n "$BASE"' in block, "BASE emptiness not checked"
    assert re.search(r'git fetch -q origin "\$BASE"[^\n]*(\|\||then|; then)', block) or \
        re.search(r'if ! git fetch -q origin "\$BASE"', block), "fetch failure not checked"
    for reason in ("no default branch", "fetch", "gitleaks exited"):
        assert re.search(rf"secrets not checked: [^\n]*{reason}", block), reason


def test_pre_merge_check_report_has_not_checked_for_the_secret_row():
    text = _text(PRE_MERGE)
    assert "NOT CHECKED" in text
    assert re.search(r"secrets not checked[^\n]*\n?[^\n]*NOT CHECKED|NOT CHECKED[^\n]*never PASS",
                     text), "the not-checked outcome is not tied to the NOT CHECKED row"


# --- Codex P2: scaffold labels, meetgeek public link ---------------------------------

def _step(text: str, title: str) -> str:
    return text.split(f"## {title}", 1)[1].split("\n## ", 1)[0]


def test_scaffold_step7_reports_the_labels_step6_applied():
    step7 = _step(_text(PLUGINS / "h2t-core" / "skills" / "scaffold-project" / "SKILL.md"),
                  "Step 7")
    assert "sync_labels" in step7
    assert "Show what would change, then apply after the user" not in step7
    apply_line = [ln for ln in step7.splitlines() if "--apply" in ln]
    assert apply_line, "no --apply fallback"
    assert re.search(r"only (if|when)[^\n]*(error|skip)", step7, re.I), \
        "--apply is not limited to a failed or skipped Step 6"


def test_meetgeek_upload_has_a_required_revoke_step_with_a_check():
    text = _text(CONNECTORS / "meetgeek.md")
    flow = _step(text, "Local File Upload Flow")
    assert "h2t-ops meetgeek drive-audit --revoke --min-age-hours 24 --json" in flow
    assert "h2t-ops meetgeek drive-audit --json" in flow, "no read-back after the revoke"
    assert "`public`" in flow
    # An id in the read-back's `errors` is absent from `public` without being closed (Codex round 2).
    assert "not verified" in flow and "own `errors` list must be empty" in flow


def test_pre_merge_check_never_claims_a_clean_scan_by_grep():
    text = _text(PRE_MERGE)
    assert "No secrets found" not in text
    assert not re.search(r"grep[^\n]*(api_key|secret|password|token)", text, re.I)


def test_pre_merge_check_takes_the_base_branch_from_github():
    text = _text(PRE_MERGE)
    assert "defaultBranchRef" in text
    assert "main...HEAD" not in text and "main..HEAD" not in text


def test_pre_merge_check_names_no_missing_skill_and_the_real_plans_dir():
    text = _text(PRE_MERGE)
    assert "dev-session-start" not in text
    assert "docs/superpowers/plans/" in text
    assert "`docs/plans/`" not in text

"""doctor keeps the run history in .h2t/lint-state.jsonl itself (#613).

The docs-lint skill used to run a bash+jq state engine over that file: the last schema-1
line, set differences of finding ids, hand-appended rows. `doctor --record` appends this
run's state and `doctor --since-last` reports fixed / remaining / new ids against the last
recorded run, so the skill only calls the command.
"""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / "plugins" / "h2t-dev" / "skills" / "docs-lint" / "SKILL.md"


def _repo(tmp_path: Path, plans: list[str]) -> Path:
    for d in ("specs", "plans"):
        (tmp_path / "docs" / "superpowers" / d).mkdir(parents=True)
    (tmp_path / "docs" / "README.md").write_text("# Docs\n")
    for name in plans:
        (tmp_path / "docs" / "superpowers" / "plans" / name).write_text("---\ntitle: x\n---\n")
    return tmp_path


def _doctor(repo: Path, monkeypatch, capsys, *flags: str) -> dict:
    from h2t_ops.tools.docs import lint
    monkeypatch.setattr(sys, "argv", ["h2t-docs-lint", "doctor", "--json", "--no-pymarkdown",
                                      "--root", str(repo), *flags])
    lint.main()
    return json.loads(capsys.readouterr().out)


def _state(repo: Path) -> list[dict]:
    path = repo / ".h2t" / "lint-state.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _naming(name: str) -> str:
    return f"naming:docs/superpowers/plans/{name}"


def test_record_appends_this_runs_state(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path, ["a.md", "b.md"])
    report = _doctor(repo, monkeypatch, capsys, "--record")
    rows = _state(repo)
    assert len(rows) == 1
    row = rows[0]
    assert row["schema"] == 1
    assert row["ts"].endswith("Z")
    assert set(row["finding_ids"]) == {f["id"] for f in report["findings"]}
    assert {_naming("a.md"), _naming("b.md")} <= set(row["finding_ids"])
    assert row["findings_after"] == len(report["findings"])


def test_since_last_without_history_says_so(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path, ["a.md"])
    report = _doctor(repo, monkeypatch, capsys, "--since-last")
    assert report["delta"] is None
    assert not (repo / ".h2t" / "lint-state.jsonl").exists(), "--since-last alone writes nothing"


def test_since_last_compares_with_the_last_recorded_run(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path, ["a.md", "b.md"])
    _doctor(repo, monkeypatch, capsys, "--record")
    (repo / "docs" / "superpowers" / "plans" / "a.md").unlink()
    (repo / "docs" / "superpowers" / "plans" / "c.md").write_text("---\ntitle: x\n---\n")

    report = _doctor(repo, monkeypatch, capsys, "--since-last", "--record")
    delta = report["delta"]
    assert delta["since"] == _state(repo)[0]["ts"]
    assert _naming("a.md") in delta["fixed"]
    assert _naming("b.md") in delta["remaining"]
    assert _naming("c.md") in delta["new"]
    assert _naming("c.md") not in delta["remaining"] and _naming("a.md") not in delta["remaining"]

    rows = _state(repo)
    assert len(rows) == 2
    assert _naming("c.md") in rows[1]["new"]
    assert rows[1]["fixed"] == len(delta["fixed"])


def test_since_last_reads_the_rows_the_skill_used_to_write(tmp_path, monkeypatch, capsys):
    """Rows appended by the old skill text (maintenance and full mode), a corrupt line and
    a row of another schema: the last schema-1 row wins, as `fromjson? | select` chose it."""
    repo = _repo(tmp_path, ["b.md"])
    old_maintenance = {"schema": 1, "ts": "2026-01-01T00:00:00Z", "mode": "maintenance",
                       "findings_after": 1, "new": [], "finding_ids": ["naming:gone.md"]}
    old_full = {"schema": 1, "ts": "2026-02-01T00:00:00Z", "mode": "full", "project_type": "unknown",
                "findings_before": 3, "findings_after": 2, "fixed": 1, "new": [], "pass": True,
                "finding_ids": [_naming("b.md"), "naming:old.md", "naming:old.md"]}
    (repo / ".h2t").mkdir()
    (repo / ".h2t" / "lint-state.jsonl").write_text(
        "\n".join([json.dumps(old_maintenance), json.dumps(old_full), "{not json",
                   json.dumps({"schema": 2, "finding_ids": ["x"]}), ""]), encoding="utf-8")

    delta = _doctor(repo, monkeypatch, capsys, "--since-last")["delta"]
    assert delta["since"] == "2026-02-01T00:00:00Z"
    assert delta["fixed"] == ["naming:old.md"]
    assert _naming("b.md") in delta["remaining"]
    assert _naming("b.md") not in delta["new"]


def test_delta_is_complete_when_ids_are_distinct_and_nothing_is_capped(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path, [])
    for d in ("docs/adr", "docs/reports", ".claude/rules"):
        (repo / d).mkdir(parents=True)
    for f in (".claude/rules/documentation.md", ".pymarkdown.yaml", ".vale.ini"):
        (repo / f).write_text("x\n")
    _doctor(repo, monkeypatch, capsys, "--record")
    report = _doctor(repo, monkeypatch, capsys, "--since-last")
    assert report["findings"] == [], "the control needs a repo without findings"
    delta = report["delta"]
    assert delta["complete"] is True and delta["incomplete_reasons"] == []


def test_findings_of_one_file_share_an_id(tmp_path, monkeypatch, capsys):
    """Four missing frontmatter fields of one plan are four findings and one id."""
    repo = _repo(tmp_path, ["a.md"])
    _doctor(repo, monkeypatch, capsys, "--record")
    delta = _doctor(repo, monkeypatch, capsys, "--since-last")["delta"]
    assert "ids_collide" in delta["incomplete_reasons"]


def test_delta_is_incomplete_when_ids_collide(tmp_path, monkeypatch, capsys):
    """Pathless findings of one type share an id: a new one beside an old one is invisible."""
    from h2t_ops.tools.docs import lint
    repo = _repo(tmp_path, ["a.md"])
    two = [{"type": "structure", "severity": "low", "path": "", "message": m, "id": "structure"}
           for m in ("one", "two")]
    monkeypatch.setattr(lint, "_collect_all_findings", lambda rp, no_pymarkdown=False: two)
    _doctor(repo, monkeypatch, capsys, "--record")
    delta = _doctor(repo, monkeypatch, capsys, "--since-last")["delta"]
    assert delta["new"] == []
    assert delta["complete"] is False
    assert delta["incomplete_reasons"] == ["ids_collide"]


def test_delta_is_incomplete_when_a_dimension_was_truncated(tmp_path, monkeypatch, capsys):
    """Past the per-dimension cap, ids that are not listed cannot be compared."""
    repo = _repo(tmp_path, [f"p{i}.md" for i in range(60)])
    _doctor(repo, monkeypatch, capsys, "--record")
    delta = _doctor(repo, monkeypatch, capsys, "--since-last")["delta"]
    assert delta["complete"] is False
    assert "truncated" in delta["incomplete_reasons"]


def test_text_mode_prints_the_delta(tmp_path, monkeypatch, capsys):
    from h2t_ops.tools.docs import lint
    repo = _repo(tmp_path, ["a.md"])
    monkeypatch.setattr(sys, "argv", ["h2t-docs-lint", "doctor", "--no-pymarkdown",
                                      "--root", str(repo), "--since-last"])
    with pytest.raises(SystemExit):
        lint.main()
    assert "no recorded run" in capsys.readouterr().out


def test_skill_calls_the_command_instead_of_a_jq_state_engine():
    text = SKILL.read_text(encoding="utf-8")
    blocks = text.split("```")[1::2]
    assert not re.search(r"\bjq\b", text), "the delta comes from doctor --since-last"
    assert not [b for b in blocks if "lint-state" in b], "the state file is the command's"
    assert "/tmp/" not in text
    assert "--since-last" in text and "--record" in text
    assert "delta.complete" in text and "comparison incomplete" in text

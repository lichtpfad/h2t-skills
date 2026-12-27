"""`h2t-scaffold-project github --milestones` creates the milestones (#611).

The skill looped `gh milestone create`, a command gh does not have. The milestones now come
from the package command, through the REST endpoint `gh api repos/<slug>/milestones`.
"""
import argparse
from pathlib import Path
from types import SimpleNamespace

from h2t_ops.lifecycle import scaffold_project

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "plugins" / "h2t-core" / "skills" / "scaffold-project" / "SKILL.md"


def _args(**kw) -> argparse.Namespace:
    base = {"github": "acme/widget", "description": "", "source": "/src", "private": True,
            "milestones": None}
    base.update(kw)
    return argparse.Namespace(**base)


class _Gh:
    """A stubbed `gh`: the repo exists after create, milestones live in a list."""

    def __init__(self, existing=(), fail_create=False):
        self.calls: list[list[str]] = []
        self.titles = list(existing)
        self.fail_create = fail_create

    def __call__(self, cmd, cwd=None):
        self.calls.append(cmd)
        if cmd[:3] == ["gh", "repo", "create"]:
            if self.fail_create:
                return SimpleNamespace(returncode=1, stdout="", stderr="name already exists")
            return SimpleNamespace(returncode=0, stdout="https://github.com/acme/widget\n", stderr="")
        if cmd[:2] == ["gh", "api"] and "-f" not in cmd:
            return SimpleNamespace(returncode=0, stdout="".join(t + "\n" for t in self.titles), stderr="")
        if cmd[:2] == ["gh", "api"]:
            title = cmd[cmd.index("-f") + 1].split("=", 1)[1]
            self.titles.append(title)
            return SimpleNamespace(returncode=0, stdout="{}", stderr="")
        raise AssertionError(f"unexpected command {cmd}")

    def created(self) -> list[str]:
        return [c[c.index("-f") + 1] for c in self.calls if c[:2] == ["gh", "api"] and "-f" in c]


def _run(monkeypatch, gh, **kw) -> dict:
    monkeypatch.setattr(scaffold_project, "_run", gh)
    monkeypatch.setattr(scaffold_project, "run_sync_labels", lambda name: {"status": "ok"})
    return scaffold_project.cmd_github(_args(**kw))


def test_milestones_are_created_through_the_rest_endpoint(monkeypatch):
    gh = _Gh()
    result = _run(monkeypatch, gh, milestones="M1, M2")
    assert result["status"] == "ok"
    assert gh.created() == ["title=M1", "title=M2"]
    post = [c for c in gh.calls if "-f" in c][0]
    assert post[:3] == ["gh", "api", "repos/acme/widget/milestones"]
    assert result["milestones"] == {"created": ["M1", "M2"], "existing": [], "failed": []}


def test_an_existing_milestone_is_not_an_error(monkeypatch):
    gh = _Gh(existing=["M1"])
    result = _run(monkeypatch, gh, milestones="M1,M2")
    assert result["status"] == "ok"
    assert gh.created() == ["title=M2"]
    assert result["milestones"] == {"created": ["M2"], "existing": ["M1"], "failed": []}


def test_no_flag_touches_no_milestone(monkeypatch):
    gh = _Gh()
    result = _run(monkeypatch, gh)
    assert [c for c in gh.calls if c[:2] == ["gh", "api"]] == []
    assert "milestones" not in result


def test_no_milestones_when_the_repo_was_not_created(monkeypatch):
    gh = _Gh(fail_create=True)
    result = _run(monkeypatch, gh, milestones="M1")
    assert result["status"] == "error"
    assert [c for c in gh.calls if c[:2] == ["gh", "api"]] == []


def test_the_parser_takes_the_flag(monkeypatch, capsys):
    import sys
    seen = {}
    monkeypatch.setattr(scaffold_project, "cmd_github", lambda a: seen.setdefault("a", a) and {})
    monkeypatch.setattr(sys, "argv", ["h2t-scaffold-project", "github", "--github", "acme/w",
                                      "--source", ".", "--milestones", "M1,M2"])
    scaffold_project.main()
    assert seen["a"].milestones == "M1,M2"


def test_skill_has_no_gh_milestone_command():
    text = SKILL.read_text(encoding="utf-8")
    assert "gh milestone" not in text, "gh has no milestone command; use --milestones"
    assert "--milestones" in text


def test_labels_are_synced_on_the_full_slug(monkeypatch):
    """sync_labels passes its argument to `gh --repo`: a bare name lands on the configured
    owner, not on the repo just created."""
    from unittest.mock import MagicMock, patch
    monkeypatch.setattr(scaffold_project, "_run", _Gh())
    with patch("h2t_ops.lifecycle.scaffold_project.subprocess.run") as sub:
        sub.return_value = MagicMock(returncode=0, stdout="OK: type:bug", stderr="")
        result = scaffold_project.cmd_github(_args(github="acme/widget"))
    cmd = sub.call_args[0][0]
    assert "acme/widget" in cmd and "widget" not in [c for c in cmd if c != "acme/widget"]
    assert result["sync_labels"]["status"] == "ok"
    assert result["sync_labels"]["repo"] == "acme/widget"
    assert result["sync_labels"]["applied"] is True


def test_skill_quotes_milestone_titles_against_expansion():
    text = SKILL.read_text(encoding="utf-8")
    assert "--milestones='{milestones}'" in text
    assert '--milestones "{milestones}"' not in text
    assert "'\\''" in text, "the skill says how a title with a single quote is passed"

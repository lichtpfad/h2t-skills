"""`h2t-ops sessions overview`: the dev-overview dashboard, gh stubbed, config in a temp home."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import date

import pytest

from h2t_ops.core import paths
from h2t_ops.lifecycle.pulse import cli, overview, record

TODAY = date(2026, 12, 20)


@pytest.fixture(autouse=True)
def _machine(monkeypatch):
    monkeypatch.setenv("H2T_MACHINE_NAME", "test-machine")


def _domains(doc: dict) -> None:
    cfg = paths.config_dir()
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "domains.yaml").write_text(json.dumps(doc), encoding="utf-8")


def _session(sid: str, project: str, day: str) -> None:
    f = record.upsert(sid, {"tool": "claude", "origin": "live", "user_msgs": 1, "project": project,
                            "domain": "dev", "started_at": f"{day}T10:00:00Z"})
    # upsert stamps updated_at with now; the class is decided from it, so set it to the day.
    # Published by rename, as handoff does: the index sees a leaf by the directory's stat.
    lines = [f"updated_at: {day}T10:00:00Z" if ln.startswith("updated_at:") else ln
             for ln in f.read_text(encoding="utf-8").splitlines()]
    tmp = f.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def _repo_data(open_issues: int, milestones: list[tuple[str, int, int]],
               commit_date: str = "2026-12-19T00:00:00Z") -> dict:
    return {"data": {"repository": {
        "issues": {"totalCount": open_issues,
                   "nodes": [{"number": 100 + i, "title": f"issue {i}"} for i in range(min(open_issues, 3))]},
        "milestones": {"nodes": [{"title": t, "openIssues": {"totalCount": o},
                                  "closedIssues": {"totalCount": c}} for t, o, c in milestones]},
        "defaultBranchRef": {"target": {"oid": "abcdef1234567", "committedDate": commit_date,
                                        "messageHeadline": "last commit"}},
    }}}


class FakeGh:
    """gh stub: `api graphql` answers per repo from a table; a repo mapped to an exception
    raises it, as the runner does on a failed or timed-out call."""

    def __init__(self, repos: dict, repo_list: list | None = None):
        self.repos, self.repo_list, self.calls = repos, repo_list, []

    def __call__(self, args: list[str]):
        self.calls.append(args)
        if args[:2] == ["repo", "list"]:
            if isinstance(self.repo_list, Exception):
                raise self.repo_list
            return self.repo_list or []
        owner = next(a.split("=", 1)[1] for a in args if a.startswith("owner="))
        name = next(a.split("=", 1)[1] for a in args if a.startswith("name="))
        got = self.repos[f"{owner}/{name}"]
        if isinstance(got, Exception):
            raise got
        return got


def test_rows_from_domains_with_milestone_class_and_sort():
    _domains({"domains": {"dev": {"projects": [
        {"id": "alpha", "label": "Alpha", "github": "acme/alpha"},
        {"id": "beta", "label": "Beta tools", "github_repos": ["acme/beta-a", "acme/beta-b"]},
        {"id": "gamma", "github": "acme/gamma"},
    ]}}})
    _session("s-alpha", "alpha", "2026-12-18")     # 2 days: active
    _session("s-beta", "beta", "2026-12-10")       # 10 days: slow
    gh = FakeGh({
        "acme/alpha": _repo_data(2, [("M1", 1, 3), ("M2", 4, 0)]),
        "acme/beta-a": _repo_data(5, []),
        "acme/beta-b": _repo_data(9, [("v1", 1, 1)]),
        "acme/gamma": _repo_data(1, []),
    })
    out = overview.build(gh=gh, today=TODAY)

    assert out["source"] == "domains"
    order = [(r["repo"], r["activity"]) for r in out["repos"]]
    assert order == [("acme/alpha", "active"), ("acme/beta-b", "slow"),
                     ("acme/beta-a", "slow"), ("acme/gamma", "stalled")]
    alpha = out["repos"][0]
    # The current milestone is the open one with the most open issues: M2, not M1.
    assert alpha["milestone"] == {"title": "M2", "closed": 0, "total": 4}
    assert alpha["open_issues"] == 2 and alpha["days_since_session"] == 2
    assert alpha["last_session"] == "2026-12-18"
    assert alpha["last_commit"]["date"] == "2026-12-19"
    assert [i["number"] for i in alpha["top_issues"]] == [100, 101]
    beta_a = next(r for r in out["repos"] if r["repo"] == "acme/beta-a")
    assert beta_a["milestone"] is None and beta_a["label"] == "Beta tools"
    assert beta_a["listed_as"] == "github_repos"
    gamma = out["repos"][-1]
    assert gamma["last_session"] is None and gamma["days_since_session"] is None
    assert out["summary"]["open_issues"] == 17 and out["summary"]["repos"] == 4
    assert out["summary"]["most_progress"] == {"repo": "acme/beta-b", "percent": 50}


@pytest.mark.parametrize(("day", "cls"), [("2026-12-17", "active"), ("2026-12-16", "slow"),
                                          ("2026-12-06", "slow"), ("2026-12-05", "stalled")])
def test_day_thresholds_are_the_skills(day, cls):
    _domains({"domains": {"dev": {"projects": [{"id": "alpha", "github": "acme/alpha"}]}}})
    _session("s1", "alpha", day)
    out = overview.build(gh=FakeGh({"acme/alpha": _repo_data(0, [])}), today=TODAY)
    assert out["repos"][0]["activity"] == cls


def test_one_failing_repo_is_a_row_with_an_error():
    _domains({"domains": {"dev": {"projects": [
        {"id": "alpha", "github": "acme/alpha"}, {"id": "broken", "github": "acme/broken"}]}}})
    gh = FakeGh({"acme/alpha": _repo_data(1, []),
                 "acme/broken": overview.GhError("gh timed out after 20 s")})
    out = overview.build(gh=gh, today=TODAY)
    broken = next(r for r in out["repos"] if r["repo"] == "acme/broken")
    assert broken["error"] == "gh timed out after 20 s"
    assert broken["open_issues"] is None and broken["activity"] == "stalled"
    assert out["summary"]["open_issues"] == 1 and out["summary"]["errors"] == 1


def test_runner_turns_timeout_and_failure_into_gh_error(monkeypatch):
    def timeout(*a, **k):
        raise subprocess.TimeoutExpired(cmd="gh", timeout=k.get("timeout"))
    monkeypatch.setattr(overview.subprocess, "run", timeout)
    with pytest.raises(overview.GhError, match="timed out"):
        overview.run_gh(["api", "graphql"])

    def fails(*a, **k):
        assert k["timeout"] == overview.TIMEOUT_S
        return subprocess.CompletedProcess(a[0], 1, stdout="", stderr="HTTP 404: Not Found\n")
    monkeypatch.setattr(overview.subprocess, "run", fails)
    with pytest.raises(overview.GhError, match="HTTP 404"):
        overview.run_gh(["api", "graphql"])

    def missing(*a, **k):
        raise FileNotFoundError("gh")
    monkeypatch.setattr(overview.subprocess, "run", missing)
    with pytest.raises(overview.GhError, match="gh"):
        overview.run_gh(["api", "graphql"])


def test_sessions_tier_maps_repo_paths_to_github_remotes(tmp_path):
    repo = tmp_path / "work"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin",
                    "git@github.com:acme/from-sessions.git"], check=True)
    plain = tmp_path / "plain"
    subprocess.run(["git", "init", "-q", str(plain)], check=True)       # no remote: skipped
    record.upsert("s1", {"tool": "claude", "origin": "live", "user_msgs": 1, "project": "fs",
                         "domain": "dev", "repo": str(repo), "started_at": "2026-12-19T10:00:00Z"})
    record.upsert("s2", {"tool": "claude", "origin": "live", "user_msgs": 1, "project": "pl",
                         "domain": "dev", "repo": str(plain), "started_at": "2026-12-19T10:00:00Z"})
    out = overview.build(gh=FakeGh({"acme/from-sessions": _repo_data(3, [])}), today=TODAY)
    assert out["source"] == "sessions"
    assert [(r["repo"], r["project"]) for r in out["repos"]] == [("acme/from-sessions", "fs")]


def test_gh_tier_drops_quiet_repos():
    gh = FakeGh({"acme/busy": _repo_data(2, []),
                 "acme/quiet": _repo_data(0, [], commit_date="2026-01-01T00:00:00Z"),
                 "acme/fresh": _repo_data(0, [], commit_date="2026-12-01T00:00:00Z")},
                repo_list=[{"nameWithOwner": "acme/busy"}, {"nameWithOwner": "acme/quiet"},
                           {"nameWithOwner": "acme/fresh"}])
    out = overview.build(gh=gh, today=TODAY)
    assert out["source"] == "gh"
    assert sorted(r["repo"] for r in out["repos"]) == ["acme/busy", "acme/fresh"]
    listing = next(c for c in gh.calls if c[:2] == ["repo", "list"])
    assert "--source" in listing and "--no-archived" in listing


def test_cli_json_and_human(monkeypatch, capsys):
    _domains({"domains": {"dev": {"projects": [
        {"id": "beta", "label": "Beta tools", "github_repos": ["acme/beta-a"]},
        {"id": "broken", "github": "acme/broken"}]}}})
    gh = FakeGh({"acme/beta-a": _repo_data(4, [("v1", 1, 3)]),
                 "acme/broken": overview.GhError("HTTP 404")})
    monkeypatch.setattr(overview, "run_gh", gh)

    assert cli.main(["overview", "--json"]) == 0
    env = json.loads(capsys.readouterr().out)
    assert [r["repo"] for r in env["result"]["repos"]] == ["acme/beta-a", "acme/broken"]

    assert cli.main(["overview"]) == 0
    text = capsys.readouterr().out
    assert "acme/beta-a (Beta tools)" in text
    assert "████████░░" in text and "v1 (3/4)" in text      # round(7.5) is 8
    assert "error: HTTP 404" in text
    assert "#100 issue 0" in text


def _flag_of(args: list[str], prefix: str) -> str:
    """The flag right before the `prefix=` argument."""
    i = next(n for n, a in enumerate(args) if a.startswith(prefix))
    return args[i - 1]


def test_owner_and_name_go_as_raw_strings_and_a_bad_slug_never_reaches_gh():
    # -F reads `@file` from disk and sends digits as numbers; -f sends the text as is.
    _domains({"domains": {"dev": {"projects": [
        {"id": "num", "github": "acme/123"}, {"id": "leak", "github": "acme/@.env"},
        {"id": "sp", "github": "acme/a b"}]}}})
    gh = FakeGh({"acme/123": _repo_data(1, [])})
    out = overview.build(gh=gh, today=TODAY)
    graphql = [c for c in gh.calls if c[:2] == ["api", "graphql"]]
    assert len(graphql) == 1
    assert _flag_of(graphql[0], "owner=") == "-f" and _flag_of(graphql[0], "name=") == "-f"
    bad = {r["repo"]: r["error"] for r in out["repos"] if r["error"]}
    assert set(bad) == {"acme/@.env", "acme/a b"}
    assert all("owner/name" in e for e in bad.values())


def test_a_failed_repo_listing_is_reported_not_an_empty_dashboard():
    gh = FakeGh({}, repo_list=overview.GhError("gh auth login required"))
    out = overview.build(gh=gh, today=TODAY)
    assert out["repos"] == []
    assert out["summary"]["discovery_error"] == "gh auth login required"
    assert "could not list repositories: gh auth login required" in overview.render(out)


def test_ok_listing_has_no_discovery_error():
    _domains({"domains": {"dev": {"projects": [{"id": "alpha", "github": "acme/alpha"}]}}})
    out = overview.build(gh=FakeGh({"acme/alpha": _repo_data(0, [])}), today=TODAY)
    assert out["summary"]["discovery_error"] is None


def test_unregistered_repos_each_take_their_own_last_session(tmp_path):
    """Sessions of repos that map to no project share the id "unregistered": the class must
    come from each repository's own newest session, not from the shared id."""
    for name, day in (("today", "2026-12-20"), ("old", "2026-10-21")):
        repo = tmp_path / name
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "remote", "add", "origin",
                        f"https://github.com/acme/{name}.git"], check=True)
        f = record.upsert(f"s-{name}", {"tool": "claude", "origin": "live", "user_msgs": 1,
                                        "project": "unregistered", "domain": "", "repo": str(repo),
                                        "started_at": f"{day}T10:00:00Z"})
        lines = [f"updated_at: {day}T10:00:00Z" if ln.startswith("updated_at:") else ln
                 for ln in f.read_text(encoding="utf-8").splitlines()]
        tmp = f.with_suffix(".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, f)
    gh = FakeGh({"acme/today": _repo_data(0, []), "acme/old": _repo_data(0, [])})
    out = overview.build(gh=gh, today=TODAY)
    got = {r["repo"]: (r["last_session"], r["activity"]) for r in out["repos"]}
    assert got == {"acme/today": ("2026-12-20", "active"), "acme/old": ("2026-10-21", "stalled")}
    assert all("session_at" not in r for r in out["repos"])


def test_a_registered_project_keeps_the_project_wide_last_session(tmp_path):
    """Two repositories of one registered project: activity is the project's newest session,
    as for the domains tier; only placeholder ids are dated per repository (Codex round 2)."""
    for name, day in (("app", "2026-12-20"), ("lib", "2026-10-21")):
        repo = tmp_path / name
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "remote", "add", "origin",
                        f"https://github.com/acme/{name}.git"], check=True)
        f = record.upsert(f"s-{name}", {"tool": "claude", "origin": "live", "user_msgs": 1,
                                        "project": "widget", "domain": "work", "repo": str(repo),
                                        "started_at": f"{day}T10:00:00Z"})
        lines = [f"updated_at: {day}T10:00:00Z" if ln.startswith("updated_at:") else ln
                 for ln in f.read_text(encoding="utf-8").splitlines()]
        tmp = f.with_suffix(".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, f)
    gh = FakeGh({"acme/app": _repo_data(0, []), "acme/lib": _repo_data(0, [])})
    out = overview.build(gh=gh, today=TODAY)
    got = {r["repo"]: (r["last_session"], r["activity"]) for r in out["repos"]}
    assert got == {"acme/app": ("2026-12-20", "active"), "acme/lib": ("2026-12-20", "active")}


def test_milestones_query_asks_for_the_graphql_maximum():
    assert "milestones(states: OPEN, first: 100)" in overview._QUERY

"""#723: no agent commit on the default branch of a repository with origin."""
from __future__ import annotations

import json
import shlex
import subprocess

import pytest

from h2t_ops.core import paths
from h2t_ops.hooks import commit_guard
from h2t_ops.hooks.emit import Reply


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@x",
                    *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """A repository on main whose origin is acme/widgets, origin/HEAD -> origin/main."""
    r = tmp_path / "widgets"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "commit", "-q", "--allow-empty", "-m", "init")
    git(r, "remote", "add", "origin", "git@github.com:acme/widgets.git")
    git(r, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(r, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    return r


@pytest.fixture(autouse=True)
def enabled(enable_guards):
    enable_guards("commit")


def event(command, cwd):
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": "s1",
            "tool_input": {"command": command}, "cwd": str(cwd)}


def test_commit_on_main_with_origin_is_refused_with_the_remedy(repo):
    reply = commit_guard.handle(event("git commit -m x", repo))
    assert reply.block
    assert "acme/widgets" in reply.text and "origin/main" in reply.text
    assert "git switch -c" in reply.text and "PR" in reply.text


def test_commit_on_a_feature_branch_passes(repo):
    git(repo, "switch", "-q", "-c", "feat/x")
    assert commit_guard.handle(event("git commit -m x", repo)) == Reply()


def test_a_repository_without_origin_passes(tmp_path):
    r = tmp_path / "local"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    assert commit_guard.handle(event("git commit -m x", r)) == Reply()


def test_the_default_branch_is_read_from_origin_head(repo):
    """A repo whose default is master: main is an ordinary branch there."""
    git(repo, "branch", "-q", "master")
    git(repo, "update-ref", "refs/remotes/origin/master", "HEAD")
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/master")
    assert commit_guard.handle(event("git commit -m x", repo)) == Reply()
    git(repo, "switch", "-q", "master")
    assert commit_guard.handle(event("git commit -m x", repo)).block


@pytest.mark.parametrize("command", [
    "git -C {repo} commit -m x",
    "cd {repo} && git add a && git commit -m x",
    "GIT_EDITOR=true git -c core.hooksPath=/dev/null commit --amend",
    "ls; git commit -am x",
])
def test_spellings_that_reach_the_commit(repo, tmp_path, command):
    cwd = tmp_path if "{repo}" in command else repo
    assert commit_guard.handle(event(command.format(repo=shlex.quote(str(repo))), cwd)).block


@pytest.mark.parametrize("command", [
    "git status", "git commit-tree HEAD^{tree}", "echo git commit", "git log --grep commit",
])
def test_other_commands_pass(repo, command):
    assert commit_guard.handle(event(command, repo)) == Reply()


def test_a_declared_exception_passes_and_is_logged(repo):
    f = paths.config_dir() / "commit-guard.yaml"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("allow:\n  - Acme/*\n", encoding="utf-8")
    assert commit_guard.handle(event("git commit -m x", repo)) == Reply()
    row = json.loads(commit_guard.log_path().read_text(encoding="utf-8").splitlines()[-1])
    assert row["repo"] == "acme/widgets" and row["decision"] == "allowed-by-config"


def test_an_unreadable_exception_file_does_not_open_the_branch(repo):
    f = paths.config_dir() / "commit-guard.yaml"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("allow: [unclosed\n", encoding="utf-8")
    assert commit_guard.handle(event("git commit -m x", repo)).block


def test_off_unless_enabled(repo, enable_guards):
    enable_guards("plain")
    assert commit_guard.handle(event("git commit -m x", repo)) == Reply()


@pytest.mark.parametrize("url", [
    "git@github.com:acme/widgets.git", "https://github.com/acme/widgets.git",
    "https://github.com/acme/widgets", "ssh://git@github.com/acme/widgets.git",
])
def test_slug_of_every_remote_spelling(url):
    assert commit_guard._slug(url) == "acme/widgets"


def test_a_home_relative_cd_is_followed(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert commit_guard.commit_dirs("cd ~/widgets && git commit -m x", "/elsewhere") == [
        str(repo)]

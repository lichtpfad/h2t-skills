"""#762: at the end of a turn, the agent's commits that no remote branch holds."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
from datetime import UTC, datetime, timedelta

import pytest

from h2t_ops.hooks import push_reminder
from h2t_ops.hooks.emit import Reply


def git(repo, *args, env=None):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@x",
                    *args], check=True, capture_output=True,
                   env={**os.environ, **env} if env else None)


@pytest.fixture
def repo(tmp_path):
    """A clone on main of a local bare origin, in step with it."""
    origin = tmp_path / "widgets.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    r = tmp_path / "widgets"
    git(tmp_path, "clone", "-q", str(origin), str(r))
    git(r, "commit", "-q", "--allow-empty", "-m", "init")
    git(r, "push", "-q", "origin", "main")
    return r


def transcript(tmp_path, *commands, cwd):
    """A session transcript whose assistant ran each command through Bash in cwd, a few
    seconds ago."""
    f = tmp_path / "session.jsonl"
    stamp = (datetime.now(UTC) - timedelta(seconds=5)).isoformat().replace("+00:00", "Z")
    rows = [{"type": "user", "cwd": str(cwd), "message": {"content": "commit it"}}]
    rows += [{"type": "assistant", "cwd": str(cwd), "timestamp": stamp, "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": c}}]}} for c in commands]
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return str(f)


def stop(path, **extra):
    return {"hook_event_name": "Stop", "session_id": "s1", "transcript_path": path,
            "stop_hook_active": False, **extra}


def committed(repo, tmp_path, message="work"):
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    return transcript(tmp_path, f"git commit -m {message}", cwd=repo)


def test_a_commit_not_pushed_stops_the_turn_once(repo, tmp_path, enable_guards):
    enable_guards("push")
    path = committed(repo, tmp_path)
    reply = push_reminder.handle(stop(path))
    assert reply.block is True
    assert "ветка main: 1" in reply.text and str(repo) in reply.text
    assert push_reminder.handle(stop(path)) == Reply()        # the same state: said once


def test_a_new_commit_is_a_new_state(repo, tmp_path, enable_guards):
    enable_guards("push")
    path = committed(repo, tmp_path)
    assert push_reminder.handle(stop(path)).block is True
    git(repo, "commit", "-q", "--allow-empty", "-m", "more")
    reply = push_reminder.handle(stop(path))
    assert reply.block is True and "ветка main: 2" in reply.text


def test_pushed_commits_pass(repo, tmp_path, enable_guards):
    enable_guards("push")
    path = committed(repo, tmp_path)
    git(repo, "push", "-q", "origin", "main")
    assert push_reminder.handle(stop(path)) == Reply()


def test_a_branch_never_pushed_counts(repo, tmp_path, enable_guards):
    enable_guards("push")
    git(repo, "switch", "-q", "-c", "feat/x")
    path = committed(repo, tmp_path)
    reply = push_reminder.handle(stop(path))
    assert reply.block is True and "ветка feat/x: 1" in reply.text and "ветка main" not in reply.text


def test_a_branch_left_before_the_session_is_not_counted(repo, tmp_path, enable_guards):
    """A squash-merged branch whose remote was deleted: its commits are on no remote, and
    the work is long in main. 19 of them came up on the first live run."""
    enable_guards("push")
    git(repo, "switch", "-q", "-c", "old/merged")
    git(repo, "commit", "-q", "--allow-empty", "-m", "old",
        env={"GIT_COMMITTER_DATE": "2026-05-01T12:00:00Z"})
    git(repo, "switch", "-q", "main")
    path = committed(repo, tmp_path)
    reply = push_reminder.handle(stop(path))
    assert reply.block is True and "ветка main: 1" in reply.text
    assert "old/merged" not in reply.text


def test_git_dash_c_from_elsewhere_is_followed(repo, tmp_path, enable_guards):
    enable_guards("push")
    git(repo, "commit", "-q", "--allow-empty", "-m", "work")
    path = transcript(tmp_path, f"git -C {shlex.quote(str(repo))} commit -m work", cwd=tmp_path)
    assert push_reminder.handle(stop(path)).block is True


def test_a_session_that_did_not_commit_is_not_reminded(repo, tmp_path, enable_guards):
    """Unpushed commits from before, or by the owner, are not this session's."""
    enable_guards("push")
    git(repo, "commit", "-q", "--allow-empty", "-m", "owner's")
    path = transcript(tmp_path, "git status", "echo commit", cwd=repo)
    assert push_reminder.handle(stop(path)) == Reply()


def test_a_repository_without_origin_passes(tmp_path, enable_guards):
    enable_guards("push")
    r = tmp_path / "local"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    path = committed(r, tmp_path)
    assert push_reminder.handle(stop(path)) == Reply()


def test_stop_hook_active_passes(repo, tmp_path, enable_guards):
    """The turn the reminder itself started: blocking again would loop."""
    enable_guards("push")
    path = committed(repo, tmp_path)
    assert push_reminder.handle(stop(path, stop_hook_active=True)) == Reply()


def test_off_unless_enabled(repo, tmp_path, enable_guards):
    path = committed(repo, tmp_path)
    assert push_reminder.handle(stop(path)) == Reply()        # no user.yaml
    enable_guards("commit")
    assert push_reminder.handle(stop(path)) == Reply()        # another guard only


def test_a_missing_transcript_passes(enable_guards):
    enable_guards("push")
    assert push_reminder.handle(stop("/no/such/transcript.jsonl")) == Reply()

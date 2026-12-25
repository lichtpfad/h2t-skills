"""push-reminder (Stop): the agent's commits that no remote branch holds yet (#762).

A commit the agent made and never pushed stays on the disk: 12 of 63 repositories had a
default branch ahead of GitHub, the oldest commits from May (#723). In half of them a commit
straight to `main` is the normal process, so the cure is the push, not a refusal of the
commit (commit-guard, #761). This hook reminds once and pushes nothing: a push publishes,
and some of the repositories are public.

At the end of a turn the hook reads the session transcript for the Bash `git commit`
commands of this session (`cd dir` and `git -C dir` followed, commit_guard.commit_dirs). For
each such repository with an `origin` it counts, per local branch, the commits no remote
branch holds (`git rev-list --count <branch> --not --remotes`). If there are any, the stop is
blocked once with the list: the agent pushes or tells the owner why the commits stay.

The same state (repository, branch, tip) is reminded once per session, written to
run/push-reminder/<session>.jsonl, and `stop_hook_active` passes: a blocking Stop hook must
not loop (grade-guard). Opt-in like every guard: `guards: [push]` in user.yaml.

Not covered: a commit made by a script the agent started, a `git commit` inside `bash -c`,
and a subagent's commit (its transcript is a separate file).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from h2t_ops.hooks.commit_guard import _git, _slug, commit_dirs
from h2t_ops.hooks.emit import Reply
from h2t_ops.hooks.switch import guard_enabled

_SID = re.compile(r"^[A-Za-z0-9_.-]+$")


def state_path(session_id: str) -> Path:
    from h2t_ops.core import paths
    return paths.run_dir() / "push-reminder" / f"{session_id}.jsonl"


def session_commit_dirs(transcript_path: str) -> list[str]:
    """The directory of every `git commit` the session ran through Bash, oldest first."""
    try:
        raw = Path(transcript_path).read_bytes()
    except OSError:
        return []
    out: list[str] = []
    for line in raw.splitlines():
        if b"commit" not in line or b'"tool_use"' not in line:   # most lines: no parse
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if entry.get("type") != "assistant":
            continue
        cwd = str(entry.get("cwd") or "")
        for block in (entry.get("message") or {}).get("content") or []:
            if (isinstance(block, dict) and block.get("type") == "tool_use"
                    and block.get("name") == "Bash"):
                command = str((block.get("input") or {}).get("command") or "")
                out.extend(commit_dirs(command, cwd))
    return out


def unpushed(where: str) -> tuple[str, str, list[tuple[str, str, int]]] | None:
    """(top level, owner/name, [(branch, tip, commits no remote holds)]), or None when the
    directory is no repository with an origin."""
    top = _git(where, "rev-parse", "--show-toplevel")
    url = _git(where, "remote", "get-url", "origin") if top else None
    if not top or not url:
        return None
    top = str(Path(top))    # git answers C:/x on Windows; the owner's spelling is C:\x
    refs = _git(top, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads")
    rows = []
    for ref in (refs or "").splitlines():
        branch, _, tip = ref.rpartition(" ")
        count = _git(top, "rev-list", "--count", f"refs/heads/{branch}", "--not", "--remotes")
        if count and count.isdigit() and int(count) > 0:
            rows.append((branch, tip, int(count)))
    return top, _slug(url), rows


def _reminded(session_id: str) -> set[str]:
    try:
        text = state_path(session_id).read_text(encoding="utf-8")
    except OSError:
        return set()
    return {line for line in text.splitlines() if line}


def _remember(session_id: str, keys: list[str]) -> None:
    from h2t_ops.core import store
    from h2t_ops.core.errors import H2TError
    try:
        for key in keys:
            store.append(state_path(session_id), key, place="run")
    except (OSError, H2TError) as exc:
        # Not remembered means reminded again next turn: said, not swallowed (hooks.md).
        print(f"h2t push-reminder: state not written: {exc}", file=sys.stderr)


def handle(event: dict) -> Reply:
    if not guard_enabled("push") or event.get("stop_hook_active"):
        return Reply()
    session_id = str(event.get("session_id") or "")
    if not _SID.match(session_id):
        return Reply()
    seen, lines, keys = _reminded(session_id), [], []
    tops: set[str] = set()
    for where in session_commit_dirs(str(event.get("transcript_path") or "")):
        found = unpushed(where)
        if found is None or found[0] in tops:
            continue
        top, slug, rows = found
        tops.add(top)
        fresh = [r for r in rows if f"{top}\t{r[0]}\t{r[1]}" not in seen]
        if not fresh:
            continue
        keys += [f"{top}\t{b}\t{tip}" for b, tip, _ in fresh]
        lines.append(f"- {top} ({slug}): " + ", ".join(f"ветка {b}: {n}" for b, _, n in fresh))
    if not lines:
        return Reply()
    _remember(session_id, keys)
    return Reply(text=(
        "h2t push-reminder: коммиты не отправлены на GitHub, их нет ни в одной ветке origin "
        "(число коммитов по веткам):\n" + "\n".join(lines) + "\n"
        "Отправь их: git push origin <ветка>. Если в репозитории работают через PR, а коммиты "
        "лежат в основной ветке, её не пушь: перенеси коммиты в новую ветку и открой PR. Если "
        "коммиты должны остаться на диске, скажи владельцу почему. Для этого состояния "
        "напоминание больше не повторится."), block=True)

"""commit-guard (PreToolUse: Bash): no agent commit on the default branch of a repo with origin (#723).

Work that is committed straight to `main` stays on the disk: there is no branch to push and
no PR to merge, and a protected `main` then refuses the push. The guard refuses `git commit`
when the repository has an `origin` and its current branch is the default one (`origin/HEAD`,
else `origin/main` or `origin/master`). The remedy is in the refusal: a branch, then a PR.

Opt-in like every guard that imposes a rule on the user's repositories: `guards: [commit]`
in user.yaml (§15 rule 5, switch.py). Exceptions are declared, not remembered: repositories
listed in config/commit-guard.yaml by their GitHub `owner/name` (a path differs per machine),
each pass written to logs/commit-guard.jsonl.

    allow:
      - lichtpfad/config      # fnmatch, case-insensitive: lichtpfad/* allows all of them

Not covered: a commit made by a script the agent started (no Bash command names it), and a
`git commit` inside a `bash -c` string.
"""
from __future__ import annotations

import fnmatch
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from h2t_ops.hooks.emit import Reply
from h2t_ops.hooks.outward_door import _is_operator, _tokens
from h2t_ops.hooks.switch import guard_enabled

_GIT_VALUE_OPTIONS = {"-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}


def log_path() -> Path:
    from h2t_ops.core import paths
    return paths.logs_dir() / "commit-guard.jsonl"


def config_path() -> Path:
    from h2t_ops.core import paths
    return paths.config_dir() / "commit-guard.yaml"


def _move(here: str, to: str) -> str:
    """Where `cd to` or `git -C to` lands from `here`; ~ is the user's home."""
    if to.startswith("~"):
        from h2t_ops.core import paths
        return str(paths.expand_user_dest(to))
    return os.path.join(here, to)


def commit_dirs(command: str, cwd: str) -> list[str]:
    """The directory of every `git commit` in the command: `-C dir` and a leading `cd dir`
    move it, as they would in the shell."""
    try:
        tokens = _tokens(command)
    except ValueError:
        return []
    out, here, segment = [], cwd, []
    for tok in [*tokens, ";"]:
        if not _is_operator(tok):
            if segment or "=" not in tok or tok.startswith("-"):   # VAR=x git commit
                segment.append(tok)
            continue
        if segment[:1] == ["cd"] and len(segment) > 1:
            here = _move(here, segment[1])
        elif segment and Path(segment[0]).name in ("git", "git.exe"):
            where, i = here, 1
            while i < len(segment) and segment[i].startswith("-"):
                opt = segment[i]
                if opt == "-C" and i + 1 < len(segment):
                    where = _move(where, segment[i + 1])
                    i += 2
                elif opt in _GIT_VALUE_OPTIONS and "=" not in opt:
                    i += 2
                else:
                    i += 1
            if i < len(segment) and segment[i] == "commit":
                out.append(where)
        segment = []
    return out


def _git(where: str, *args: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", where, *args], capture_output=True, text=True,
                              timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _default_branch(where: str) -> str | None:
    head = _git(where, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if head:
        return head.removeprefix("origin/")
    for name in ("main", "master"):
        if _git(where, "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{name}") is not None:
            return name
    return None


def _slug(url: str) -> str:
    """owner/name of a GitHub-style remote URL: https, ssh and scp-like spellings."""
    path = url.split(":", 1)[1] if "://" not in url and ":" in url else url.split("://", 1)[-1]
    parts = [p for p in path.removesuffix(".git").split("/") if p]
    return "/".join(parts[-2:])


def _allowed(slug: str) -> bool:
    import yaml
    f = config_path()
    try:
        doc = yaml.safe_load(f.read_text(encoding="utf-8-sig")) or {}
    except FileNotFoundError:
        return False
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        print(f"h2t commit-guard: {f} is not read ({exc}); no exception applies", file=sys.stderr)
        return False
    allow = doc.get("allow", []) if isinstance(doc, dict) else []
    return any(isinstance(p, str) and fnmatch.fnmatch(slug.casefold(), p.casefold())
               for p in allow)


def _log(event: dict, where: str, slug: str, branch: str) -> None:
    from h2t_ops.core import store
    from h2t_ops.core.errors import H2TError
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "session_id": event.get("session_id"),
           "repo": slug, "dir": where, "branch": branch, "decision": "allowed-by-config"}
    try:
        store.append(log_path(), json.dumps(row, ensure_ascii=False), place="logs")
    except (OSError, H2TError) as exc:
        print(f"h2t commit-guard: log row not written: {exc}", file=sys.stderr)


def handle(event: dict) -> Reply:
    if event.get("tool_name") != "Bash" or not guard_enabled("commit"):
        return Reply()
    command = str((event.get("tool_input") or {}).get("command") or "")
    for where in commit_dirs(command, str(event.get("cwd") or os.getcwd())):
        url = _git(where, "remote", "get-url", "origin")
        branch = _git(where, "symbolic-ref", "--quiet", "--short", "HEAD")
        if not url or not branch or branch != _default_branch(where):
            continue
        slug = _slug(url)
        if _allowed(slug):
            _log(event, where, slug, branch)
            continue
        return Reply(text=(
            f"h2t commit-guard: коммит в основную ветку {branch} репозитория {slug} закрыт. "
            f"Сделай ветку от origin/{branch} (git switch -c feat/<тема>), закоммить там и "
            f"открой PR. Если в этом репозитории коммиты в {branch} разрешены, владелец "
            f"вписывает его в {config_path()}: allow: [{slug}]."), block=True)
    return Reply()

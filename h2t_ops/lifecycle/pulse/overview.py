"""`h2t-ops sessions overview`: every project's GitHub state and how recently it was worked on.

The repositories come from the first source that names any (the dev-overview skill's tiers):

1. domains.yaml in the config place: each project's `github:` and every `github_repos:` entry;
2. the session index: the `origin` remote of each repository a session ran in, GitHub only;
3. `gh repo list` of the signed-in account, no forks or archived repos, minus the repos with
   no open issue and no commit in 90 days.

GitHub is read through `gh`, one GraphQL call per repository with its own timeout. A call
that fails or times out makes a row with `error`, never an exception. Activity is the age of
the project's newest session record across every machine, not of the last commit.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

from h2t_ops.core import paths
from h2t_ops.lifecycle.index import build as index_build
from h2t_ops.lifecycle.index import query

TIMEOUT_S = 20
ACTIVE_DAYS, SLOW_DAYS = 3, 14      # ≤3 active, 4–14 slow, older or never stalled
QUIET_DAYS = 90                     # tier 3 drops a repo with no open issue and no commit since
CLASSES = ("active", "slow", "stalled")

_QUERY = """query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {
  issues(states: OPEN, first: 3, orderBy: {field: CREATED_AT, direction: DESC}) {
    totalCount nodes { number title } }
  milestones(states: OPEN, first: 100) { nodes { title
    openIssues: issues(states: OPEN) { totalCount }
    closedIssues: issues(states: CLOSED) { totalCount } } }
  defaultBranchRef { target { ... on Commit { oid committedDate messageHeadline } } }
} }"""
# issues first: 3, the newest the skill shows inline. milestones first: 100 is the GraphQL
# maximum; a repository with more than 100 open milestones is not handled (no paging).

_SLUG = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
# Never a placeholder id: work in one unregistered repo would make every other one look active.
_PLACEHOLDER_PROJECTS = {"", "unregistered", "unknown"}
_GITHUB = re.compile(r"github\.com[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?/?$")


class GhError(Exception):
    """A gh call that failed, timed out or answered with something that is not JSON."""


def run_gh(args: list[str]):
    """Parsed JSON of `gh <args>`; GhError with gh's own message on any failure."""
    try:
        done = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise GhError(f"gh timed out after {TIMEOUT_S} s") from None
    except OSError as exc:
        raise GhError(f"gh cannot run: {exc}") from None
    if done.returncode != 0:
        lines = (done.stderr or done.stdout or "").strip().splitlines()
        raise GhError(lines[-1] if lines else f"gh exited {done.returncode}")
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise GhError("gh answered with something that is not JSON") from None


def _remote(repo_path: str) -> str:
    try:
        done = subprocess.run(["git", "-C", repo_path, "remote", "get-url", "origin"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def _slug(url: str) -> str:
    m = _GITHUB.search(url.strip())
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def _from_domains() -> list[dict]:
    _mapping, domains = index_build.load_ontology(paths.config_dir())
    out, seen = [], set()
    for domain, data in (domains.get("domains") or {}).items():
        for proj in (data or {}).get("projects") or []:
            if not isinstance(proj, dict) or not proj.get("id"):
                continue
            pid = str(proj["id"])
            label = str(proj.get("label") or pid)
            listed = [(proj["github"], "github")] if proj.get("github") else []
            listed += [(r, "github_repos") for r in proj.get("github_repos") or []]
            for slug, how in listed:
                slug = str(slug).strip()
                if slug and slug not in seen:
                    seen.add(slug)
                    out.append({"repo": slug, "domain": str(domain), "project": pid,
                                "label": label, "listed_as": how})
    return out


def _from_sessions(git_remote: Callable[[str], str]) -> list[dict]:
    with query.connect() as conn:
        rows = conn.execute("SELECT repo, project, domain, updated_at FROM sessions "
                            "WHERE COALESCE(repo, '') <> '' ORDER BY updated_at DESC, path").fetchall()
    out, seen_paths, seen = [], set(), set()
    for repo_path, project, domain, updated_at in rows:
        if repo_path in seen_paths:
            continue
        seen_paths.add(repo_path)
        slug = _slug(git_remote(repo_path))
        if slug and slug not in seen:
            seen.add(slug)
            out.append({"repo": slug, "domain": domain or "", "project": project or "",
                        "label": project or "", "listed_as": "session",
                        "session_at": updated_at})      # newest first: this repo's own newest
    return out


def _from_gh(gh: Callable) -> tuple[list[dict], str | None]:
    """(repos, why the listing failed or None)."""
    try:
        listed = gh(["repo", "list", "--no-archived", "--source", "--json", "nameWithOwner",
                     "--limit", "100"])
    except GhError as exc:
        return [], str(exc)
    return [{"repo": r["nameWithOwner"], "domain": "", "project": "", "label": "",
             "listed_as": "gh"} for r in listed or [] if isinstance(r, dict) and r.get("nameWithOwner")], None


def _last_sessions() -> dict[str, str]:
    """Newest updated_at per project, every machine."""
    with query.connect() as conn:
        return {p: u for p, u in conn.execute(
            "SELECT project, max(updated_at) FROM sessions WHERE COALESCE(updated_at, '') <> '' "
            "GROUP BY project")}


def _day(stamp: str | None) -> date | None:
    if not stamp:
        return None
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().date()
    except ValueError:
        try:
            return date.fromisoformat(stamp[:10])
        except ValueError:
            return None


def activity(days: int | None) -> str:
    if days is None or days > SLOW_DAYS:
        return "stalled"
    return "active" if days <= ACTIVE_DAYS else "slow"


def _github(gh: Callable, slug: str) -> dict:
    owner, _, name = slug.partition("/")
    # -f, not -F: -F reads `@path` as a file to upload and sends digits as a number.
    got = gh(["api", "graphql", "-f", f"query={_QUERY}", "-f", f"owner={owner}", "-f", f"name={name}"])
    repo = ((got or {}).get("data") or {}).get("repository")
    if not repo:
        errors = (got or {}).get("errors") or []
        raise GhError(errors[0].get("message", "no such repository") if errors else "no such repository")
    milestones = [{"title": m["title"], "open": m["openIssues"]["totalCount"],
                   "closed": m["closedIssues"]["totalCount"]}
                  for m in (repo.get("milestones") or {}).get("nodes") or []]
    current = max(milestones, key=lambda m: m["open"], default=None)   # first wins a tie
    target = (repo.get("defaultBranchRef") or {}).get("target") or {}
    commit_day = _day(target.get("committedDate"))
    return {
        "milestone": ({"title": current["title"], "closed": current["closed"],
                       "total": current["open"] + current["closed"]} if current else None),
        "open_issues": repo["issues"]["totalCount"],
        "top_issues": [{"number": i["number"], "title": i["title"]} for i in repo["issues"]["nodes"]],
        "last_commit": ({"sha": target.get("oid", "")[:7], "date": commit_day.isoformat(),
                         "message": target.get("messageHeadline", "")} if commit_day else None),
    }


def _fetch(gh: Callable, slug: str) -> dict:
    if not _SLUG.fullmatch(slug):
        return {"milestone": None, "open_issues": None, "top_issues": [], "last_commit": None,
                "error": f"{slug!r} is not an owner/name slug of letters, digits, _ . -"}
    try:
        return {**_github(gh, slug), "error": None}
    except (GhError, KeyError, TypeError, AttributeError) as exc:
        message = str(exc) if isinstance(exc, GhError) else f"unexpected answer from gh: {exc!r}"
        return {"milestone": None, "open_issues": None, "top_issues": [], "last_commit": None,
                "error": message}


def _sort_key(row: dict):
    return CLASSES.index(row["activity"]), -(row["open_issues"] or 0), row["repo"]


def _summary(rows: list[dict], discovery_error: str | None = None) -> dict:
    with_ms = [r for r in rows if r["milestone"] and r["milestone"]["total"]]
    best = max(with_ms, key=lambda r: r["milestone"]["closed"] / r["milestone"]["total"], default=None)
    return {"open_issues": sum(r["open_issues"] or 0 for r in rows), "repos": len(rows),
            "errors": sum(1 for r in rows if r["error"]),
            "discovery_error": discovery_error,
            "most_progress": ({"repo": best["repo"],
                               "percent": round(100 * best["milestone"]["closed"] / best["milestone"]["total"])}
                              if best else None)}


def build(*, gh: Callable | None = None, today: date | None = None,
                   git_remote: Callable[[str], str] = _remote) -> dict:
    gh = gh or run_gh
    today = today or date.today()
    repos, source, discovery_error = _from_domains(), "domains", None
    if not repos:
        repos, source = _from_sessions(git_remote), "sessions"
    if not repos:
        (repos, discovery_error), source = _from_gh(gh), "gh"
    last = _last_sessions()
    with ThreadPoolExecutor(max_workers=8) as pool:
        fetched = list(pool.map(lambda r: _fetch(gh, r["repo"]), repos))
    rows = []
    for entry, got in zip(repos, fetched, strict=True):
        entry = dict(entry)
        own = entry.pop("session_at", None)
        # A registered project is dated by its newest session in any of its repositories; a
        # placeholder id ("unregistered") is shared by unrelated repositories, so those are
        # dated by their own newest session (sessions tier) or not at all.
        if entry["project"] not in _PLACEHOLDER_PROJECTS:
            day = _day(last.get(entry["project"]))
        else:
            day = _day(own)
        days = (today - day).days if day else None
        row = {**entry, **got, "last_session": day.isoformat() if day else None,
               "days_since_session": days, "activity": activity(days)}
        if source == "gh" and not row["error"] and not row["open_issues"]:
            commit = row["last_commit"]
            if not commit or (today - date.fromisoformat(commit["date"])).days > QUIET_DAYS:
                continue
        rows.append(row)
    rows.sort(key=_sort_key)
    return {"date": today.isoformat(), "source": source, "repos": rows, "summary": _summary(rows, discovery_error)}



_HEAD = {"active": "Active (last session 3 days ago or less)",
         "slow": "Slow (last session 4 to 14 days ago)",
         "stalled": "Stalled (last session over 14 days ago, or none)"}


def bar(closed: int, total: int) -> str:
    full = round(closed / total * 10) if total else 0
    return "█" * full + "░" * (10 - full)


def _line(row: dict) -> list[str]:
    name = row["repo"] + (f" ({row['label']})" if row["listed_as"] == "github_repos" else "")
    last = (f"last session {row['days_since_session']}d ago ({row['last_session']})"
            if row["last_session"] else "no sessions")
    if row["error"]:
        return [f"{name}   error: {row['error']}   {last}"]
    ms = row["milestone"]
    progress = (f"{bar(ms['closed'], ms['total'])}  {ms['title']} ({ms['closed']}/{ms['total']})"
                if ms else "no open milestone")
    out = [f"{name}   {progress}   open issues: {row['open_issues']}   {last}"]
    if row["top_issues"]:
        out.append("  open: " + ", ".join(f"#{i['number']} {i['title']}" for i in row["top_issues"]))
    return out


def render(result: dict) -> str:
    lines = [f"Dev overview {result['date']} (repos from {result['source']})"]
    for cls in CLASSES:
        rows = [r for r in result["repos"] if r["activity"] == cls]
        if rows:
            lines += ["", _HEAD[cls], *[ln for r in rows for ln in _line(r)]]
    s = result["summary"]
    lines += ["", f"open issues: {s['open_issues']} across {s['repos']} repos"]
    if s["most_progress"]:
        lines.append(f"most progress: {s['most_progress']['repo']} ({s['most_progress']['percent']}%)")
    if s["errors"]:
        lines.append(f"repos gh could not read: {s['errors']}")
    if s["discovery_error"]:
        lines.append(f"could not list repositories: {s['discovery_error']}")
    return "\n".join(lines)

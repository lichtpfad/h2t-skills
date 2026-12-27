#!/usr/bin/env python3
"""Scaffold a new project directory in h2t ecosystem.

Usage:
  scaffold_project.py create --id X --type TYPE --stack S --dir D [--description T] [--dry-run]
  scaffold_project.py github --github OWNER/REPO --source PATH [--description T] [--private]
"""
import argparse
import io
import json
import subprocess
import sys
from pathlib import Path

from h2t_ops.core import paths, store
from h2t_ops.tools.docs.project_types import PROJECT_TYPES, SCAFFOLD_TYPE_TO_TEMPLATE

# The project types and docs-init ship in the package (h2t_ops.tools.docs): no h2t-dev
# plugin tree to find them in.
_PROJECT_TYPES_AVAILABLE = True

_COMMAND = "h2t-scaffold-project"   # its allow-list: h2t_ops/core/repo_writers.py


_H2T_LINT_ENTRIES = """\
# docs-lint temp files
.h2t/lint-before.json
.h2t/lint-after.json
# scratch: probes, dumps, drafts — per task, never committed. Run EVIDENCE goes to
# docs/.artifacts/<run_id>/ and IS committed. Scratch vs run-record split.
/.scratch/
"""

GITIGNORE_TEMPLATES: dict[str, str] = {
    "python": """\
.venv/
__pycache__/
*.pyc
*.pyo
*.pyd
dist/
build/
*.egg-info/
.env
.env.*
""" + _H2T_LINT_ENTRIES,
    "js": """\
node_modules/
dist/
.env
.env.*
*.log
.DS_Store
""" + _H2T_LINT_ENTRIES,
    "ts": """\
node_modules/
dist/
.env
.env.*
*.log
*.js.map
.DS_Store
""" + _H2T_LINT_ENTRIES,
    "rust": """\
target/
.env
.env.*
""" + _H2T_LINT_ENTRIES,
    "none": """\
.env
.env.*
*.log
""" + _H2T_LINT_ENTRIES,
}

DCC_GITIGNORE = """\
*.cache
*.bak
Backup/
.env
.env.*
""" + _H2T_LINT_ENTRIES

CLAUDE_MD_TEMPLATE = """\
# {id}

## What

{description}

## Stack

{stack_display}

## Commands

```bash
# TODO: fill in
```

## Scratch and evidence

- Probes, dumps, drafts → `.scratch/<issue>-<slug>/` (git-ignored; emptied when the issue closes).
- Evidence that a run happened (receipt, gate output, log tail) → `docs/.artifacts/<run_id>/`, committed.
- Scripts that survive their first use → `scripts/`, with `--help` and dry-run by default.
- Never write scripts, dumps or drafts into `docs/superpowers/plans|specs` (guarded).
"""

README_TEMPLATE = "# {id}\n\n{description}\n"

# Local fallbacks — exact copy of old DIR_STRUCTURE/TYPE_TO_TEMPLATE
# Used only when project_types lib is unavailable (stale cache run)
_DIR_STRUCTURE_FALLBACK: dict[str, list[str]] = {
    "code": ["src", "tests", "docs"],
    "docs": ["docs", "research"],
    "dcc": ["assets", "scripts", "exports"],
    "directory": [],
}

_TYPE_TO_TEMPLATE_FALLBACK: dict[str, str] = {
    "code-github": "code_repo",
    "code-local": "code_repo",
    "docs": "research_project",
    "dcc": "creative_project",
    "directory": "ops_workflow",
}


def template_for_type(project_type: str) -> str:
    mapping = SCAFFOLD_TYPE_TO_TEMPLATE if _PROJECT_TYPES_AVAILABLE else _TYPE_TO_TEMPLATE_FALLBACK
    return mapping.get(project_type, "code_repo")


def write_setup_report(
    *,
    project_dir: Path,
    project_id: str,
    template: str,
    status: str,
    actions: list[str],
) -> dict:
    import datetime

    report = {
        "schema": "h2t_project_setup_report/v0.1",
        "schema_version": "0.1",
        "producer": "h2t-core/scaffold-project",
        "produced_at": datetime.datetime.utcnow().isoformat() + "Z",
        "project_id": project_id,
        "template": template,
        "repo_root": str(project_dir),
        "status": status,
        "actions": actions,
        "safe_next_action": "Run h2t-core:session-start in the project directory",
        "evidence": {
            "project_dir_exists": project_dir.exists(),
        },
    }
    store.repo(project_dir, _COMMAND).replace(".h2t/project-setup-report.json",
                                              json.dumps(report, ensure_ascii=False, indent=2))
    return report


def _run(cmd: list[str], cwd: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8")


_STRUCTURE_YAML_TEMPLATE = """\
# Structure guard configuration — managed by h2t-core:scaffold-project
# Used by h2t_ops/hooks/structure_guard.py (the structure-guard hook)

# An unlisted top-level directory is BLOCKED, not warned about. Add a new one
# here before writing into it — including any not needed on day one.
allowed_root_dirs:
  - src/
  - tests/
  - docs/
  - scripts/
  - .h2t/
  - .claude/
  - .github/

# Sections under docs/. A NEW first-level section and a NEW loose file in the
# docs/ root are BLOCKED; a directory that already exists is allowed by existing,
# so this list never has to grow to match the repo. Add a section here only when
# you mean to introduce one.
allowed_doc_dirs:
  - superpowers/
  - adr/
  - reports/
  - archive/

# A blacklist of shapes — the obvious cases only. It can never be the main
# defence: it has to name what an agent might invent, and the next write invents
# something else. The two allowlists above are the defence.
forbidden_patterns:
  - "tmp_*"
  - "*_tmp.*"
  - "*_v2.*"
  - "*_copy.*"
  - "*_backup.*"

plan_dirs:
  - path: "docs/superpowers/plans/"
    pattern: "^\\d{4}-\\d{2}-\\d{2}-.+\\.md$"

# Dirs whose Markdown files must open with a --- frontmatter block.
# Presence-only block (structure_guard); field-level validation is docs-lint's job.
frontmatter_dirs:
  - docs/superpowers/plans/
  - docs/superpowers/specs/
  - docs/adr/
"""


def write_structure_yaml(project_dir: Path) -> bool:
    """Write .h2t/structure.yaml if it doesn't exist. Returns True if written."""
    if (project_dir / ".h2t" / "structure.yaml").exists():
        return False
    store.repo(project_dir, _COMMAND).create(".h2t/structure.yaml", _STRUCTURE_YAML_TEMPLATE)
    return True


def cmd_create(args: argparse.Namespace) -> dict:
    base = paths.expand_user_dest(args.dir).resolve()
    project_dir = base / args.id
    type_base = args.type.split("-")[0]
    template = template_for_type(args.type)
    if _PROJECT_TYPES_AVAILABLE:
        dirs = PROJECT_TYPES.get(template, {}).get("root_dirs", [])
    else:
        dirs = _DIR_STRUCTURE_FALLBACK.get(type_base, [])
    is_git = args.type in ("code-github", "code-local")

    if args.dry_run:
        items = [f"mkdir {project_dir}"] if not project_dir.exists() else []
        for d in dirs:
            if not (project_dir / d).exists():
                items.append(f"mkdir {project_dir / d}")
        for fname in (".gitignore", "README.md", "CLAUDE.md"):
            if not (project_dir / fname).exists():
                items.append(f"write {project_dir / fname}")
        if is_git and not (project_dir / ".git").exists():
            items.append(f"git init {project_dir}")
            items.append("initial commit (chore: initial scaffold) — new files only")
        return {
            "status": "dry-run",
            "merge": project_dir.exists(),
            "path": str(project_dir),
            "would_create": items,
        }

    if project_dir.exists() and not args.merge:
        return {"status": "exists", "path": str(project_dir),
                "message": f"Directory {project_dir} already exists"}

    is_merge = project_dir.exists() and args.merge
    if not is_merge:
        store.mkdir(project_dir, place="repo", dest=True)   # the directory you named
        actions = [f"Created {project_dir}"]
        status_key = "ok"
    else:
        actions = [f"Merging into existing {project_dir}"]
        status_key = "merged"
    rw = store.repo(project_dir, _COMMAND)

    created_files: list[str] = []

    for d in dirs:
        dp = project_dir / d
        if dp.is_dir():
            continue
        if dp.exists():
            actions.append(f"Skipped {d}/ — path exists as file, not dir")
            continue
        rw.mkdir(d)
        actions.append(f"Created {project_dir / d}")

    gi_path = project_dir / ".gitignore"
    if not gi_path.exists():
        gi_content = DCC_GITIGNORE if type_base == "dcc" else GITIGNORE_TEMPLATES.get(
            args.stack or "none", GITIGNORE_TEMPLATES["none"]
        )
        rw.create(".gitignore", gi_content)
        actions.append("Created .gitignore")
        created_files.append(".gitignore")

    desc = args.description or "TODO"
    readme_path = project_dir / "README.md"
    if not readme_path.exists():
        rw.create("README.md", README_TEMPLATE.format(id=args.id, description=desc))
        actions.append("Created README.md")
        created_files.append("README.md")

    claude_path = project_dir / "CLAUDE.md"
    if not claude_path.exists():
        stack_display = args.stack if (args.stack and args.stack != "none") else "N/A"
        rw.create("CLAUDE.md",
                  CLAUDE_MD_TEMPLATE.format(id=args.id, description=desc, stack_display=stack_display))
        actions.append("Created CLAUDE.md")
        created_files.append("CLAUDE.md")

    # Evidence store: docs/.artifacts/<run_id>/ is committed (standards/scratch-and-run-records.md).
    # .gitkeep so the directory exists from day one and CI's truth-gate can point a command at it.
    artifacts_dir = project_dir / "docs" / ".artifacts"
    if (project_dir / "docs").is_dir() and not artifacts_dir.exists():
        rw.create("docs/.artifacts/.gitkeep", "")
        actions.append("Created docs/.artifacts/ (run evidence store)")
        created_files.append("docs/.artifacts/.gitkeep")

    # Generate .h2t/structure.yaml (idempotent — skip if exists)
    if write_structure_yaml(project_dir):
        actions.append("Created .h2t/structure.yaml")
        if is_git:
            created_files.append(".h2t/structure.yaml")

    if is_git:
        needs_init = not (project_dir / ".git").exists()
        if needs_init:
            r = _run(["git", "init"], cwd=str(project_dir))
            if r.returncode != 0:
                return {"status": "error", "error": f"git init failed: {r.stderr.strip()}"}
            # Force main branch regardless of system default
            _run(["git", "symbolic-ref", "HEAD", "refs/heads/main"], cwd=str(project_dir))
            actions.append("git init (branch: main)")

        if is_merge:
            if created_files:
                _run(["git", "add", "--"] + created_files, cwd=str(project_dir))
                r2 = _run(["git", "commit", "-m", "chore: scaffold merge — add missing files"],
                          cwd=str(project_dir))
                if r2.returncode == 0:
                    actions.append("Committed scaffold files (merge — new files only)")
                else:
                    actions.append(f"Commit skipped: {r2.stderr.strip()}")
            else:
                actions.append("No new files — commit skipped")
        else:
            _run(["git", "add", "."], cwd=str(project_dir))
            r2 = _run(["git", "commit", "-m", "chore: initial scaffold"], cwd=str(project_dir))
            if r2.returncode == 0:
                actions.append("Initial commit: chore: initial scaffold")
            else:
                actions.append(f"Initial commit skipped: {r2.stderr.strip()}")

    di = run_docs_init(args.id, project_dir, template=template)
    actions.append(f"docs-init: {di['status']}")
    if di["status"] == "error":
        return {"status": "error", "error": f"docs-init failed: {di.get('error', '')}"}
    if di["status"] == "ok":
        _critical_files = ["docs/README.md"]
        _critical_dirs = [
            "docs/adr", "docs/reports",
            "docs/superpowers/specs", "docs/superpowers/plans",
        ]
        _missing = [
            p for p in _critical_files if not (project_dir / p).is_file()
        ] + [
            p for p in _critical_dirs if not (project_dir / p).is_dir()
        ]
        if _missing:
            return {
                "status": "error",
                "error": f"docs-init reported ok but critical paths missing: {_missing}",
            }
    if di["status"] == "skip":
        actions.append("WARNING: docs-init skipped — docs structure may be incomplete")

    if is_git:
        ih = install_hooks(project_dir)
        actions.append(f"install-hooks: {ih['status']}")

    write_setup_report(
        project_dir=project_dir,
        project_id=args.id,
        template=template,
        status=status_key,
        actions=actions,
    )

    return {"status": status_key, "path": str(project_dir), "actions": actions}


def cmd_github(args: argparse.Namespace) -> dict:
    cmd = [
        "gh", "repo", "create", args.github,
        "--description", args.description or "",
        "--source", args.source,
        "--remote", "origin",
        "--push",
    ]
    if args.private:
        cmd.append("--private")
    else:
        cmd.append("--public")

    r = _run(cmd)
    if r.returncode == 0:
        url = r.stdout.strip() or f"https://github.com/{args.github}"
        # The full slug: sync_labels hands it to `gh --repo`, where a bare name means the
        # configured owner, not the repository just created.
        sl = run_sync_labels(args.github)
        result = {"status": "ok", "repo": args.github, "url": url,
                  "sync_labels": {**sl, "repo": args.github, "applied": sl["status"] == "ok"}}
        titles = [t.strip() for t in (getattr(args, "milestones", None) or "").split(",") if t.strip()]
        if titles:
            result["milestones"] = create_milestones(args.github, titles)
        return result
    return {"status": "error", "error": r.stderr.strip()}


def create_milestones(slug: str, titles: list[str]) -> dict:
    """Create each milestone through the REST endpoint; gh has no `milestone` command.

    A title the repository already has (open or closed) is reported, not created again.
    """
    out: dict[str, list] = {"created": [], "existing": [], "failed": []}
    r = _run(["gh", "api", f"repos/{slug}/milestones?state=all", "--paginate", "--jq", ".[].title"])
    have = set(r.stdout.splitlines()) if r.returncode == 0 else set()
    for title in titles:
        if title in have:
            out["existing"].append(title)
            continue
        c = _run(["gh", "api", f"repos/{slug}/milestones", "-f", f"title={title}"])
        if c.returncode == 0:
            out["created"].append(title)
            have.add(title)
        elif "already_exists" in c.stderr:
            out["existing"].append(title)
        else:
            out["failed"].append({"title": title, "error": c.stderr.strip()[:200]})
    return out


def run_docs_init(repo_name: str, project_dir: Path, *, template: str = "code_repo") -> dict:
    """Scaffold docs/ in a new project through docs-init, which ships in this package.

    The plugin original skipped when h2t-dev was not installed and failed when it was
    installed without the script (#458). Neither absence exists here: the module is part of
    the package, so the call always runs, and a failure is reported as an error.
    """
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "h2t_ops.tools.docs.docs_init",
            repo_name,
            "--repo-root",
            str(project_dir),
            "--template",
            template,
            "--apply",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if r.returncode == 0:
        return {"status": "ok", "output": r.stdout.strip()[:400]}
    return {"status": "error", "error": r.stderr.strip()[:400] or r.stdout.strip()[:400]}


def run_sync_labels(repo_name: str) -> dict:
    if not repo_name:
        return {"status": "skip", "reason": "no repo name"}
    r = subprocess.run(
        [sys.executable, "-m", "h2t_ops.tools.docs.sync_labels", repo_name, "--apply"],
        capture_output=True, text=True,
    )
    if r.returncode == 0:
        return {"status": "ok", "output": r.stdout.strip()[:200]}
    return {"status": "error", "error": r.stderr.strip()[:200]}


# `h2t-hook <name>`, not a path into the plugin cache. This dict is written into somebody
# else's `.claude/settings.json`, which is normally committed: an absolute path under one
# home directory is wrong on the next machine, and the `latest` junction it used to point at
# is refreshed only by `install-h2t-ops`, never by `/plugin marketplace update`. The launcher
# resolves the handler when the hook fires, through the same ladder the entry points use.
_HOOK_ENTRIES = {
    "Stop": [
        {
            "matcher": "",
            "hooks": [{"type": "command", "command": "h2t-hook on-stop"}],
        }
    ],
    "PostToolUse": [
        {
            "matcher": "Bash(git commit*)",
            "hooks": [
                {"type": "command", "command": "h2t-hook post-git-commit-docs-lint"}
            ],
        }
    ],
}


def _entry_commands(entry: dict) -> list[str]:
    return [
        command.get("command", "")
        for command in entry.get("hooks", [])
        if command.get("type") == "command"
    ]


def ensure_hook_report_cache_ignored(project_dir: Path) -> None:
    dot_git = project_dir / ".git"
    if dot_git.is_dir():
        exclude = (dot_git / "info" / "exclude").resolve()
    elif dot_git.is_file():
        # A worktree: git names the file, and info/exclude is the main repository's,
        # outside project_dir.
        r = _run(["git", "rev-parse", "--git-path", "info/exclude"], cwd=str(project_dir))
        if r.returncode != 0 or not r.stdout.strip():
            return
        exclude = (project_dir / r.stdout.strip()).resolve()
    else:
        return
    if not exclude.parent.exists():
        return
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    line = ".h2t/lifecycle/*.json"
    if line not in existing.splitlines():
        suffix = "" if existing.endswith("\n") or not existing else "\n"
        root = project_dir.resolve()
        if root in exclude.parents:
            store.repo(root, _COMMAND).append(exclude.relative_to(root).as_posix(), suffix + line)
        else:   # the path came from this repository's git, not from the user
            store.append(exclude, suffix + line, place="repo", dest=True)


def install_hooks(project_dir: Path) -> dict:
    settings_path = project_dir / ".claude" / "settings.json"
    if settings_path.exists():
        try:
            data = json.loads(settings_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            data = {}
    else:
        data = {}
    hooks = data.setdefault("hooks", {})
    for event, entries in _HOOK_ENTRIES.items():
        existing = hooks.setdefault(event, [])
        for entry in entries:
            desired_commands = set(_entry_commands(entry))
            already_present = any(
                desired_commands.intersection(_entry_commands(existing_entry))
                for existing_entry in existing
            )
            if not already_present:
                existing.append(entry)
    store.repo(project_dir, _COMMAND).replace(".claude/settings.json", json.dumps(data, indent=2))
    ensure_hook_report_cache_ignored(project_dir)
    return {"status": "ok", "path": str(settings_path)}


def _print_json(payload) -> None:
    """The report goes out as UTF-8 whatever the console codepage says.

    Windows Python encodes a piped stdout with the ANSI codepage, so the em dashes in
    these action strings left as cp1252 (byte 0x97) and every caller decoding UTF-8 got
    a decode error in place of the report — measured on windows-latest, not reasoned.
    lib/gather/runner.py:48 solves the same problem the same way.
    """
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="")
    out.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    out.flush()
    out.detach()  # leave the underlying buffer open


def main() -> None:
    parser = argparse.ArgumentParser(description="Scaffold h2t project")
    sub = parser.add_subparsers(dest="cmd")

    p_create = sub.add_parser("create")
    p_create.add_argument("--id", required=True)
    p_create.add_argument("--type", required=True,
                          choices=["code-github", "code-local", "dcc", "docs", "directory"])
    p_create.add_argument("--stack", default="none",
                          choices=["python", "js", "ts", "rust", "none"])
    p_create.add_argument("--dir", required=True)
    p_create.add_argument("--description", default="")
    p_create.add_argument("--dry-run", action="store_true")
    p_create.add_argument("--merge", action="store_true",
                          help="Supplement existing directory — idempotent, skip existing files")

    p_gh = sub.add_parser("github")
    p_gh.add_argument("--github", required=True, help="owner/repo")
    p_gh.add_argument("--description", default="")
    p_gh.add_argument("--source", required=True, help="local project directory")
    p_gh.add_argument("--private", action="store_true")
    p_gh.add_argument("--milestones", default=None,
                      help="comma-separated milestone titles to create, e.g. 'M1,M2'")

    args = parser.parse_args()

    if args.cmd == "create":
        result = cmd_create(args)
    elif args.cmd == "github":
        result = cmd_github(args)
    else:
        parser.print_help()
        sys.exit(1)

    _print_json(result)


if __name__ == "__main__":
    main()

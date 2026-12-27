"""dev-overview runs one command and computes nothing itself (#612)."""
from __future__ import annotations

import re
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "plugins/h2t-core/skills/dev-overview/SKILL.md"
BLOCK = re.compile(r"<!-- version-check:begin -->.*?<!-- version-check:end -->", re.S)


def _body() -> str:
    text = SKILL.read_text(encoding="utf-8")
    return BLOCK.sub("", text.split("\n---\n", 1)[1])     # past the frontmatter and the version check


def test_skill_calls_the_overview_command():
    assert "h2t-ops sessions overview --json" in _body()


def test_skill_has_no_github_calls_owner_or_home_paths():
    body = _body()
    found = {p: body.count(p) for p in ("gh api", "gh repo list", "gh issue list", "~/Projects",
                                        "lichtpfad")}
    assert {p: n for p, n in found.items() if n} == {}

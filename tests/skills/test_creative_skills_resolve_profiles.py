"""The creative skills take a profile from `h2t-creative`, not from their own lookup (#614, #615).

They used to list two folders and pick "first, else second", which missed the 3.x folder
that `assemble` reads; style-validate described its checks in prose; style-create told the
user to copy a profile out of the plugin cache. Now: `profiles` / `profile-dir` resolve,
`validate` checks, and no skill names a plugin-cache path or rebuilds the profile path.
"""
from __future__ import annotations

from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parents[2] / "plugins" / "h2t-creative" / "skills"
FOUR = ("deck", "landing", "style-create", "style-validate")


def _text(skill: str) -> str:
    return (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("skill", FOUR)
def test_no_skill_rebuilds_the_profile_lookup(skill):
    text = _text(skill)
    for banned in ('$(h2t-creative root)/profiles', 'ls "$(h2t-creative profiles-dir)"',
                   "<first>", "plugins/cache"):
        assert banned not in text, f"{skill}: {banned}"


@pytest.mark.parametrize("skill", ("deck", "landing", "style-validate"))
def test_the_consuming_skills_resolve_through_the_command(skill):
    text = _text(skill)
    assert "h2t-creative profiles --json" in text
    assert "h2t-creative profile-dir" in text or "h2t-creative validate" in text


def test_style_validate_runs_the_command_instead_of_describing_checks():
    text = _text("style-validate")
    assert "h2t-creative validate" in text
    for prose_check in ("export function init(", "--color-bg", "## Brand Intent"):
        assert prose_check not in text, prose_check


def test_style_create_starts_components_from_a_resolved_profile():
    assert "h2t-creative profile-dir h2t-default" in _text("style-create")

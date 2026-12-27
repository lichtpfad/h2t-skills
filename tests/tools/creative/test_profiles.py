"""`h2t-creative profiles`, `profile-dir` and `assemble` resolve a profile through one function (#614).

The skills used to re-implement the lookup in prose (`ls "$(h2t-creative profiles-dir)"
"$(h2t-creative root)/profiles"`, first folder else second) and so missed the 3.x folder
`~/.h2t/creative/profiles/`, which `assemble` reads. Now every command asks `cli.find_profile`.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from h2t_ops.resources import resource_dir
from h2t_ops.tools.creative import assembler, cli

SHIPPED = resource_dir("creative") / "profiles"


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(assembler, "PROFILES_DIR", assembler.PROFILES_DIR)
    return home


def _listing(capsys) -> dict[str, dict]:
    assert cli.main(["profiles", "--json"]) == 0
    return {p["name"]: p for p in json.loads(capsys.readouterr().out)}


def test_a_profile_only_in_the_3x_folder_is_seen_by_every_command(home, tmp_path, capsys):
    old = home / ".h2t" / "creative" / "profiles" / "old-style"
    shutil.copytree(SHIPPED / "h2t-default", old)
    (old / "palettes" / "default.css").write_text(":root { --color-bg: #abcdef; }\n", encoding="utf-8")

    entry = _listing(capsys)["old-style"]
    assert entry["source"] == "3.x"
    assert Path(entry["path"]) == old

    assert cli.main(["profile-dir", "old-style"]) == 0
    assert Path(capsys.readouterr().out.strip()) == old

    recipe = tmp_path / "recipe.yaml"
    recipe.write_text("title: T\nsections:\n  - component: hero\n    content:\n      headline: H\n",
                      encoding="utf-8")
    out = tmp_path / "dist"
    assert cli.main(["assemble", "--profile", "old-style", "--type", "landing",
                     "--recipe", str(recipe), "--out", str(out)]) == 0
    assert "#abcdef" in (out / "profile.css").read_text(encoding="utf-8")


def test_the_listing_names_every_shipped_profile_and_a_user_one_shadows_it(home, capsys):
    mine = home / ".h2t" / "data" / "creative" / "profiles" / "h2t-default"
    shutil.copytree(SHIPPED / "h2t-default", mine)
    listing = _listing(capsys)
    shipped = {d.name for d in SHIPPED.iterdir() if d.is_dir()}
    assert shipped <= set(listing)
    assert listing["h2t-default"]["source"] == "user"
    assert Path(listing["h2t-default"]["path"]) == mine
    assert listing["h2t-mono"]["source"] == "shipped"


def test_the_human_listing_has_name_source_and_path(home, capsys):
    assert cli.main(["profiles"]) == 0
    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("h2t-mono"))
    assert "shipped" in line and str(SHIPPED / "h2t-mono") in line


@pytest.mark.parametrize("name", ["nope", "../profiles", "."])
def test_profile_dir_of_an_unknown_name_exits_not_found(home, capsys, name):
    assert cli.main(["profile-dir", name]) == 5
    assert name in capsys.readouterr().err

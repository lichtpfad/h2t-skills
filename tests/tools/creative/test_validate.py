"""`h2t-creative validate <name>`: the checks style-validate used to describe in prose (#615).

Each rule has a passing case (a copy of the shipped h2t-default) and a failing one (the same
copy with one thing broken). A `fail` makes the profile invalid; a `warn` and an `info` do not.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from h2t_ops.resources import resource_dir
from h2t_ops.tools.creative import cli, profilecheck

SHIPPED = resource_dir("creative") / "profiles"


@pytest.fixture
def profile(tmp_path) -> Path:
    p = tmp_path / "fixture"
    shutil.copytree(SHIPPED / "h2t-default", p)
    return p


def _levels(report: dict, check: str) -> list[str]:
    return [r["level"] for r in report["results"] if r["check"] == check]


def _messages(report: dict, level: str) -> str:
    return "\n".join(r["message"] for r in report["results"] if r["level"] == level)


# Four shipped profiles name the text color `--color-text`; base/deck.css reads it as an
# alias of `--color-fg`, and the owner chose to accept both names (2026-12-28). h2t-graphs
# still names its fonts `--font-sans` / `--font-mono`: this pins today's result, so a
# change to the rule or to the profile shows up here.
SHIPPED_FAILS = {
    "h2t-graphs": ["defines none of --font-display, --font-body, --font"],
}


@pytest.mark.parametrize("name", sorted(d.name for d in SHIPPED.iterdir() if d.is_dir()))
def test_shipped_profiles_against_the_ported_rules(name):
    report = profilecheck.validate(SHIPPED / name)
    assert _messages(report, "fail").splitlines() == SHIPPED_FAILS.get(name, [])


def test_the_fixture_passes(profile):
    report = profilecheck.validate(profile)
    assert report["ok"]
    assert not _messages(report, "warn")


# 1. DESIGN.md sections


def test_a_missing_design_section_fails(profile):
    design = profile / "DESIGN.md"
    design.write_text(design.read_text(encoding="utf-8").replace("## Typography", "## Type"),
                      encoding="utf-8")
    report = profilecheck.validate(profile)
    assert not report["ok"]
    assert "## Typography" in _messages(report, "fail")


def test_available_palettes_absent_warns_only_with_two_palettes(profile):
    assert "## Available Palettes" not in (profile / "DESIGN.md").read_text(encoding="utf-8")
    assert not _messages(profilecheck.validate(profile), "warn")
    shutil.copy(profile / "palettes" / "default.css", profile / "palettes" / "night.css")
    report = profilecheck.validate(profile)
    assert report["ok"]
    assert "## Available Palettes" in _messages(report, "warn")


# 2. tokens.css


def test_tokens_without_a_font_var_fail(profile):
    tokens = profile / "tokens.css"
    tokens.write_text(tokens.read_text(encoding="utf-8").replace("--font-", "--face-"), encoding="utf-8")
    report = profilecheck.validate(profile)
    assert not report["ok"]
    assert "--font" in _messages(report, "fail")


def test_a_bare_font_var_is_enough(profile):
    tokens = profile / "tokens.css"
    tokens.write_text(":root { --font: monospace; }\n", encoding="utf-8")
    assert _levels(profilecheck.validate(profile), "tokens.css") == ["pass"]


def test_a_color_var_in_tokens_warns(profile):
    tokens = profile / "tokens.css"
    tokens.write_text(tokens.read_text(encoding="utf-8") + ":root { --color-bg: #000; }\n",
                      encoding="utf-8")
    report = profilecheck.validate(profile)
    assert report["ok"]
    assert "--color-*" in _messages(report, "warn")


# 3. palettes


def test_a_palettes_dir_without_default_fails(profile):
    (profile / "palettes" / "default.css").rename(profile / "palettes" / "other.css")
    report = profilecheck.validate(profile)
    assert not report["ok"]
    assert "palettes/default.css" in _messages(report, "fail")


def test_default_palette_without_accent_fails(profile):
    (profile / "palettes" / "default.css").write_text(
        ":root { --color-bg: #fff; --color-fg: #000; }\n", encoding="utf-8")
    report = profilecheck.validate(profile)
    assert not report["ok"]
    assert "--color-accent" in _messages(report, "fail")


@pytest.mark.parametrize("text", ["--color-fg", "--color-text"])
def test_either_name_of_the_text_color_passes(profile, text):
    (profile / "palettes" / "default.css").write_text(
        f":root {{ --color-bg: #fff; {text}: #000; --color-accent: #00f; }}\n", encoding="utf-8")
    assert profilecheck.validate(profile)["ok"]


def test_no_text_color_names_both_names(profile):
    (profile / "palettes" / "default.css").write_text(
        ":root { --color-bg: #fff; --color-accent: #00f; }\n", encoding="utf-8")
    report = profilecheck.validate(profile)
    assert not report["ok"]
    assert "--color-fg or --color-text" in _messages(report, "fail")


def test_a_palette_with_another_set_of_colors_warns(profile):
    (profile / "palettes" / "night.css").write_text(
        ":root { --color-bg: #000; --color-fg: #fff; --color-accent: #f00; }\n", encoding="utf-8")
    report = profilecheck.validate(profile)
    assert report["ok"]
    assert "night.css" in _messages(report, "warn")


def test_a_legacy_profile_takes_colors_from_tokens(profile):
    shutil.rmtree(profile / "palettes")
    report = profilecheck.validate(profile)
    assert not report["ok"]
    assert "tokens.css" in _messages(report, "fail")
    tokens = profile / "tokens.css"
    tokens.write_text(tokens.read_text(encoding="utf-8")
                      + ":root { --color-bg: #fff; --color-fg: #000; --color-accent: #00f; }\n",
                      encoding="utf-8")
    report = profilecheck.validate(profile)
    assert report["ok"]
    assert "Legacy profile" in _messages(report, "info")


# 4. components


def test_a_missing_component_file_fails(profile):
    (profile / "components" / "section" / "section.css").unlink()
    report = profilecheck.validate(profile)
    assert not report["ok"]
    assert "section.css" in _messages(report, "fail")
    assert _levels(report, "components/hero") == ["pass"]


def test_a_missing_component_fails(profile):
    shutil.rmtree(profile / "components" / "footer")
    report = profilecheck.validate(profile)
    assert _levels(report, "components/footer") == ["fail"]


# 5. fx


def test_no_fx_dir_means_no_fx_check(profile):
    assert _levels(profilecheck.validate(profile), "fx/background.js") == []


def test_fx_without_destroy_fails(profile):
    (profile / "fx").mkdir()
    (profile / "fx" / "background.js").write_text("export function init(canvas) {}\n", encoding="utf-8")
    report = profilecheck.validate(profile)
    assert not report["ok"]
    assert "export function destroy(" in _messages(report, "fail")


def test_fx_with_both_exports_passes(profile):
    (profile / "fx").mkdir()
    (profile / "fx" / "background.js").write_text(
        "export function init(canvas) {}\nexport function destroy() {}\n", encoding="utf-8")
    assert _levels(profilecheck.validate(profile), "fx/background.js") == ["pass"]


# The command


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return home


def test_validate_resolves_the_name_like_assemble_and_exits_by_result(home, capsys):
    old = home / ".h2t" / "creative" / "profiles" / "old-style"
    shutil.copytree(SHIPPED / "h2t-default", old)
    assert cli.main(["validate", "old-style", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] and Path(report["path"]) == old

    (old / "components" / "cta" / "manifest.yaml").unlink()
    assert cli.main(["validate", "old-style"]) == 1
    out = capsys.readouterr().out
    assert "manifest.yaml" in out and "FAIL" in out


def test_validate_of_an_unknown_profile_exits_not_found(home, capsys):
    assert cli.main(["validate", "nope", "--json"]) == 5
    assert "nope" in capsys.readouterr().err


# Unreadable files and comments (codex review of #765)


def test_a_non_utf8_file_is_a_fail_result_not_a_crash(profile):
    (profile / "DESIGN.md").write_bytes("# Caf\xe9\n## Brand Intent\n".encode("cp1252"))
    report = profilecheck.validate(profile)
    assert not report["ok"]
    assert "DESIGN.md: not UTF-8" in _messages(report, "fail")


def test_the_cli_still_prints_a_report_for_a_non_utf8_file(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    old = home / ".h2t" / "creative" / "profiles" / "latin"
    shutil.copytree(SHIPPED / "h2t-default", old)
    (old / "tokens.css").write_bytes(":root { --font: 'Caf\xe9'; }\n".encode("cp1252"))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    assert cli.main(["validate", "latin", "--json"]) == 1
    assert "tokens.css: not UTF-8" in capsys.readouterr().out


def test_a_commented_out_declaration_does_not_count(profile):
    (profile / "palettes" / "default.css").write_text(
        ":root { --color-bg: #fff; --color-fg: #000; /* --color-accent: red; */ }\n", encoding="utf-8")
    report = profilecheck.validate(profile)
    assert not report["ok"]
    assert "--color-accent" in _messages(report, "fail")

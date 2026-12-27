"""Check a creative profile directory for completeness (#615).

These are the checks the style-validate skill used to describe in prose, ported as written.
Each result has a level: `fail` makes the profile invalid; `warn` and `info` are reported and
do not. One deliberate reading: the skill listed `## Available Palettes` among the required
sections and, in the next line, made its absence a warning when `palettes/` holds two or more
files and nothing otherwise. The shipped h2t-default has one palette and no such section, so
the second line is the rule here. The `--color-*` warning on tokens.css is given only when
`palettes/` exists: a legacy profile keeps its colors in tokens.css by design (check 3).
"""
from __future__ import annotations

import re
from pathlib import Path

SECTIONS = ("## Brand Intent", "## Color Tokens", "## Typography", "## Restrictions")
PALETTES_SECTION = "## Available Palettes"
FONT_VARS = ("--font-display", "--font-body", "--font")
# Each base color with the names a profile may give it. base/deck.css reads the text color as
# `var(--color-text, var(--color-fg))`, so both names draw (owner, 2026-12-28).
BASE_COLORS = (("--color-bg",), ("--color-fg", "--color-text"), ("--color-accent",))
_BASE_NAMES = ", ".join(" or ".join(names) for names in BASE_COLORS)
COMPONENTS = ("nav", "hero", "section", "cta", "footer")
FX_EXPORTS = ("export function init(", "export function destroy(")

_DEFINED = re.compile(r"(--[\w-]+)\s*:")
_COMMENT = re.compile(r"/\*.*?\*/", re.S)


def _defined(css: str) -> set[str]:
    """Custom properties declared in the CSS; a commented-out declaration does not count."""
    return set(_DEFINED.findall(_COMMENT.sub("", css)))


def _colors(css: str) -> set[str]:
    return {v for v in _defined(css) if v.startswith("--color-")}


def validate(profile_dir: Path) -> dict:
    results: list[dict] = []

    def add(check: str, level: str, message: str) -> None:
        results.append({"check": check, "level": level, "message": message})

    unreadable: set[Path] = set()

    def _read(path: Path) -> str:
        """The file's text, "" when absent. A file that cannot be read is a fail result
        naming it, once, and reads as empty, so the report is still printed."""
        if not path.is_file():
            return ""
        try:
            return path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError) as e:
            if path not in unreadable:
                unreadable.add(path)
                why = "not UTF-8" if isinstance(e, UnicodeDecodeError) else str(e)
                add("read", "fail", f"{path.relative_to(profile_dir).as_posix()}: {why}")
            return ""

    palettes = profile_dir / "palettes"
    palette_files = sorted(palettes.glob("*.css")) if palettes.is_dir() else []

    # 1. DESIGN.md sections
    design_path = profile_dir / "DESIGN.md"
    headings = {line.strip() for line in _read(design_path).splitlines()}
    if not design_path.is_file():
        add("DESIGN.md", "fail", "DESIGN.md is missing")
    else:
        missing = [s for s in SECTIONS if s not in headings]
        if missing:
            add("DESIGN.md", "fail", "missing sections: " + ", ".join(missing))
        else:
            add("DESIGN.md", "pass", "all required sections present")
        if PALETTES_SECTION not in headings and len(palette_files) >= 2:
            add("DESIGN.md", "warn",
                f"{PALETTES_SECTION} is missing while palettes/ holds {len(palette_files)} files")

    # 2. tokens.css: a font var, no color vars
    tokens_path = profile_dir / "tokens.css"
    tokens = _defined(_read(tokens_path))
    if not tokens_path.is_file():
        add("tokens.css", "fail", "tokens.css is missing")
    elif not tokens & set(FONT_VARS):
        add("tokens.css", "fail", "defines none of " + ", ".join(FONT_VARS))
    else:
        add("tokens.css", "pass", "font vars present")
    if palettes.is_dir() and _colors(_read(tokens_path)):
        add("tokens.css", "warn", "tokens.css defines --color-* variables: move them to palettes/default.css")

    # 3. colors: palettes/default.css, else tokens.css (legacy)
    if palettes.is_dir():
        default_path = palettes / "default.css"
        if not default_path.is_file():
            add("palettes", "fail", "palettes/default.css is missing")
        else:
            default = _colors(_read(default_path))
            missing = [" or ".join(n) for n in BASE_COLORS if not set(n) & default]
            if missing:
                add("palettes", "fail", "palettes/default.css does not define " + ", ".join(missing))
            else:
                add("palettes", "pass", "palettes/default.css defines " + _BASE_NAMES)
            for other in palette_files:
                if other.name == "default.css":
                    continue
                colors = _colors(_read(other))
                if colors != default:
                    diff = sorted(default - colors) + [f"+{c}" for c in sorted(colors - default)]
                    add("palettes", "warn",
                        f"palettes/{other.name} differs from default.css: " + ", ".join(diff))
    else:
        add("palettes", "info", "Legacy profile (no palettes/ dir): colors expected in tokens.css")
        missing = [" or ".join(n) for n in BASE_COLORS if not set(n) & tokens]
        if missing:
            add("palettes", "fail", "tokens.css does not define " + ", ".join(missing))
        else:
            add("palettes", "pass", "tokens.css defines " + _BASE_NAMES)

    # 4. components
    for name in COMPONENTS:
        d = profile_dir / "components" / name
        missing = [f for f in (f"{name}.html", f"{name}.css", "manifest.yaml") if not (d / f).is_file()]
        if missing:
            add(f"components/{name}", "fail", "missing " + ", ".join(missing))
        else:
            add(f"components/{name}", "pass", "complete")

    # 5. fx contract, only when fx/ exists
    if (profile_dir / "fx").is_dir():
        js_path = profile_dir / "fx" / "background.js"
        js = _read(js_path)
        missing = [e for e in FX_EXPORTS if e not in js]
        if not js_path.is_file():
            add("fx/background.js", "fail", "fx/background.js is missing")
        elif missing:
            add("fx/background.js", "fail", "does not contain " + ", ".join(missing))
        else:
            add("fx/background.js", "pass", "exports init and destroy")

    return {"profile": profile_dir.name, "path": str(profile_dir),
            "ok": not any(r["level"] == "fail" for r in results), "results": results}

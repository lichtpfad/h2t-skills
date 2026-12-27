"""`h2t-creative`: profiles and the assembler, from the package.

`root` prints the shipped resources (`profiles/`, `base/`, `shared/`). `profiles-dir` prints
where profiles the user creates live: `~/.h2t/data/creative/profiles/`, outside every
install, so an update cannot wipe them — the plugin bin this replaces answered with its own
directory, and style-create wrote new profiles into the plugin cache. A profile is looked up
there first, then in the 3.x directory `~/.h2t/creative/profiles/` (read only, until the
migration moves it), then among the shipped ones: `find_profile`, the one resolver behind
`assemble`, `profiles` (every name with its path and source), `profile-dir <name>` and
`validate <name>` (the completeness checks of `h2t_ops.tools.creative.profilecheck`). `verify` checks a built deck
against the approved text its markdown names (`h2t_ops.tools.creative.fidelity`). `recipe` turns
that deck markdown into the recipe `assemble` reads (`h2t_ops.tools.creative.deckmd`). `check`
opens a built deck in Chrome and checks what was drawn: fonts, consistency between slides,
screenshots against a baseline (`h2t_ops.tools.creative.deckcheck`).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from h2t_ops.core import paths, store
from h2t_ops.resources import resource_dir

USAGE = ("usage: h2t-creative {root,profiles-dir,profiles,profile-dir,validate,assemble,recipe,verify,check}"
         " [args]")


def user_profiles_dir() -> Path:
    """data/creative/profiles under the one root, `~/.h2t` (#548 option A, §3)."""
    return paths.data_dir() / "creative" / "profiles"


def profile_sources() -> list[tuple[str, Path]]:
    """Where profiles are looked up, in order: 4.0's user directory, the 3.x one (4.0.x
    fallback), the shipped ones. A name in an earlier directory shadows a later one."""
    return [("user", user_profiles_dir()), ("3.x", paths.legacy("creative")),
            ("shipped", resource_dir("creative") / "profiles")]


def find_profile(name: str) -> tuple[Path, str] | None:
    """(directory, source) of the profile with this name, or None. A name is one path part."""
    if not name or name in {".", ".."} or Path(name).name != name:
        return None
    for source, d in profile_sources():
        if (d / name).is_dir():
            return d / name, source
    return None


def list_profiles() -> list[dict]:
    """Every profile name once, with the directory find_profile resolves it to."""
    seen: set[str] = set()
    for _, d in profile_sources():
        if d.is_dir():
            seen.update(p.name for p in d.iterdir() if p.is_dir() and not p.name.startswith("."))
    out = []
    for name in sorted(seen):
        found = find_profile(name)
        if found:
            out.append({"name": name, "path": str(found[0]), "source": found[1]})
    return out


def profiles(args: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="h2t-creative profiles",
                                 description="List every profile with its directory and source "
                                             "(user, 3.x, shipped), as assemble resolves it.")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(args)
    found = list_profiles()
    if a.json:
        print(json.dumps(found, ensure_ascii=False, indent=2))
        return 0
    for p in found:
        print(f'{p["name"]}\t{p["source"]}\t{p["path"]}')
    return 0


def _resolve_or_report(name: str) -> Path | None:
    found = find_profile(name)
    if found is None:
        print(f"ERROR: profile '{name}' not found; `h2t-creative profiles` lists them", file=sys.stderr)
        return None
    return found[0]


def profile_dir(args: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="h2t-creative profile-dir",
                                 description="Print the directory of one profile, as assemble resolves it. "
                                             "Exit 5 when there is no such profile.")
    ap.add_argument("name")
    a = ap.parse_args(args)
    found = _resolve_or_report(a.name)
    if found is None:
        return 5
    print(found)
    return 0


def validate(args: list[str]) -> int:
    from h2t_ops.tools.creative import profilecheck

    ap = argparse.ArgumentParser(prog="h2t-creative validate",
                                 description="Check a profile for completeness: DESIGN.md sections, tokens.css, "
                                             "palettes, the five components, the fx/ contract. "
                                             "Exit 1 on a fail result, 5 when there is no such profile.")
    ap.add_argument("name")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(args)
    found = _resolve_or_report(a.name)
    if found is None:
        return 5
    report = profilecheck.validate(found)
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1
    marks = {"pass": "PASS", "fail": "FAIL", "warn": "WARN", "info": "INFO"}
    for r in report["results"]:
        print(f'{marks[r["level"]]} {r["check"]}: {r["message"]}')
    if report["ok"]:
        print(f"Profile '{a.name}' is valid ({found}).")
    else:
        print(f"FAIL: profile '{a.name}' is incomplete ({found}).")
    return 0 if report["ok"] else 1


def _profile_name(args: list[str]) -> str | None:
    for i, arg in enumerate(args):
        if arg == "--profile" and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith("--profile="):
            return arg.split("=", 1)[1]
    return None


def _resolve(path: str, deck: Path) -> Path:
    """A source path as written in the deck: relative to the working directory, else to the deck."""
    p = Path(path)
    return p if p.is_absolute() or p.exists() else deck.parent / p


def verify(args: list[str]) -> int:
    from h2t_ops.tools.creative import fidelity

    ap = argparse.ArgumentParser(prog="h2t-creative verify",
                                 description="Check a built deck against the approved text its markdown names.")
    ap.add_argument("--deck", required=True, help="deck markdown with `verbatim_source` in its frontmatter")
    ap.add_argument("--page", required=True, help="built page, e.g. dist/index.html")
    ap.add_argument("--source", help="approved markdown; overrides `verbatim_source`")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(args)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # the report quotes the source (#428)
    deck = Path(a.deck)
    deck_md = deck.read_text(encoding="utf-8")
    source = a.source or fidelity.frontmatter(deck_md).get("verbatim_source")
    source_md = _resolve(source, deck).read_text(encoding="utf-8") if source else None
    report = fidelity.verify(deck_md, source_md, Path(a.page).read_text(encoding="utf-8"))
    report["source"] = source
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1
    if source is None:
        print("no verbatim_source: only slide placement checked")
    for o in report["omitted"]:
        text, why = (o.get("text", ""), o.get("why", "")) if isinstance(o, dict) else (o, "")
        print(f"  not shown by decision: {text[:80]} — {why}")
    for old, new in report["renamed"].items():
        print(f"  renamed: «{old}» → «{new}»")
    for key, title in (("stale_omit", "omit entries not found in the source"),
                       ("misplaced", "blocks not on their slide"),
                       ("missing", f"fragments of {source} not in the deck word for word")):
        if report[key]:
            print(f"FAIL: {len(report[key])} {title}:", file=sys.stderr)
            for item in report[key]:
                print(f"  - {item[:140]}", file=sys.stderr)
    if report["ok"]:
        print("PASS: deck fidelity" + (f" against {source}" if source else ""))
    return 0 if report["ok"] else 1


def check(args: list[str]) -> int:
    from h2t_ops.tools.creative import deckcheck

    ap = argparse.ArgumentParser(
        prog="h2t-creative check",
        description="Open a built deck in Chrome, slide by slide: the font that drew each text, the title "
                    "and header tag on every slide, a screenshot per slide. Exit 1 on a fail finding.")
    ap.add_argument("--page", required=True, help="built page, e.g. dist/index.html")
    ap.add_argument("--out", required=True, help="directory for slide-NN.png and report.json")
    ap.add_argument("--baseline", help="directory of an earlier --out: report which slides changed")
    ap.add_argument("--slide", default=".slide", help="selector of one slide (default: assembler markup)")
    ap.add_argument("--headline", default=".slide-headline", help="selector of the slide title")
    ap.add_argument("--kicker", default=".kicker", help="selector of the header tag above the title")
    ap.add_argument("--hash", default="#slide-{n}", help="URL hash that opens slide n (default: assembler)")
    ap.add_argument("--except", dest="except_", default="",
                    help="slide numbers left out of the consistency check, e.g. 1,15")
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(args)
    out = Path(a.out)
    try:
        slides = deckcheck.measure(Path(a.page), out, slide_sel=a.slide, headline_sel=a.headline,
                                   kicker_sel=a.kicker, hash_format=a.hash, width=a.width, height=a.height)
    except deckcheck.BrowserMissing as e:
        print(f"ERROR: {e}. The deck is unchecked.", file=sys.stderr)
        return 3
    skip = {int(x) for x in a.except_.split(",") if x.strip()}
    findings = deckcheck.judge_fonts(slides) + deckcheck.judge_consistency(slides, skip)
    report = {"ok": not any(f["level"] == "fail" for f in findings), "slides": len(slides),
              "findings": findings,
              "shots": deckcheck.compare_shots(out, Path(a.baseline)) if a.baseline else None}
    store.replace(out / "report.json", json.dumps({**report, "measured": slides}, ensure_ascii=False, indent=2),
                  place="repo", dest=True)
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1
    for f in findings:
        where = f["slide"] if isinstance(f["slide"], int) else ",".join(map(str, f["slide"]))
        print(f'{f["level"].upper()} [{f["check"]}] slide {where}: {f["message"]}')
    if report["shots"]:
        sh = report["shots"]
        print(f'shots: same {sh["same"]}, changed {[c["slide"] for c in sh["changed"]]}, '
              f'new {sh["new"]}, gone {sh["gone"]}')
    print(("PASS" if report["ok"] else "FAIL") + f": {len(slides)} slides, screenshots in {out}")
    return 0 if report["ok"] else 1


def recipe(args: list[str]) -> int:
    import yaml

    from h2t_ops.tools.creative import deckmd

    ap = argparse.ArgumentParser(prog="h2t-creative recipe",
                                 description="Turn a deck markdown into a deck recipe with block roles.")
    ap.add_argument("--deck", required=True, help="deck markdown: `## Slide N.` headings, `::: role` blocks")
    ap.add_argument("--out", required=True, help="recipe file to write, e.g. recipe.yaml")
    ap.add_argument("--assets", action="append", default=[],
                    help="directory an `![…](file.svg)` is inlined from; the deck's own directory is searched first")
    ap.add_argument("--profile", help="overrides `profile` in the frontmatter")
    a = ap.parse_args(args)
    deck = Path(a.deck)
    data = deckmd.to_recipe(deck.read_text(encoding="utf-8"), [deck.parent, *map(Path, a.assets)])
    if a.profile:
        data["profile"] = a.profile
    # --out is a file the user named, like assemble's --out directory (plan R7)
    store.replace(Path(a.out), yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000),
                  place="repo", dest=True)
    print(f"{a.out}: {len(data['slides'])} slides")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    command = args[0] if args else ""
    if command == "root":
        print(resource_dir("creative"))
        return 0
    if command == "profiles-dir":
        print(user_profiles_dir())
        return 0
    if command == "profiles":
        return profiles(args[1:])
    if command == "profile-dir":
        return profile_dir(args[1:])
    if command == "validate":
        return validate(args[1:])
    if command == "assemble":
        from h2t_ops.tools.creative import assembler

        name = _profile_name(args[1:])
        found = find_profile(name) if name else None
        if found is not None:
            # The assembler copy reads PROFILES_DIR once per run; base/ and shared/ stay
            # the shipped ones. A user profile shadows a shipped one of the same name.
            assembler.PROFILES_DIR = found[0].parent
        # assembler.main parses sys.argv itself, exactly as the plugin script runs it.
        sys.argv = ["h2t-creative assemble", *args[1:]]
        assembler.main()
        return 0
    if command == "recipe":
        return recipe(args[1:])
    if command == "verify":
        return verify(args[1:])
    if command == "check":
        return check(args[1:])
    if command in {"-h", "--help"}:
        print(__doc__.splitlines()[0])
        print(USAGE)
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

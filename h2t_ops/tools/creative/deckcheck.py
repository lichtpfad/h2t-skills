"""`h2t-creative check`: what a deck looks like when drawn, slide by slide.

Three checks, each one caught a defect on the MiDRASH deck (14.12.2026) that the eye and
the CSS did not:

- fonts: which font actually drew each text node (CDP `CSS.getPlatformFontsForNode`), Hebrew
  reported apart. There the CSS named the deck font and Arial Hebrew drew the vowel signs.
- consistency: the computed style of the header tag and the title on every slide, their
  position, and the text styles that appear on one slide only. There two "reference" slides
  disagreed (title 36/48 against 48/60), and the sizes jumped between slides.
- screenshots: one PNG per slide; with a baseline, which slides changed and where. There it
  proved that a late edit touched slide 11 only.

The browser step (`measure`) needs Playwright and a Chrome; the judges are plain functions
over its output, so they are tested without a browser.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path

POSITION_TOLERANCE = 4  # px: a title that moves less than this has not jumped

# Runs in the page with the active slide. Marks every visible element that holds text of
# its own with `data-h2tqa=<index>`, in the slide and in the same-origin iframes inside it
# (MiDRASH drew its diagrams in `srcdoc` iframes, and the Arial Hebrew was in one of them),
# so the CDP step finds the same nodes by that value.
_MEASURE_JS = r"""
([slideSel, headSel, kickSel]) => {
  const css = el => el.ownerDocument.defaultView.getComputedStyle(el);
  const visible = el => {
    const r = el.getBoundingClientRect();
    const cs = css(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none';
  };
  const slides = [...document.querySelectorAll(slideSel)];
  const slide = slides.find(visible);
  if (!slide) return null;
  const style = el => {
    const cs = css(el);
    const fs = Math.round(parseFloat(cs.fontSize));
    const lh = cs.lineHeight === 'normal' ? 'normal' : Math.round(parseFloat(cs.lineHeight));
    const tt = cs.textTransform === 'uppercase' ? '/uppercase' : '';
    return `${fs}/${lh}/${cs.fontWeight}${tt}`;
  };
  const ownText = el => [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('').trim();
  const role = sel => {
    const box = sel ? slide.querySelector(sel) : null;
    if (!box || !visible(box)) return null;
    // the style of the text as drawn: a wrapper (.kicker > p) has its own, unused, font size
    const el = ownText(box) ? box : [...box.querySelectorAll('*')].find(e => ownText(e) && visible(e)) || box;
    const r = el.getBoundingClientRect();
    return {style: style(el), left: Math.round(r.left), top: Math.round(r.top)};
  };
  const docs = [document];
  const roots = [slide];
  for (const f of slide.querySelectorAll('iframe')) {
    let d = null;
    try { d = f.contentDocument; } catch (e) { d = null; }  // cross-origin: not readable
    if (d && d.body && visible(f)) { docs.push(d); roots.push(d.body); }
  }
  for (const d of docs) d.querySelectorAll('[data-h2tqa]').forEach(e => e.removeAttribute('data-h2tqa'));
  const texts = [];
  for (const root of roots) {
    for (const el of root.querySelectorAll('*')) {
      const own = ownText(el);
      if (!own || !visible(el)) continue;
      el.setAttribute('data-h2tqa', String(texts.length));
      texts.push({style: style(el), text: own.slice(0, 60), hebrew: /[\u0590-\u05FF]/.test(own)});
    }
  }
  return {
    index: slides.indexOf(slide) + 1,
    cover: /cover/.test(slide.className),
    webfonts: docs.some(d => d.fonts.size > 0),
    headline: role(headSel),
    kicker: role(kickSel),
    texts,
  };
}
"""


# --- judges ----------------------------------------------------------------------------

def judge_fonts(slides: list[dict]) -> list[dict]:
    """A glyph drawn by a system font on a page that brought its own fonts is a fail."""
    findings = []
    for s in slides:
        if not s.get("webfonts"):
            continue
        for t in s["texts"]:
            system = [f for f in t["fonts"] if not f["custom"] and f["glyphs"]]
            if not system:
                continue
            names = ", ".join(f'{f["family"]} ({f["glyphs"]})' for f in system)
            what = "Hebrew text" if t["hebrew"] else "text"
            findings.append({
                "level": "fail", "check": "fonts", "slide": s["n"], "hebrew": t["hebrew"],
                "message": f'{what} «{t["text"]}» drawn by a system font: {names}',
            })
    return findings


def _variants(slides: list[dict], role: str, except_slides: set[int]) -> list[dict]:
    by_style: dict[str, list[int]] = defaultdict(list)
    for s in slides:
        if s.get("cover") or s["n"] in except_slides or not s.get(role):
            continue
        by_style[s[role]["style"]].append(s["n"])
    if len(by_style) < 2:
        return []
    main = max(by_style, key=lambda k: len(by_style[k]))
    return [{
        "level": "fail", "check": "consistency", "role": role, "slide": nums,
        "message": f"{role} {style} on slides {nums}; the rest of the deck uses {main}",
    } for style, nums in by_style.items() if style != main]


def _jumps(slides: list[dict], except_slides: set[int]) -> list[dict]:
    placed = [s for s in slides if s.get("headline") and not s.get("cover") and s["n"] not in except_slides]
    if len(placed) < 2:
        return []
    usual = Counter((s["headline"]["left"], s["headline"]["top"]) for s in placed).most_common(1)[0][0]
    moved = [s["n"] for s in placed
             if abs(s["headline"]["left"] - usual[0]) > POSITION_TOLERANCE
             or abs(s["headline"]["top"] - usual[1]) > POSITION_TOLERANCE]
    if not moved:
        return []
    return [{
        "level": "warn", "check": "consistency", "role": "headline", "slide": moved,
        "message": f"headline is not at x={usual[0]}, y={usual[1]} as on the other slides: slides {moved}",
    }]


def _lone_styles(slides: list[dict], except_slides: set[int]) -> list[dict]:
    compared = [s for s in slides if not s.get("cover") and s["n"] not in except_slides]
    if len(compared) < 3:  # with two slides every difference is "on one slide only"
        return []
    where: dict[str, set[int]] = defaultdict(set)
    for s in compared:
        for t in s["texts"]:
            where[t["style"]].add(s["n"])
    by_slide: dict[int, list[str]] = defaultdict(list)
    for style, ns in where.items():
        if len(ns) == 1:
            by_slide[next(iter(ns))].append(style)
    return [{
        "level": "warn", "check": "consistency", "role": "text", "slide": [n],
        "message": f"slide {n} uses text styles no other slide has: {', '.join(sorted(styles))}",
    } for n, styles in sorted(by_slide.items())]


def judge_consistency(slides: list[dict], except_slides: set[int] | None = None) -> list[dict]:
    """Title and header tag look the same on every slide; nothing jumps or stands alone."""
    skip = except_slides or set()
    return (_variants(slides, "headline", skip) + _variants(slides, "kicker", skip)
            + _jumps(slides, skip) + _lone_styles(slides, skip))


def compare_shots(now: Path, baseline: Path) -> dict:
    """Slides whose screenshot equals the baseline, the changed ones with the box that changed."""
    from PIL import Image, ImageChops

    report: dict = {"same": [], "changed": [], "new": [], "gone": []}
    names = sorted({p.name for p in now.glob("slide-*.png")} | {p.name for p in baseline.glob("slide-*.png")})
    for name in names:
        n = int(name[6:-4])
        a, b = now / name, baseline / name
        if not b.exists():
            report["new"].append(n)
        elif not a.exists():
            report["gone"].append(n)
        else:
            with Image.open(a) as ia, Image.open(b) as ib:
                if ia.size != ib.size:
                    report["changed"].append({"slide": n, "box": None})
                    continue
                box = ImageChops.difference(ia.convert("RGB"), ib.convert("RGB")).getbbox()
            if box:
                report["changed"].append({"slide": n, "box": list(box)})
            else:
                report["same"].append(n)
    return report


# --- browser ---------------------------------------------------------------------------

def _marked_nodes(node: dict, found: dict | None = None) -> dict[str, int]:
    """`data-h2tqa` value -> CDP nodeId, walking iframe documents (`pierce`) as well."""
    found = {} if found is None else found
    attrs = node.get("attributes") or []
    for k, v in zip(attrs[::2], attrs[1::2]):
        if k == "data-h2tqa":
            found[v] = node["nodeId"]
    for child in node.get("children") or []:
        _marked_nodes(child, found)
    if node.get("contentDocument"):
        _marked_nodes(node["contentDocument"], found)
    return found


class BrowserMissing(RuntimeError):
    """Playwright or a Chrome to drive is not installed."""


def _launch(pw):
    errors = []
    # A deck opened from disk is a file:// page; Chrome gives each file its own origin, so an
    # iframe with src="diagram.html" would be unreadable (MiDRASH slides 7 and 8) without this.
    args = ["--allow-file-access-from-files"]
    for kwargs in ({"channel": "chrome"}, {}):  # the system Chrome first, then Playwright's own
        try:
            return pw.chromium.launch(args=args, **kwargs)
        except Exception as e:  # noqa: BLE001 - each failure is reported if both fail
            errors.append(str(e).splitlines()[0])
    raise BrowserMissing("no Chrome to launch: " + " | ".join(errors))


def measure(page_path: Path, out: Path, *, slide_sel: str, headline_sel: str, kicker_sel: str,
            hash_format: str, width: int, height: int) -> list[dict]:
    """Open each slide by its hash, measure it, read its fonts over CDP, save its screenshot."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        from h2t_ops.setup import hints

        raise BrowserMissing(f"Playwright is not installed: {hints.add_extra('creative-qa')}") from e

    from h2t_ops.core import store

    url = page_path.resolve().as_uri()
    slides = []
    with sync_playwright() as pw:
        browser = _launch(pw)
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(url)
        count = page.locator(slide_sel).count()
        cdp = page.context.new_cdp_session(page)
        for n in range(1, count + 1):
            page.goto("about:blank")
            page.goto(url + hash_format.format(n=n))
            page.evaluate("document.fonts.ready.then(() => true)")
            page.wait_for_timeout(150)  # the deck script shows the slide after load
            m = page.evaluate(_MEASURE_JS, [slide_sel, headline_sel, kicker_sel])
            if not m or m["index"] != n:
                raise RuntimeError(f"slide {n}: {hash_format.format(n=n)} did not show it "
                                   f"(visible: {m and m['index']}); set --hash")
            cdp.send("DOM.enable")
            cdp.send("CSS.enable")
            tree = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})["root"]
            ids = _marked_nodes(tree)
            for i, t in enumerate(m["texts"]):
                fonts = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": ids[str(i)]})["fonts"]
                t["fonts"] = [{"family": f["familyName"], "custom": f["isCustomFont"], "glyphs": f["glyphCount"]}
                              for f in fonts]
            # --out is a directory the user named, like assemble's (plan R7)
            store.replace(out / f"slide-{n:02d}.png", page.screenshot(), place="repo", dest=True)
            m["n"] = n
            del m["index"]
            slides.append(m)
        browser.close()
    return slides

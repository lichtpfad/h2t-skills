"""`h2t-creative check` end to end in a real Chrome: skipped where Playwright or Chrome is absent.

The fixture is a two-slide deck in assembler markup whose second slide holds a diagram in a
`srcdoc` iframe, as the MiDRASH deck did. Its Hebrew is set in a system font on a page that
loads a web font. The fixture font is Latin only (a subset of JetBrains Mono Hebrew Bridge,
OFL, licence beside it), so the CSS names the deck font and the browser draws the Hebrew with
a system one: the exact defect of slide 8 there (Arial Hebrew for the vowel signs).
"""
import base64
import json

import pytest

pytest.importorskip("playwright.sync_api")

from pathlib import Path  # noqa: E402

from h2t_ops.tools.creative import cli, deckcheck  # noqa: E402

FONT = Path(__file__).parents[2] / "fixtures" / "creative" / "deckfont-latin.ttf"

_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
@font-face {{ font-family: 'DeckFont'; src: url(data:font/ttf;base64,{font}) format('truetype'); }}
body {{ margin: 0; font-family: 'DeckFont', monospace; }}
.slide {{ display: none; width: 800px; height: 450px; }}
.slide--active {{ display: block; }}
.slide-headline {{ font-size: 40px; line-height: 48px; margin: 0; }}
</style></head><body class="deck">
<section class="slide"><h1 class="slide-headline">One</h1></section>
<section class="slide"><h1 class="slide-headline">Two</h1>
<iframe width="600" height="200" srcdoc="{srcdoc}"></iframe></section>
<script>
var s=document.querySelectorAll('.slide');
function show(){{var i=(parseInt((location.hash.match(/\\d+/)||[1])[0],10)||1)-1;
s.forEach(function(e,j){{e.classList.toggle('slide--active',j===i);}});}}
window.addEventListener('hashchange',show);show();
</script></body></html>"""

_SRCDOC = ("&lt;style&gt;@font-face {{ font-family: DeckFont; src: url(data:font/ttf;base64,{font}) }}"
           " p {{ font-family: DeckFont }}&lt;/style&gt;"
           "&lt;p&gt;own&lt;/p&gt;&lt;p&gt;בְּרֵאשִׁית&lt;/p&gt;")


@pytest.fixture
def deck(tmp_path):
    font = base64.b64encode(FONT.read_bytes()).decode()
    page = tmp_path / "index.html"
    page.write_text(_PAGE.format(font=font, srcdoc=_SRCDOC.format(font=font)), encoding="utf-8")
    return page


def _measure(page, out):
    try:
        return deckcheck.measure(page, out, slide_sel=".slide", headline_sel=".slide-headline",
                                 kicker_sel=".kicker", hash_format="#slide-{n}", width=800, height=450)
    except deckcheck.BrowserMissing as e:
        pytest.skip(str(e))


def test_fonts_inside_an_iframe_are_measured(deck, tmp_path):
    slides = _measure(deck, tmp_path / "out")
    texts = {t["text"]: t for t in slides[1]["texts"]}
    assert "own" in texts and "בְּרֵאשִׁית" in texts
    findings = deckcheck.judge_fonts(slides)
    assert [(f["slide"], f["hebrew"]) for f in findings] == [(2, True)]


def test_cli_writes_shots_and_fails(deck, tmp_path, capsys):
    out = tmp_path / "out"
    try:
        code = cli.main(["check", "--page", str(deck), "--out", str(out), "--width", "800", "--height", "450"])
    except deckcheck.BrowserMissing as e:
        pytest.skip(str(e))
    if code == 3:
        pytest.skip("no browser")
    assert code == 1
    assert sorted(p.name for p in out.glob("slide-*.png")) == ["slide-01.png", "slide-02.png"]
    assert json.loads((out / "report.json").read_text(encoding="utf-8"))["ok"] is False

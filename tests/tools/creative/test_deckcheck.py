"""`h2t-creative check`: the judges that turn per-slide measurements into findings.

The measurements are what the browser step returns; these tests feed them by hand, so the
rules are checked without a browser. Cases come from the MiDRASH deck (14.12.2026): Hebrew
drawn by Arial Hebrew on one slide, two header styles among the reference slides, a slide
whose text sizes appear nowhere else.
"""
from PIL import Image

from h2t_ops.tools.creative import deckcheck


def _text(style="28/36/400", fonts=None, hebrew=False, text="body"):
    return {"style": style, "text": text, "hebrew": hebrew,
            "fonts": fonts if fonts is not None else [{"family": "JetBrains Mono Hebrew Bridge", "custom": True, "glyphs": 10}]}


def _slide(n, headline="48/60/700", kicker="18/24/700/uppercase", texts=None, head_pos=(96, 96), cover=False, webfonts=True):
    return {
        "n": n, "cover": cover, "webfonts": webfonts,
        "headline": {"style": headline, "left": head_pos[0], "top": head_pos[1]} if headline else None,
        "kicker": {"style": kicker, "left": 96, "top": 60} if kicker else None,
        "texts": texts if texts is not None else [_text()],
    }


def _levels(findings, check):
    return [f["level"] for f in findings if f["check"] == check]


# --- fonts -----------------------------------------------------------------------------

def test_fonts_pass_when_every_glyph_is_from_a_page_font():
    assert deckcheck.judge_fonts([_slide(1), _slide(2)]) == []


def test_fonts_fail_on_system_fallback_and_name_hebrew():
    arial = [{"family": "JetBrains Mono Hebrew Bridge", "custom": True, "glyphs": 3},
             {"family": "Arial Hebrew", "custom": False, "glyphs": 2}]
    slides = [_slide(1), _slide(8, texts=[_text(fonts=arial, hebrew=True, text="וְ the")])]
    findings = deckcheck.judge_fonts(slides)
    assert _levels(findings, "fonts") == ["fail"]
    f = findings[0]
    assert f["slide"] == 8 and "Arial Hebrew" in f["message"] and f["hebrew"] is True


def test_fonts_without_webfonts_are_not_judged():
    """A profile on system-ui declares no font of its own: a system font is the design."""
    system = [{"family": "Helvetica", "custom": False, "glyphs": 40}]
    assert deckcheck.judge_fonts([_slide(1, texts=[_text(fonts=system)], webfonts=False)]) == []


# --- consistency -----------------------------------------------------------------------

def test_consistency_pass_on_uniform_deck():
    assert deckcheck.judge_consistency([_slide(1), _slide(2), _slide(3)]) == []


def test_headline_style_variants_fail_and_name_the_minority():
    slides = [_slide(6, headline="36/48/700"), _slide(7), _slide(8), _slide(9)]
    findings = [f for f in deckcheck.judge_consistency(slides) if f["level"] == "fail"]
    assert len(findings) == 1
    assert findings[0]["role"] == "headline" and findings[0]["slide"] == [6]


def test_kicker_style_variants_fail():
    slides = [_slide(1, kicker="36/48/700/uppercase"), _slide(2), _slide(3)]
    fails = [f for f in deckcheck.judge_consistency(slides) if f["level"] == "fail"]
    assert [f["role"] for f in fails] == ["kicker"] and fails[0]["slide"] == [1]


def test_cover_and_excepted_slides_are_left_out():
    slides = [_slide(1, headline="88/96/700", cover=True), _slide(2), _slide(3), _slide(4, headline="64/72/700")]
    assert [f for f in deckcheck.judge_consistency(slides, except_slides={4}) if f["level"] == "fail"] == []


def test_headline_position_jump_is_a_warning():
    slides = [_slide(1), _slide(2), _slide(3, head_pos=(96, 410))]
    findings = deckcheck.judge_consistency(slides)
    assert _levels(findings, "consistency") == ["warn"]
    assert findings[0]["slide"] == [3]


def test_text_style_on_one_slide_only_is_a_warning():
    slides = [_slide(1), _slide(2), _slide(3, texts=[_text(), _text(style="36/48/400")])]
    warns = [f for f in deckcheck.judge_consistency(slides) if f["level"] == "warn"]
    assert len(warns) == 1 and warns[0]["slide"] == [3] and "36/48/400" in warns[0]["message"]


# --- screenshots -----------------------------------------------------------------------

def test_compare_shots_names_changed_slides(tmp_path):
    base, now = tmp_path / "base", tmp_path / "now"
    base.mkdir()
    now.mkdir()
    for d in (base, now):
        Image.new("RGB", (40, 30), "black").save(d / "slide-01.png")
    Image.new("RGB", (40, 30), "black").save(base / "slide-02.png")
    changed = Image.new("RGB", (40, 30), "black")
    changed.putpixel((5, 7), (255, 0, 0))
    changed.save(now / "slide-02.png")
    Image.new("RGB", (40, 30), "black").save(now / "slide-03.png")

    report = deckcheck.compare_shots(now, base)
    assert report["same"] == [1]
    assert report["changed"] == [{"slide": 2, "box": [5, 7, 6, 8]}]
    assert report["new"] == [3]


def test_lone_styles_leave_out_the_cover():
    """The cover is meant to look unlike the rest: its title size is no finding."""
    slides = [_slide(1, cover=True, texts=[_text(style="88/96/700")]), _slide(2), _slide(3)]
    assert deckcheck.judge_consistency(slides) == []


def test_lone_styles_need_three_slides():
    """With two slides to compare every difference is "on one slide only": no signal."""
    slides = [_slide(1, texts=[_text(style="22/30/400")]), _slide(2)]
    assert deckcheck.judge_consistency(slides) == []

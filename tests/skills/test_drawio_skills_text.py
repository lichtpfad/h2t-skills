"""The two draw.io skills name commands, not one machine or one project (#620, #621).

A skill runs existing commands and shows their output. These literals were in the text:
a macOS app path and `open`, which exist on one platform, and the paths, plan and example
nodes of the project the diagram-node skill was written in, plus a script that exists
nowhere.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ARCH = Path(__file__).resolve().parents[2] / "plugins" / "h2t-arch" / "skills"
DRAWIO = ARCH / "drawio" / "SKILL.md"
NODE = ARCH / "diagram-node"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_drawio_skill_names_no_app_path_and_no_open():
    text = _text(DRAWIO)
    assert "/Applications/" not in text
    assert not re.search(r"^\s*open\s", text, re.MULTILINE), "`open` is macOS only"


@pytest.mark.parametrize("literal", [
    "add_annotation", "docs/research/sources/", "datascience/", "gate_params.yaml",
    "2026-03-09", "CMC", "HMM", "CoinMarketCap",
])
def test_diagram_node_carries_no_author_project(literal):
    for doc in (NODE / "SKILL.md", NODE / "node-types.md"):
        assert literal not in _text(doc), f"{literal} in {doc.name}"


def test_diagram_node_places_the_annotation_with_the_command():
    assert "h2t-drawio annotate" in _text(NODE / "SKILL.md")

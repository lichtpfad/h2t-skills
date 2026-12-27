"""`h2t-drawio annotate`: one note cell beside one node (#621)."""
from __future__ import annotations

import xml.etree.ElementTree as ET

from h2t_ops.tools.drawio import cli
from h2t_ops.tools.drawio.annotate import annotation_id
from h2t_ops.tools.drawio.generate import generate_diagram

FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<mxfile host="test">
  <diagram id="p1" name="Page-1">
    <mxGraphModel>
      <root>
        <mxCell id="0"/>
        <mxCell id="1" parent="0"/>
        <mxCell id="group" value="Group" style="swimlane;" vertex="1" parent="1">
          <mxGeometry x="0" y="0" width="600" height="400" as="geometry"/>
        </mxCell>
        <mxCell id="api" value="API" style="rounded=1;" vertex="1" parent="group">
          <mxGeometry x="40" y="60" width="140" height="60" as="geometry"/>
        </mxCell>
        <UserObject id="db" label="DB" link="docs/db.md">
          <mxCell style="shape=cylinder;" vertex="1" parent="1">
            <mxGeometry x="300" y="200" width="120" height="80" as="geometry"/>
          </mxCell>
        </UserObject>
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>
"""
NOTE = "<b>API: public entry point</b><br/>Input: HTTP requests"


def _fixture(tmp_path):
    path = tmp_path / "arch.drawio"
    path.write_text(FIXTURE, encoding="utf-8")
    return path


def _cells(path, cell_id):
    return [e for e in ET.parse(path).getroot().iter() if e.get("id") == cell_id]


def test_annotate_puts_a_note_beside_the_node_in_its_parent(tmp_path, capsys):
    path = _fixture(tmp_path)
    assert cli.main(["annotate", str(path), "api", "--html", NOTE,
                     "--width", "190", "--height", "95"]) == 0
    [note] = _cells(path, annotation_id("api"))
    assert note.get("value") == NOTE
    assert note.get("parent") == "group" and note.get("vertex") == "1"
    geo = note.find("mxGeometry").attrib
    assert (geo["x"], geo["y"], geo["width"], geo["height"]) == ("200", "60", "190", "95")
    assert annotation_id("api") in capsys.readouterr().out


def test_annotating_again_replaces_the_text_and_keeps_the_moved_position(tmp_path):
    path = _fixture(tmp_path)
    cli.main(["annotate", str(path), "api", "--html", "first"])
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('x="200" y="60"', 'x="500" y="10"'), encoding="utf-8")
    cli.main(["annotate", str(path), "api", "--html", "second"])
    [note] = _cells(path, annotation_id("api"))
    assert note.get("value") == "second"
    assert note.find("mxGeometry").get("x") == "500"


def test_a_node_wrapped_in_a_user_object_is_found(tmp_path):
    path = _fixture(tmp_path)
    html = tmp_path / "note.html"
    html.write_text("<b>DB</b>", encoding="utf-8")
    assert cli.main(["annotate", str(path), "db", "--html-file", str(html)]) == 0
    [note] = _cells(path, annotation_id("db"))
    assert note.get("value") == "<b>DB</b>" and note.get("parent") == "1"


def test_an_unknown_node_exits_5_and_leaves_the_file(tmp_path, capsys):
    path = _fixture(tmp_path)
    assert cli.main(["annotate", str(path), "nope", "--html", NOTE]) == 5
    assert "'nope' not found" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == FIXTURE


def test_regenerating_the_diagram_keeps_the_annotation(tmp_path):
    graph = {"nodes": [{"id": "api", "label": "API", "type": "rounded_rect"}], "edges": []}
    path = tmp_path / "gen.drawio"
    generate_diagram(graph, path)
    assert cli.main(["annotate", str(path), "api", "--html", NOTE]) == 0
    generate_diagram(graph, path)
    [note] = _cells(path, annotation_id("api"))
    assert note.get("value") == NOTE

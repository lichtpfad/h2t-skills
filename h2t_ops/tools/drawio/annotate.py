"""Place an annotation next to one node of a .drawio file (#621).

An annotation is a separate text cell beside the node, in the node's parent, holding a
short HTML note. One node has at most one: annotating again replaces the text and size
and keeps the position the user moved it to.

The cell id is derived from the node id and looks like a draw.io id (20+ letters and
digits), so `h2t-drawio generate` keeps it as a user cell when it rebuilds the file.
"""
from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from pathlib import Path

from h2t_ops.core import store

ANNOTATION_STYLE = ("text;html=1;whiteSpace=wrap;align=left;verticalAlign=top;spacing=6;"
                    "strokeColor=#999999;fillColor=#FFFFFF;")


class AnnotateError(Exception):
    """The node cannot be annotated; `code` is the exit code."""

    def __init__(self, message: str, code: int):
        super().__init__(message)
        self.code = code


def annotation_id(node_id: str) -> str:
    return "annot" + hashlib.sha1(node_id.encode("utf-8")).hexdigest()[:20]


def _cell(elem: ET.Element) -> ET.Element | None:
    """The mxCell of an element: itself, or the child of a UserObject/object wrapper."""
    return elem if elem.tag == "mxCell" else elem.find("mxCell")


def _find(root: ET.Element, cell_id: str) -> tuple[ET.Element, ET.Element] | None:
    """(container of the cell, the cell element) for the first element with this id."""
    for container in root.iter("root"):
        for elem in container:
            if elem.get("id") == cell_id:
                return container, elem
    return None


def annotate_node(drawio_path: str | Path, node_id: str, html: str,
                  width: int = 200, height: int = 100, gap: int = 20) -> str:
    path = Path(drawio_path)
    if not path.is_file():
        raise AnnotateError(f"no such file: {path}", 5)
    tree = ET.parse(path)
    root = tree.getroot()

    found = _find(root, node_id)
    if found is None:
        compressed = any((d.text or "").strip() and d.find("mxGraphModel") is None
                         for d in root.iter("diagram"))
        hint = (" The file is saved compressed; in draw.io turn off File > Properties >"
                " Compressed and save again." if compressed else "")
        raise AnnotateError(f"node {node_id!r} not found in {path}.{hint}", 5)
    container, node = found
    node_cell = _cell(node)
    node_geo = node_cell.find("mxGeometry") if node_cell is not None else None
    if node_cell is None or node_cell.get("vertex") != "1" or node_geo is None:
        raise AnnotateError(f"{node_id!r} is not a node (no vertex with a geometry)", 2)

    note_id = annotation_id(node_id)
    existing = _find(root, note_id)
    if existing is not None:
        note = existing[1]
        geo = note.find("mxGeometry")
    else:
        x = float(node_geo.get("x", "0")) + float(node_geo.get("width", "0")) + gap
        note = ET.Element("mxCell", {"id": note_id, "style": ANNOTATION_STYLE, "vertex": "1",
                                     "parent": node_cell.get("parent", "1")})
        geo = ET.SubElement(note, "mxGeometry", {"x": f"{x:g}", "y": node_geo.get("y", "0"),
                                                 "as": "geometry"})
        container.insert(list(container).index(node) + 1, note)
    note.set("value", html)
    geo.set("width", str(width))
    geo.set("height", str(height))

    store.replace(path, ET.tostring(root, encoding="UTF-8", xml_declaration=True),
                  place="repo", dest=True)
    return note_id

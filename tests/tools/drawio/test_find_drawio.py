"""`h2t-drawio export` finds the draw.io Desktop app on each platform (#620).

The code picks candidates by `export.sys.platform`, reads the install folders from
`export.os.environ`, looks on PATH through `export.shutil.which` and tests each candidate
with `export._is_file`. The tests patch exactly those names.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from h2t_ops.tools.drawio import cli, export

MAC_APP = Path("/Applications/draw.io.app/Contents/MacOS/draw.io")


def _only(monkeypatch, platform: str, present: set[Path], on_path: dict[str, str] | None = None):
    monkeypatch.setattr(export.sys, "platform", platform)
    monkeypatch.setattr(export, "_is_file", lambda p: Path(p) in present)
    monkeypatch.setattr(export.shutil, "which", lambda name: (on_path or {}).get(name))


def test_macos_finds_the_app_bundle(monkeypatch):
    _only(monkeypatch, "darwin", {MAC_APP})
    assert export.find_drawio(None) == MAC_APP


def test_windows_finds_the_per_user_install(monkeypatch, tmp_path):
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "pf"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    exe = tmp_path / "local" / "Programs" / "draw.io" / "draw.io.exe"
    _only(monkeypatch, "win32", {exe})
    assert export.find_drawio(None) == exe


def test_windows_finds_the_machine_install(monkeypatch, tmp_path):
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "pf"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    exe = tmp_path / "pf" / "draw.io" / "draw.io.exe"
    _only(monkeypatch, "win32", {exe})
    assert export.find_drawio(None) == exe


def test_linux_finds_drawio_on_path(monkeypatch):
    _only(monkeypatch, "linux", set(), on_path={"drawio": "/usr/bin/drawio"})
    assert export.find_drawio(None) == Path("/usr/bin/drawio")


def test_a_configured_path_wins(monkeypatch, tmp_path):
    mine = tmp_path / "my-drawio"
    _only(monkeypatch, "darwin", {MAC_APP, mine})
    assert export.find_drawio(str(mine)) == mine


def test_a_configured_path_that_is_missing_is_an_error_not_a_fallback(monkeypatch, tmp_path):
    mine = tmp_path / "gone"
    _only(monkeypatch, "darwin", {MAC_APP})
    with pytest.raises(export.DrawioNotFound, match="gone"):
        export.find_drawio(str(mine))


def test_nothing_found_names_every_place_searched(monkeypatch, tmp_path):
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "pf"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    _only(monkeypatch, "win32", set())
    with pytest.raises(export.DrawioNotFound) as caught:
        export.find_drawio(None)
    message = str(caught.value)
    assert str(tmp_path / "pf" / "draw.io" / "draw.io.exe") in message
    assert str(tmp_path / "local" / "Programs" / "draw.io" / "draw.io.exe") in message
    assert "export.drawio_path" in message


def test_the_shipped_defaults_name_no_app_path():
    """A default in defaults.yaml would count as a configured path and stop the search."""
    assert "drawio_path" not in export._load_config(None).get("export", {})


def test_cli_prints_the_search_and_exits_3(monkeypatch, tmp_path, capsys):
    source = tmp_path / "d.drawio"
    source.write_text("<mxfile/>", encoding="utf-8")
    _only(monkeypatch, "linux", set())
    assert cli.main(["export", str(source)]) == 3
    err = capsys.readouterr().err
    assert "drawio" in err and "PATH" in err

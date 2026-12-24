"""#713: one secrets file that is not UTF-8 must not take the connectors table down, and its
contents must not reach the output."""
from __future__ import annotations

import json

from h2t_ops.setup import legacy


def test_a_non_utf8_secrets_file_leaves_the_table_and_names_the_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("H2T_PATH_ROOT", str(tmp_path / "h2t"))
    for k in ("NOTION_API_TOKEN", "MEETGEEK_API_KEY", "GRANOLA_API_KEY", "EXA_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(legacy, "resolve_h2t_ops", lambda **_: {"status": "ready", "path": "h2t-ops"})
    shared = tmp_path / "h2t" / "secrets" / "shared"
    shared.mkdir(parents=True)
    bad = shared / "notion.env"
    bad.write_bytes(b"NOTION_API_TOKEN=\xff\xfe\xc0broken\n")

    result = legacy.connector_matrix(home=tmp_path)

    assert result["kind"] == legacy.KIND_CONNECTORS
    rows = {row["connector"]: row for row in result["connectors"]}
    assert {"gmail", "telegram", "notion", "meetgeek", "research"} <= set(rows)
    assert rows["notion"]["status"] == "error"
    assert str(bad) in json.dumps(rows["notion"]["checks"])
    assert "broken" not in json.dumps(result)


def test_the_cli_prints_the_table_not_a_setup_error(tmp_path):
    import os
    import subprocess
    import sys
    shared = tmp_path / "h2t" / "secrets" / "shared"
    shared.mkdir(parents=True)
    (shared / "notion.env").write_bytes(b"NOTION_API_TOKEN=\xff\xfe\xc0broken\n")
    env = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path),
           "H2T_PATH_ROOT": str(tmp_path / "h2t")}
    run = subprocess.run([sys.executable, "-c", "from h2t_ops.cli import main; main()", "setup",
                          "connectors-check", "--json"],
                         capture_output=True, text=True, env=env, timeout=60)
    out = json.loads(run.stdout)
    assert out["kind"] == legacy.KIND_CONNECTORS, run.stdout[:300]
    rows = {row["connector"]: row for row in out["connectors"]}
    assert rows["notion"]["status"] == "error"
    assert rows["telegram"]["checks"]["config"]["status"] == "unreadable"
    assert "broken" not in run.stdout + run.stderr

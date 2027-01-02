import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import h2t_ops
from h2t_ops.setup import state, version_check


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    return tmp_path


def _commit(tool_root, version=None):
    names = ["h2t-ops", "h2t-gather", "h2t-hook"]
    state.commit(state.Install(version=version or h2t_ops.__version__, generation="g",
                               tool_root=str(tool_root),
                               entrypoints={n: str(tool_root / "bin" / n) for n in names}))
    return names


def test_not_installed():
    r = version_check.check(h2t_ops.__version__, which=lambda n: None)
    assert (r["ok"], r["reason"]) == (False, "not_installed")
    assert "h2t-setup" in r["hint"] and "sync" in r["hint"]


def test_version_mismatch_hints_sync(tmp_path):
    _commit(tmp_path / "tools", version="0.0.1")
    r = version_check.check("9.9.9", which=lambda n: str(tmp_path / "tools/bin" / n))
    assert r["reason"] == "version" and "h2t-setup" in r["hint"] and "sync" in r["hint"]


def test_expect_matches_but_install_version_differs(tmp_path):
    _commit(tmp_path / "tools", version="0.0.1")
    r = version_check.check(h2t_ops.__version__, which=lambda n: str(tmp_path / "tools/bin" / n))
    assert r["reason"] == "version"


def test_skill_older_than_the_install_hints_reload_not_sync(tmp_path, monkeypatch):
    # 4.10.0 against 4.9.0: a string comparison would call the skill the newer side.
    monkeypatch.setattr(h2t_ops, "__version__", "4.10.0")
    _commit(tmp_path / "tools", version="4.10.0")
    r = version_check.check("4.9.0", which=lambda n: str(tmp_path / "tools/bin" / n))
    assert (r["ok"], r["reason"]) == (False, "version")
    assert "/reload-plugins" in r["hint"] and "h2t-setup" not in r["hint"]
    assert "4.9.0" in r["hint"] and "4.10.0" in r["hint"]


@pytest.mark.parametrize("expect, installed", [
    ("4.11.0", "4.10.0"),  # the skill is newer than the CLI
    ("4.9.0", "4.9.0"),    # the running copy is not the recorded install
    ("garbage", "4.10.0"),
])
def test_other_version_mismatches_still_hint_sync(tmp_path, monkeypatch, expect, installed):
    monkeypatch.setattr(h2t_ops, "__version__", "4.10.0")
    _commit(tmp_path / "tools", version=installed)
    r = version_check.check(expect, which=lambda n: str(tmp_path / "tools/bin" / n))
    assert r["reason"] == "version"
    assert "h2t-setup sync" in r["hint"] and "/reload-plugins" not in r["hint"]


def test_entry_point_outside_tool_root_is_path(tmp_path):
    _commit(tmp_path / "tools")

    def which(n):
        return str(tmp_path / "other/bin" / n) if n == "h2t-gather" else str(tmp_path / "tools/bin" / n)
    r = version_check.check(h2t_ops.__version__, which=which)
    assert r["reason"] == "path"
    assert "uv tool update-shell" in r["hint"] and str(tmp_path / "tools" / "bin") in r["hint"]
    assert "перезапусти харнесс" in r["hint"]


def test_missing_entry_point_is_path(tmp_path):
    _commit(tmp_path / "tools")
    r = version_check.check(h2t_ops.__version__, which=lambda n: None)
    assert r["reason"] == "path"


def test_sibling_prefix_is_not_inside_tool_root(tmp_path):
    _commit(tmp_path / "tools")
    r = version_check.check(h2t_ops.__version__, which=lambda n: str(tmp_path / "tools2/bin" / n))
    assert r["reason"] == "path"


def test_all_match_is_ok(tmp_path):
    _commit(tmp_path / "tools")
    r = version_check.check(h2t_ops.__version__, which=lambda n: str(tmp_path / "tools/bin" / n))
    assert r == {"ok": True, "version": h2t_ops.__version__, "reason": None, "hint": None}


def _console_script():
    exe = Path(sys.executable).parent
    for d in (exe, exe / "Scripts"):
        for name in ("h2t-ops", "h2t-ops.exe"):
            if (d / name).is_file():
                return str(d / name)
    found = shutil.which("h2t-ops")
    if not found:
        pytest.skip("h2t-ops console script not found next to the interpreter or on PATH")
    return found


def _cli(tmp_path, *args):
    env = {"HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "PATH": str(tmp_path)}
    for key in ("SYSTEMROOT", "SystemRoot"):
        if key in os.environ:
            env[key] = os.environ[key]
    return subprocess.run([_console_script(), *args], capture_output=True, text=True,
                          encoding="utf-8", env=env)


def test_cli_version_expect_json_exit_3(tmp_path):
    p = _cli(tmp_path, "version", "--expect", "0.0.0", "--json")
    assert p.returncode == 3, p.stderr
    out = json.loads(p.stdout)
    assert out["ok"] is False and out["result"]["reason"] == "not_installed"
    assert out["error"]["type"] == "config"
    assert out["error"]["message"]
    assert "h2t-setup" in out["error"]["hint"]
    assert out["error"]["hint"] == out["result"]["hint"]
    # One path for every h2t command: h2t-setup's errors carry the reason there too.
    assert out["error"]["details"] == {"reason": "not_installed"}


def test_cli_dash_dash_version_still_works(tmp_path):
    p = _cli(tmp_path, "--version")
    assert p.returncode == 0 and h2t_ops.__version__ in p.stdout


def test_windows_layout_copies_in_separate_bin_dir_are_ok(tmp_path):
    # uv on Windows copies each entry point into the bin dir (~/.local/bin) instead of
    # symlinking it, so realpath never leads into the tool root. The receipt's install-path,
    # recorded in install.json, is that copy; PATH reaching it is the healthy case.
    tool_root, bin_dir = tmp_path / "tools" / "h2t-ops", tmp_path / "bin"
    tool_root.mkdir(parents=True)
    bin_dir.mkdir()
    names = ["h2t-ops", "h2t-gather", "h2t-hook"]
    for n in names:
        (bin_dir / f"{n}.exe").write_bytes(b"MZ")
    state.commit(state.Install(version=h2t_ops.__version__, generation="g",
                               tool_root=str(tool_root),
                               entrypoints={n: str(bin_dir / f"{n}.exe") for n in names}))
    r = version_check.check(h2t_ops.__version__, which=lambda n: str(bin_dir / f"{n}.exe"))
    assert r == {"ok": True, "version": h2t_ops.__version__, "reason": None, "hint": None}


def test_windows_layout_a_different_copy_on_path_is_still_path(tmp_path):
    tool_root, bin_dir, other = tmp_path / "tools" / "h2t-ops", tmp_path / "bin", tmp_path / "old"
    names = ["h2t-ops", "h2t-hook"]
    state.commit(state.Install(version=h2t_ops.__version__, generation="g",
                               tool_root=str(tool_root),
                               entrypoints={n: str(bin_dir / f"{n}.exe") for n in names}))
    r = version_check.check(h2t_ops.__version__,
                            which=lambda n: str((other if n == "h2t-hook" else bin_dir) / f"{n}.exe"))
    assert r["reason"] == "path" and "h2t-hook" in r["hint"] and "h2t-ops," not in r["hint"]

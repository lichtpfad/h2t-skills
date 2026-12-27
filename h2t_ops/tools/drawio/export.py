#!/usr/bin/env python3
"""Export draw.io diagrams to PNG/SVG/PDF via draw.io Desktop CLI.

Usage:
    from export import export_diagram
    path = export_diagram("input.drawio", fmt="png")
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

from h2t_ops.core import store
from h2t_ops.resources import resource_dir

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

RESOURCE_DIR = resource_dir("drawio")
DEFAULT_CONFIG = RESOURCE_DIR / "defaults.yaml"

SUPPORTED_FORMATS = {"png", "svg", "pdf"}

_MAC_APP = "/Applications/draw.io.app/Contents/MacOS/draw.io"
_is_file = os.path.isfile


class DrawioNotFound(FileNotFoundError):
    """The draw.io Desktop app is in none of the places searched."""


# ---------------------------------------------------------------------------
# Finding draw.io Desktop
# ---------------------------------------------------------------------------


def _candidates() -> list[str]:
    """Where draw.io Desktop installs itself on this platform, in search order."""
    if sys.platform == "darwin":
        return [_MAC_APP]
    if sys.platform == "win32":
        found = []
        for var, tail in (("ProgramFiles", ("draw.io", "draw.io.exe")),
                          ("LOCALAPPDATA", ("Programs", "draw.io", "draw.io.exe"))):
            base = os.environ.get(var)
            if base:
                found.append(str(Path(base).joinpath(*tail)))
        return found
    return []


def find_drawio(configured: str | None) -> Path:
    """The draw.io executable: the configured path if given, else the platform's places.

    A configured path that does not exist is an error, not a reason to search elsewhere.
    """
    hint = "Set export.drawio_path in a .drawio-skill.yaml and pass it with --config."
    if configured:
        path = Path(configured)
        if _is_file(str(path)):
            return path
        raise DrawioNotFound(f"draw.io not found at the configured export.drawio_path: {path}")
    searched = []
    for candidate in _candidates():
        if _is_file(candidate):
            return Path(candidate)
        searched.append(candidate)
    for name in ("drawio", "draw.io"):
        on_path = shutil.which(name)
        if on_path:
            return Path(on_path)
        searched.append(f"{name} on PATH")
    raise DrawioNotFound("draw.io Desktop not found. Searched: " + "; ".join(searched)
                         + f". {hint}")


# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------


def _load_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    with open(path) as f:
        return yaml.safe_load(f) or {}


def _load_config(config_path: str | Path | None) -> dict:
    """Load defaults.yaml, then merge project config on top."""
    base = _load_yaml(DEFAULT_CONFIG)
    if config_path:
        project = _load_yaml(Path(config_path))
        for key, value in project.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                base[key].update(value)
            else:
                base[key] = value
    return base


# ---------------------------------------------------------------------------
# Main export function
# ---------------------------------------------------------------------------


def export_diagram(
    drawio_path: str | os.PathLike,
    fmt: str = "png",
    output_path: str | os.PathLike | None = None,
    config_path: str | Path | None = None,
    page_index: int | None = None,
    all_pages: bool = False,
) -> str:
    """Export a .drawio file to PNG, SVG, or PDF using draw.io Desktop CLI.

    Args:
        drawio_path: Path to the source .drawio file.
        fmt: Output format — "png", "svg", or "pdf".
        output_path: Explicit output file path. If None, auto-generates
            as ``{name}.drawio.{fmt}`` next to the source file.
        config_path: Optional project config (.drawio-skill.yaml) override.
        page_index: Export a specific page (0-based). Mutually exclusive
            with all_pages.
        all_pages: Export all pages. Mutually exclusive with page_index.

    Returns:
        Absolute path to the exported file.

    Raises:
        FileNotFoundError: If source file or draw.io CLI not found.
        ValueError: If format is unsupported or args conflict.
        RuntimeError: If export process fails or output not created.
    """
    # -- Validate format -----------------------------------------------------
    fmt = fmt.lower()
    if fmt not in SUPPORTED_FORMATS:
        raise ValueError(
            f"Unsupported format '{fmt}'. Must be one of: {', '.join(sorted(SUPPORTED_FORMATS))}"
        )

    if page_index is not None and all_pages:
        raise ValueError("Cannot specify both page_index and all_pages")

    # -- Resolve paths -------------------------------------------------------
    source = Path(drawio_path).resolve()
    if not source.exists():
        raise FileNotFoundError(f"Source file not found: {source}")

    config = _load_config(config_path)
    export_config = config.get("export", {})

    cli_path = find_drawio(export_config.get("drawio_path"))

    # -- Determine output path -----------------------------------------------
    if output_path is not None:
        out = Path(output_path).resolve()
    else:
        # {name}.drawio.{fmt} next to the source
        stem = source.stem  # e.g. "test" from "test.drawio"
        out = source.parent / f"{stem}.drawio.{fmt}"

    # -- Build CLI command ---------------------------------------------------
    cmd: list[str] = [
        str(cli_path),
        "--export",
        "--format", fmt,
        "--output", str(out),
    ]

    border = export_config.get("border", 10)
    cmd.extend(["--border", str(border)])

    scale = export_config.get("scale", 1)
    if scale != 1:
        cmd.extend(["--scale", str(scale)])

    transparent = export_config.get("transparent", False)
    if transparent and fmt == "png":
        cmd.append("--transparent")

    embed_diagram = config.get("embed_diagram", True)
    if embed_diagram and fmt in ("png", "svg"):
        cmd.append("--embed-diagram")

    if all_pages:
        cmd.append("--all-pages")
    elif page_index is not None:
        cmd.extend(["--page-index", str(page_index)])

    # Source file goes last
    cmd.append(str(source))

    # -- Run -----------------------------------------------------------------
    # draw.io writes the output itself: the path is checked and handed over (§7.2, R7).
    with store.managed(out, place="repo", library="drawio", dest=True):
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError(
                f"draw.io export timed out after 30s. Command: {' '.join(cmd)}"
            )

    if result.returncode != 0:
        stderr = result.stderr.strip() if result.stderr else "(no stderr)"
        raise RuntimeError(
            f"draw.io export failed (rc={result.returncode}): {stderr}"
        )

    # -- Verify output -------------------------------------------------------
    if not out.exists():
        raise RuntimeError(
            f"Export completed but output file not found: {out}"
        )

    return str(out)

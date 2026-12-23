"""What an outward command will send, and where its checklist lives (#756).

One contract with two sides: `h2t-ops <connector> <command> --preview` prints the preview
and the checklist path, the skill writes the checklist there, and the outward-door hook
reads it back before the command runs. Both sides take the text, the digest and the path
from here, so they cannot disagree on what "this text" means.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from h2t_ops.core import paths


@dataclass(frozen=True)
class Preview:
    channel: str            # gmail, telegram
    action: str             # the subcommand: reply, send, send-file …
    to: str                 # as the provider will address it
    text: str               # the final text: the signature already appended
    subject: str = ""

    @property
    def sha256(self) -> str:
        return digest(self.text)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def checks_dir() -> Path:
    return paths.run_dir() / "outward"


def checklist_path(sha256: str) -> Path:
    return checks_dir() / f"{sha256[:16]}.md"


def render(p: Preview) -> str:
    """The `--preview` output: what goes out, and the checklist the hook will look for."""
    lines = [f"channel: {p.channel} {p.action}", f"to: {p.to}"]
    if p.subject:
        lines.append(f"subject: {p.subject}")
    lines += [f"sha256: {p.sha256}", f"checklist: {checklist_path(p.sha256)}",
              "--- text ---", p.text]
    return "\n".join(lines)


def report(p: Preview, as_json: bool):
    """What `--preview` returns. Creates the checklist folder, so the path it names can be
    written at once; nothing else is touched."""
    checks_dir().mkdir(parents=True, exist_ok=True)
    if as_json:
        return {"channel": p.channel, "action": p.action, "to": p.to, "subject": p.subject,
                "text": p.text, "sha256": p.sha256, "checklist": str(checklist_path(p.sha256))}
    return render(p)


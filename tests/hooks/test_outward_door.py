"""outward-door: a one-way h2t-ops command waits for its checklist and the owner's click (#756).

The numbered cases are the issue's acceptance list. The handler runs in-process; the
wrapper cases run `hooks/run` with a fake `h2t-hook`, as the harness would. Gmail is never
reached: the two reads a preview makes (a reply's recipient, a draft's text) are patched.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from h2t_ops.core import outward, paths
from h2t_ops.hooks import emit, outward_door

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "plugins" / "h2t-core" / "hooks" / "run"
BASH = shutil.which("bash")

BODY = "Hallo Anna,\n\nanbei die Unterlagen.\n\nGruß\nStas\n"


def event(command: str) -> dict:
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}}


@pytest.fixture
def letter(tmp_path):
    f = tmp_path / "letter.txt"
    f.write_text(BODY, encoding="utf-8")
    return f


@pytest.fixture(autouse=True)
def no_gmail(monkeypatch):
    from h2t_ops.connectors.gmail import commands
    monkeypatch.setattr(commands, "_reply_target",
                        lambda thread_id: ("anna@kanzlei.example", "Re: Unterlagen"))
    monkeypatch.setattr(commands, "_draft", lambda draft_id: {
        "to": "anna@kanzlei.example", "subject": "Unterlagen", "body": "edited in Gmail"})


def checklist(text: str, to: str = "anna@kanzlei.example", sections=None,
              sha: str | None = None) -> Path:
    sha = sha or outward.digest(text)
    sections = sections if sections is not None else {
        "понимание": "Анна просит документы до пятницы.",
        "утверждения": "Сумма 2 000 EUR: из письма от 11.11.",
    }
    body = "".join(f"## {name}\n{content}\n\n" for name, content in sections.items())
    f = outward.checklist_path(outward.digest(text))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"---\nsha256: {sha}\nto: {to}\n---\n\n{body}", encoding="utf-8")
    return f


def config(text: str) -> None:
    f = paths.config_dir() / "outward.yaml"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


# 1
def test_reply_without_checklist_is_refused_with_what_is_missing(letter):
    reply = outward_door.handle(event(f"h2t-ops gmail reply 18c --file {shlex.quote(str(letter))}"))
    assert reply.block
    assert "нет листа проверки" in reply.text
    assert str(outward.checklist_path(outward.digest(BODY))) in reply.text


# 2
def test_reply_with_its_checklist_asks_the_owner(letter):
    checklist(BODY)
    reply = outward_door.handle(event(f"h2t-ops gmail reply 18c --file {shlex.quote(str(letter))}"))
    assert not reply.block and reply.decision == "ask"
    assert "anna@kanzlei.example" in reply.text
    assert "Hallo Anna," in reply.text
    assert "понимание, утверждения: заполнены" in reply.text


# 3
def test_a_checklist_for_another_text_is_refused(letter):
    checklist("Hallo Anna, alte Fassung\n")
    reply = outward_door.handle(event(f"h2t-ops gmail reply 18c --file {shlex.quote(str(letter))}"))
    assert reply.block
    assert "к другому тексту" in reply.text


def test_a_checklist_whose_digest_does_not_match_its_name_is_refused(letter):
    checklist(BODY, sha="0" * 64)
    reply = outward_door.handle(event(f"h2t-ops gmail reply 18c --file {shlex.quote(str(letter))}"))
    assert reply.block


def test_an_empty_section_is_refused(letter):
    checklist(BODY, sections={"понимание": "", "утверждения": "есть"})
    reply = outward_door.handle(event(f"h2t-ops gmail reply 18c --file {shlex.quote(str(letter))}"))
    assert reply.block
    assert "понимание" in reply.text


# 4
def test_send_without_checklist_is_refused(letter):
    reply = outward_door.handle(
        event(f"h2t-ops gmail send anna@kanzlei.example Unterlagen --file {shlex.quote(str(letter))}"))
    assert reply.block


# 7
def test_no_config_asks_with_the_no_rules_mark(letter):
    checklist(BODY)
    reply = outward_door.handle(event(f"h2t-ops gmail reply 18c --file {shlex.quote(str(letter))}"))
    assert reply.decision == "ask"
    assert "правил для этого адресата нет" in reply.text
    assert "уровень 2" in reply.text


def test_a_configured_level_3_recipient_needs_the_judges_section(letter):
    config("recipients:\n  - match: '*@kanzlei.example'\n    level: 3\n")
    checklist(BODY)
    reply = outward_door.handle(event(f"h2t-ops gmail reply 18c --file {shlex.quote(str(letter))}"))
    assert reply.block
    assert "судьи" in reply.text


def test_level_1_asks_without_a_checklist():
    config("recipients:\n  - match: 'me'\n    level: 1\n")
    reply = outward_door.handle(event("h2t-ops telegram send me --message 'тест'"))
    assert reply.decision == "ask"
    assert "уровень 1" in reply.text


def test_an_unreadable_config_is_refused(letter):
    config("recipients: [unclosed\n")
    checklist(BODY)
    reply = outward_door.handle(event(f"h2t-ops gmail reply 18c --file {shlex.quote(str(letter))}"))
    assert reply.block
    assert "outward.yaml" in reply.text


def test_the_signature_is_part_of_the_checked_text(letter, monkeypatch):
    from h2t_ops.connectors.gmail import signature
    monkeypatch.setattr(signature, "resolve", lambda name: "Stas Glazov\nStudio")
    checklist(BODY)  # checked without the signature
    reply = outward_door.handle(
        event(f"h2t-ops gmail reply 18c --file {shlex.quote(str(letter))} --signature Studio"))
    assert reply.block and "к другому тексту" in reply.text
    checklist(BODY.rstrip() + "\n\nStas Glazov\nStudio")
    reply = outward_door.handle(
        event(f"h2t-ops gmail reply 18c --file {shlex.quote(str(letter))} --signature Studio"))
    assert reply.decision == "ask"


def test_draft_send_asks_without_a_checklist_and_shows_the_draft():
    reply = outward_door.handle(event("h2t-ops gmail draft-send r-123 --confirm-send"))
    assert reply.decision == "ask"
    assert "edited in Gmail" in reply.text


@pytest.mark.parametrize("command", [
    "h2t-ops gmail search 'from:anna'",
    "h2t-ops telegram messages @anna",
    "git commit -m 'gmail send fix'",
    "h2t-ops gmail reply 18c --file x.txt --preview",
    "echo 'h2t-ops gmail send is held'",
])
def test_commands_that_send_nothing_pass(command):
    reply = outward_door.handle(event(command))
    assert not reply.block and not reply.decision


@pytest.mark.parametrize("prefix", ["", "cd /tmp && ", "uv run ", "/Users/x/.local/bin/",
                                    "H2T_X=1 ", "h2t-ops gmail list; "])
def test_every_spelling_of_the_call_is_held(prefix, letter):
    reply = outward_door.handle(
        event(f"{prefix}h2t-ops gmail send anna@kanzlei.example S --file {shlex.quote(str(letter))}"))
    assert reply.block or reply.decision


def test_the_legacy_ingest_spelling_is_held(letter):
    reply = outward_door.handle(
        event(f"h2t-ops ingest gmail send anna@kanzlei.example S --file {shlex.quote(str(letter))}"))
    assert reply.block or reply.decision


def test_a_shell_expansion_in_the_call_is_refused():
    reply = outward_door.handle(
        event('h2t-ops telegram send @anna --message "$(cat letter.txt)"'))
    assert reply.block
    assert "--file" in reply.text


@pytest.mark.parametrize("command", [
    "bash -c 'h2t-ops gmail send a@b.c S --body hi'",
    "eval 'h2t-ops telegram send @a --message hi'",
])
def test_a_call_hidden_in_a_string_is_refused(command):
    assert outward_door.handle(event(command)).block


def test_two_outward_calls_in_one_command_are_refused(letter):
    checklist(BODY, to="@anna")
    reply = outward_door.handle(event(
        f"h2t-ops telegram send @anna --file {shlex.quote(str(letter))} && h2t-ops telegram send @bob --file {shlex.quote(str(letter))}"))
    assert reply.block
    assert "одно" in reply.text


def test_a_call_h2t_ops_would_reject_is_refused():
    reply = outward_door.handle(event("h2t-ops gmail send only-one-arg"))
    assert reply.block


def test_preview_and_hook_agree_on_the_checklist_path(letter, capsys):
    """The round trip: the path `--preview` prints is the one the hook reads."""
    from h2t_ops.cli import dispatch
    assert dispatch(["gmail", "reply", "18c", "--file", str(letter), "--preview", "--json"]) == 0
    printed = json.loads(capsys.readouterr().out)["result"]["checklist"]
    checklist(BODY)
    assert Path(printed) == outward.checklist_path(outward.digest(BODY))
    assert outward_door.handle(
        event(f"h2t-ops gmail reply 18c --file {shlex.quote(str(letter))}")).decision == "ask"


def test_the_ask_envelope_is_the_permission_decision():
    env = emit.envelope("PreToolUse", emit.Reply(text="why", decision="ask"))
    assert env == {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "permissionDecision": "ask",
                                          "permissionDecisionReason": "why"}}


# --- the wrapper: 5 and 6 ---------------------------------------------------------------

@pytest.fixture
def wrapper(tmp_path):
    if BASH is None:
        pytest.skip("bash is not on PATH")
    home = tmp_path / "home"
    (home / ".h2t" / "run").mkdir(parents=True)
    marker = tmp_path / "started"
    plugin = tmp_path / "plugin"
    plugin.mkdir()
    (plugin / "release.env").write_text("VERSION=4.0.0\n", encoding="utf-8")

    def run(command: str, *, handler: str = "exit 0", installed: bool = True, limit: str = "29"):
        fake = tmp_path / "h2t-hook"
        fake.write_text(f'#!/usr/bin/env bash\ntouch "{marker.as_posix()}"\ncat >/dev/null\n'
                        f'{handler}\n', encoding="utf-8")
        fake.chmod(0o755)
        env_file = home / ".h2t" / "run" / "install.env"
        env_file.write_text(f"STATE=ready\nVERSION=4.0.0\nH2T_HOOK={fake.as_posix()}\n"
                            if installed else "", encoding="utf-8")
        marker.unlink(missing_ok=True)
        env = {"PATH": os.environ.get("PATH", ""), "HOME": home.as_posix(),
               "CLAUDE_PLUGIN_ROOT": plugin.as_posix()}
        done = subprocess.run([BASH, RUN.as_posix(), "outward-door", limit],
                              input=json.dumps(event(command)).encode(),
                              capture_output=True, env=env, timeout=30)
        return done, marker.exists()
    return run


# 5
@pytest.mark.parametrize("command", ["h2t-ops gmail search x", "h2t-ops telegram messages @a",
                                     "ls -la"])
def test_the_prefilter_starts_no_python_for_reads(wrapper, command):
    done, started = wrapper(command)
    assert (done.returncode, started) == (0, False)


def test_the_prefilter_passes_every_one_way_command(wrapper):
    from h2t_ops.core.registry import discover
    doors = [(spec.name, sub) for spec in discover() for sub in spec.one_way]
    assert len(doors) == 8
    for connector, sub in doors:
        done, started = wrapper(f"h2t-ops {connector} {sub} x")
        assert started, (connector, sub)


# 6
@pytest.mark.parametrize("handler", ["exit 1", "exit 5", "kill -9 $$"])
def test_a_failing_handler_is_a_refusal(wrapper, handler):
    done, started = wrapper("h2t-ops gmail send a b c", handler=handler)
    assert started
    assert done.returncode == 2
    assert "не выполнено" in done.stderr.decode()


def test_a_missing_cli_is_a_refusal(wrapper):
    done, _ = wrapper("h2t-ops gmail send a b c", installed=False)
    assert done.returncode == 2


def test_a_hung_handler_is_a_refusal(wrapper):
    # The watchdog limit is the second argument: 1 s against a handler that sleeps 20.
    done, _ = wrapper("h2t-ops gmail send a b c", handler="sleep 20", limit="1")
    assert done.returncode == 2


@pytest.mark.parametrize("flag", ["--cc", "--bcc"])
def test_a_copy_recipient_raises_the_level(letter, flag):
    """#720: the accountant in Cc is the accountant; the level is the highest of To, Cc, Bcc."""
    config("recipients:\n  - match: '*@kanzlei.example'\n    level: 3\n")
    checklist(BODY, to="me@own.example")
    reply = outward_door.handle(event(
        f"h2t-ops gmail send me@own.example S --file {shlex.quote(str(letter))} "
        f"{flag} anna@kanzlei.example"))
    assert reply.block
    assert "судьи" in reply.text


def test_the_window_names_the_copy_recipients(letter):
    checklist(BODY, to="me@own.example")
    reply = outward_door.handle(event(
        f"h2t-ops gmail send me@own.example S --file {shlex.quote(str(letter))} "
        f"--cc anna@kanzlei.example --bcc bob@kanzlei.example"))
    assert reply.decision == "ask"
    assert "Копия: anna@kanzlei.example" in reply.text
    assert "Скрытая копия: bob@kanzlei.example" in reply.text

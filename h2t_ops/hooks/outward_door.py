"""PreToolUse Bash: a one-way h2t-ops command waits for its checklist and the owner's click (#756).

A sent letter cannot be taken back (a one-way door). The rule "show the text and wait for
the owner's approval" lived in instructions, and on 2026-12-21 an agent with that rule in
its context took "yes, let's start with this letter" for approval. So the hold is here,
not in memory (decision #757, variant A).

What it holds: a subcommand a connector lists in `ConnectorSpec.one_way`. Before it runs:

1. the preview — recipient and final text, signature appended — comes from the connector's
   own `preview()`, the code the command sends with, not from reading the Bash string;
2. the risk level comes from the user's `config/outward.yaml`; without one, level 2 and a
   line saying no rules exist for this recipient;
3. at level 2 and 3 a checklist for exactly this text must exist (core/outward.py);
4. then the call goes to the owner as a permission prompt ("ask"), never straight through.

Everything it cannot read is a refusal: a shell expansion in the call, a call h2t-ops
would reject, two outward calls in one command, an unreadable config. The wrapper turns a
crash or a timeout of this handler into a refusal too (hooks/run). Out of reach by design:
a script of the agent's own that calls a provider API without h2t-ops.
"""
from __future__ import annotations

import contextlib
import fnmatch
import importlib
import io
import shlex
from email.utils import getaddresses
from pathlib import Path

from h2t_ops.hooks.emit import Reply

DEFAULT_LEVEL = 2
DEFAULT_CHECKLIST = {2: ["понимание", "утверждения"], 3: ["понимание", "утверждения", "судьи"]}
NO_RULES = "правил для этого адресата нет"
SHOWN_LINES = 12
_OPERATORS = ";&|()<>\n"
_SHELLS = {"bash", "sh", "zsh", "dash"}


def _refuse(why: str) -> Reply:
    return Reply(text=f"h2t outward-door: {why}", block=True)


def _tokens(command: str) -> list[str]:
    lex = shlex.shlex(command, posix=True, punctuation_chars=_OPERATORS)
    lex.whitespace = " \t\r"   # a newline separates commands, like ; does
    lex.whitespace_split = True
    return list(lex)


def _is_operator(token: str) -> bool:
    return bool(token) and all(c in _OPERATORS for c in token)


def _is_entry(tokens: list[str], i: int) -> bool:
    tok = tokens[i]
    if Path(tok).name in ("h2t-ops", "h2t-ops.exe"):
        return True
    return tok in ("h2t_ops", "h2t_ops.cli") and i > 0 and tokens[i - 1] == "-m"


def _calls(tokens: list[str]) -> list[list[str]]:
    """The argv of every h2t-ops call: from the entry point to the next operator or entry."""
    calls, current = [], None
    for i, tok in enumerate(tokens):
        if _is_entry(tokens, i):
            current = []
            calls.append(current)
        elif _is_operator(tok):
            current = None
        elif current is not None:
            current.append(tok)
    for argv in calls:
        if argv[:1] == ["ingest"]:   # the 3.x spelling, still dispatched (cli.py)
            del argv[0]
    return calls


def _one_way(argv: list[str]) -> bool:
    from h2t_ops.core.registry import discover
    if not argv:
        return False
    spec = next((s for s in discover() if s.name == argv[0]), None)
    sub = next((a for a in argv[1:] if not a.startswith("-")), None)
    return spec is not None and sub in spec.one_way


def _rules() -> dict | None:
    """config/outward.yaml, checked; None when the user has none. Raises ValueError."""
    import yaml

    from h2t_ops.core import paths
    f = paths.config_dir() / "outward.yaml"
    if not f.exists():
        return None
    try:
        doc = yaml.safe_load(f.read_text(encoding="utf-8-sig")) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ValueError(f"{f} не читается: {exc}") from exc
    if not isinstance(doc, dict):
        raise ValueError(f"{f}: ожидался словарь")
    level = doc.get("default_level", DEFAULT_LEVEL)
    checklist = doc.get("checklist", DEFAULT_CHECKLIST)
    recipients = doc.get("recipients", [])
    ok = (level in (1, 2, 3) and isinstance(checklist, dict)
          and all(k in (2, 3) and isinstance(v, list) for k, v in checklist.items())
          and isinstance(recipients, list)
          and all(isinstance(r, dict) and isinstance(r.get("match"), str)
                  and r.get("level") in (1, 2, 3) for r in recipients))
    if not ok:
        raise ValueError(f"{f}: default_level 1-3, checklist {{2|3: [разделы]}}, "
                         "recipients [{match, level}]")
    return {"default_level": level, "checklist": {**DEFAULT_CHECKLIST, **checklist},
            "recipients": recipients}


def _level(rules: dict | None, channel: str, to: str) -> tuple[int, bool]:
    """The highest level among the recipients, and whether every one of them has a rule."""
    if rules is None:
        return DEFAULT_LEVEL, False
    addresses = ([a for _, a in getaddresses([to]) if a] if channel == "gmail" else [to]) or [to]
    level, ruled = 0, True
    for address in addresses:
        hit = next((r["level"] for r in rules["recipients"]
                    if fnmatch.fnmatch(address.casefold(), r["match"].casefold())), None)
        ruled = ruled and hit is not None
        level = max(level, hit if hit is not None else rules["default_level"])
    return level, ruled


def _front(f: Path) -> dict[str, str]:
    lines = f.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, _, value = line.partition(":")
        out[key.strip()] = value.strip()
    return out


def _sections(f: Path) -> dict[str, bool]:
    """Every `## heading` of the checklist, and whether anything is written under it."""
    found: dict[str, bool] = {}
    name = None
    for line in f.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            name = line[3:].strip().casefold()
            found[name] = False
        elif name is not None and line.strip():
            found[name] = True
    return found


def _check_list(p, level: int, required: list[str]) -> tuple[str | None, str]:
    """(refusal, summary line)."""
    from h2t_ops.core import outward
    f = outward.checklist_path(p.sha256)
    again = f"Путь и хэш печатает та же команда с --preview; разделы уровня {level}: " \
            f"{', '.join(required)}."
    if not f.exists():
        others = [g for g in outward.checks_dir().glob("*.md") if _front(g).get("to") == p.to]
        if others:
            return (f"лист проверки для {p.to} есть, но к другому тексту: текст менялся после "
                    f"проверки ({others[0]}). Проверь новый текст и запиши лист в {f}. {again}",
                    "")
        return f"нет листа проверки к этому тексту: {f}. {again}", ""
    if _front(f).get("sha256") != p.sha256:
        return (f"лист проверки {f} к другому тексту: sha256 в нём не совпал с текстом. "
                f"{again}", "")
    sections = _sections(f)
    empty = [name for name in required if not sections.get(name.casefold())]
    if empty:
        return f"в листе проверки {f} пусто или нет раздела: {', '.join(empty)}. {again}", ""
    return None, f"Лист проверки: {', '.join(required)}: заполнены ({f})"


def _shown(text: str) -> str:
    lines = text.splitlines()
    head = [line if len(line) <= 200 else line[:200] + "…" for line in lines[:SHOWN_LINES]]
    title = (f"Текст ({SHOWN_LINES} строк из {len(lines)}):" if len(lines) > SHOWN_LINES
             else "Текст:")
    return "\n".join([title, *head])


def handle(event: dict) -> Reply:
    if event.get("tool_name") != "Bash":
        return Reply()
    command = str((event.get("tool_input") or {}).get("command") or "")
    try:
        tokens = _tokens(command)
    except ValueError as exc:
        if "h2t-ops" in command or "h2t_ops" in command:
            return _refuse(f"команда не разбирается ({exc}), а в ней h2t-ops: отправка закрыта.")
        return Reply()
    for i, tok in enumerate(tokens):
        nested = i > 0 and (tokens[i - 1] == "eval" or (
            tokens[i - 1] == "-c" and i > 1 and Path(tokens[i - 2]).name in _SHELLS))
        if nested and ("h2t-ops" in tok or "h2t_ops" in tok):
            return _refuse("h2t-ops внутри строки для bash -c или eval: хук не видит, что "
                           "уйдёт. Запусти h2t-ops напрямую.")
    outward_calls = [argv for argv in _calls(tokens) if _one_way(argv)]
    if not outward_calls:
        return Reply()
    if len(outward_calls) > 1:
        return _refuse("в одной команде несколько отправлений наружу. Отправляй одно "
                       "действие за вызов: каждое владелец подтверждает отдельно.")
    argv = outward_calls[0]
    if any("$" in a or "`" in a for a in argv):
        return _refuse("в вызове подстановка shell ($ или `): хук не знает, какой текст уйдёт. "
                       "Запиши текст в файл и передай --file.")

    from h2t_ops.cli import build_parser
    try:
        with contextlib.redirect_stderr(io.StringIO()) as err:
            args = build_parser().parse_args(argv)
    except SystemExit:
        return _refuse(f"h2t-ops отвергнет этот вызов: {err.getvalue().strip()[-300:]}")
    if getattr(args, "preview", False):
        return Reply()   # prints, sends nothing

    from h2t_ops.core.errors import H2TError
    connector = argv[0]
    try:
        p = importlib.import_module(f"h2t_ops.connectors.{connector}.commands").preview(args)
    except (H2TError, OSError) as exc:
        return _refuse(f"не удалось собрать предпросмотр ({type(exc).__name__}: {exc}). "
                       "Без адресата и текста окно владельцу не показывается.")
    try:
        rules = _rules()
    except ValueError as exc:
        return _refuse(f"настройка уровней outward.yaml: {exc}")
    level, ruled = _level(rules, p.channel, p.recipients)

    risk = f"Риск: уровень {level}" + ("" if ruled else f", {NO_RULES}")
    if p.action == "draft-send":
        # The draft's text is what Gmail holds now; the owner may have rewritten it there,
        # and the owner's own final text is the owner's responsibility.
        check = "Лист проверки: не нужен, черновик уже в Gmail; ниже его текст сейчас"
    elif level == 1:
        check = "Лист проверки: не нужен на уровне 1"
    else:
        required = (rules or {"checklist": DEFAULT_CHECKLIST})["checklist"][level]
        refusal, check = _check_list(p, level, required)
        if refusal:
            return _refuse(refusal)

    lines = [f"Наружу: {p.channel} {p.action} → {p.to}"]
    lines += [f"{name}: {value}" for name, value in (("Копия", p.cc), ("Скрытая копия", p.bcc))
              if value]
    if p.subject:
        lines.append(f"Тема: {p.subject}")
    lines += [risk, check, _shown(p.text)]
    return Reply(text="\n".join(lines), decision="ask")

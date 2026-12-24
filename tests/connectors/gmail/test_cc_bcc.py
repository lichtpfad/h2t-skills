"""#720: Cc and Bcc on gmail draft, send, reply and forward, and `gmail read` shows them."""
from __future__ import annotations

import base64
import email
import email.policy

import pytest

from h2t_ops.cli import build_parser
from h2t_ops.connectors.gmail import client as gmod
from h2t_ops.connectors.gmail import commands


class _Exec:
    def __init__(self, v): self._v = v
    def execute(self): return self._v


class _Svc:
    def __init__(self): self.created = {}
    def users(self): return self
    def drafts(self): return self
    def messages(self): return self

    def create(self, userId, body):
        self.created.update(body)
        return _Exec({"id": "d1"})

    def send(self, userId, body):
        self.created.update(body)
        return _Exec({"id": "m1"})


def _client():
    c = gmod.GmailClient.__new__(gmod.GmailClient)
    c.service = _Svc()
    return c


def _sent(c) -> email.message.Message:
    raw = c.service.created.get("raw") or c.service.created["message"]["raw"]
    return email.message_from_bytes(base64.urlsafe_b64decode(raw), policy=email.policy.default)


@pytest.mark.parametrize("as_draft", [True, False])
def test_send_message_writes_cc_and_bcc_headers(as_draft):
    c = _client()
    c.send_message(to="a@x.de", subject="S", body="B", as_draft=as_draft,
                   cc=["Jürgen Groß <j@x.de>", "k@x.de"], bcc=["b@x.de"])
    msg = _sent(c)
    assert [a.addr_spec for a in msg["cc"].addresses] == ["j@x.de", "k@x.de"]
    assert msg["cc"].addresses[0].display_name == "Jürgen Groß"
    assert [a.addr_spec for a in msg["bcc"].addresses] == ["b@x.de"]


def test_send_message_without_cc_writes_no_cc_header():
    c = _client()
    c.send_message(to="a@x.de", subject="S", body="B", as_draft=True)
    msg = _sent(c)
    assert msg["cc"] is None and msg["bcc"] is None


@pytest.mark.parametrize("argv", [
    ["gmail", "draft", "a@x.de", "S", "B"],
    ["gmail", "send", "a@x.de", "S", "B"],
    ["gmail", "reply", "t1", "--body", "B"],
    ["gmail", "forward", "m1", "--to", "a@x.de"],
])
def test_every_write_command_takes_cc_and_bcc(argv):
    args = build_parser().parse_args([*argv, "--cc", "c1@x.de", "c2@x.de", "--bcc", "b@x.de"])
    assert args.cc == ["c1@x.de", "c2@x.de"] and args.bcc == ["b@x.de"]


class _Recorder:
    calls: list = []

    def __init__(self): pass

    def send_message(self, **kw):
        self.calls.append(("send_message", kw))
        return {"id": "d1"}

    def reply_to_thread(self, thread_id, **kw):
        self.calls.append(("reply_to_thread", kw))
        return {"id": "d1", "to": "a@x.de"}

    def forward_message(self, message_id, **kw):
        self.calls.append(("forward_message", kw))
        return {"id": "d1"}


@pytest.mark.parametrize("argv", [
    ["gmail", "draft", "a@x.de", "S", "B"],
    ["gmail", "reply", "t1", "--body", "B"],
    ["gmail", "forward", "m1", "--to", "a@x.de"],
])
def test_run_passes_cc_and_bcc_to_the_client(argv, monkeypatch):
    _Recorder.calls = []
    monkeypatch.setattr(gmod, "GmailClient", _Recorder)
    args = build_parser().parse_args([*argv, "--cc", "c@x.de", "--bcc", "b@x.de"])
    commands.run(args)
    (_, kw), = _Recorder.calls
    assert kw["cc"] == ["c@x.de"] and kw["bcc"] == ["b@x.de"]


def test_read_shows_cc_and_bcc():
    c = _client()
    msg = c._parse_message({"id": "m1", "threadId": "t1", "payload": {"headers": [
        {"name": "To", "value": "a@x.de"}, {"name": "Cc", "value": "c@x.de"},
        {"name": "Bcc", "value": "b@x.de"}], "body": {}}})
    assert msg["cc"] == "c@x.de" and msg["bcc"] == "b@x.de"
    shown = gmod.format_message_detail({**msg, "subject": "S", "from": "f@x.de", "date": "d",
                                        "body": ""})
    assert "**Cc:** c@x.de" in shown and "**Bcc:** b@x.de" in shown


def test_preview_carries_cc_and_bcc(tmp_path):
    args = build_parser().parse_args(["gmail", "draft", "a@x.de", "S", "B", "--cc", "c@x.de",
                                      "--bcc", "b@x.de", "--preview"])
    p = commands.preview(args)
    assert (p.to, p.cc, p.bcc) == ("a@x.de", "c@x.de", "b@x.de")
    from h2t_ops.core import outward
    shown = outward.render(p)
    assert "cc: c@x.de" in shown and "bcc: b@x.de" in shown

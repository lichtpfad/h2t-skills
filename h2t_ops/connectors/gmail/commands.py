"""Gmail CLI adapter. argparse only at module scope; client imported in handlers."""
from __future__ import annotations

from pathlib import Path
from typing import Any

PROVIDER = "gmail"


def register(subparsers: Any) -> None:
    p = subparsers.add_parser("gmail", help="Work with Gmail messages and labels")
    cmds = p.add_subparsers(dest="gmail_cmd", required=True)

    def add_signature(sp):
        sp.add_argument("--signature", default=None, metavar="VARIANT",
                        help="append this variant from about-me/signatures.md "
                             "(e.g. А, or the full heading)")

    def add_preview(sp):
        # Prints what would go out and sends nothing: the outward-door contract (#756).
        sp.add_argument("--preview", action="store_true",
                        help="print recipient, final text, sha256 and checklist path; send nothing")

    def add_copies(sp):
        # Cc and Bcc (#720); the outward-door hook takes the level over them too.
        sp.add_argument("--cc", nargs="+", default=None, metavar="ADDR")
        sp.add_argument("--bcc", nargs="+", default=None, metavar="ADDR")

    def add_fmt(sp):
        sp.add_argument("--json", dest="as_json", action="store_true",
                        help="raw machine-readable envelope")
        sp.add_argument("--format", dest="fmt", choices=["md", "human"], default="human",
                        help="md = markdown detail, human = concise (default)")

    lp = cmds.add_parser("list", help="List messages")
    lp.add_argument("--max", type=int, default=10)
    lp.add_argument("--unread", action="store_true")
    lp.add_argument("--query", default=None)
    add_fmt(lp)

    rp = cmds.add_parser("read", help="Read a message")
    rp.add_argument("message_id")
    add_fmt(rp)

    tp = cmds.add_parser("threads", help="List threads")
    tp.add_argument("--max", type=int, default=10)
    tp.add_argument("--unread", action="store_true")
    tp.add_argument("--query", default=None)
    add_fmt(tp)

    thp = cmds.add_parser("thread", help="Read a thread")
    thp.add_argument("thread_id")
    add_fmt(thp)

    ap = cmds.add_parser("attachment", help="Download a message attachment")
    ap.add_argument("message_id")
    ap.add_argument("attachment_id")
    ap.add_argument("--output", default=None,
                    help="file to write (default: a new file in the inbox place)")
    add_fmt(ap)

    sp = cmds.add_parser("search", help="Search messages")
    sp.add_argument("query")
    sp.add_argument("--max", type=int, default=10)
    add_fmt(sp)

    snp = cmds.add_parser("send", help="Send a message")
    add_preview(snp)
    snp.add_argument("to")
    snp.add_argument("subject")
    snp.add_argument("body", nargs="?")
    snp.add_argument("--file")
    snp.add_argument("--attach", nargs="+")
    snp.add_argument("--thread-id", dest="thread_id")
    snp.add_argument("--reply-to", dest="reply_to")
    snp.add_argument("--draft", action="store_true")
    add_copies(snp)
    add_signature(snp)
    add_fmt(snp)

    dp = cmds.add_parser("draft", help="Create a draft")
    add_preview(dp)
    dp.add_argument("to")
    dp.add_argument("subject")
    dp.add_argument("body", nargs="?")
    dp.add_argument("--file")
    dp.add_argument("--attach", nargs="+")
    dp.add_argument("--thread-id", dest="thread_id")
    dp.add_argument("--reply-to", dest="reply_to")
    add_copies(dp)
    add_signature(dp)
    add_fmt(dp)

    dsp = cmds.add_parser("draft-send",
                          help="Send an existing draft by id; Gmail removes it from Drafts")
    add_preview(dsp)
    dsp.add_argument("draft_id", help="the draft id `draft`/`reply`/`forward` printed")
    dsp.add_argument("--confirm-send", dest="confirm_send", action="store_true",
                     help="required — nothing is sent without it")
    add_fmt(dsp)

    rep = cmds.add_parser("reply", help="Reply to a thread (draft by default)")
    add_preview(rep)
    rep.add_argument("thread_id")
    rep.add_argument("--body", dest="body", default=None)
    rep.add_argument("--file", dest="file", default=None)
    rep.add_argument("--send", dest="send", action="store_true")
    rep.add_argument("--confirm-send", dest="confirm_send", action="store_true")
    add_copies(rep)
    add_signature(rep)
    add_fmt(rep)

    fwp = cmds.add_parser("forward", help="Forward a message (draft by default)")
    add_preview(fwp)
    fwp.add_argument("message_id")
    fwp.add_argument("--to", dest="to", required=True)
    fwp.add_argument("--body", dest="body", default=None)
    fwp.add_argument("--send", dest="send", action="store_true")
    fwp.add_argument("--confirm-send", dest="confirm_send", action="store_true")
    add_copies(fwp)
    add_signature(fwp)
    add_fmt(fwp)

    lcp = cmds.add_parser("label-create", help="Create a new Gmail label")
    lcp.add_argument("name")
    add_fmt(lcp)

    ldp = cmds.add_parser("label-delete", help="Delete a Gmail label (requires exact name match)")
    ldp.add_argument("label_id")
    ldp.add_argument("--confirm-name", dest="confirm_name", required=True,
                     help="Exact label name — must match to proceed")
    add_fmt(ldp)

    lbl = cmds.add_parser("labels", help="List all labels")
    add_fmt(lbl)

    lm = cmds.add_parser("label", help="Modify message labels")
    lm.add_argument("message_id")
    lm.add_argument("--add", nargs="+")
    lm.add_argument("--remove", nargs="+")
    add_fmt(lm)

    trp = cmds.add_parser("trash", help="Move a thread to Trash (recoverable)")
    trp.add_argument("thread_id")
    trp.add_argument("--confirm-subject", dest="confirm_subject", required=True,
                     help="Exact thread subject — must match to proceed")
    add_fmt(trp)

    utp = cmds.add_parser("untrash", help="Restore a thread from Trash")
    utp.add_argument("thread_id")
    add_fmt(utp)

    dlp = cmds.add_parser("delete", help="Permanently delete a thread (irreversible)")
    dlp.add_argument("thread_id")
    dlp.add_argument("--confirm-subject", dest="confirm_subject", required=True,
                     help="Exact thread subject — must match to proceed")
    dlp.add_argument("--confirm-permanent", dest="confirm_permanent", action="store_true",
                     help="Required — explicitly acknowledges permanent deletion")
    add_fmt(dlp)

    p.set_defaults(_handler=run)


def _fmt(args) -> str:
    return "json" if getattr(args, "as_json", False) else getattr(args, "fmt", "human")


def _paged(page: dict, args, rendered: str | None = None) -> Any:
    """Wrap a client page so every format carries count and truncation."""
    from h2t_ops.core.envelope import Paged

    extra = {}
    if page.get("estimated_total") is not None:
        extra["estimated_total"] = page["estimated_total"]
    return Paged(page["items"], truncated=page.get("truncated", False),
                 limit=getattr(args, "max", None), extra=extra, rendered=rendered)


def run(args) -> Any:
    """Dispatch a gmail subcommand. Returns a result or raises core.errors."""
    from h2t_ops.connectors.gmail import signature
    from h2t_ops.connectors.gmail.client import (  # lazy (spec §4.1)
        GmailClient,
        format_message_detail,
        format_message_list,
        format_thread_detail,
        format_thread_list,
    )
    from h2t_ops.core.errors import UsageError

    def _read_file(path):
        from pathlib import Path as _P
        try:
            return _P(path).read_text(encoding="utf-8")
        except FileNotFoundError as e:
            raise UsageError(f"file not found: {path}") from e

    cmd = args.gmail_cmd
    if getattr(args, "preview", False):
        from h2t_ops.core import outward
        return outward.report(preview(args), _fmt(args) == "json")
    client = GmailClient()
    if cmd == "list":
        page = client.list_messages_page(
            max_results=args.max, query=args.query, unread_only=args.unread)
        return _paged(page, args, None if _fmt(args) == "json"
                      else format_message_list(page["items"]))
    if cmd == "search":
        page = client.list_messages_page(query=args.query, max_results=args.max)
        return _paged(page, args, None if _fmt(args) == "json"
                      else format_message_list(page["items"]))
    if cmd == "read":
        msg = client.get_message(args.message_id)
        return msg if _fmt(args) == "json" else format_message_detail(msg)
    if cmd == "threads":
        rows = client.list_threads(
            max_results=args.max, query=args.query, unread_only=args.unread)
        return rows if _fmt(args) == "json" else format_thread_list(rows)
    if cmd == "thread":
        row = client.get_thread(args.thread_id)
        return row if _fmt(args) == "json" else format_thread_detail(row)
    if cmd == "attachment":
        result = client.download_attachment(args.message_id, args.attachment_id, args.output)
        if _fmt(args) == "json":
            return result
        return f"✓ Attachment saved to {result['saved_path']}"
    if cmd in ("send", "draft"):
        body = _read_file(args.file) if args.file else args.body
        if not body:
            raise UsageError(f"{cmd}: provide body arg or --file")
        body = signature.append(body, getattr(args, "signature", None))
        as_draft = cmd == "draft" or getattr(args, "draft", False)
        result = client.send_message(
            to=args.to,
            subject=args.subject,
            body=body,
            attachments=args.attach,
            as_draft=as_draft,
            thread_id=getattr(args, "thread_id", None),
            reply_to_message_id=getattr(args, "reply_to", None),
            cc=getattr(args, "cc", None),
            bcc=getattr(args, "bcc", None),
        )
        if _fmt(args) == "json":
            return {"id": result["id"], "draft": as_draft}
        return (f"✓ {'Draft created' if as_draft else 'Message sent'} "
                f"(ID: {result['id']})")
    if cmd == "draft-send":
        result = client.send_draft(args.draft_id, confirm_send=args.confirm_send)
        if _fmt(args) == "json":
            return result
        return (f"✓ Draft {result['draft_id']} sent to {result.get('to')} "
                f"(message ID: {result.get('id')})")
    if cmd == "reply":
        body = _read_file(args.file) if args.file else args.body
        if not body:
            raise UsageError("gmail reply: provide --body or --file")
        body = signature.append(body, getattr(args, "signature", None))
        result = client.reply_to_thread(
            args.thread_id,
            body=body,
            send=getattr(args, "send", False),
            confirm_send=getattr(args, "confirm_send", False),
            cc=getattr(args, "cc", None),
            bcc=getattr(args, "bcc", None),
        )
        # The resolved recipient is printed so a wrong address is visible at once (#498).
        if _fmt(args) == "json":
            return {"id": result.get("id"), "draft": not getattr(args, "send", False),
                    "to": result.get("to")}
        is_draft = not getattr(args, "send", False)
        return (f"✓ {'Draft reply created' if is_draft else 'Reply sent'} "
                f"to {result.get('to')} (ID: {result.get('id')})")
    if cmd == "forward":
        result = client.forward_message(
            args.message_id,
            to=args.to,
            body=signature.append(getattr(args, "body", None), getattr(args, "signature", None)),
            send=getattr(args, "send", False),
            confirm_send=getattr(args, "confirm_send", False),
            cc=getattr(args, "cc", None),
            bcc=getattr(args, "bcc", None),
        )
        if _fmt(args) == "json":
            return {"id": result.get("id"), "draft": not getattr(args, "send", False),
                    "to": args.to}
        is_draft = not getattr(args, "send", False)
        return (f"✓ {'Draft forward created' if is_draft else 'Message forwarded'} "
                f"to {args.to} (ID: {result.get('id')})")
    if cmd == "label-create":
        result = client.create_label(args.name)
        if _fmt(args) == "json":
            return result
        return f"✓ Label created: {result.get('name')} (ID: {result.get('id')})"
    if cmd == "label-delete":
        result = client.delete_label(args.label_id, confirm_name=args.confirm_name)
        if _fmt(args) == "json":
            return result
        return f"✓ Label deleted: {result.get('name')} (ID: {result.get('label_id')})"
    if cmd == "labels":
        labels = client.list_labels()
        if _fmt(args) == "json":
            return labels
        lines = [f"Found {len(labels)} label(s):\n"]
        lines += [f"- {lb['name']} (ID: {lb['id']})" for lb in labels]
        return "\n".join(lines)
    if cmd == "label":
        result = client.modify_labels(
            message_id=args.message_id,
            add_labels=args.add,
            remove_labels=args.remove,
        )
        label_ids = result.get("labelIds", [])
        if _fmt(args) == "json":
            return {"labelIds": label_ids}
        return f"✓ Labels modified. Current: {', '.join(label_ids)}"
    if cmd == "trash":
        return client.trash_thread(args.thread_id, args.confirm_subject)
    if cmd == "untrash":
        return client.untrash_thread(args.thread_id)
    if cmd == "delete":
        if not args.confirm_permanent:
            raise UsageError(
                "gmail delete: --confirm-permanent required for irreversible deletion"
            )
        return client.delete_thread(args.thread_id, args.confirm_subject)
    raise UsageError(f"unknown gmail subcommand: {cmd}")


def _body(args) -> str | None:
    """The text a send/draft/reply/forward carries, the signature appended — as run() builds it."""
    from h2t_ops.connectors.gmail import signature
    from h2t_ops.core.errors import UsageError

    path = getattr(args, "file", None)
    if path:
        try:
            body = Path(path).read_text(encoding="utf-8")
        except FileNotFoundError as e:
            raise UsageError(f"file not found: {path}") from e
    else:
        body = getattr(args, "body", None)
    return signature.append(body, getattr(args, "signature", None))


def _reply_target(thread_id: str) -> tuple[str, str]:
    from h2t_ops.connectors.gmail.client import GmailClient
    last, to = GmailClient().reply_target(thread_id)
    subject = last.get("subject") or ""
    return to, subject if subject.lower().startswith("re:") else f"Re: {subject}"


def _draft(draft_id: str) -> dict:
    from h2t_ops.connectors.gmail.client import GmailClient
    return GmailClient().get_draft(draft_id)


def preview(args) -> Any:
    """What a one-way gmail command will send (#756). Reads Gmail only where the command does:
    a reply's recipient comes from the thread, a draft-send's text from the draft."""
    from h2t_ops.core.errors import UsageError
    from h2t_ops.core.outward import Preview

    cmd = args.gmail_cmd
    copies = {"cc": ", ".join(getattr(args, "cc", None) or []),
              "bcc": ", ".join(getattr(args, "bcc", None) or [])}
    if cmd in ("send", "draft"):
        return Preview("gmail", cmd, args.to, _body(args) or "", args.subject, **copies)
    if cmd == "reply":
        to, subject = _reply_target(args.thread_id)
        return Preview("gmail", cmd, to, _body(args) or "", subject, **copies)
    if cmd == "forward":
        return Preview("gmail", cmd, args.to, _body(args) or "",
                       f"переслать письмо {args.message_id}", **copies)
    if cmd == "draft-send":
        d = _draft(args.draft_id)
        return Preview("gmail", cmd, d.get("to", ""), d.get("body", ""), d.get("subject", ""),
                       cc=d.get("cc", ""), bcc=d.get("bcc", ""))
    raise UsageError(f"gmail {cmd}: not an outward command")


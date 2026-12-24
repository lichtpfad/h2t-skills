"""GmailClient — bidirectional Gmail adapter (re-wrapped, typed errors).

Auth / token-load / refresh logic now lives in `h2t_ops/core/google_auth.py`
(T1 of #132). Gmail consumes it via `resolve_google_credentials("gmail", ...)`
+ `build_google_service(...)`. Public API (constructor + method signatures +
behavior) is byte-identical to the previous re-wrapped client; the 30
existing Gmail tests are the regression guard.
"""
from __future__ import annotations

import base64
import re
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, getaddresses, parseaddr
from pathlib import Path
from typing import Any

from h2t_ops.core import downloads, paths, store
from h2t_ops.core.errors import AuthError, ConfigError, UsageError, broken_install_hint
from h2t_ops.core.google_auth import (
    build_google_service,
    resolve_google_credentials,
)

_GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.labels",
]

# Back-compat alias — pre-T1 code referenced `SCOPES` at module scope.
SCOPES = _GMAIL_SCOPES


class _UnboundHttpError(Exception):
    """Placeholder so `except HttpError` is a valid target before google is bound.

    `from googleapiclient.errors import HttpError` at module scope is removed per
    spec §4.1 (google libs are an optional dep). `_get_service` binds the real
    class once auth has succeeded; tests monkeypatch this name.
    """


HttpError: type = _UnboundHttpError  # lazy seam — re-bound by _bind_http_error()


def _bind_http_error() -> None:
    """One-shot: swap the placeholder for the real googleapiclient HttpError.

    Called at the end of `_get_service` (after `build()` succeeded, so google is
    importable). Idempotent and a no-op once already bound.
    """
    global HttpError
    if HttpError is _UnboundHttpError:
        try:
            from googleapiclient.errors import HttpError as _real
        except ImportError as e:
            raise ConfigError(
                "Google API libraries not installed.",
                hint=broken_install_hint("google-api-python-client", "google-auth", "google-auth-oauthlib"),
            ) from e
        HttpError = _real


def _map_http_error(e: Exception, *, op: str):
    """Map a googleapiclient HttpError (or arbitrary exc) to a typed H2TError.

    Mirrors notion `_map_sdk_exc`: an already-typed `H2TError` passes through
    UNCHANGED (ТЗ-0 CRITICAL: re-wrapped typed errors must not be downgraded).
    """
    from h2t_ops.core.errors import (
        H2TError,
        NetworkError,
        NotFoundError,
        ProviderError,
    )
    if isinstance(e, H2TError):
        return e
    status = getattr(getattr(e, "resp", None), "status", None) or getattr(e, "status_code", 0)
    try:
        status = int(status)
    except (TypeError, ValueError):
        status = 0
    if status in (401, 403):
        return AuthError(f"Gmail auth/permission denied (HTTP {status}) during {op}: {e}")
    if status == 404:
        return NotFoundError(f"Gmail resource not found (HTTP {status}) during {op}: {e}")
    if status >= 500:
        return ProviderError(f"Gmail server error (HTTP {status}) during {op}: {e}")
    s = str(e).lower()
    if "timeout" in s or "timed out" in s or "connection" in s or "network" in s:
        return NetworkError(f"Gmail network error during {op}: {e}")
    return ProviderError(f"Failed to {op}: {e}")


class GmailClient:
    """Gmail API client — read and write."""

    def __init__(self) -> None:
        self.service = self._get_service()

    def _get_service(self):
        creds = resolve_google_credentials("gmail", _GMAIL_SCOPES)
        service = build_google_service("gmail", "v1", creds)
        _bind_http_error()  # bind real HttpError now that google is importable
        return service

    # --- Read ---
    #
    # API / pagination / query logic is byte-identical to the legacy methods.
    # ONLY delta: `except HttpError as e: raise Exception(...)` becomes
    # `raise _map_http_error(e, op=...) from e` (typed errors, spec §5).

    def list_messages(
        self,
        max_results: int = 10,
        query: str | None = None,
        unread_only: bool = False,
    ) -> list[dict[str, Any]]:
        return self.list_messages_page(
            max_results=max_results, query=query, unread_only=unread_only
        )["items"]

    def list_messages_page(
        self,
        max_results: int = 10,
        query: str | None = None,
        unread_only: bool = False,
    ) -> dict[str, Any]:
        """Same as list_messages, plus what Gmail said about the rest."""
        try:
            if unread_only and query:
                query = f"is:unread {query}"
            elif unread_only:
                query = "is:unread"
            results = self.service.users().messages().list(
                userId="me", maxResults=max_results, q=query
            ).execute()
            messages = results.get("messages", [])
            return {
                "items": [self.get_message(m["id"]) for m in messages],
                "truncated": bool(results.get("nextPageToken")),
                "estimated_total": results.get("resultSizeEstimate"),
            }
        except HttpError as e:
            raise _map_http_error(e, op="list messages") from e

    def get_message(self, message_id: str) -> dict[str, Any]:
        try:
            message = self.service.users().messages().get(
                userId="me", id=message_id, format="full"
            ).execute()
            return self._parse_message(message)
        except HttpError as e:
            raise _map_http_error(e, op=f"get message {message_id}") from e

    def search_messages(self, query: str, max_results: int = 10) -> list[dict[str, Any]]:
        return self.list_messages(max_results=max_results, query=query)

    def list_threads(
        self,
        max_results: int = 10,
        query: str | None = None,
        unread_only: bool = False,
    ) -> list[dict[str, Any]]:
        try:
            if unread_only and query:
                query = f"is:unread {query}"
            elif unread_only:
                query = "is:unread"
            results = self.service.users().threads().list(
                userId="me", maxResults=max_results, q=query
            ).execute()
            threads = results.get("threads", [])
            return [self.get_thread(row["id"]) for row in threads]
        except HttpError as e:
            raise _map_http_error(e, op="list threads") from e

    def get_thread(self, thread_id: str) -> dict[str, Any]:
        try:
            thread = self.service.users().threads().get(
                userId="me", id=thread_id, format="full"
            ).execute()
            return {
                "id": thread["id"],
                "messages": [self._parse_message(msg) for msg in thread.get("messages", [])],
            }
        except HttpError as e:
            raise _map_http_error(e, op=f"get thread {thread_id}") from e

    def list_labels(self) -> list[dict[str, str]]:
        try:
            results = self.service.users().labels().list(userId="me").execute()
            return results.get("labels", [])
        except HttpError as e:
            raise _map_http_error(e, op="list labels") from e

    def download_attachment(
        self,
        message_id: str,
        attachment_id: str,
        output_path: str | Path | None = None,
    ) -> dict[str, Any]:
        """--output: that file, replaced. None: a new file in the inbox, named after the
        message part that carries this attachment (§6 п. 1, R47)."""
        try:
            result = self.service.users().messages().attachments().get(
                userId="me", messageId=message_id, id=attachment_id
            ).execute()
            data = result.get("data", "")
            payload = self._decode_base64_data(data)
            if output_path:
                target = store.replace(paths.expand_user_dest(str(output_path)), payload,
                                       place="inbox", dest=True)
                defaulted = False
            else:
                name = self._attachment_name(message_id, attachment_id)
                target, defaulted = downloads.save_bytes_default(name, payload)
            return {
                "message_id": message_id,
                "attachment_id": attachment_id,
                "saved_path": str(target),
                "path": str(target),
                "defaulted": defaulted,
                "size": len(payload),
            }
        except HttpError as e:
            raise _map_http_error(
                e, op=f"download attachment {attachment_id} from {message_id}"
            ) from e

    # --- Write ---

    def send_message(
        self,
        to: str,
        subject: str,
        body: str,
        attachments: list[str] | None = None,
        as_draft: bool = False,
        thread_id: str | None = None,
        reply_to_message_id: str | None = None,
        references: str | None = None,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
    ) -> dict[str, Any]:
        if thread_id and reply_to_message_id:
            self._refuse_draft_reply_target(thread_id, reply_to_message_id)
        try:
            message = MIMEMultipart() if attachments else MIMEText(body)
            # Encode each display name on its own (#504). Assigned raw, a non-ASCII name
            # turns the whole value, address included, into one encoded word, and Gmail
            # answers "Invalid To header".
            encoded_to = ", ".join(formataddr(a) for a in getaddresses([to]) if a[1])
            if not encoded_to:
                raise UsageError(f"gmail: no recipient address in {to!r}")
            message["to"] = encoded_to
            for header, addrs in (("cc", cc), ("bcc", bcc)):   # #720, encoded as To (#504)
                encoded = ", ".join(formataddr(a) for a in getaddresses(addrs or []) if a[1])
                if encoded:
                    message[header] = encoded
            message["subject"] = subject
            if reply_to_message_id:
                message["In-Reply-To"] = reply_to_message_id
                message["References"] = references or reply_to_message_id
            if attachments:
                message.attach(MIMEText(body, "plain"))
                for file_path in attachments:
                    self._attach_file(message, file_path)

            raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
            if as_draft:
                draft_body: dict[str, Any] = {"raw": raw}
                if thread_id:
                    draft_body["threadId"] = thread_id
                return self.service.users().drafts().create(
                    userId="me", body={"message": draft_body}
                ).execute()
            else:
                send_body: dict[str, Any] = {"raw": raw}
                if thread_id:
                    send_body["threadId"] = thread_id
                return self.service.users().messages().send(
                    userId="me", body=send_body
                ).execute()
        except HttpError as e:
            raise _map_http_error(
                e, op="create draft" if as_draft else "send message"
            ) from e

    def _refuse_draft_reply_target(self, thread_id: str, message_id: str) -> None:
        """--reply-to must name a sent or received message, never an unsent draft (#647).

        A draft's Message-ID is known to nobody but this mailbox. A reply threaded on it is
        listed in the thread by the API and does not show in Gmail's conversation view.
        `gmail read` returns `message_id` for a draft as for any message, so the newest id
        of a thread is easily a draft's. `reply` already skips drafts (_reply_target).
        """
        try:
            thread = self.service.users().threads().get(
                userId="me", id=thread_id, format="metadata", metadataHeaders=["Message-ID"]
            ).execute()
        except HttpError as e:
            raise _map_http_error(e, op=f"get thread {thread_id}") from e

        def mid(m: dict[str, Any]) -> str:
            for h in (m.get("payload") or {}).get("headers") or []:
                if h.get("name", "").lower() == "message-id":
                    return h.get("value", "").strip()
            return ""

        messages = thread.get("messages") or []
        if not any(mid(m) == message_id.strip() and "DRAFT" in (m.get("labelIds") or [])
                   for m in messages):
            return
        real = [mid(m) for m in messages if "DRAFT" not in (m.get("labelIds") or []) and mid(m)]
        raise UsageError(
            f"gmail: --reply-to {message_id} is an unsent draft in thread {thread_id}; "
            "a reply must point at a sent or received message",
            hint=f"--reply-to {real[-1]} (the newest message in the thread that is not a draft), "
                 f"or `h2t-ops gmail reply {thread_id}`" if real
            else f"the thread holds only drafts; there is nothing to reply to in {thread_id}",
        )

    def send_draft(self, draft_id: str, *, confirm_send: bool = False) -> dict[str, Any]:
        """Send an existing draft as it stands; Gmail removes it from Drafts (#531).

        `drafts.send`, never a new message: the text sent is the text the owner approved,
        and no approved copy is left behind to be sent a second time."""
        if not confirm_send:
            raise UsageError("gmail draft-send: --confirm-send is required")
        try:
            draft = self.service.users().drafts().get(
                userId="me", id=draft_id, format="metadata").execute()
        except HttpError as e:
            raise _map_http_error(e, op=f"get draft {draft_id}") from e
        headers = {h.get("name", "").lower(): h.get("value", "")
                   for h in (draft.get("message") or {}).get("payload", {}).get("headers", [])}
        try:
            sent = self.service.users().drafts().send(
                userId="me", body={"id": draft_id}).execute()
        except HttpError as e:
            raise _map_http_error(e, op=f"send draft {draft_id}") from e
        return {"id": sent.get("id"), "thread_id": sent.get("threadId"), "draft_id": draft_id,
                "to": headers.get("to", ""), "subject": headers.get("subject", "")}

    def modify_labels(
        self,
        message_id: str,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> dict[str, Any]:
        try:
            body: dict[str, Any] = {}
            if add_labels:
                body["addLabelIds"] = add_labels
            if remove_labels:
                body["removeLabelIds"] = remove_labels
            return self.service.users().messages().modify(
                userId="me", id=message_id, body=body
            ).execute()
        except HttpError as e:
            raise _map_http_error(e, op=f"modify labels for {message_id}") from e

    def reply_to_thread(
        self,
        thread_id: str,
        *,
        body: str,
        body_file: str | None = None,
        send: bool = False,
        confirm_send: bool = False,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
    ) -> dict[str, Any]:
        if send and not confirm_send:
            raise UsageError("gmail reply: --confirm-send is required with --send")
        last, to_addr = self.reply_target(thread_id)
        subject = last.get("subject") or ""
        # Threading headers carry the RFC 822 Message-ID; the Gmail API id means
        # nothing to other mail clients (#498).
        message_id = last.get("message_id") or None
        references = f"{last.get('references') or ''} {message_id or ''}".strip() or None
        reply_body = Path(body_file).read_text(encoding="utf-8") if body_file else body
        result = self.send_message(
            to=to_addr,
            subject=subject if subject.lower().startswith("re:") else f"Re: {subject}",
            body=reply_body,
            thread_id=thread_id,
            reply_to_message_id=message_id,
            references=references,
            as_draft=not send,
            cc=cc,
            bcc=bcc,
        )
        return {**result, "to": to_addr}

    def reply_target(self, thread_id: str) -> tuple[dict[str, Any], str]:
        """The message a reply answers and its recipient: the reply and its preview (#756)."""
        thread = self.get_thread(thread_id)
        messages = thread.get("messages") or []
        if not messages:
            raise UsageError(f"gmail reply: thread has no messages: {thread_id}")
        last, to_addr = self._reply_target(thread_id, messages)
        if not to_addr:
            raise UsageError(f"gmail reply: no recipient — newest message in {thread_id} has no From")
        return last, to_addr

    def get_draft(self, draft_id: str) -> dict[str, Any]:
        """A draft's message, parsed like any message: what draft-send would send (#756)."""
        try:
            draft = self.service.users().drafts().get(
                userId="me", id=draft_id, format="full").execute()
        except HttpError as e:
            raise _map_http_error(e, op=f"get draft {draft_id}") from e
        return self._parse_message(draft["message"])

    @staticmethod
    def _reply_target(thread_id: str, messages: list[dict[str, Any]]) -> tuple[dict[str, Any], str]:
        """The message being answered and its recipient, by Gmail's own Reply rule.

        #498: the newest message's From addressed the reply to the owner whenever the
        owner wrote last. Own drafts are not part of the conversation; the owner's own
        messages carry the SENT label; every From on them counts as an owner address, so a
        send-as alias is recognised. An incoming message is answered at its Reply-To.
        """
        def labels(m: dict[str, Any]) -> list[str]:
            return m.get("labelIds") or []

        def addr(value: str | None) -> str:
            return parseaddr(value or "")[1].lower()

        thread = [m for m in messages if "DRAFT" not in labels(m)]
        if not thread:
            raise UsageError(f"gmail reply: no recipient — thread {thread_id} holds only drafts")
        owner = {addr(m.get("from")) for m in thread if "SENT" in labels(m)} - {""}

        def own(m: dict[str, Any]) -> bool:
            return "SENT" in labels(m) or addr(m.get("from")) in owner

        last = thread[-1]
        if not own(last):
            return last, last.get("reply_to") or last.get("from") or ""
        others = [a for a in getaddresses([last.get("to") or ""]) if a[1] and a[1].lower() not in owner]
        if others:
            # Readable here; send_message does the RFC 2047 encoding (#504).
            return last, ", ".join(
                formataddr(a) if a[0].isascii() else f'"{a[0]}" <{a[1]}>' for a in others
            )
        for m in reversed(thread):
            if not own(m) and m.get("from"):
                return last, m.get("reply_to") or m["from"]
        raise UsageError(
            f"gmail reply: no recipient — every message in thread {thread_id} is the owner's own"
        )

    def forward_message(
        self,
        message_id: str,
        *,
        to: str,
        body: str | None = None,
        send: bool = False,
        confirm_send: bool = False,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
    ) -> dict[str, Any]:
        if send and not confirm_send:
            raise UsageError("gmail forward: --confirm-send is required with --send")
        msg = self.get_message(message_id)
        subject = msg.get("subject") or ""
        orig_body = msg.get("body") or ""
        fwd_subject = subject if subject.lower().startswith("fwd:") else f"Fwd: {subject}"
        quoted = "\n\n---------- Forwarded message ----------\n" + orig_body
        fwd_body = (body + quoted) if body else quoted
        return self.send_message(
            to=to,
            subject=fwd_subject,
            body=fwd_body,
            as_draft=not send,
            cc=cc,
            bcc=bcc,
        )

    def create_label(self, name: str) -> dict[str, Any]:
        try:
            body = {
                "name": name,
                "labelListVisibility": "labelShow",
                "messageListVisibility": "show",
            }
            return self.service.users().labels().create(userId="me", body=body).execute()
        except HttpError as e:
            raise _map_http_error(e, op=f"create label {name!r}") from e

    def delete_label(self, label_id: str, *, confirm_name: str) -> dict[str, Any]:
        labels = self.list_labels()
        match = next((lb for lb in labels if lb.get("id") == label_id), None)
        actual = (match or {}).get("name", "")
        if actual.strip().lower() != confirm_name.strip().lower():
            raise UsageError(
                f'label mismatch — expected "{confirm_name}", got "{actual}"'
            )
        try:
            self.service.users().labels().delete(userId="me", id=label_id).execute()
        except HttpError as e:
            raise _map_http_error(e, op=f"delete label {label_id}") from e
        return {"label_id": label_id, "name": actual, "deleted": True}

    def _thread_subject(self, thread_id: str) -> str:
        """Fetch first message subject — used for confirm-subject validation."""
        thread = self.get_thread(thread_id)
        messages = thread.get("messages", [])
        return messages[0].get("subject", "") if messages else ""

    def _validate_subject(self, thread_id: str, confirm_subject: str) -> str:
        actual = self._thread_subject(thread_id)
        if actual.strip().lower() != confirm_subject.strip().lower():
            from h2t_ops.core.errors import UsageError
            raise UsageError(
                f"subject mismatch — got {actual!r}, confirm-subject was {confirm_subject!r}"
            )
        return actual

    def trash_thread(self, thread_id: str, confirm_subject: str) -> dict[str, Any]:
        actual = self._validate_subject(thread_id, confirm_subject)
        try:
            self.service.users().threads().trash(userId="me", id=thread_id).execute()
        except HttpError as e:
            raise _map_http_error(e, op=f"trash thread {thread_id}") from e
        return {"thread_id": thread_id, "subject": actual, "trashed": True}

    def untrash_thread(self, thread_id: str) -> dict[str, Any]:
        try:
            self.service.users().threads().untrash(userId="me", id=thread_id).execute()
        except HttpError as e:
            raise _map_http_error(e, op=f"untrash thread {thread_id}") from e
        return {"thread_id": thread_id, "trashed": False}

    def delete_thread(self, thread_id: str, confirm_subject: str) -> dict[str, Any]:
        actual = self._validate_subject(thread_id, confirm_subject)
        try:
            self.service.users().threads().delete(userId="me", id=thread_id).execute()
        except HttpError as e:
            mapped = _map_http_error(e, op=f"delete thread {thread_id}")
            if getattr(mapped, "hint", None) is None and "insufficientPermissions" in str(e):
                from h2t_ops.core.errors import AuthError
                raise AuthError(
                    str(mapped),
                    hint="Permanent delete requires 'gmail' OAuth scope. "
                         "Re-authorize with full scope: delete the token file and re-run.",
                ) from e
            raise mapped from e
        return {"thread_id": thread_id, "subject": actual, "deleted": True}

    # --- Helpers ---

    def _parse_message(self, message: dict[str, Any]) -> dict[str, Any]:
        # RFC 5322 field names are case-insensitive, and Gmail returns them in the
        # case the sender wrote them: our own drafts arrive as "to" / "subject".
        # First occurrence wins — folding the case made a duplicate spelling able to
        # override the header a mail client shows, and trash --confirm-subject reads
        # its answer from here.
        headers: dict[str, str] = {}
        for h in message["payload"]["headers"]:
            headers.setdefault(h["name"].lower(), h["value"])
        return {
            "id": message["id"],
            "threadId": message["threadId"],
            "labelIds": message.get("labelIds", []),
            "snippet": message.get("snippet", ""),
            "from": headers.get("from", ""),
            "to": headers.get("to", ""),
            "cc": headers.get("cc", ""),
            "bcc": headers.get("bcc", ""),
            "subject": headers.get("subject", ""),
            "date": headers.get("date", ""),
            "message_id": headers.get("message-id", ""),
            "references": headers.get("references", ""),
            "reply_to": headers.get("reply-to", ""),
            "body": self._get_message_body(message["payload"]),
            "attachments": self._collect_attachments(message["payload"]),
        }

    def _get_message_body(self, payload: dict[str, Any]) -> str:
        if "body" in payload and "data" in payload["body"]:
            return self._decode_base64_data(payload["body"]["data"]).decode("utf-8")
        if "parts" in payload:
            for part in payload["parts"]:
                if part["mimeType"] == "text/plain" and "data" in part["body"]:
                    return self._decode_base64_data(part["body"]["data"]).decode("utf-8")
                elif part["mimeType"] == "text/html" and "data" in part["body"]:
                    html = self._decode_base64_data(part["body"]["data"]).decode("utf-8")
                    return self._html_to_text(html)
                elif "parts" in part:
                    body = self._get_message_body(part)
                    if body:
                        return body
        return ""

    def _collect_attachments(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for part in payload.get("parts", []) or []:
            filename = part.get("filename", "") or ""
            body = part.get("body", {}) or {}
            attachment_id = body.get("attachmentId")
            if filename and attachment_id:
                rows.append({
                    "attachmentId": attachment_id,
                    "filename": filename,
                    "mimeType": part.get("mimeType", ""),
                    "size": body.get("size", 0),
                })
            if part.get("parts"):
                rows.extend(self._collect_attachments(part))
        return rows

    def _attachment_name(self, message_id: str, attachment_id: str) -> str:
        """The attachments API gives bytes only: the name is the filename of the part with
        this attachmentId, last segment only; none found → <message>-<attachment[:12]>.bin."""
        msg = self.service.users().messages().get(userId="me", id=message_id, format="full").execute()
        for row in self._collect_attachments(msg.get("payload", {}) or {}):
            if row["attachmentId"] == attachment_id:
                name = downloads.last_segment(row["filename"])
                if name:
                    return name
        return downloads.plain_name(f"{message_id}-{attachment_id[:12]}.bin")

    @staticmethod
    def _decode_base64_data(data: str) -> bytes:
        if not data:
            return b""
        padding = "=" * (-len(data) % 4)
        return base64.urlsafe_b64decode(data + padding)

    def _html_to_text(self, html: str) -> str:
        text = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
        text = re.sub(r"</p>", "\n\n", text, flags=re.IGNORECASE)
        text = re.sub(r"<[^>]+>", "", text)
        import html as html_module
        text = html_module.unescape(text)
        return re.sub(r"\n\s*\n", "\n\n", text).strip()

    def _attach_file(self, message: MIMEMultipart, file_path: str) -> None:
        path = Path(file_path)
        if not path.exists():
            # legacy raised FileNotFoundError; re-typed to UsageError so a bad
            # attachment path is exit-2 (usage). Raised during MIME assembly
            # byte-identically BEFORE base64/send.
            raise UsageError(f"attachment not found: {file_path}")
        with open(path, "rb") as f:
            part = MIMEBase("application", "octet-stream")
            part.set_payload(f.read())
        encoders.encode_base64(part)
        # filename as a parameter: email encodes only it (RFC 2231). Inlined into the
        # value, a non-ASCII name made the whole header an encoded-word and Gmail
        # dropped the attachment (#594).
        part.add_header("Content-Disposition", "attachment", filename=path.name)
        message.attach(part)


# --- Formatting helpers (used by CLI) ---

def format_message_list(messages: list[dict[str, Any]]) -> str:
    if not messages:
        return "No messages found."
    lines = [f"Found {len(messages)} message(s):\n"]
    for i, msg in enumerate(messages, 1):
        is_unread = "UNREAD" in msg.get("labelIds", [])
        mark = "📩 " if is_unread else "   "
        lines += [
            f"{mark}{i}. **{msg['subject']}**",
            f"   From: {msg['from']}",
            f"   Date: {msg['date']}",
            f"   ID: `{msg['id']}`",
            f"   Snippet: {msg['snippet'][:100]}...",
            "",
        ]
    return "\n".join(lines)


def format_message_detail(message: dict[str, Any]) -> str:
    lines = [
        f"# {message['subject']}\n",
        f"**From:** {message['from']}",
        f"**To:** {message['to']}",
        *[f"**{name}:** {message[key]}" for key, name in (("cc", "Cc"), ("bcc", "Bcc"))
          if message.get(key)],
        f"**Date:** {message['date']}",
        f"**Labels:** {', '.join(message.get('labelIds', []))}",
        "\n---\n",
        message["body"],
    ]
    attachments = message.get("attachments", [])
    if attachments:
        lines.extend([
            "\n---\n",
            "**Attachments:**",
        ])
        lines.extend([
            f"- {row['filename']} (ID: `{row['attachmentId']}`)"
            for row in attachments
        ])
    return "\n".join(lines)


def format_thread_list(threads: list[dict[str, Any]]) -> str:
    if not threads:
        return "No threads found."
    lines = [f"Found {len(threads)} thread(s):\n"]
    for i, thread in enumerate(threads, 1):
        messages = thread.get("messages", [])
        latest = messages[-1] if messages else {}
        unread = any("UNREAD" in msg.get("labelIds", []) for msg in messages)
        mark = "📩 " if unread else "   "
        lines += [
            f"{mark}{i}. Thread `{thread['id']}`",
            f"   Messages: {len(messages)}",
            f"   Latest subject: {latest.get('subject', '')}",
            f"   Latest from: {latest.get('from', '')}",
            f"   Latest date: {latest.get('date', '')}",
            "",
        ]
    return "\n".join(lines)


def format_thread_detail(thread: dict[str, Any]) -> str:
    lines = [f"# Thread {thread['id']}", ""]
    for msg in thread.get("messages", []):
        lines.extend([
            f"## {msg.get('subject', '')}",
            f"**From:** {msg.get('from', '')}",
            f"**To:** {msg.get('to', '')}",
            f"**Date:** {msg.get('date', '')}",
            f"**Labels:** {', '.join(msg.get('labelIds', []))}",
            f"**Message ID:** `{msg.get('id', '')}`",
            "",
            msg.get("body", ""),
            "",
        ])
    return "\n".join(lines).strip()

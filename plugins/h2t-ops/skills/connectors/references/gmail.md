# Gmail Connector Reference

## Intent Map

| Intent | Command |
| --- | --- |
| list recent messages | `h2t-ops gmail list --max 10 --json` |
| search mail | `h2t-ops gmail search "from:example@example.com newer_than:7d" --max 10 --json` |
| read message | `h2t-ops gmail read MESSAGE_ID_FROM_SEARCH --json` |
| list labels | `h2t-ops gmail labels --json` |
| create draft | `h2t-ops gmail draft person@example.com "Subject" "Body" --json` |
| send email | `h2t-ops gmail send person@example.com "Subject" "Body" --json` |
| draft with Cc and Bcc (also on `send`, `reply`, `forward`) | `h2t-ops gmail draft person@example.com "Subject" "Body" --cc a@example.com b@example.com --bcc c@example.com --json` |
| send an approved draft as it stands | `h2t-ops gmail draft-send DRAFT_ID --confirm-send --json` |
| modify labels | `h2t-ops gmail label MESSAGE_ID_FROM_SEARCH --add LabelName --json` |

## Safety

- List, search, read, and labels are read-only.
- Draft, send, and label modification require explicit user intent.
- Prefer draft over send when user intent is ambiguous.
- Do not include raw email bodies, addresses, or private snippets in GitHub issues.

## The outward door: checklist, then the owner's click (#756)

`draft`, `reply`, `forward`, `send` and `draft-send` here, and `send`, `send-file` and
`forward-message` in Telegram, are one-way: once the message is out it cannot be taken back.
A PreToolUse hook of h2t-core holds every such call. It runs only after the owner presses
"yes" in a Claude Code prompt that shows the recipient, the risk level and the final text.
A `--confirm-send` flag does not replace that click: the agent sets the flag itself.

1. Run the same command with `--preview`. It sends nothing and prints the recipient, the
   final text (signature included), its `sha256` and the `checklist:` path.
2. At level 2 or 3, write the checklist to that path:

   ```markdown
   ---
   sha256: <the sha256 from --preview>
   to: <the to from --preview>
   ---

   ## понимание
   What the incoming message asks and what the addressee expects now; each point answered or open.

   ## утверждения
   Every claim in the text and its source.
   ```

   Level 3 adds `## судьи`: what the independent judges found and what changed.
3. Run the command without `--preview`. The owner sees the prompt.

The levels and the sections per level come from `~/.h2t/config/outward.yaml`:

```yaml
default_level: 2
checklist:
  2: [понимание, утверждения]
  3: [понимание, утверждения, судьи]
recipients:            # first match wins; * as in a file name
  - match: "*@kanzlei.example"
    level: 3
  - match: me
    level: 1           # a prompt, no checklist
```

Without that file every recipient is level 2 and the prompt says no rules exist for them.

The hook refuses, with the reason: no checklist, a checklist for another text (the text
changed after the check, or the signature was added later), an empty section, a `$(...)` or
`$VAR` in the call (pass the text with `--file`), two outward calls in one command, and any
failure of the hook itself. `draft-send` needs no checklist: it sends the draft as Gmail
holds it, which the owner may have rewritten.

## Commands

```bash
h2t-ops gmail list --max 10 --json
h2t-ops gmail search "subject:invoice newer_than:30d" --max 10 --json
h2t-ops gmail read MESSAGE_ID_FROM_SEARCH --json
h2t-ops gmail draft person@example.com "Follow-up" "Draft body" --json
```

## Auth

Gmail shares one Google login with Calendar and Drive: the OAuth client is
`h2t-ops paths get secret:google.client`, this machine's token is
`h2t-ops paths get secret:google.token` (exit 3: no token on this machine).
`h2t-ops google auth` creates the token. Another program that needs an access token
asks `h2t-ops google token --json` instead of reading the file.

In Claude Code, check readiness through:

```text
/h2t-core:setup connectors-check
```

## Commands Reference (P0)

```bash
# Reply to a thread (draft by default)
h2t-ops gmail reply THREAD_ID --body "My reply" --json
# Reply and actually send (requires both flags)
h2t-ops gmail reply THREAD_ID --body "My reply" --send --confirm-send --json

# Forward a message (draft by default)
h2t-ops gmail forward MESSAGE_ID --to recipient@example.com --json
# Forward and actually send (requires both flags)
h2t-ops gmail forward MESSAGE_ID --to recipient@example.com --send --confirm-send --json

# Create a label
h2t-ops gmail label-create "Project X" --json

# Delete a label (requires exact name match guard)
h2t-ops gmail label-delete LABEL_ID --confirm-name "Project X" --json
```

## Signature

`draft`, `send`, `reply` and `forward` take `--signature <variant>`: the ```` ```text ```` block
under that heading in `~/.h2t/config/about-me/signatures.md` is appended to the body (for
`forward`, before the forwarded message). Name a variant by its letter (`А`) or the full
heading. Gmail does not add the account signature to API drafts, and `sendAs` is never read.
An unknown variant or a missing file fails with `ok: false` and creates nothing (#585).
Choosing the variant for an addressee is the caller's job; no flag means no signature.

```bash
h2t-ops gmail draft person@example.com "Subject" "Body" --signature А --json
```

## Safety (P0 additions)

- `reply` and `forward` always default to draft — real send requires both `--send` AND `--confirm-send`.
- **`--reply-to` names a sent or received message, never a draft.** `gmail read` returns `message_id` for a draft too, so the newest id in a thread is often an unsent draft's; a reply threaded on it does not show in Gmail's conversation view. With `--thread-id`, `draft`/`send` refuse such an id and the hint names the newest real one. Prefer `gmail reply THREAD_ID`, which skips drafts itself (#647).
- **Sending what the owner approved: `draft-send`, never a second `reply --send`.** `h2t-ops gmail draft-send DRAFT_ID --confirm-send` sends that draft through `drafts.send`: the text is the approved text, and Gmail removes the draft, so no approved copy is left to be sent twice. `DRAFT_ID` is the id `draft`/`reply`/`forward` printed, not a message id from `search`. It prints the `to` it went to. Without `--confirm-send` nothing is read or sent (#531).
- `label-delete` requires `--confirm-name` with the exact label name (case-insensitive match).
- **Verify the recipient after every `draft`, `reply`, `forward` and `send`.** Find the created message (`gmail search "in:drafts newer_than:1d" --json` for drafts) and run `h2t-ops gmail read <message_id> --json`; compare `to`, `cc` and `bcc` with the intended people. Do not report the draft as ready until all three match, and show those lines to the user. The outward-door hook takes the risk level over To, Cc and Bcc together: a level-3 address in Cc makes the whole letter level 3 (#720). `reply` and `forward` print the resolved `to` (also in `--json`). `reply` follows Gmail's own Reply: own drafts are skipped; if the newest message is your own, it goes to that message's other recipients, else to the last other sender; a thread of only your own messages fails loud (#498, fixed in 1.6.19). Negative case: 2026-09-28 a reply with delivery questions for an exhibition curator was sent to the owner's own address and went unnoticed for six days.

## Manual E2E Smoke Recipe

> Automated live E2E never sends real messages. All commands default to draft.
> Real send requires both `--send` and `--confirm-send`.
> Run only with `$env:H2T_E2E_CONNECTORS="1"`.

### Draft smoke (safe, no real send)

```python
import subprocess, sys

to_addr = "your-test-address@example.com"

# Step 1: Create a seed draft
result = subprocess.run([sys.executable, "-m", "h2t_ops.cli",
    "gmail", "send", to_addr, "h2t-e2e-connector-api-gmail",
    "--body", "seed", "--draft", "--json"],
    capture_output=True, text=True, check=True)
import json
seed = json.loads(result.stdout)
# Note: draft id is seed["id"], but no thread_id exposed via send draft — use gmail search

# Step 2: Search for the draft to get thread_id
search_result = subprocess.run([sys.executable, "-m", "h2t_ops.cli",
    "gmail", "search", "subject:h2t-e2e-connector-api-gmail", "--max", "1", "--json"],
    capture_output=True, text=True, check=True)
msgs = json.loads(search_result.stdout)
thread_id = msgs[0]["threadId"] if msgs else None

# Step 3: Reply as draft (no real send)
if thread_id:
    result2 = subprocess.run([sys.executable, "-m", "h2t_ops.cli",
        "gmail", "reply", thread_id, "--body", "reply draft", "--json"],
        capture_output=True, text=True, check=True)
    reply = json.loads(result2.stdout)
    assert reply.get("draft") is True

# Cleanup: Delete drafts manually from Gmail Drafts folder.
```

## Common Failures

- Missing OAuth token: run `h2t-ops google auth` once (one browser consent for Gmail, Calendar and Drive).
- Expired token that cannot refresh: `h2t-ops google auth --force`.
- Write command ambiguity: create a draft unless the user explicitly says send.
- Reply addressed to yourself (before 1.6.19): the last message in the thread was your own. Upgrade; on an old install use `gmail draft <address> ...` with the address set explicitly, then verify `to` with `gmail read`.

# MeetGeek Connector Reference

## Intent Map

| Intent | Command |
| --- | --- |
| auth check | `h2t-ops meetgeek auth-check --json` |
| list teams | `h2t-ops meetgeek teams --json` |
| list meetings | `h2t-ops meetgeek list --limit 20 --json` |
| list meetings by date range | `h2t-ops meetgeek list --from 2026-05-01 --to 2026-05-27 --json` |
| get meeting | `h2t-ops meetgeek get MEETING_ID_FROM_LIST --json` |
| transcript | `h2t-ops meetgeek transcript MEETING_ID_FROM_LIST --format md` |
| summary | `h2t-ops meetgeek summary MEETING_ID_FROM_LIST --format md` |
| highlights | `h2t-ops meetgeek highlights MEETING_ID_FROM_LIST --format md` |
| insights | `h2t-ops meetgeek insights MEETING_ID_FROM_LIST --format md` |
| action items | `h2t-ops meetgeek action-items MEETING_ID_FROM_LIST --json` |
| recording URL | `h2t-ops meetgeek download-url MEETING_ID_FROM_LIST --json` |
| submit public URL | `h2t-ops meetgeek submit-url URL_TO_RECORDING --json` |
| upload a local recording | `h2t-ops meetgeek upload --from-file PATH_TO_FILE --json` |

## Safety

- Auth-check, teams, list, get, transcript, summary, highlights, insights, and download-url are provider reads.
- Submit-url writes to MeetGeek and requires explicit user intent.
- Local recordings go through connector verbs (`upload`, `sync`, `convert`, `drive-audit`, `staging-purge`); there is no separate skill for them.
- `list` returns one page: `--limit` is the page size, `--cursor` takes the next one, and a date range needs both `--from` and `--to`. The retired script walked every page and capped the total.
- `transcript`/`summary`/`highlights`/`insights --format md` fetch the meeting's metadata for the frontmatter, which carries `provider_url`.
- A public Drive link is a step in the flow, not a resting state: see Retention below.
- Do not include transcript bodies in GitHub issues.

## Commands

```bash
h2t-ops meetgeek auth-check --json
h2t-ops meetgeek list --limit 20 --json
h2t-ops meetgeek get MEETING_ID_FROM_LIST --json
h2t-ops meetgeek transcript MEETING_ID_FROM_LIST --format md
```

## Auth

MeetGeek expects `MEETGEEK_API_KEY` from the environment or from the file
`h2t-ops paths get secret:meetgeek` prints.

In Claude Code, check readiness through:

```text
/h2t-core:setup connectors-check
```

## Local File Upload Flow

MeetGeek API accepts only public URLs, not local files. For a local `.webm` / `.mp4`
recording, run one command. It converts the file, uploads it to Drive, makes it readable
by link, submits that link to MeetGeek, and records the result in its upload journal.

1. Show the plan first; nothing is converted or uploaded:
   ```bash
   h2t-ops meetgeek upload --from-file PATH_TO_FILE --dry-run --json
   ```
2. Upload. `--from-file` also takes a glob; files already submitted are skipped:
   ```bash
   h2t-ops meetgeek upload --from-file PATH_TO_FILE --json
   ```
3. Fetch the transcript once MeetGeek has processed it (check with `h2t-ops meetgeek list`):
   ```bash
   h2t-ops meetgeek transcript MEETING_ID --format md
   ```
4. **Required: close the public link.** The upload leaves the Drive file readable by anyone
   with the link, so MeetGeek can fetch it. The batch's own cleanup closes links only on
   uploads older than 24 hours, so this upload stays public until you close it. Once
   24 hours have passed since the upload, revoke:
   ```bash
   h2t-ops meetgeek drive-audit --revoke --min-age-hours 24 --json
   ```
   Then check:
   ```bash
   h2t-ops meetgeek drive-audit --json
   ```
   The `public` list of this read holds every journalled upload that is still public. It
   must be empty, except for uploads younger than 24 hours. Show any other id to the user:
   that file is still public. The read's own `errors` list must be empty too: an id there
   is a file whose sharing could not be read, so it is not in `public` and still not
   verified as closed. Report it as "not verified", never as closed. In the revoke run, an
   id in `skipped_recent` was younger than 24 hours, and an id in `errors` was not revoked.

Do not build the Drive link and submit it by hand: the command picks the download URL
MeetGeek can fetch, and the journal is what `drive-audit` reads.

**Do NOT** route local recording files to a separate transcription pipeline: meeting recordings go through MeetGeek.

## Retention (the recovery verbs)

The recovery pipeline (`h2t-ops meetgeek upload`, `sync`, `convert` — once a plugin script,
now verbs of the connector) sweeps after itself: every `upload --from-file` batch revokes
public ACLs and deletes staged media older than 24 hours, then reports what it did under
`housekeeping` in its JSON. Both sweeps are also available on their own:

```bash
h2t-ops meetgeek drive-audit --revoke --min-age-hours 24 --json
h2t-ops meetgeek staging-purge --dry-run --json
```

The grace period is not a preference. `submit-url` returns when MeetGeek accepts the URL,
not when it has fetched the file, so anything retired on the strength of Stage 3 returning
success can be pulled out from under the download. `staging-purge` deletes a converted file
only when the recording is `submitted`, its source recording still exists locally, and the
Drive copy is still there — each gate is a way the deletion would otherwise be the loss of
the last copy.

## Common Failures

- Listed meeting returns 404 from singular metadata endpoint: use current connector version with list fallback.
- Transcript missing for a fresh meeting: wait for MeetGeek processing.
- Local recording upload request: `h2t-ops meetgeek upload --from-file PATH_TO_FILE --json` (see Local File Upload Flow).

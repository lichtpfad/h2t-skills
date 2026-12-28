# Drive Connector Reference

## Intent Map

| Intent | Command |
| --- | --- |
| list files | `h2t-ops drive list --max 20 --json` |
| search files | `h2t-ops drive search "presentation" --max 20 --json` |
| list folders | `h2t-ops drive folders --json` |
| download file | `h2t-ops drive download FILE_ID_FROM_SEARCH --dest ./downloads --json` |
| list folder contents by URL | extract folder ID and run `h2t-ops drive list FOLDER_ID --json` |
| export Google Doc | `h2t-ops drive export FILE_ID_FROM_SEARCH --format md --dest ./export.md --json` |
| upload one file | `h2t-ops drive upload ./presentation.html --folder "Uploads" --no-convert --json` |
| markdown to a new Google Doc | `h2t-ops drive upload ./brief.md --parent-id DRIVE_FOLDER_ID --title "Interview Guide" --json` |
| read Sheet cell range | `h2t-ops drive sheets read SHEET_ID --range "Sheet1!A1:H20" --json` |
| update Sheet cell (in place, keeps formatting) | `h2t-ops drive sheets update SHEET_ID --range "Sheet1!B12" --value "text" --json` |
| update Sheet range from JSON 2D array | `h2t-ops drive sheets update SHEET_ID --range "Sheet1!B12:H12" --values-file cells.json --json` |
| write a formula / parse numbers | `h2t-ops drive sheets update SHEET_ID --range "Sheet1!H2" --value "=SUM(E5:E14)" --input-mode user-entered --json` |
| upload folder | `h2t-ops drive upload-folder ./deploy --parent-id DRIVE_FOLDER_ID --dry-run --json` |
| list tabs in a Google Doc | `h2t-ops drive docs-tab list DOC_ID --json` |
| add a new tab to a Google Doc | `h2t-ops drive docs-tab add DOC_ID "Tab Title" --json` |
| write markdown content to a tab | `h2t-ops drive docs-tab write DOC_ID TAB_ID --content-file notes.md --json` |
| read text from a tab | `h2t-ops drive docs-tab read DOC_ID TAB_ID --json` |
| overwrite tab content (clear first) | `h2t-ops drive docs-tab write DOC_ID TAB_ID --content-file notes.md --clear-first --json` |
| get file metadata by id | `h2t-ops drive get-file FILE_ID --json` |
| trash a file (recoverable) | `h2t-ops drive trash FILE_ID --confirm-name "exact name" --json` |
| permanently delete a file | `h2t-ops drive delete FILE_ID --confirm-name "exact name" --confirm-permanent --json` |
| create a new Google Doc | `h2t-ops drive docs create "Title" --json` |
| upload file and update if exists | `h2t-ops drive upload ./note.md --folder "Folder" --update-existing --json` |
| check who can reach a file | `h2t-ops drive share FILE_ID --get-link --json` |
| open link access (public) | `h2t-ops drive share FILE_ID --anyone --confirm-public --json` |
| close link access again | `h2t-ops drive share FILE_ID --revoke-anyone --json` |

## Safety

- List, search, folders, download, export, get-file, and docs-tab read are read-only.
- Upload and upload-folder write to Drive and require explicit user intent.
- `docs-tab write` inserts content at the start of an existing tab — use `--clear-first` to replace content instead of appending.
- `docs-tab write` turns a GFM table (header row, then a `|---|---|` separator) into a real Docs table with a bold header. Markup inside cells is dropped to plain text; column alignment and escaped `\|` are not supported. Docs adds an empty paragraph before each table.
- `trash` is recoverable from Drive Trash. `delete` is **permanent and irreversible** — requires `--confirm-permanent`.
- Both `trash` and `delete` require `--confirm-name` matching the exact file name (case-insensitive) as a safety guard.
- Run `upload-folder --dry-run --json` before a real recursive upload.
- `share --anyone` makes the file readable by anyone holding the URL and does not expire. Pair every grant with `share --revoke-anyone` once the fetch it was for is done — 26 recordings shared for a one-off upload stayed public for 108 days (#386).
- Do not write ad-hoc Google Drive API scripts when a command is missing; use `issue-policy.md`.

## Commands

```bash
h2t-ops drive search "lecture" --max 20 --json
h2t-ops drive list <folder_id_from_url> --json
h2t-ops drive export FILE_ID_FROM_SEARCH --format md --dest ./lecture.md --json
h2t-ops drive export FILE_ID_FROM_SEARCH --format text --dest ./lecture.txt --json
h2t-ops drive upload-folder ./deploy --parent-id DRIVE_FOLDER_ID --dry-run --json
h2t-ops drive upload-folder ./deploy --parent-id DRIVE_FOLDER_ID --update-existing --json

# Single-file upload with update-existing
h2t-ops drive upload ./note.md --folder "Target" --update-existing --json

# Get file metadata
h2t-ops drive get-file FILE_ID --json

# Create a new Google Doc
h2t-ops drive docs create "My Report" --json
h2t-ops drive docs create "My Report" --folder-id FOLDER_ID --json

# Trash/delete (destructive: see Safety above)
h2t-ops drive trash FILE_ID --confirm-name "exact-file-name.txt" --json
h2t-ops drive delete FILE_ID --confirm-name "exact-file-name.txt" --confirm-permanent --json

# Google Docs tabs
h2t-ops drive docs-tab list DOC_ID --json
h2t-ops drive docs-tab add DOC_ID "Meeting Notes" --json   # → returns tab_id
h2t-ops drive docs-tab read DOC_ID TAB_ID --json
h2t-ops drive docs-tab write DOC_ID TAB_ID --content-file ./notes.md --json
h2t-ops drive docs-tab write DOC_ID TAB_ID --content-file ./notes.md --clear-first --json
```

## URL helpers

- Folder link pattern:
  `https://drive.google.com/drive/folders/<FOLDER_ID>` -> folder id is the part after `/folders/`.
- File link pattern:
  `https://drive.google.com/file/d/<FILE_ID>/...` -> file id is the part after `/d/`.
- Google Doc link pattern:
  `https://docs.google.com/document/d/<DOC_ID>/...` -> export with `h2t-ops drive export <DOC_ID> --format text --json`.
- Google Sheet link pattern:
  `https://docs.google.com/spreadsheets/d/<SHEET_ID>/...` -> export with `h2t-ops drive export <SHEET_ID> --format csv --json` or `--format xlsx`.
- Google Slides link pattern:
  `https://docs.google.com/presentation/d/<SLIDES_ID>/...` -> export with `h2t-ops drive export <SLIDES_ID> --format pdf --json` or `--format pptx`.

For folder links, there is no dedicated “download folder” command; enumerate entries via `list`, then download each file id with `download`.

## Auth

Drive uses the same Google OAuth token family as Gmail and Calendar.

In Claude Code, check readiness through:

```text
/h2t-core:setup connectors-check
```

## Common Failures

- `--format txt` is accepted as an alias for `--format text`; `--format markdown` is accepted as an alias for `--format md`.
- Binary export formats (`pdf`, `docx`, `xlsx`, `pptx`) write raw bytes to `--dest`; they cannot be used with `--print`.
- Markdown → Google Doc: `upload ./brief.md` converts natively via Drive (`.md`/`.docx`/`.html` are in the convert map) — no pandoc dependency. Use `--title` to name the resulting doc; without it the filename stem is used.
- Editing a Sheet: use `sheets update` (in-place `values.update`) — it preserves formatting/merges/frozen rows. Do NOT `upload --update-existing` a CSV/XLSX to edit cells; that replaces the whole file and wipes formatting. `--value` writes one cell; `--values-file` takes a JSON 2D array for a range.
- `sheets update` defaults to `--input-mode raw`: `"=1+1"` is stored as text, and `"15900"` as a string that `SUM` ignores, with the total silently showing 0. Pass `--input-mode user-entered` for formulas and numbers given as strings.
- Sheets requires the Google Sheets API enabled in the OAuth client's GCP project (the `drive` scope is sufficient — no re-auth). If disabled: `SERVICE_DISABLED` error with an activation URL.
- Markdown export works without optional `html2text`; when `html2text` is not installed, h2t-ops uses a smaller stdlib HTML-to-Markdown fallback.
- Ambiguous folder name: use `upload-folder --parent-id` or inspect folders first.
- `upload-folder <dir>` uploads the **contents** of `<dir>` into `--parent-id`; it does not
  create a folder named after `<dir>`. To create a subfolder, pass a wrapper directory that
  contains it: `upload-folder ./wrap --parent-id X` where `./wrap/Target/` holds the files.
- Existing same-name file: default is skip; use `--update-existing` only when replacement is intended.
- Cloud HTML deployment: preserve relative paths with `upload-folder`, not single-file upload.
- `delete` without `--confirm-permanent` raises UsageError — this is intentional.
- `trash`/`delete` name mismatch (case-insensitive): command checks actual Drive file name before executing.

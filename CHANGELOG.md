# Changelog

One CHANGELOG for the whole pack from 4.0.0 on. The per-plugin files
(`plugins/*/CHANGELOG.md`) are the history up to 3.x; their `Unreleased` entries ship in
4.0.0.

## Unreleased

- `h2t-ops version --expect`: when the skill is older than the installed CLI, the hint says to
  reload the plugins (`/reload-plugins`, else restart Claude Code) instead of `h2t-setup sync`.
  A window opened before an update keeps the old skills; the install itself is current.

## 4.2.0

### Guards on outward and unpushed work

- `outward-door` (PreToolUse, h2t-core): a one-way command, `gmail draft|reply|forward|send|draft-send`
  and `telegram send|send-file|forward-message`, runs only after a preview built by the
  connector, a risk level from `~/.h2t/config/outward.yaml` (level 2 when the file is absent),
  a checklist for this exact text at levels 2 and 3 (matched by sha256), and the owner's yes in
  the permission prompt. `--preview` on those commands sends nothing (refs #756).
- `push-reminder` (Stop, h2t-core, opt-in with `guards: [push]` in `user.yaml`): at the end of a
  turn it names the branches whose commits from this session no remote holds, once per state.
  Branches whose tip predates the session's first commit are not counted, so branches left
  behind by squash merges stay out of it (#762).
- `commit-guard` (PreToolUse, opt-in with `guards: [commit]`): blocks an agent commit on the
  default branch of a repository with `origin`; `~/.h2t/config/commit-guard.yaml` allows a repo
  (#723). Off by default: agents commit to main as normal practice in many repos.

### Gmail

- `--cc` and `--bcc` on `gmail draft|send|reply|forward`; `gmail read` returns them. The outward
  door takes the highest risk level over To, Cc and Bcc and lists every recipient (#720).

### Skills call the commands that exist

- `h2t-creative profiles [--json]`, `profile-dir <name>` and `validate <name>`: one profile
  resolver (user folder, then the 3.x folder, then shipped) used by `assemble` and by the deck,
  landing, style-create and style-validate skills. `validate` checks the profile files the
  skill used to describe in prose; the text colour may be `--color-fg` or `--color-text`
  (#614, #615).
- `h2t-scaffold-project github --milestones "M1,M2"` creates milestones through the GitHub API
  (the skill looped `gh milestone create`, which does not exist); labels are synced on the full
  `owner/name` slug (#611).
- `h2t-docs-lint doctor --record` and `--since-last` keep the run history in
  `.h2t/lint-state.jsonl` and report new and fixed findings; `delta.complete` is false when
  finding ids collide or a dimension was capped, and the skill then says "comparison
  incomplete" instead of PASS (#613).
- `h2t-ops sessions overview [--json]`: the dev-overview dashboard in one command. Repositories
  from domains.yaml, else the repositories sessions ran in, else `gh repo list`; a failed
  listing is reported in `summary.discovery_error` (#612).
- MeetGeek: the local-file flow is `h2t-ops meetgeek upload --from-file`, followed after 24 hours
  by `drive-audit --revoke` and a read-back (#619).
- pre-merge-check scans secrets with gitleaks over `FETCH_HEAD..HEAD` of the default branch; a
  missing tool, base or fetch reports NOT CHECKED, never a pass (#630).
- snap installs the release binaries of `lichtpfad/h2t-snap` (latest), and ten more skill texts
  point at real commands and paths (#623).

### Fixes

- The SessionStart index names `~/.h2t/secrets/` (#749); the external install guide describes
  the 4.x bootstrap (#748); `connectors-check` reports a non-UTF-8 secrets file per row instead
  of failing the run (#713).
- CI: `issue-fields` warns instead of failing; `closed-without-trace` accepts a resolution
  comment on a `type:decision` issue and an issue closed by a merged PR or commit in another
  repository (#752).

### Creative

- `h2t-creative check --page dist/index.html --out qa`: opens every slide in Chrome and checks
  what was drawn. Fonts: the font that drew each text over CDP, Hebrew named apart, including
  text in iframes; a system font on a page with its own fonts fails. Consistency: one style
  for the title and the header tag across slides, the title in one place, no text style on
  one slide only. Screenshots per slide, and with `--baseline` the slides that changed.
  Playwright comes with the new extra `creative-qa`. The deck skill runs it as Step 3c. Each
  check caught a defect on the MiDRASH deck (14.12.2026) that the eye and the CSS missed.

## 4.1.3

### Dropbox

- `dropbox upload` sends a file over 150 MB in 32 MB parts through an upload session,
  still without overwriting. Every upload request is resent after a connection reset or a
  429, at most 4 times. Progress goes to stderr; a name Dropbox refuses (`desktop.ini`) is
  reported as skipped, not failed (#740).
- `dropbox delete <path> [<path> ...] --confirm-delete [--dry-run]` removes files and
  folders through `files/delete_v2`, so Dropbox keeps them in its deleted files, where they
  can be restored. It shows the plan first; `--dry-run` stops there. A path already gone is
  `already gone`, not a failure (#742).

## 4.1.2

### Social

- `run insights` JSON output v1 (`schema_version` `h2t_social_insights/v1`), no report files (#689).
- Threads insights in `run insights` (#674).
- Facebook Page insights in `run insights`: reach and engagement per day, refused metrics listed in `unavailable` (#675).
- `accounts discover` table output (#679).
- `run insights --store`: mirror the run into SQLite (#694).
- `schedule add|remove`: daily insights run in Windows Task Scheduler (#677).
- `tokens refresh`: Threads long-lived token refresh (#676).
- `setup connectors-check`: the social row shows which layer each secret is read from (#678).
- `run insights`: Instagram online followers per day for the last 29 days, in `online_followers_by_date`; it replaces `online_followers_hour_as_reported`, which averaged the 24 hours Meta returns without a date range (#737).
- `run insights`: a Facebook Page `date` is now the day the value covers. It was the day after: Meta's `end_time` closes the day. Runs stored before this keep the old dates (#737).

### Dropbox

- `dropbox list --link <url>` and `dropbox meta --link <url>` read a shared folder link,
  read-only (#729).
- A Windows drive-letter path (`C:/...`) is refused with the Git Bash fix in the hint:
  Git Bash rewrites a `/path` argument into one (#725).

### Telegram

- A session database another h2t-ops command holds open is reported as `SESSION_LOCKED`
  (exit 1, retry later), no longer as an incompatible session that needs a new login (#688).

### Machine name

- `h2t-ops setup setup` pins the machine name in `state/machine-name`, so a process Claude Code
  did not start (a scheduled task, another terminal) records sessions under the same
  machine. `H2T_MACHINE_NAME` still wins (#606).

### Hooks

- The plan closer acts only on the repository a `gh pr merge` targeted: `--repo`/`-R`,
  `GH_REPO` or a leading `cd` are honoured, and a merge in another repository no longer
  marks this one's plans done (#662).

### Setup

- On Windows, `dev-sync` run from the installed tool stops with `relaunch_required`; its hint
  is now `uv run --directory <checkout> h2t-setup dev-sync`, which reaches the commit. The
  old hint reinstalled the CLI and left the version check red (#663).

### CI

- The test workflow is named `tests` (was `h2t-evals gate`); the dormant `h2t-evals
  validate-repo` job is gone (#735).

## 4.1.1

### Security

- Eight pinned dependencies upgraded past their known vulnerabilities (#668): pillow 13.0.0,
  cryptography 50.0.2, oauthlib 4.0.1, pyasn1 0.6.5, urllib3 2.8.0, anyio 4.16.0, certifi
  2026.10.23, httplib2 0.32.1. `pip-audit` on the release `constraints.txt` reports none.

### Social (first part)

- `h2t-ops social`: a read-only connector for Instagram and Threads (#667). `accounts
  discover|list`, `check`, `run insights` and `journal`; every run is recorded in an
  append-only journal with its raw API bodies. Reference: `references/social.md`.
- Secret key names come from config: defaults in the package's `social/defaults.yaml`,
  overridable with a `secrets:` block in `accounts.yaml`.
- `run insights` needs the `timezone` setting.
- Not built yet: Facebook Page insights, account-level insights, audience, stories,
  comments in the insights run, writes to a network, Threads token refresh. Instagram
  `online_followers` comes back empty from Meta.

## 4.1.0

The pack no longer carries its author's values: everything that was one person's setup is
now a setting you give it (#581). Run `h2t-ops setup doctor` after updating: see
"Before you update" below.

### Before you update

- **Values that were built in are now settings.** Each key resolves environment variable →
  `~/.h2t/config/user.yaml` → a neutral default (empty or off), and `h2t-ops settings
  list|get` shows where each value came from. New variables: `H2T_PATH_LAKE`,
  `H2T_PATH_INBOX`, `H2T_PATH_KB`, `H2T_GITHUB_OWNER`, `H2T_NOTION_TASKS_DB`. An empty
  string counts as unset.
- **`h2t-ops setup doctor` lists what to set** under `settings_gaps`, each with its
  evidence and a `user.yaml` snippet: `gap` (you had it before: set it), `info` (decide),
  `manual` (doctor cannot see it). Run it before installing this release, from the release
  wheel or a checkout, and clear every `gap`.
- What used to be assumed and now has to be said:
  - `language` (the session language);
  - `github.owner` (labels and repositories default to no organisation);
  - `guards`: grade-guard, plain-guard and structure-guard run only when listed;
  - `sessions.summaries`: the daily pass summarises sessions with a model, which costs money
    and sends transcript text out, only when this is `true` (nested under `sessions:`);
  - `context.strategy` and `context.by_domain` (which `about-me/` files a session gathers);
  - `domain_patterns` (path → domain for repositories not yet registered); none ship;
  - `notion.tasks_database_id` and `notion.tasks_schema` for the daily brief.
- `~/.dor` is read only until a machine has migrated.

### Daily brief

- **Tasks ranked by what a date means** (#507): `h2t-ops notion brief-tasks` puts each open
  task in one section: the day's plan, the plan not done, external deadlines, checks due,
  dates without a reason, the rest. A date nobody gave a reason for never reaches HIGH.
  Property names come from `notion.tasks_schema`; nothing is assumed.
- **Yesterday's "Tomorrow"** from the evening journal is offered as today's plan when the
  plan is empty, and written only after you say yes (#597).
- **The task's area comes from your tasks database** (#650): set `notion.tasks_schema.area`
  to the select column, and each task's `domain` is that column's value. Without it, the
  `daily_brief.domains` keyword groups are used, and a keyword now matches only as a whole
  word ("PR" no longer matches inside "Prüfungsbericht").
- The fallback ranking on the author's old schema (`Status`, `Priority`, `Due`) is gone.

### Gmail

- `--signature <variant>` on `draft`, `send`, `reply` and `forward` appends the block under
  that heading in `about-me/signatures.md` (#585).
- `gmail draft-send DRAFT_ID --confirm-send` sends an approved draft as it stands and prints
  its `to` (#531).
- Attachments with non-ASCII file names arrive as attachments (#594).
- `draft` and `send` with `--thread-id` refuse a `--reply-to` that names an unsent draft;
  the hint names the newest real message (#647). A reply threaded on a draft did not show
  in Gmail's conversation view.

### Notion, Drive, Telegram, Google

- `notion update-block` changes one block's text in place; `notion delete-blocks` removes
  blocks or a heading's section. Both are a dry run without `--yes` (#603, #587).
- `drive docs-tab read` returns tables as GFM instead of dropping them (#598).
- `telegram send-file` and `forward-message` resolve a numeric user id as `send` does. An
  id cached as more than one peer is refused (`PEER_AMBIGUOUS`) rather than guessed, and an
  unresolvable peer is `PEER_UNRESOLVED`, no longer a session error telling you to log in
  again (#646).
- `h2t-ops google token --json` hands out a fresh access token for other tools (#584).
- `contracts/pos-interop.json` 1.0.0 records the interfaces the pack shares with POS, and a
  test holds them (#582).

### Sessions

- **Session pulse** (#566): every session with a user message is recorded, listed and
  resumable; an empty one never reaches the synced records.

### h2t-creative

- `h2t-creative verify` checks that a deck built from approved text keeps it word for word
  and on the right slide (#600).
- Deck block roles and one deck frame every profile renders (#601).
- `h2t-creative recipe` turns deck markdown into a recipe (#602).

### Setup and docs-lint

- `h2t-setup sync` reads uv's receipt, not `install.json`, for the editable stop (#579).
- docs-lint: `template_dirs_exclude` lets a repository drop a template directory; the check
  stops requiring it and `fix` stops recreating it (#645). Extra `docs/` directories are
  declared per repository as `extra_doc_dirs` in its own docs-lint config, and doctor's
  hint now says so (#656).

### Release

- A tag publishes only when CI is green on its commit, the installed wheel runs in an empty
  HOME without a traceback, and the POS contract holds against the wheel. The notes of
  every release record the tag, its commit and the wheel's sha256 (#583).

## 4.0.0

The pack is rebuilt around one package (#541), and its data moves to one root, `~/.h2t`
(#548): see "One storage root" below.

### One version, one install

- **One version for the whole pack.** The CLI (the distribution `h2t-ops`, package
  `h2t_ops`) and all five plugins carry the same version, 4.0.0. A plugin and the CLI it calls can no longer drift apart unnoticed.
- **The install is one command:** `uvx --isolated --python 3.12.11 --managed-python -c
  "<constraints>" --from "h2t-ops @ <wheel>" h2t-setup sync`, with the release's own wheel
  and constraints. The exact line for this release is in the README and in the Release
  notes. It needs only uv, and no clone.
- **`h2t-setup sync`** brings a machine to the release `main` points at: the CLI as a
  `uv tool` (verified by running it), and in Claude Code the `lichtpfad` marketplace with
  `h2t-core` and `h2t-ops` at the same version. Each step is skipped when it already
  matches, so running it again is the repair. It keeps the last two versions of each plugin
  in the cache and snapshots what it changes under `~/.h2t/run/rollback/`.
- **`h2t-setup update`** is `sync` that first shows "installed → target" and this
  CHANGELOG and asks. It asks only in a terminal; without one it refuses with
  `reason: confirmation_required`, and `sync` is the form for an agent.
- **`h2t-setup dev-sync`** installs the CLI editable from a checkout. On an editable install
  `sync` and `update` stop with `reason: editable` and change nothing.
- **A marketplace pinned to a ref** is not re-pinned by `sync`: re-pinning means
  `marketplace remove`, which uninstalls the plugins. `sync` shows the commands; `update`
  asks and runs them, restoring scope and the disabled state.
- **Codex:** skills and the CLI are supported; `sync` installs no Codex plugins and prints
  the `codex plugin add` commands instead.
- **From 3.x:** run the bootstrap once. `/plugin marketplace update` alone brings the
  plugins and leaves the CLI behind; the first session after it says so and names the
  bootstrap.

### Plugins carry text only

- Every Python script left the plugins. Skills, references, agents and `hooks/hooks.json`
  stay; the code lives in the `h2t_ops` package and is reached through `h2t-*` commands
  (19 of them, among them `h2t-setup`, `h2t-hook`, `h2t-docs-lint`, `h2t-drawio`,
  `h2t-creative`, `h2t-runbook`).
- Every h2t skill starts with `h2t-ops version --expect 4.0.0 --json` and stops with the
  remedy when the CLI is missing, at another version, or not on PATH.

### Hooks

- **The hook wrapper.** Every hook runs through the plugin's `hooks/run`, a bash wrapper
  that compares two version strings and calls `h2t-hook <name>` from the installed CLI.
  When the CLI is missing or at another version, hooks stay quiet and the first
  `SessionStart` of a session says so once, naming the bootstrap. On Windows the hooks need
  Git Bash.
- **post-git-commit-docs-lint now really runs docs-lint** after a commit that touches docs
  in a project made by `scaffold-project`, for up to 8 s (`H2T_LINT_HOOK_TIMEOUT`). In 3.x
  it could not find its script on a user's machine and was effectively a no-op, so expect
  its findings where there were none before.
- **grade-guard and plain-guard are silent on `Stop`.** They print nothing and log every
  verdict to `~/.h2t/logs/grade-guard.jsonl` and `~/.h2t/logs/plain-guard.jsonl`.
- **Failing hooks are logged.** Every failing hook, including one whose JSON input does not
  parse, is logged to `~/.h2t/logs/hooks.jsonl` instead of vanishing. Only a failure during
  `SessionStart` is also reported in the session; on every other event h2t hooks print
  nothing.

### Creative profiles

- Profiles you create with `style-create` now live in `~/.h2t/data/creative/profiles/`
  (`h2t-creative profiles-dir`), outside every install, so an update cannot wipe them.
  `assemble` looks there first, then among the shipped profiles.
- Profiles created under 3.x sit inside the plugin cache and are **not moved**; the cache
  cleanup of a later `sync` deletes old versions. Copy them before that:

  ```bash
  ls ~/.claude/plugins/cache/lichtpfad/h2t-creative/*/profiles/
  mkdir -p "$(h2t-creative profiles-dir)"
  cp -R ~/.claude/plugins/cache/lichtpfad/h2t-creative/<3.x version>/profiles/<your profile> "$(h2t-creative profiles-dir)"/
  ```

  The shipped profiles (`h2t-default`, `h2t-editorial`, `h2t-graphs`, `h2t-mono`,
  `h2t-pfad`, `h2t-terminal`) need no copy.

### One storage root (#548)

- **Everything lives under `~/.h2t`**, one directory per class: `config/`, `secrets/shared/`,
  `secrets/local/`, `records/`, `data/`, `state/`, `logs/`, plus `run/` and `layout.json`.
  The README section "Where Your Data Lives" has the tree and says which classes may be
  synced. Places outside the root — `lake`, `inbox`, `kb` — are declared in
  `config/paths.yaml` (`h2t-ops paths set <place> <path>`); the vault comes from
  `H2T_PATH_VAULT`. Skills ask `h2t-ops paths get <id>` instead of spelling a path, and
  `h2t-ops paths list` shows every place and why it is where it is.
- **Migration: `h2t-setup layout migrate`**, run by `h2t-setup sync` after the CLI is
  installed. It copies into the new layout: the 3.x `.env` keys and the Notion token
  (`secrets/shared/<provider>.env`); the Google OAuth client (`secrets/shared`) and this
  machine's Google token (`secrets/local`); Telegram's `api_id`/`api_hash`
  (`secrets/shared/telegram.env`), its session and login state (`secrets/local`) and the
  dialogs marker (`state/telegram`); this machine's sessions, activity and evals
  (`records/`, the evals spool to `state/`); the Granola and MeetGeek cursors; the DOR
  registry (`records/imports`); research and creative profiles (`data/`); and the
  `config/*.yaml.bak*` copies (`state/backups`). Byte copies are checked by hash, converted
  files by rule, secrets by the set of key/value hashes. The
  old files stay, are read as a fallback through 4.0.x and get a `MOVED-TO.txt`. Where
  sources disagree on a key, the senior value wins — a file already at the new address
  first; for `H2T_EVALS_*` too, ahead of `~/.dor/secrets.env` — and the other is kept as
  `<file>.from-<source>` (`<file>-2.from-<source>` on a repeat); `h2t-ops doctor` lists
  them. `paths.yaml` is written only when there is a place to declare. When the machine
  cannot be named, the migration stops and asks for `--machine <name>`.
- **Rollback: `h2t-setup layout rollback --sync-paused`**, after pausing the sync of
  `records/` and `secrets/shared/`. It removes only the files the migration created and
  nobody changed since, restores what it added to, and lists the rest. If the migration's
  check fails because an old file changed while it ran, roll back and migrate again.
- **`h2t-ops doctor` checks the layout:** secrets tracked in git, `secrets/local` inside a
  synced folder, sync conflict copies, leftover temp files, the index schema, places that
  are declared but missing, and entries in `~/.h2t` that are not places of the package
  (`.DS_Store` and h2t-transcription's `graphs/` are known). On macOS and Linux it reports a
  directory under `secrets/` that is not 0700 and a file that is not 0600, except in
  `secrets/shared/`: a sync tool sets the modes there, and a Windows peer sends 0644 with
  every edit. It never prints a value.
- **Downloads with no path go to the `inbox` place** (or `~/.h2t/data/inbox` while it is not
  set) under a free name, and say where they went. `drive download` without `--dest` no
  longer writes into the current directory.
- **`latest.json` is no longer written.** A session record is
  `records/sessions/<machine>/<project>/<session_id>.md` with frontmatter, and "the last
  session of this project" is a query to `state/index.sqlite`, across every machine.
- **Google:** the package's token file holds no access token; each command gets one from the
  refresh token in memory. The token is per machine, in `secrets/local/google.token.json`
  (`h2t-ops paths get secret:google.token`): each machine logs in itself, and the file is
  not synced. A token without a `refresh_token` never wins a migration. The file is written
  only at login and when Google issues a new refresh token. At those two moments, through
  4.0.x, the full credentials — `token` and `expiry` of that moment included — are also
  written into this machine's 3.x `tokens.json` while that file exists, for readers such as
  POS; the access token there goes stale after an hour and is not refreshed on disk.
- **`config/user.yaml`** is yours; the package only reads it: `timezone`,
  `notion.tasks_database_id`, `domain_patterns`. The calendar zone is `--tz`, then
  `H2T_CALENDAR_TZ`, then `timezone`, then the system zone (UTC on Windows). `notion search`
  and `find-project-tasks` without a database id use `notion.tasks_database_id`, and exit 2
  when it is not set.
- **A Granola manifest under a `--to` other than `<lake>/granola` is not moved.** The next
  `granola sync` without `--to` starts a new manifest in `<lake>/granola`; pass the old `--to`
  to keep using the old one.

**The 3.x path variables are no longer read.** `h2t-ops doctor` names any still set.

| variable | what to do |
|---|---|
| `H2T_LAKE_ROOT` | when there is no `paths.yaml` yet, the migration creates it with this value as `lake`; when the file already exists it is left alone, so declare the lake yourself: `h2t-ops paths set lake <path>`. Then remove the variable |
| `H2T_SECRETS_FILE` | nothing: the migration reads its file once as one more secrets source; then remove it |
| `H2T_EVALS_SPOOL` | nothing: the migration copies that spool into `state/evals-spool.sqlite`; then remove it |
| `H2T_CONFIG_ROOT`, `H2T_SESSION_ROOT`, `H2T_ACTIVITY_SPOOL`, `H2T_EVALS_ROOT` | the migration copies only from the 3.x default; set to another existing place, it stops and names the variable. Move what it names to the default (`~/.h2t/config`, `~/.h2t/sessions`, `~/.h2t/activity/spool.jsonl`, `~/.h2t/evals`), remove the variable, migrate. To move the whole root, use `H2T_PATH_ROOT` |

Two path variables replace them: `H2T_PATH_ROOT` moves the whole `~/.h2t` except `run/`;
`H2T_PATH_VAULT` (default `~/.dor/vault`) is the vault's address, shared with POS — set it
in POS's environment too if the vault moves. `H2T_KB_ROOT` stays: `llm-kb-engine` reads it.

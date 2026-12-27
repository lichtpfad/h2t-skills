---
name: style-validate
description: "Validates a h2t-creative profile directory for completeness. Checks DESIGN.md required sections, tokens.css required variables, all 5 components exist with manifest.yaml, fx/ exports contract if present. Triggers: 'validate profile', 'check style', 'style-validate', 'h2t-creative:style-validate'"
compatibility: "Claude Code"
metadata:
  author: lichtpfad
  version: 1.0.1
---

# h2t-creative: style-validate

Validate a profile directory for completeness before use.

<!-- version-check:begin -->
## Version check

Run this before any other command of this skill:

```bash
h2t-ops version --expect 4.1.3 --json
```

Act on the result, in this order:

1. JSON with `"ok": true` — continue.
2. JSON with `"ok": false` — show the user `error.hint` as it is and stop this skill until
   it is resolved. Do not run anything the hint names unless the user asks you to: on
   `reason: path` it is a command for the user to decide on. `error.details.reason` names the
   case: `not_installed`, `version` or `path`.
3. `command not found` — read `~/.h2t/run/install.env`
   (`grep -E '^(STATE|H2T_HOOK)=' ~/.h2t/run/install.env`). With `STATE=ready` the install
   is fine and PATH does not reach it: show the directory of the `H2T_HOOK=` path, ask the
   user to restart the harness, and offer `uv tool update-shell` for them to run. Without
   it there is no install: give the user `uvx --isolated --python 3.12.11 --managed-python -c "https://github.com/lichtpfad/h2t-skills/releases/download/v4.1.3/constraints.txt" --from "h2t-ops @ https://github.com/lichtpfad/h2t-skills/releases/download/v4.1.3/h2t_ops-4.1.3-py3-none-any.whl" h2t-setup sync`.
4. Anything else (a non-zero exit without JSON, the usage text of an older CLI) — give the
   user `uvx --isolated --python 3.12.11 --managed-python -c "https://github.com/lichtpfad/h2t-skills/releases/download/v4.1.3/constraints.txt" --from "h2t-ops @ https://github.com/lichtpfad/h2t-skills/releases/download/v4.1.3/h2t_ops-4.1.3-py3-none-any.whl" h2t-setup sync`.
<!-- version-check:end -->

## Usage

Invoked with profile name argument, e.g.: `h2t-creative:style-validate h2t-default`

The name is resolved the way `h2t-creative assemble` resolves it: your profiles first, then
the 3.x folder, then the shipped ones. `h2t-creative profiles --json` lists them all.

## Run

```bash
h2t-creative validate <name> --json
```

Exit code: 0 the profile is valid, 1 at least one `fail` result, 5 there is no profile of
that name. `results` holds one entry per check (`DESIGN.md`, `tokens.css`, `palettes`,
`components/<name>`, `fx/background.js`) with `level` (`pass`, `fail`, `warn`, `info`) and
`message`.

## Output

Show every result as it came, one line each, `fail` and `warn` first, then the verdict:
`ok: true` is valid; otherwise name the failed items exactly as `message` gives them. Do not
add checks of your own and do not judge a profile without running the command.

---
name: diagram-node
description: >-
  Documents architecture diagram nodes: researches APIs, ML algorithms, or
  internal processes to produce a 6-line draw.io annotation and a research doc.
  Triggers on "document node", "annotate [node name]",
  "research [API/algorithm] for diagram", TYPE_SOURCE, TYPE_ML, TYPE_PROCESS,
  TYPE_GATE, TYPE_CONTRACT, TYPE_SCHEMA, TYPE_PIPELINE tasks, and
  "h2t-arch:diagram-node".
compatibility: "Requires the h2t-ops CLI (h2t-drawio annotate places the annotation in the
  .drawio file)."
metadata:
  author: lichtpfad
  version: 1.0.0
---

# Diagram Node Documenter

Produces a diagram annotation (≤6 lines) + research doc for one architecture node, and
places the annotation beside the node with `h2t-drawio annotate`.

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

## Pipeline (6 steps)

```
CLASSIFY → RESEARCH (subagent) → EXTRACT → DRAFT → VALIDATE → PLACE
```

### Step 1: CLASSIFY
Determine node TYPE from the table below. If unclear: read the node's spec file or diagram tooltip.

### Step 2: RESEARCH
**Always use a Haiku subagent.** Main context fills up fast, so delegate all reading and searching.

The paths below are what to look for, not fixed locations: find the project's own
equivalents first (`ls docs/`, the node's `link` or tooltip in the diagram) and name them
in the subagent prompt.

| TYPE | Subagent task |
|---|---|
| TYPE_SOURCE | The project's existing research note on this API (if it exists, skip re-research) + the client code and config for the API |
| TYPE_ML | WebSearch: "[algorithm] [problem it solves] academic" → validate approach |
| TYPE_PROCESS | The spec of this process + the code that implements it |
| TYPE_GATE | The ADRs that define the gate + the config holding its thresholds |
| TYPE_SCHEMA | The schema doc of the source (built from TYPE_SOURCE research) |
| TYPE_CONTRACT | The model definitions (types, schemas) + the project's conventions doc |
| TYPE_STORAGE | The database schema doc + the ADR that chose the storage |
| TYPE_PIPELINE | Spec + code → identify sub-modules |

**Subagent prompt template:**
```
Research [NODE NAME] ([TYPE]).
Read: [specific files / search queries]
Return ONLY a structured table: [field] | [value] | [notes]
Do NOT write files, do NOT edit code.
```

### Step 3: EXTRACT
From subagent output extract:
- Key metrics / endpoints / algorithm params
- Constraints / limitations / known risks
- Input → Output data flow

Save full findings as a research doc (mandatory deliverable). Put it where the project
keeps research notes; if it has no such place, ask the user once and use the answer for
every node. One doc per node, named after it (for example `<research-dir>/[api-slug].md`).

### Step 4: DRAFT
Fill the TYPE_* template (see node-types.md). Hard limit: **≤6 lines**, HTML-formatted.

```html
<b>[Node Name]</b><br/>
[line 2]<br/>
[line 3]<br/>
[line 4]<br/>
[line 5]<br/>
[line 6, or ⚠️ risk / → Page N reference]
```

For complex nodes: line 6 = `→ Page N: [detail page name]`

### Step 5: VALIDATE
Check the diagram for this node's neighbors:
- Does declared Input match what upstream node outputs?
- Does declared Output match what downstream node expects?
- If mismatch → flag it, don't silently fix

### Step 6: PLACE
Write the annotation to a file and place it beside the node. `NODE_ID` is the node's id in
the .drawio file; the size comes from the table in node-types.md.

```bash
h2t-drawio annotate docs/diagrams/architecture.drawio NODE_ID \
  --html-file annotation.html --width 200 --height 115
```

The command prints `<file>: <annotation id>` and exits 0. It adds one text cell to the right
of the node, in the node's container. Running it again on the same node replaces the text
and size and keeps the position the user moved the note to. `h2t-drawio generate` keeps the
note when it rebuilds the file. Exit 5: the node id is not in the file (the message says if
the file is saved compressed). Show the message to the user.

## Output (report to the user or orchestrator)

```
node_id:        [e.g. api_gateway]
annotation_id:  [printed by h2t-drawio annotate]
research_doc:   [path of the doc from Step 3]
mismatches:     [from Step 5, or none]
```

## Dependency Order (TYPE_SCHEMA blocked by TYPE_SOURCE)

```
TYPE_SOURCE (all external APIs) → TYPE_SCHEMA → TYPE_PROCESS → TYPE_CONTRACT
TYPE_GATE and TYPE_CONTRACT can run in parallel any time
TYPE_ML: independent, but requires research on its input features first
```

Do not document a TYPE_SCHEMA node until the source API is fully researched.

## Common Mistakes

| Mistake | Fix |
|---|---|
| Researching in main context (not subagent) | Always delegate RESEARCH to Haiku subagent |
| Annotation > 6 lines | Cut ruthlessly: move details to research doc |
| Skipping the research doc | This is mandatory: the orchestrator needs it for the GitHub issue |
| Fabricating API plan/credits | Only use data from actual config files or account docs |
| Documenting TYPE_SCHEMA before TYPE_SOURCE | Blocked dependency: do SOURCE first |
| Writing annotation without VALIDATE step | Mismatched input/output propagates silently |
| Editing the .drawio XML by hand | Place the annotation with `h2t-drawio annotate` |

## Reference

Node type templates and annotation sizes → see `node-types.md` in this directory.

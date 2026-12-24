# H2T Ops External Install + Debug Log

Use this checklist when installing `h2t-core` / `h2t-ops` for another user.

## Access

The repository is public. Nothing has to be granted before installing, and nothing has to
be cloned.

## Install

Take the bootstrap command of the current release from the README, section
[Install For A User](../README.md#install-for-a-user). It changes with every release, so it
is not copied here. It installs the CLI and the plugins at one version:

```bash
uvx --isolated ... h2t-setup sync
```

To keep the install output for debugging, run the same command through a log:

```bash
script -q h2t-install-log.txt uvx --isolated ... h2t-setup sync   # macOS
script -q -c 'uvx --isolated ... h2t-setup sync' h2t-install-log.txt   # Linux
```

```powershell
Start-Transcript h2t-install-log.txt
uvx --isolated ... h2t-setup sync
Stop-Transcript
```

Then, in Claude Code, `/reload-plugins` or a new session.

Checks:

```bash
h2t-ops version
h2t-ops setup doctor --json
h2t-ops setup connectors-check --json
h2t-ops connectors
```

## Debug Log To Send Back

Ask the user to run the commands below and send the resulting `h2t-debug-log.txt`, with
`h2t-install-log.txt` if the install failed.

### macOS / Linux

```bash
{
  echo "## date"
  date -u
  echo
  echo "## system"
  uname -a
  echo
  echo "## tools"
  command -v claude || true
  command -v uv || true
  command -v h2t-ops || true
  claude --version || true
  uv --version || true
  h2t-ops version || true
  echo
  echo "## plugins"
  ls -la ~/.claude/plugins 2>/dev/null || true
  cat ~/.claude/plugins/installed_plugins.json 2>/dev/null || true
  echo
  echo "## h2t setup"
  h2t-ops setup doctor --json 2>&1 || true
  h2t-ops setup connectors-check --json 2>&1 || true
  echo
  echo "## h2t-ops"
  h2t-ops connectors 2>&1 || true
  h2t-ops drive --help 2>&1 || true
} > h2t-debug-log.txt
```

### Windows PowerShell

```powershell
$out = "h2t-debug-log.txt"
Remove-Item $out -ErrorAction SilentlyContinue

function Add-Section($name, $script) {
  Add-Content $out "`n## $name"
  try {
    & $script 2>&1 | Out-String | Add-Content $out
  } catch {
    Add-Content $out $_.Exception.Message
  }
}

Add-Section "date" { Get-Date -AsUTC }
Add-Section "system" { Get-ComputerInfo | Select-Object OsName, OsVersion, CsSystemType }
Add-Section "tools" {
  Get-Command claude, uv, h2t-ops -ErrorAction SilentlyContinue
  claude --version
  uv --version
  h2t-ops version
}
Add-Section "plugins" {
  Get-ChildItem "$env:USERPROFILE\.claude\plugins" -Force -ErrorAction SilentlyContinue
  Get-Content "$env:USERPROFILE\.claude\plugins\installed_plugins.json" -ErrorAction SilentlyContinue
}
Add-Section "h2t setup" {
  h2t-ops setup doctor --json
  h2t-ops setup connectors-check --json
}
Add-Section "h2t-ops" {
  h2t-ops connectors
  h2t-ops drive --help
}
```

## Privacy

Before sending the log, remove:

- OAuth tokens;
- API keys;
- Telegram phone numbers and codes;
- email bodies;
- private file names if sensitive.

The setup doctor and connector checks are designed to report presence/status,
not secret values. Still review the log manually before sharing.


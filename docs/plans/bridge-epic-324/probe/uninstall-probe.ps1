# Removes the issue-324 probe plugin. ADMINISTRATOR PowerShell, Premiere closed. Remove its entry in
# Edit > Preferences > Control Surface first. Deletes the file only if its hash matches the install receipt.
$ErrorActionPreference = 'Stop'
$receipt = Get-Content 'E:\Me\5.Claude\Transcriber_v2\.claude\worktrees\bridge-epic-324\output\native-cutdeck-probe\install-receipt.json' | ConvertFrom-Json
if (Get-Process -Name 'Adobe Premiere Pro' -ErrorAction SilentlyContinue) { throw 'Close Premiere first' }
if ((Get-FileHash -LiteralPath $receipt.Path -Algorithm SHA256).Hash -ne $receipt.Hash) { throw "$($receipt.Path) does not match the receipt" }
Remove-Item -LiteralPath $receipt.Path
"Removed $($receipt.Path)"

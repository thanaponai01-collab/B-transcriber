# Installs the THROWAWAY issue-324 probe plugin beside CutDeck Bridge v0.1. ADMINISTRATOR PowerShell, Premiere closed.
# It never touches CutDeckBridge.acsrf (v0.1 stays installed as the rollback) and never overwrites a file.
$ErrorActionPreference = 'Stop'
$src = 'E:\Me\5.Claude\Transcriber_v2\.claude\worktrees\bridge-epic-324\output\native-cutdeck-probe\CutDeckBridgeProbe.acsrf'
$target = 'C:\Program Files\Adobe\Common\Plug-ins\ControlSurface\CutDeckBridgeProbe.acsrf'
$receipt = 'E:\Me\5.Claude\Transcriber_v2\.claude\worktrees\bridge-epic-324\output\native-cutdeck-probe\install-receipt.json'
$expected = '072BBA2BA11EF3DC7DEFF7A01197E018FFEF89973F77CD0AB3A7C4D93BACB0BE'
if (Get-Process -Name 'Adobe Premiere Pro' -ErrorAction SilentlyContinue) { throw 'Close Premiere first' }
if ((Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash -ne $expected) { throw "$src is not the verified probe build" }
if (Test-Path -LiteralPath $target) { throw "$target exists; never overwrite it" }
Copy-Item -LiteralPath $src -Destination $target
Get-FileHash -LiteralPath $target -Algorithm SHA256 | Select-Object Hash, Path | ConvertTo-Json | Set-Content $receipt
"Installed probe $((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash). Start Premiere, then Edit > Preferences > Control Surface > Add > CutDeck Bridge Probe."

param([string]$SdkRoot = '')
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$output = Join-Path $repo 'output\native-cutdeck'
$sdk = @{}
if ($SdkRoot) { $sdk.SdkRoot = $SdkRoot }
& (Join-Path $PSScriptRoot 'build.ps1') @sdk
& (Join-Path $PSScriptRoot 'build.ps1') @sdk -Test
# The harness points TMP here and serves its own pipe name, so nothing reaches a running Premiere.
$scratch = Join-Path $output 'harness-temp'
if (Test-Path -LiteralPath $scratch) { Remove-Item -LiteralPath $scratch -Recurse -Force }
New-Item -ItemType Directory -Path $scratch | Out-Null
$previousPipe = $env:CUTDECK_NATIVE_PIPE
$env:CUTDECK_NATIVE_PIPE = "CutDeckNativeTest-$PID-$([guid]::NewGuid().ToString('N'))"
try {
  $transcript = & (Join-Path $output 'CutDeckBridgeHarness.exe') (Join-Path $output 'CutDeckBridge.acsrf') $scratch
  $code = $LASTEXITCODE
} finally {
  $env:CUTDECK_NATIVE_PIPE = $previousPipe
}
$transcript | Set-Content -LiteralPath (Join-Path $output 'harness-proof.txt') -Encoding utf8
$transcript
if ($code -ne 0) { throw "CutDeck Bridge harness failed: $code" }
Write-Output 'PASS CutDeck Bridge against the synthetic host. Real Premiere behavior is the README Live gate.'

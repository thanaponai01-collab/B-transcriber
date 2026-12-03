param([string]$SdkRoot = '', [switch]$Asan)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$output = Join-Path $repo $(if ($Asan) { 'output\native-cutdeck\asan' } else { 'output\native-cutdeck' })
$sdk = @{}
if ($SdkRoot) { $sdk.SdkRoot = $SdkRoot }
if ($Asan) { $sdk.Asan = $true }
& (Join-Path $PSScriptRoot 'build.ps1') @sdk
& (Join-Path $PSScriptRoot 'build.ps1') @sdk -Test
# The harness points TMP here and serves its own pipe name, so nothing reaches a running Premiere.
$scratch = Join-Path $output 'harness-temp'
if (Test-Path -LiteralPath $scratch) { Remove-Item -LiteralPath $scratch -Recurse -Force }
New-Item -ItemType Directory -Path $scratch | Out-Null
$previousPipe, $previousPath = $env:CUTDECK_NATIVE_PIPE, $env:PATH
$env:CUTDECK_NATIVE_PIPE = "CutDeckNativeTest-$PID-$([guid]::NewGuid().ToString('N'))"
if ($Asan) {
  # The AddressSanitizer runtime DLL ships with the MSVC tools, not beside the build.
  $vc = & (Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe') -latest -products '*' -property installationPath
  $tools = (Get-Content (Join-Path $vc 'VC\Auxiliary\Build\Microsoft.VCToolsVersion.default.txt')).Trim()
  $env:PATH = (Join-Path $vc "VC\Tools\MSVC\$tools\bin\Hostx64\x64") + ';' + $env:PATH
}
try {
  $transcript = & (Join-Path $output 'CutDeckBridgeHarness.exe') (Join-Path $output 'CutDeckBridge.acsrf') $scratch
  $code = $LASTEXITCODE
} finally {
  $env:CUTDECK_NATIVE_PIPE, $env:PATH = $previousPipe, $previousPath
}
$transcript | Set-Content -LiteralPath (Join-Path $output 'harness-proof.txt') -Encoding utf8
$transcript
if ($code -ne 0) { throw "CutDeck Bridge harness failed: $code" }
Write-Output 'PASS CutDeck Bridge against the synthetic host. Real Premiere behavior is the README Live gate.'

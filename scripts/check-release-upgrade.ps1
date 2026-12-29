[CmdletBinding()]
param(
  [Parameter(Mandatory)][string]$Setup,
  [Parameter(Mandatory)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version
)
$ErrorActionPreference = 'Stop'
$fixtures = New-Item -ItemType Directory -Force -Path (Join-Path $env:TEMP 'Omnora-upgrade-fixtures')
$legacy = @{
  '0.9.0' = @('FormaBox-0.9.0-Windows-x64-Full-Setup.exe', '4a071286003863138fca327aaf6a88e77fedfbaab8c8ca581b1837b4f63ed4b1')
  '0.9.3' = @('Omnora-0.9.3-Windows-x64-Full-Setup.exe', '15612f4b40298d56a88994cd3bc08c394104fd8115de59e93852113430b4f1a9')
  '0.9.4' = @('Omnora-0.9.4-Windows-x64-Full-Setup.exe', '09e7b50f6fd03390430ff974075051761cfa68b96d93008c042fdc4405766bbc')
  '1.0.0' = @('Omnora-1.0.0-Windows-x64-Full-Setup.exe', 'b195e92a5b5b30c3daa49c82fa31a83112c9b1d8be468d820fe08975dc3d5617')
  '2.1.1' = @('Omnora-2.1.1-Windows-x64-Full-Setup.exe', '08370fef92d8295eb28a39b9547be8ffaea14bf0e9aaee7788c4c96627ca7528')
}
if ($legacy.ContainsKey($version)) {
  $name, $digest = $legacy[$version]
} else {
  $name = "Omnora-$version-Windows-x64-Full-Setup.exe"
  $headers = @{}
  if ($env:GITHUB_ACTIONS -eq 'true' -and $env:GH_TOKEN) { $headers.Authorization = "Bearer $env:GH_TOKEN" }
  $release = Invoke-RestMethod -Headers $headers -Uri "https://api.github.com/repos/astra-xr/Omnora/releases/tags/v$version" -TimeoutSec 60
  $assets = @($release.assets | Where-Object { $_.name -ceq $name })
  if ($assets.Count -ne 1 -or $assets[0].digest -cnotmatch '^sha256:[0-9a-f]{64}$') {
    throw "Missing SHA-256 for published installer fixture $version"
  }
  $digest = $assets[0].digest.Substring(7)
}
$previous = Join-Path $fixtures.FullName "$([guid]::NewGuid().ToString('N'))-$name"
try {
  curl.exe --fail --location --retry 3 --output $previous "https://github.com/astra-xr/Omnora/releases/download/v$version/$name"
  if ($LASTEXITCODE -or (Get-FileHash -LiteralPath $previous).Hash -ne $digest) {
    throw "Invalid published installer fixture $version"
  }
  if ($env:GITHUB_ACTIONS -eq 'true') { $env:OMNORA_VERIFY_EXCERPT_CLIPBOARD = '1' }
  ./scripts/test-windows-upgrade.ps1 -Setup $setup -PreviousSetup $previous -PreviousVersion $version
} finally {
  if (Test-Path -LiteralPath $previous -PathType Leaf) { Remove-Item -LiteralPath $previous }
}

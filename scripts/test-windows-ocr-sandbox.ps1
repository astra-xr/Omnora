[CmdletBinding()]
param([Parameter(Mandatory)][string]$Sandbox, [switch]$Media, [switch]$Office, [switch]$Parser)

$ErrorActionPreference = 'Stop'
$binary = (Resolve-Path -LiteralPath $Sandbox).Path
$temp = (Resolve-Path -LiteralPath ([IO.Path]::GetTempPath())).Path.TrimEnd('\')
$kind = if ($Media) { 'media' } elseif ($Office) { 'office' } elseif ($Parser) { 'parser' } else { 'ocr' }
$workspace = (New-Item -ItemType Directory -Path (Join-Path $temp "omnora-$kind-$([guid]::NewGuid())")).FullName
$fixture = (New-Item -ItemType Directory -Path (Join-Path $temp "omnora-fixture-$([guid]::NewGuid())")).FullName
$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
try {
    $marker = Join-Path $fixture 'private.txt'
    $inputFile = Join-Path $fixture 'stdin.txt'
    $out = Join-Path $fixture 'stdout.txt'
    $err = Join-Path $fixture 'stderr.txt'
    Set-Content -LiteralPath $marker -Value 'Private test fixture' -Encoding utf8
    Set-Content -LiteralPath $inputFile -Value 'Probe input' -Encoding utf8
    Copy-Item -LiteralPath $binary -Destination (Join-Path $workspace 'probe.exe')
    $listener.Start()
    $port = $listener.LocalEndpoint.Port
    $control = [Net.Sockets.TcpClient]::new()
    try {
        $control.Connect([Net.IPAddress]::Loopback, $port)
        $listener.AcceptTcpClient().Dispose()
    } finally {
        $control.Dispose()
    }
    $mode = '--probe'
    if ($kind -ne 'ocr') {
        $mode = "--$kind-probe"
        $outputDir = New-Item -ItemType Directory -Path (Join-Path $workspace 'out')
    }
    $probe = Start-Process -FilePath $binary -ArgumentList "$mode `"$marker`" $port" `
        -WorkingDirectory $workspace -RedirectStandardInput $inputFile `
        -RedirectStandardOutput $out -RedirectStandardError $err -WindowStyle Hidden -PassThru
    if (!$probe.WaitForExit(25000)) {
        $probe.Kill()
        $probe.WaitForExit()
        Get-Content -LiteralPath $out, $err
        throw "$kind isolation probe timed out."
    }
    if ($probe.ExitCode) {
        Get-Content -LiteralPath $out, $err
        throw "$kind isolation probe failed with code $($probe.ExitCode)."
    }
    if ($kind -ne 'ocr' -and !(Test-Path -LiteralPath (Join-Path $outputDir.FullName 'result.txt') -PathType Leaf)) {
        throw "Missing $kind output"
    }
    Write-Host "Windows $kind probe verified AppContainer token, inaccessible private file, read-only runtime and denied loopback."
} finally {
    $listener.Stop()
    foreach ($path in @($workspace, $fixture)) {
        $resolved = (Resolve-Path -LiteralPath $path).Path
        if ($resolved.StartsWith("$temp\omnora-", [StringComparison]::OrdinalIgnoreCase)) {
            Remove-Item -LiteralPath $resolved -Recurse -Force
        }
    }
}

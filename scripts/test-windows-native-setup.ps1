[CmdletBinding()]
param([Parameter(Mandatory)][string]$Setup, [string]$PreviousSetup)

$ErrorActionPreference = 'Stop'
$exe = (Resolve-Path -LiteralPath $Setup).Path
$version = (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion
$firstSetup = $exe
if ($PreviousSetup) {
    $firstSetup = (Resolve-Path -LiteralPath $PreviousSetup).Path
}
$firstVersion = (Get-Item -LiteralPath $firstSetup).VersionInfo.ProductVersion
if ($PreviousSetup -and [version]$firstVersion -ge [version]$version) {
    throw 'PreviousSetup must be an older native Omnora installer.'
}
$root = (New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) "Omnora-native-$([guid]::NewGuid().ToString('N').Substring(0,12))")).FullName
$target = Join-Path $root '万象 安装验收'
$app = Join-Path $target 'Omnora.exe'
$marker = Join-Path $target '.omnora-native-files'

function Invoke-Hidden([string]$Path, [string]$Arguments) {
    $process = Start-Process -FilePath $Path -ArgumentList $Arguments -WindowStyle Hidden -PassThru
    if (!$process.WaitForExit(180000)) {
        $process.Kill()
        throw 'The installer verification timed out.'
    }
    return $process.ExitCode
}

$arguments = '--quiet --side-by-side --directory "' + $target + '"'
if ((Invoke-Hidden $firstSetup $arguments) -ne 0) { throw "Clean installation failed in $target" }
if ((Get-Item -LiteralPath $app).VersionInfo.ProductVersion -ne $firstVersion -or !(Test-Path -LiteralPath $marker)) {
    throw 'The installed version or file inventory is missing.'
}
$worker = Join-Path $target 'worker/formabox/__init__.py'
$personal = Join-Path $target 'python/保留资料.txt'
Set-Content -LiteralPath $personal -Value 'Local user file fixture' -Encoding utf8
$tracked = @($app, $worker, (Join-Path $target 'Uninstall.exe'), $personal)
$before = @{}
foreach ($file in $tracked) { $before[$file] = (Get-FileHash -LiteralPath $file).Hash }
$locked = [IO.File]::Open($worker, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
try {
    if ((Invoke-Hidden $exe $arguments) -eq 0) { throw 'A locked-file upgrade unexpectedly succeeded.' }
} finally {
    $locked.Dispose()
}
foreach ($file in $tracked) {
    if ((Get-FileHash -LiteralPath $file).Hash -ne $before[$file]) {
        throw "The original file differs after rollback: $file"
    }
}
if (Test-Path -LiteralPath (Join-Path $target '.omnora-setup')) { throw 'The completed rollback left its transaction open.' }
if ((Invoke-Hidden $exe $arguments) -ne 0) { throw 'Retry failed after releasing the locked file.' }
$uninstaller = Join-Path $target 'Uninstall.exe'
if ((Get-Item -LiteralPath $app).VersionInfo.ProductVersion -ne $version -or
    (Get-Item -LiteralPath $uninstaller).VersionInfo.ProductVersion -ne $version -or
    (Get-FileHash -LiteralPath $personal).Hash -ne $before[$personal]) {
    throw 'The retry did not install the expected version or changed the personal file.'
}
$workerVersion = & (Join-Path $target 'omnora-cli.exe') --version
if ($LASTEXITCODE -ne 0 -or "$workerVersion" -ne $version) {
    throw 'The installed CLI and worker did not report the expected version.'
}
if ((Invoke-Hidden $uninstaller '--quiet') -ne 0) { throw 'The uninstaller failed to start.' }
$deadline = [DateTime]::UtcNow.AddSeconds(45)
while ((Test-Path -LiteralPath $marker) -and [DateTime]::UtcNow -lt $deadline) {
    Start-Sleep -Milliseconds 150
}
if ((Test-Path -LiteralPath $marker) -or (Test-Path -LiteralPath $app) -or
    (Test-Path -LiteralPath $uninstaller) -or
    (Get-FileHash -LiteralPath $personal).Hash -ne $before[$personal]) {
    throw 'Uninstall did not remove managed files while preserving the personal file.'
}
Write-Host "Native setup $firstVersion -> $version passed initial install, locked-file rollback, retry, CLI version and uninstall."
Write-Host "The test install used an unregistered directory in $root."


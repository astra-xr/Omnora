#requires -Version 7
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Setup,
    [Parameter(Mandatory)][ValidatePattern('^(smoke|[0-9]+\.[0-9]+\.[0-9]+)$')][string]$Case,
    [string]$ExpectedSid
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$setupPath = (Resolve-Path -LiteralPath $Setup).Path
if (!$ExpectedSid) {
    $store = Join-Path $env:LOCALAPPDATA 'OmnoraRelease'
    $account = Get-LocalUser -Name OmnoraReleaseQA
    $sid = (Get-Content -LiteralPath "$store/qa.sid" -Raw).Trim()
    if (!$account.Enabled -or $account.SID.Value -ne $sid -or
        (Get-LocalGroupMember -SID 'S-1-5-32-544' | Where-Object SID -eq $account.SID)) {
        throw 'Expected the dedicated standard Windows test account.'
    }
    $credential = Import-Clixml -LiteralPath "$store/qa.xml"
    if ($credential.UserName -ne "$env:COMPUTERNAME\$($account.Name)") { throw 'Unexpected test identity' }
    $info = [Diagnostics.ProcessStartInfo]::new((Get-Process -Id $PID).Path)
    $info.UserName = $account.Name
    $info.Domain = $env:COMPUTERNAME
    $info.Password = $credential.Password
    $info.LoadUserProfile = $true
    $info.UseShellExecute = $false
    $info.WindowStyle = 'Hidden'
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = [Text.Encoding]::UTF8
    $info.StandardErrorEncoding = [Text.Encoding]::UTF8
    $info.WorkingDirectory = $root
    foreach ($item in '-NoProfile','-NonInteractive','-File',$PSCommandPath,'-Setup',$setupPath,
             '-Case',$Case,'-ExpectedSid',$sid) { $info.ArgumentList.Add($item) }
    $process = [Diagnostics.Process]::Start($info)
    $output = $process.StandardOutput.ReadToEndAsync()
    $errors = $process.StandardError.ReadToEndAsync()
    $process.WaitForExit()
    Write-Output $output.Result
    if ($errors.Result) { [Console]::Error.WriteLine($errors.Result) }
    exit $process.ExitCode
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
if ($identity.User.Value -ne $ExpectedSid -or $identity.Name -ne "$env:COMPUTERNAME\OmnoraReleaseQA" -or
    ([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) -or
    $env:GH_TOKEN -or $env:GITHUB_TOKEN -or $env:GH_CONFIG_DIR -or
    (Test-Path -LiteralPath "$env:APPDATA/GitHub CLI/hosts.yml")) { throw 'Unsafe account for installer tests.' }
Set-Location -LiteralPath $root
$env:PYTHONUTF8 = '1'
if ($Case -eq 'smoke') {
    $sources = (Resolve-Path -LiteralPath 'build/engine-sources').Path
    $env:FORMABOX_MODEL_DIR = $sources
    $env:FORMABOX_TEST_AUDIO = Join-Path $sources 'speech-test.wav'
    $env:FORMABOX_TEST_MODEL = Join-Path $sources 'Whisper-Multilingual-Tiny.bin'
    & "$PSScriptRoot/test-windows-installer.ps1" -Setup $setupPath -ExpectBundledEngines
} else {
    & "$PSScriptRoot/check-release-upgrade.ps1" -Setup $setupPath -Version $Case
}

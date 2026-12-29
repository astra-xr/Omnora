[CmdletBinding()]
param(
    [ValidateSet('doctor','login','preview','build','test','verify','sync','publish')]
    [string]$Action = 'doctor',
    [string]$Checkout,
    [ValidatePattern('^(all|smoke|[0-9]+\.[0-9]+\.[0-9]+)$')][string]$Case = 'all',
    [ValidatePattern('^v[0-9]+\.[0-9]+\.[0-9]+$')][string]$ConfirmTag,
    [switch]$FreshEngines,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$tools = Join-Path $root '.dev/direct'
$config = Get-Content -LiteralPath "$tools/paths.json" -Raw -Encoding utf8 | ConvertFrom-Json
if (!$Checkout) { $Checkout = $config.Repo }
$Checkout = (Resolve-Path -LiteralPath $Checkout).Path
if ($PSVersionTable.PSVersion.Major -lt 7) {
    $forward = @('-Action',$Action,'-Checkout',$Checkout,'-Case',$Case)
    if ($ConfirmTag) { $forward += @('-ConfirmTag',$ConfirmTag) }
    if ($FreshEngines) { $forward += '-FreshEngines' }
    if ($Offline) { $forward += '-Offline' }
    & $config.PowerShell -NonInteractive -NoProfile -File $PSCommandPath @forward
    exit $LASTEXITCODE
}
$python = "$tools/venv/Scripts/python.exe"
$cli = "$tools/gh/bin/gh.exe"
if ((Get-FileHash -LiteralPath $cli).Hash -ne $config.CLIHash) { throw 'Unexpected GitHub CLI binary' }
$env:GOROOT = $config.Go
$env:GOTOOLCHAIN = 'local'
$env:GOCACHE = "$tools/go-cache"
$env:PIP_CACHE_DIR = "$tools/pip-cache"
$env:PYTHONUTF8 = '1'
$env:PYTHONNOUSERSITE = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
$env:GH_NO_UPDATE_NOTIFIER = '1'
$env:GIT_TERMINAL_PROMPT = '0'
$env:VSCMD_SKIP_SENDTELEMETRY = '1'
$env:TEMP = $env:TMP = (New-Item -ItemType Directory -Path "$tools/temp" -Force).FullName
foreach ($name in 'PYTHONHOME','PYTHONPATH','GITHUB_TOKEN','GH_TOKEN','GH_HOST','GH_REPO','OMNORA_RELEASE_CACHE') {
    [Environment]::SetEnvironmentVariable($name,$null,'Process')
}
$env:PATH = @("$tools/gh/bin","$tools/7zip","$tools/venv/Scripts","$env:GOROOT/bin",
    "$($config.Qt)/bin",$config.CMake,$config.Git,$PSHOME,"$env:SystemRoot/System32",
    "$env:SystemRoot","$env:SystemRoot/System32/Wbem","$env:SystemRoot/System32/WindowsPowerShell/v1.0") -join ';'
$proxy = [System.Net.WebRequest]::DefaultWebProxy.GetProxy('https://github.com')
if ($proxy.IsLoopback -and $proxy.Scheme -eq 'http' -and !$env:HTTPS_PROXY) {
    $env:HTTPS_PROXY = $proxy.AbsoluteUri
}
Set-Location -LiteralPath $Checkout
if ((git remote get-url origin) -ne 'https://github.com/astra-xr/Omnora.git' -or
    (git remote get-url --push origin) -ne 'https://github.com/astra-xr/Omnora.git') {
    throw 'Unexpected GitHub remote'
}
if ($Offline -and $Action -ne 'doctor') { throw 'Offline is only for the environment check.' }
function Invoke-ReleaseProgram([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE) { throw "$Exe returned $LASTEXITCODE" }
}
if ($Action -eq 'login') {
    & $cli auth status --hostname github.com *> $null
    if ($LASTEXITCODE) {
        Invoke-ReleaseProgram $cli @('auth','login','--hostname','github.com','--git-protocol','https','--web','--scopes','workflow')
    }
    $Action = 'doctor'
}
if ($Action -eq 'preview') {
    Invoke-ReleaseProgram $python @('-B',"$root/scripts/preview_sync.py",$Checkout)
    return
}
if ($Action -eq 'doctor') {
    Invoke-ReleaseProgram $python @('-B','-c','import sys,struct,yaml; print(sys.version); assert sys.version_info[:2]==(3,13) and struct.calcsize("P")==8 and sys.prefix!=sys.base_prefix')
    Invoke-ReleaseProgram $python @('-m','pip','check')
    Invoke-ReleaseProgram $config.NSIS @('/VERSION')
    Invoke-ReleaseProgram 'go' @('version')
    Invoke-ReleaseProgram 'qmake' @('-query','QT_VERSION')
    Invoke-ReleaseProgram 'cmake' @('--version')
    Invoke-ReleaseProgram 'git' @('--version')
    Invoke-ReleaseProgram $cli @('version')
    $null = Get-Command 7z.exe -CommandType Application
    $account = Get-LocalUser OmnoraReleaseQA
    $store = Join-Path $env:LOCALAPPDATA 'OmnoraRelease'
    if (!$account.Enabled -or !$account.PasswordRequired -or
        ($account.PasswordExpires -and $account.PasswordExpires -le (Get-Date)) -or
        $account.SID.Value -ne (Get-Content -LiteralPath "$store/qa.sid" -Raw).Trim() -or
        !(Test-Path "$store/qa.xml") -or
        (Get-LocalGroupMember -SID 'S-1-5-32-544' | Where-Object SID -eq $account.SID)) { throw 'Check the QA account' }
    Write-Output "Standard installer test account verified. Password expiry: $($account.PasswordExpires)"
    if ($Offline) { return }
}
if ($Action -in 'build','doctor','sync','publish') {
    Invoke-ReleaseProgram $cli @('api','user','--jq','.login')
    $write = & $cli api repos/astra-xr/Omnora --jq '.permissions.push'
    if ($LASTEXITCODE -or $write -cne 'true') { throw 'GitHub repository write permission is required' }
    $hostsFile = Join-Path $env:APPDATA 'GitHub CLI/hosts.yml'
    if ((Test-Path -LiteralPath $hostsFile) -and
        (Select-String -LiteralPath $hostsFile -Pattern '^\s*oauth_token:\s*\S' -Quiet)) {
        throw 'GitHub CLI did not use the Windows credential store. Check the CLI configuration.'
    }
    Write-Output 'astra-xr/Omnora write permission verified'
    if ($Action -eq 'doctor') { return }
}
if ($Action -eq 'sync') {
    if (!$ConfirmTag) { throw 'Pass -ConfirmTag vX.Y.Z for the tested release' }
    Invoke-ReleaseProgram $python @('-B','scripts/local_release.py','verify')
    $verified = Get-Content -Raw -LiteralPath 'build/local-validation/build.json' | ConvertFrom-Json
    if ($ConfirmTag -cne ('v' + $verified.version) -or (git rev-parse HEAD) -cne $verified.commit) {
        throw 'Requested tag or source does not match the tested commit.'
    }
    $message = git log -1 --format=%s
    if (!$message.StartsWith('[local-release]')) { throw 'Missing local release marker' }
    Invoke-ReleaseProgram 'git' @('push','origin',($verified.commit + ':refs/heads/main'))
    return
}
$cmd = @('-B','scripts/local_release.py',$Action)
switch ($Action) {
    'build' {
        if (!$FreshEngines) { $env:OMNORA_RELEASE_CACHE = "$tools/assets" }
        $cmd += @('--qt',$config.Qt,'--nsis',$config.NSIS)
    }
    'test' { $cmd += @('--qa-account','--case',$Case) }
    'publish' {
        if (!$ConfirmTag) { throw 'Pass -ConfirmTag vX.Y.Z for the tested release' }
        $cmd += @('--confirm-tag',$ConfirmTag)
    }
}
Invoke-ReleaseProgram $python $cmd

# For an authorized maintainer with an existing certificate and trusted SDK.
# This does not create keys, submit releases or modify the input executable.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Installer,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [Parameter(Mandatory)][string]$SignTool,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{40}$')][string]$CertificateThumbprint,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$PublisherCertificateSHA256,
    [Parameter(Mandatory)][uri]$TimestampServer
)
$ErrorActionPreference = 'Stop'
if (-not $TimestampServer.IsAbsoluteUri -or $TimestampServer.Scheme -ne 'https' -or $TimestampServer.UserInfo) {
    throw 'An HTTPS timestamp server without credentials is required.'
}
$tool = Get-Item -LiteralPath $SignTool
$source = Get-Item -LiteralPath $Installer
$folder = Get-Item -LiteralPath $OutputDirectory
if ($source.PSIsContainer -or $source.Name -cnotmatch '^Omnora-[0-9]+\.[0-9]+\.[0-9]+-Windows-x64-Full-Setup\.exe$' -or
    -not $folder.PSIsContainer -or $tool.Name -ine 'signtool.exe') { throw 'Unexpected SDK, installer or output path.' }
$sdk = Get-AuthenticodeSignature -LiteralPath $tool.FullName
if ($sdk.Status -ne 'Valid' -or $sdk.SignerCertificate.Subject -notmatch '(^|, )O=Microsoft Corporation(,|$)') {
    throw 'Untrusted SDK signing tool.'
}
function Get-PublisherDigest([Security.Cryptography.X509Certificates.X509Certificate2]$Certificate) {
    return [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($Certificate.RawData)).Replace('-', '')
}
$cert = Get-Item -LiteralPath "Cert:\CurrentUser\My\$CertificateThumbprint"
if ((Get-PublisherDigest $cert) -ine $PublisherCertificateSHA256 -or -not $cert.HasPrivateKey) {
    throw 'Publisher identity mismatch or unavailable signing key.'
}
$target = Join-Path $folder.FullName $source.Name
$stage = Join-Path $folder.FullName ([Guid]::NewGuid().ToString('N') + '.exe')
[IO.File]::Copy($source.FullName, $stage, $false)
& $tool.FullName sign /fd SHA256 /sha1 $CertificateThumbprint /tr $TimestampServer.AbsoluteUri /td SHA256 $stage
if ($LASTEXITCODE -ne 0) { throw 'Installer signing failed. Review the staged copy.' }
& $tool.FullName verify /pa /all /tw $stage
if ($LASTEXITCODE -ne 0) { throw 'Signature or timestamp verification failed.' }
$signature = Get-AuthenticodeSignature -LiteralPath $stage
if ($signature.Status -ne 'Valid' -or $signature.SignatureType -ne 'Authenticode' -or
    $null -eq $signature.TimeStamperCertificate -or
    (Get-PublisherDigest $signature.SignerCertificate) -ine $PublisherCertificateSHA256) {
    throw 'Signed installer identity mismatch.'
}
[IO.File]::Move($stage, $target)
Get-FileHash -Algorithm SHA256 -LiteralPath $target

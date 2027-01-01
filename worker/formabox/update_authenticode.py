"""Optional Windows publisher pin. Never execute or load the installer."""
import base64
import ctypes
import os
from pathlib import Path
import subprocess


# Static command. Paths travel as UTF-8 encoded in ASCII on stdin, never as code.
# Windows validates the Authenticode trust chain and countersignature. Reject
# catalog-only signatures, missing timestamps and mismatched leaf certificates.
_VERIFY = r"""
$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$PSHOME\Modules"
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Security\Microsoft.PowerShell.Security.psd1"
$path = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()))
$sig = Microsoft.PowerShell.Security\Get-AuthenticodeSignature -LiteralPath $path
if ($sig.Status -ne 'Valid' -or $sig.SignatureType -ne 'Authenticode' -or
    $null -eq $sig.TimeStamperCertificate -or $null -eq $sig.SignerCertificate) { exit 2 }
$digest = [Security.Cryptography.SHA256]::Create().ComputeHash($sig.SignerCertificate.RawData)
[Console]::Out.Write([BitConverter]::ToString($digest).Replace('-', '').ToLowerInvariant())
"""


def verify(path, pin):
    if os.name != 'nt':
        raise ValueError('没有 Windows 签名验证环境')
    system = ctypes.create_unicode_buffer(32768)
    if not 0 < ctypes.WinDLL('kernel32').GetSystemDirectoryW(system, len(system)) < len(system):
        raise ValueError('无法定位 Windows 系统目录')
    shell = Path(system.value) / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
    result = subprocess.run([str(shell), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', _VERIFY],
                            cwd=system.value, input=base64.b64encode(str(path).encode('utf-8')),
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30,
                            creationflags=subprocess.CREATE_NO_WINDOW, check=False)
    if result.returncode or result.stdout != pin.encode('ascii'):
        raise ValueError('Windows 发布者证书或时间戳验证失败')

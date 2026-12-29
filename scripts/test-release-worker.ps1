[CmdletBinding()]
param([Parameter(Mandatory)][string]$Python)
$ErrorActionPreference = 'Stop'
$engineRoot = (Resolve-Path -LiteralPath 'build/内置 引擎').Path
$env:Path = "$engineRoot\ffmpeg;$engineRoot\tesseract;$env:Path"
$env:FORMABOX_SOFFICE = Join-Path $engineRoot 'libreoffice/program/soffice.com'
$env:TESSDATA_PREFIX = Join-Path $engineRoot 'tesseract/tessdata'
& $Python -m pip install -r packaging/windows/runtime-requirements.txt -e './worker[test]'
if ($LASTEXITCODE) { throw 'Worker preparation failed' }
$env:FORMABOX_MODEL_DIR = (Resolve-Path -LiteralPath 'build/engine-sources').Path
$fsrcnn = Join-Path $env:FORMABOX_MODEL_DIR 'FSRCNN_x2.pb'
if (!(Test-Path -LiteralPath $fsrcnn -PathType Leaf)) {
    Invoke-WebRequest -TimeoutSec 45 -Uri 'https://raw.githubusercontent.com/Saafke/FSRCNN_Tensorflow/6a4812c4ef1c4f5947d79beafa32a05a6eb4a94d/models/FSRCNN_x2.pb' -OutFile $fsrcnn
}
if ((Get-FileHash -LiteralPath $fsrcnn).Hash -ne '366b33f0084c7b3f2bf6724f0a2c77bca94fcec9d7b6d72389d330073b380d5c') {
  throw 'FSRCNN test model SHA-256 mismatch'
}
$diagnostics = & $Python -X utf8 -m formabox check-engines
if ($LASTEXITCODE) { throw 'Worker preparation failed' }
$diagnostics
$engines = ($diagnostics | ConvertFrom-Json).result
foreach ($name in @('ffmpeg', 'tesseract', 'LibreOffice')) {
    $check = $engines.$name
    if (!$check.ok -or !$check.path.StartsWith("$engineRoot\")) {
        throw "Bundled engine $name failed: $($check.message)"
    }
}
& $Python -m pytest -q -ra tests
if ($LASTEXITCODE) { throw 'Release worker tests failed' }

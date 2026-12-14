# Builds dist\RemoteAudioTest\ (RemoteAudioTest.exe + config + signals) and dist\RemoteAudioTest.zip.
# Only the build machine needs Python; the result runs on any Windows 10/11 PC.
#
#   powershell -ExecutionPolicy Bypass -File build.ps1

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not (Test-Path .venv)) {
    Write-Host 'Criando .venv...'
    python -m venv .venv
}
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'

Write-Host 'Instalando dependencias...'
& $py -m pip install --quiet --upgrade pip
& $py -m pip install --quiet -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw 'pip install falhou' }

# Version shown by the program and recorded with the results (see app\version.py)
$version = ''
if (Get-Command git -ErrorAction SilentlyContinue) { $version = git describe --tags --always --dirty }
if (-not $version) { $version = 'desconhecida' }
Write-Host "Versao: $version"
New-Item -ItemType Directory -Force build | Out-Null
Set-Content build\version.txt $version -Encoding ascii

$out = Join-Path $PSScriptRoot 'dist\RemoteAudioTest'
# PyInstaller recreates $out: set collected results aside, and keep them out of the zip.
$results = Join-Path $out 'results'
$kept = Join-Path $PSScriptRoot 'dist\results_preservados'
if ((Test-Path $results) -and (Test-Path $kept)) { throw "Ja existe $kept (build anterior interrompido?). Guarde essa pasta antes de continuar." }
if (Test-Path $results) { Move-Item $results $kept }
try {

Write-Host 'Gerando executavel...'
& $py -m PyInstaller --noconfirm --clean --onedir --console `
    --name RemoteAudioTest `
    --add-data 'web;web' `
    --add-data 'build\version.txt;.' `
    --collect-data sounddevice --collect-data soundfile `
    main.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller falhou' }

Write-Host "Copiando config, exemplos e sinais para $out..."
Copy-Item subjective_test_config.json $out -Force
Copy-Item web\theme.css $out -Force
Copy-Item README.md $out -Force
foreach ($dir in 'test_signals', 'examples') {
    if (Test-Path (Join-Path $out $dir)) { Remove-Item (Join-Path $out $dir) -Recurse -Force }
    Copy-Item $dir $out -Recurse
}

$zip = Join-Path $PSScriptRoot 'dist\RemoteAudioTest.zip'
if (Test-Path $zip) { Remove-Item $zip -Force }
# The antivirus often scans freshly built files for a few seconds: retry while they are locked.
Add-Type -AssemblyName System.IO.Compression.FileSystem
for ($try = 1; ; $try++) {
    try {
        [System.IO.Compression.ZipFile]::CreateFromDirectory($out, $zip, 'Optimal', $true)
        break
    } catch {
        if (Test-Path $zip) { Remove-Item $zip -Force }
        if ($try -ge 10) { throw }
        Write-Host "Arquivos em uso (antivirus?), tentando de novo... ($try)"
        Start-Sleep -Seconds 3
    }
}

} finally {
    if (Test-Path $kept) {
        New-Item -ItemType Directory -Force $out | Out-Null
        Move-Item $kept $results
    }
}
Write-Host ''
Write-Host "Pronto: $out\RemoteAudioTest.exe"
Write-Host "        $zip"

$ErrorActionPreference = "Stop"

$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir = Join-Path $AppDir ".venv"
$PythonExe = Join-Path $VenvDir "Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    python -m venv $VenvDir
}

& $PythonExe -m pip install --upgrade pip
& $PythonExe -m pip install -r (Join-Path $AppDir "requirements.txt") pyinstaller
& $PythonExe (Join-Path $AppDir "icons\make_ico.py")

& $PythonExe -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --noconsole `
    --name SubhWhisper `
    --icon (Join-Path $AppDir "icons\subh-whisper.ico") `
    --add-data "icons\subh-whisper.ico;icons" `
    --collect-data faster_whisper `
    --collect-all ctranslate2 `
    --collect-all onnxruntime `
    --collect-all sounddevice `
    (Join-Path $AppDir "app.py")

Write-Host "Built standalone executable at: $(Join-Path $AppDir 'dist\SubhWhisper.exe')"

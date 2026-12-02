$ErrorActionPreference = "Stop"

$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir = Join-Path $AppDir ".venv"
$PythonExe = Join-Path $VenvDir "Scripts\python.exe"
$PythonwExe = Join-Path $VenvDir "Scripts\pythonw.exe"
$AppScript = Join-Path $AppDir "app.py"
$IcoScript = Join-Path $AppDir "icons\make_ico.py"
$IcoPath = Join-Path $AppDir "icons\subh-whisper.ico"

Write-Host "Setting up Subh Whisper for Windows in $AppDir..."
python -m venv $VenvDir
& $PythonExe -m pip install --upgrade pip
& $PythonExe -m pip install -r (Join-Path $AppDir "requirements.txt")

Write-Host "Generating Subh Whisper icon..."
& $PythonExe $IcoScript

$LauncherBat = Join-Path $AppDir "subh-whisper.bat"
@"
@echo off
start "" "$PythonwExe" "$AppScript" %*
"@ | Set-Content -Path $LauncherBat -Encoding ASCII

$WshShell = New-Object -ComObject WScript.Shell

$DesktopShortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "Subh Whisper.lnk"
$StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$StartMenuShortcut = Join-Path $StartMenuDir "Subh Whisper.lnk"
$StartupDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup"
$StartupShortcut = Join-Path $StartupDir "Subh Whisper.lnk"

foreach ($TargetPath in @($DesktopShortcut, $StartMenuShortcut, $StartupShortcut)) {
    $Shortcut = $WshShell.CreateShortcut($TargetPath)
    $Shortcut.TargetPath = $PythonwExe
    $Shortcut.Arguments = "`"$AppScript`""
    $Shortcut.WorkingDirectory = $AppDir
    $Shortcut.IconLocation = $IcoPath
    $Shortcut.Description = "Subh Whisper - Local Voice Dictation"
    $Shortcut.Save()
}

Write-Host "Subh Whisper installed! Launching in system tray..."
Start-Process -FilePath $PythonwExe -ArgumentList "`"$AppScript`"" -WorkingDirectory $AppDir
Write-Host "Ready! Press Ctrl+Alt+W to direct-type anywhere, or Ctrl+Alt+U for the floating UI."

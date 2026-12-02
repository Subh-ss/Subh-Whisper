# Subh Whisper (Windows Edition)

Lightweight, 100% local voice-to-text dictation for **Windows 10 / 11**, powered by `faster-whisper`, **PySide6**, **sounddevice**, **pystray**, and Win32 **`SendInput`**.

## Features
- **System Tray Soundwave Icon**: Runs in the Windows taskbar notification area near the clock:
  - **Light Gray**: Idle
  - **Blue**: Live typing directly at your active cursor (`Ctrl + Alt + W`)
  - **Deep Red**: Dictating inside the floating Subh Whisper UI (`Ctrl + Alt + U`)
- **Zero-Prompt Direct Typing**: Uses Windows native `SendInput` (`KEYEVENTF_UNICODE`) so English, Hindi, and Unicode text types smoothly into any chat box without permission popups.
- **CPU-Light & Focus-Safe**:
  - Auto-uses NVIDIA CUDA (`float16`) if available, or 2-thread `int8` CPU with an RMS silence gate so idle pauses use 0% CPU.
  - Instantly halts and clears preview buffers if you press `Backspace`, click away, switch windows, or press `Alt+Tab` / `Win`.

## Install on Windows 10 / 11
Requirements: **Python 3.10+** installed (with `Add python.exe to PATH` checked).

```powershell
git clone -b windows https://github.com/Subh-ss/Subh-Whisper.git
cd Subh-Whisper
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

The installer creates an isolated `.venv`, builds the `.ico` icon, adds **Subh Whisper** to your Desktop, Start Menu, and Windows Startup, and launches it in the system tray.

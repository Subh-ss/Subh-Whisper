# Subh Whisper (Windows Edition)

Lightweight, 100% local voice-to-text dictation for **Windows 10 / 11**, powered by `faster-whisper`, **PySide6**, **sounddevice**, **pystray**, and Win32 **`SendInput`**.

## Option 1: Download `SubhWhisper.exe` (Easiest)
1. Open the [**Releases**](https://github.com/Subh-ss/Subh-Whisper/releases) page and download **`SubhWhisper.exe`** from the latest Windows release (`v*-win`).
2. Double-click `SubhWhisper.exe` — the 3-bar soundwave icon appears near your Windows clock.
3. Press **`Ctrl + Alt + W`** to direct-type at your cursor (blue icon), or **`Ctrl + Alt + U`** for the matte-black floating UI (deep red icon).

## Option 2: Install or Build from Source
Requirements: **Python 3.10+** installed (with `Add python.exe to PATH` checked).

```powershell
git clone -b windows https://github.com/Subh-ss/Subh-Whisper.git
cd Subh-Whisper
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

To build `dist\SubhWhisper.exe` locally on Windows:
```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

## Features
- **Works With or Without an NVIDIA GPU**: Automatically uses CUDA (`float16`) if available and falls back seamlessly to 2-thread `int8` CPU with an RMS silence gate so idle pauses use 0% CPU.
- **Zero-Prompt Direct Typing**: Uses Windows native `SendInput` (`KEYEVENTF_UNICODE`) so English, Hindi, and Unicode type smoothly into any chat box.
- **Focus & Backspace Guard**: Instantly halts typing and clears preview buffers if you press `Backspace`, click away, switch windows, or press `Alt+Tab` / `Win`.

# Subh Whisper

**100% local, privacy-first, CPU-light voice-to-text dictation** for **Ubuntu GNOME** (`main` branch) and **Windows 10 / 11** (`windows` branch), powered by [`faster-whisper`](https://github.com/SYSTRAN/faster-whisper).

Speak naturally in English, Hindi, or 90+ auto-detected languages—either streaming directly into any active chat box, editor, or terminal at your cursor, or inside a sleek rounded matte-black floating UI. Everything runs locally on your machine with zero cloud APIs or subscriptions.

---

## Key Features

- **Two Dedicated Dictation Modes**
  - **Direct Type at Cursor (`Ctrl + Alt + W`)**: No popup window—stays out of your way and live-types stabilized words directly into whichever input box is focused (chat apps, WhatsApp Web, Telegram, browsers, IDEs, terminals).
  - **Floating UI Mode (`Ctrl + Alt + U`)**: Opens a rounded matte-black composer card above your windows and streams live transcription with language detection and one-click clipboard copy.
- **Color-Coded System Tray / Top-Bar Soundwave Icon**
  - **Light Gray**: Idle & ready
  - **Blue**: Live typing directly into an active external chat box (`Ctrl + Alt + W`)
  - **Deep Red**: Dictating inside the Subh Whisper floating UI (`Ctrl + Alt + U`)
- **CPU-Light & Safe by Design**
  - **Isolated Environment**: Installs inside its own `.venv`—never modifies Ubuntu's system Python.
  - **Low CPU Footprint**: Defaults to `tiny` (`int8`, `cpu_threads=2`) with an RMS silence gate so idle pauses use 0% CPU. Automatically uses NVIDIA CUDA (`float16`) on Windows when available and falls back cleanly to CPU otherwise.
  - **Instant Stop & Clear Guard**: Pressing `Backspace`, clicking away, switching windows, or pressing `Alt+Tab` / `Super` (`Win`) immediately halts typing, stops recording, and clears uncommitted preview buffers so nothing gets typed into the wrong window.
- **Customizable Models, Languages & Hotkeys**: Switch between `tiny`, `base`, `small`, `medium`, and `large-v3-turbo`, choose `Auto-Detect` or a fixed language (`en`, `hi`, `es`, `fr`, `de`, `ja`, `zh`), and rebind either global shortcut from the tray menu.

---

## Installation

### Ubuntu GNOME (Wayland & X11 — `main` branch)
**Requirements:** Python 3 + `python3-gi` (preinstalled on Ubuntu), `pw-record` (PipeWire) or `arecord` (ALSA), and `ubuntu-appindicators@ubuntu.com` (enabled by default on Ubuntu).

```bash
git clone https://github.com/Subh-ss/Subh-Whisper.git
cd Subh-Whisper
chmod +x install.sh
./install.sh
```

Launch **Subh Whisper** from the Ubuntu Applications menu or run `subh-whisper &`.
*(On Wayland, the first time you use Direct Type, GNOME will ask once to allow keyboard control via the RemoteDesktop portal and save the permission token locally.)*

### Windows 10 / 11 (`windows` branch & Releases)
- **Easiest (Standalone `.exe`):** Download `SubhWhisper.exe` from the [**Releases**](https://github.com/Subh-ss/Subh-Whisper/releases) page and double-click to run *(click **More info → Run anyway** on the initial SmartScreen prompt)*.
- **From Source (PowerShell, Python 3.10+):**
  ```powershell
  git clone -b windows https://github.com/Subh-ss/Subh-Whisper.git
  cd Subh-Whisper
  powershell -ExecutionPolicy Bypass -File .\install.ps1
  ```

---

## Project Layout
- `app.py` — Single-instance daemon, live streaming loop, global hotkeys, and focus/Backspace abort watcher
- `recorder.py` — Real-time 16 kHz mono audio capture (`pw-record`/`arecord` on Linux, `sounddevice` on Windows) and `faster-whisper` engine
- `typer.py` — Universal live text injection (GNOME `RemoteDesktop` portal on Linux, Win32 `SendInput` on Windows)
- `ui.py` — Rounded matte-black floating UI and two-mode hotkey binder (GTK3 on Linux, PySide6 on Windows)
- `tray.py` — Native top-bar / system-tray 3-bar soundwave indicator (`StatusNotifierItem` on Linux, `pystray` on Windows)
- `config.py` — Settings persistence and OS shortcut registration

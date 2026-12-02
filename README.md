# Subh Whisper

Lightweight, 100% local voice-to-text dictation for Ubuntu GNOME (Wayland & X11), powered by `faster-whisper`.

## Features
- **Top-Bar Soundwave Indicator**: Runs quietly in your Ubuntu GNOME top bar with state colors:
  - **Light Gray**: Idle
  - **Blue**: Live typing directly into an active chat box or input field
  - **Deep Red**: Dictating inside the floating Subh Whisper UI
- **Two Dedicated Shortcuts**:
  - **`Ctrl + Alt + W`** (`--toggle`): Direct Type at Cursor (no UI popup; streams words straight into whichever text box is focused).
  - **`Ctrl + Alt + U`** (`--toggle-ui`): Opens the rounded matte-black floating UI and streams live text inside it.
- **Safety & CPU Guardrails**:
  - Isolated in a `.venv` (never modifies Ubuntu's system Python).
  - Caps CPU threads (`cpu_threads=2`) with an RMS silence gate so idle pauses use 0% CPU.
  - Instantly halts and clears preview buffers if you press `Backspace`, click away, or switch windows.

## Requirements (Ubuntu GNOME)
- Python 3 + `python3-gi` (preinstalled on Ubuntu)
- `pw-record` (PipeWire) or `arecord` (ALSA)
- `ubuntu-appindicators@ubuntu.com` GNOME extension (enabled by default on Ubuntu)

## Install on Any Ubuntu Machine
```bash
git clone https://github.com/Subham-ss-77/subh-whisper.git
cd subh-whisper
chmod +x install.sh
./install.sh
```

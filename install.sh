#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
AUTOSTART_DIR="$HOME/.config/autostart"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

echo "Setting up Subh Whisper in $APP_DIR..."
python3 -m venv --system-site-packages "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

mkdir -p "$BIN_DIR" "$APPS_DIR" "$AUTOSTART_DIR" "$ICON_DIR"

cat > "$BIN_DIR/subh-whisper" <<EOF
#!/usr/bin/env bash
exec "$APP_DIR/.venv/bin/python" "$APP_DIR/app.py" "\$@"
EOF
chmod +x "$BIN_DIR/subh-whisper"
ln -sf "$BIN_DIR/subh-whisper" "$BIN_DIR/whisper-flow"

cp "$APP_DIR/icons/subh-whisper.svg" "$ICON_DIR/subh-whisper.svg"

cat > "$APPS_DIR/subh-whisper.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Subh Whisper
GenericName=Voice Dictation
Comment=Live local voice-to-text dictation powered by Whisper
Exec=$BIN_DIR/subh-whisper --show
Icon=$ICON_DIR/subh-whisper.svg
Terminal=false
Categories=AudioVideo;Utility;
Keywords=whisper;voice;dictation;speech;transcribe;
StartupNotify=false
StartupWMClass=subh-whisper
EOF

cat > "$AUTOSTART_DIR/subh-whisper.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Subh Whisper
Comment=Start Subh Whisper in the top bar
Exec=$BIN_DIR/subh-whisper
Icon=$ICON_DIR/subh-whisper.svg
Terminal=false
Categories=AudioVideo;Utility;
X-GNOME-Autostart-enabled=true
EOF

gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
update-desktop-database "$APPS_DIR" 2>/dev/null || true

echo "Subh Whisper installed! Run 'subh-whisper &' or press Ctrl+Alt+W."

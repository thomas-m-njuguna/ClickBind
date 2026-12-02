#!/usr/bin/env bash
# Installs the Linux port for the current user (no sudo, no system files).
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}/clickbind"
BIN="${HOME}/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

echo "Checking dependencies..."
missing=""
python3 - <<'PY' || missing="python3-xlib"
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
import Xlib
PY

if [ -n "$missing" ]; then
  echo
  echo "Missing Python modules. Install them first:"
  echo "  Debian/Ubuntu: sudo apt install python3-gi gir1.2-gtk-3.0 python3-xlib"
  echo "  Fedora:        sudo dnf install python3-gobject gtk3 python3-xlib"
  echo "  Arch:          sudo pacman -S python-gobject gtk3 python-xlib"
  exit 1
fi

for tool in xdotool xclip; do
  command -v "$tool" >/dev/null 2>&1 || echo "Note: $tool is not installed, some actions will be unavailable."
done

mkdir -p "$PREFIX" "$BIN" "$APPS"
cp "$DIR/clickbind.py" "$DIR/settings.py" "$DIR/actions.py" "$DIR/gestures.py" "$PREFIX"/
chmod +x "$PREFIX/clickbind.py"

cat > "$BIN/clickbind" <<EOF
#!/usr/bin/env bash
exec python3 "$PREFIX/clickbind.py" "\$@"
EOF
chmod +x "$BIN/clickbind"

sed "s|^Exec=.*|Exec=$BIN/clickbind|" "$DIR/clickbind.desktop" > "$APPS/clickbind.desktop"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS" || true

echo "Installed to $PREFIX"
echo "Run 'clickbind' or open ClickBind from your application menu."

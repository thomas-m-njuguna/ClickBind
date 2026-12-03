#!/usr/bin/env bash
# Downloads ClickBind for Linux and installs it for the current user.
#
#   curl -fsSL https://raw.githubusercontent.com/thomas-m-njuguna/ClickBind/main/linux/get-clickbind.sh | bash
#
# Needs curl or wget and tar. The app is installed by linux/install.sh, which
# checks the Python/GTK 3/X11 dependencies and prints the dnf, apt or pacman
# command if something is missing.
set -euo pipefail

REPO="${CLICKBIND_REPO:-thomas-m-njuguna/ClickBind}"
BRANCH="${CLICKBIND_BRANCH:-main}"
URL="https://github.com/${REPO}/archive/refs/heads/${BRANCH}.tar.gz"

command -v tar >/dev/null 2>&1 || { echo "tar is required."; exit 1; }

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

echo "Downloading ClickBind from ${REPO} (${BRANCH})..."
if command -v curl >/dev/null 2>&1; then
  curl -fsSL "$URL" -o "$tmp/clickbind.tar.gz"
elif command -v wget >/dev/null 2>&1; then
  wget -qO "$tmp/clickbind.tar.gz" "$URL"
else
  echo "curl or wget is required to download ClickBind."
  exit 1
fi

tar -xzf "$tmp/clickbind.tar.gz" -C "$tmp"
src="$(find "$tmp" -maxdepth 3 -type f -name install.sh -path '*/linux/*' | head -n 1)"
if [ -z "$src" ]; then
  echo "The download did not contain linux/install.sh."
  exit 1
fi

bash "$src"
echo
echo "ClickBind is installed. Start it with: clickbind"

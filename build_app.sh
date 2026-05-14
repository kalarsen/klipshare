#!/usr/bin/env bash
# build_app.sh — Build a macOS .app bundle with PyInstaller
# Must be run on macOS.
# Output: dist/Klipshare.app
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [[ "$(uname)" != "Darwin" ]]; then
    echo "ERROR: This script must be run on macOS."
    exit 1
fi

echo "==> Setting up virtual environment..."
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi
source .venv/bin/activate

echo "==> Installing dependencies..."
pip install -q -r requirements.txt pyinstaller pyinstaller-hooks-contrib

echo "==> Building macOS .app bundle..."
pyinstaller klipshare_mac.spec --noconfirm

echo ""
echo "Build complete: dist/Klipshare.app"
echo ""
echo "Run:     open dist/Klipshare.app"
echo "Install: cp -R dist/Klipshare.app /Applications/"
echo ""
echo "If macOS blocks the app (unsigned), run once:"
echo "  xattr -cr dist/Klipshare.app"

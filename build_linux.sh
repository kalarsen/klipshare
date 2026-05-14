#!/usr/bin/env bash
# build_linux.sh — Build a standalone Linux executable with PyInstaller
# Output: dist/klipshare/klipshare
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "==> Setting up virtual environment..."
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi
source .venv/bin/activate

echo "==> Installing dependencies..."
pip install -q -r requirements.txt pyinstaller pyinstaller-hooks-contrib

echo "==> Building Linux bundle..."
pyinstaller klipshare_linux.spec --noconfirm

echo ""
echo "Build complete: dist/klipshare/klipshare"
echo "Run with: ./dist/klipshare/klipshare"

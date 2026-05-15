#!/usr/bin/env bash
# build_deb.sh — Package the Linux build as a .deb
# Requires build_linux.sh to have been run first (dist/klipshare/ must exist).
# Usage: ./build_deb.sh [version]
# Output: dist/klipshare_<version>_amd64.deb
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VERSION="${1:-$(python3 -c 'from version import __version__; print(__version__)')}"
ARCH="amd64"
PKG_NAME="klipshare_${VERSION}_${ARCH}"
BUNDLE_DIR="dist/klipshare"
STAGING_DIR="dist/${PKG_NAME}"

if [ ! -f "${BUNDLE_DIR}/klipshare" ]; then
    echo "ERROR: ${BUNDLE_DIR}/klipshare not found."
    echo "Run ./build_linux.sh first."
    exit 1
fi

echo "==> Creating staging directory: ${STAGING_DIR}"
rm -rf "${STAGING_DIR}"
mkdir -p "${STAGING_DIR}/usr/lib/klipshare"
mkdir -p "${STAGING_DIR}/usr/bin"
mkdir -p "${STAGING_DIR}/usr/share/applications"
mkdir -p "${STAGING_DIR}/DEBIAN"

echo "==> Copying bundle..."
cp -r "${BUNDLE_DIR}/." "${STAGING_DIR}/usr/lib/klipshare/"

echo "==> Creating launcher wrapper..."
cat > "${STAGING_DIR}/usr/bin/klipshare" <<'EOF'
#!/bin/sh
exec /usr/lib/klipshare/klipshare "$@"
EOF
chmod 755 "${STAGING_DIR}/usr/bin/klipshare"

echo "==> Copying .desktop file..."
cp packaging/klipshare.desktop "${STAGING_DIR}/usr/share/applications/"

echo "==> Writing DEBIAN/control..."
INSTALLED_SIZE=$(du -sk "${STAGING_DIR}/usr" | cut -f1)
cat > "${STAGING_DIR}/DEBIAN/control" <<EOF
Package: klipshare
Version: ${VERSION}
Architecture: ${ARCH}
Maintainer: klipshare
Installed-Size: ${INSTALLED_SIZE}
Depends: libfuse2 | libfuse3-3
Description: Clipboard sync to macOS via shared SMB folder
 Klipshare watches your Linux clipboard and writes content to a
 configured folder (typically an SMB-mounted Mac share). Text,
 images, and files are all supported.
EOF

echo "==> Building .deb..."
dpkg-deb --build --root-owner-group "${STAGING_DIR}" "dist/${PKG_NAME}.deb"
rm -rf "${STAGING_DIR}"

echo ""
echo "Package ready: dist/${PKG_NAME}.deb"
echo "Install with:  sudo apt install ./dist/${PKG_NAME}.deb"
echo "Remove with:   sudo apt remove klipshare"

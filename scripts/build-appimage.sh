#!/usr/bin/env bash
# Build the self-extracting AppImage installer for FoxPen USB.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."

appimagetool=${APPIMAGETOOL:-appimagetool}
if [ ! -x "$(command -v "$appimagetool" 2>/dev/null || true)" ]; then
    echo "appimagetool not found. Set APPIMAGETOOL or add it to PATH." >&2
    exit 1
fi

version=$(sed -n 's/.*displayVersion: "\([0-9][0-9.]*\)".*/\1/p' \
    FoxPen.swiftpm/Package.swift | head -1)
if [ -z "$version" ]; then
    echo "Could not read the version from Package.swift." >&2
    exit 1
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
appdir="$tmp/FoxPen.AppDir"
payload="$appdir/usr/share/foxpen"
mkdir -p "$payload/share"

install -m 755 packaging/appimage/AppRun "$appdir/AppRun"
install -m 644 packaging/appimage/foxpen-installer.desktop "$appdir/foxpen-installer.desktop"
install -m 644 share/foxpen.svg "$appdir/foxpen.svg"
install -m 644 install.sh install-deps.sh foxpen.py foxpen_ui.py "$payload/"
install -m 755 foxpen_gui.py foxpen_watch.py "$payload/"
install -m 644 share/foxpen.svg "$payload/share/foxpen.svg"

outdir=${OUTDIR:-dist}
mkdir -p "$outdir"
out="$outdir/FoxPen-USB-${version}-x86_64.AppImage"
rm -f "$out" "$out.sha256"

ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 \
    "$appimagetool" --no-appstream "$appdir" "$out"

(cd "$outdir" && sha256sum "FoxPen-USB-${version}-x86_64.AppImage") > "$out.sha256"
echo
ls -lh "$out" "$out.sha256"
cat "$out.sha256"

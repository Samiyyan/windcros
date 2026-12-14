#!/usr/bin/env bash
# Build the macOS DMG: PyInstaller .app bundle, ad-hoc signed, packed in a DMG.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="${VERSION:-$(cat VERSION)}"

python3 -m PyInstaller windcros.spec --noconfirm --clean --workpath build/pyinstaller-work --distpath dist

test -d dist/Windcros.app
# Ad-hoc signing (a stable Developer ID signature requires a paid Apple
# certificate; ad-hoc lets the app run locally but Gatekeeper will warn
# for downloaded copies — documented in the README).
codesign --force --deep -s - dist/Windcros.app

rm -rf dist-artifacts dist/dmg-staging
mkdir -p dist-artifacts dist/dmg-staging
cp -R dist/Windcros.app dist/dmg-staging/
ln -s /Applications dist/dmg-staging/Applications

hdiutil create -volname "Windcros" -srcfolder dist/dmg-staging \
  -ov -format UDZO "dist-artifacts/Windcros-${VERSION}.dmg"

# Direct-download portable archive: unzip and open Windcros.app right away
# (ditto preserves the app bundle's metadata/resource forks).
ditto -ck --keepParent dist/Windcros.app "dist-artifacts/Windcros-${VERSION}-macos-portable.zip"
ls -lh dist-artifacts

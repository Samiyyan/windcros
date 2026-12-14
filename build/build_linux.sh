#!/usr/bin/env bash
# Build the Linux AppImage: PyInstaller onedir bundle wrapped in an AppImage.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="${VERSION:-$(cat VERSION)}"
export ARCH="${ARCH:-x86_64}"

python3 -m PyInstaller windcros.spec --noconfirm --clean --workpath build/pyinstaller-work --distpath dist

rm -rf dist/AppDir dist-artifacts
mkdir -p dist-artifacts \
  dist/AppDir/usr/bin \
  dist/AppDir/usr/share/applications \
  dist/AppDir/usr/share/icons/hicolor/256x256/apps

cp -r dist/Windcros dist/AppDir/usr/bin/Windcros
cp assets/icon-256.png dist/AppDir/usr/share/icons/hicolor/256x256/apps/windcros.png
cp build/windcros.desktop dist/AppDir/usr/share/applications/windcros.desktop
cp build/windcros.desktop dist/AppDir/windcros.desktop
cp assets/icon-256.png dist/AppDir/windcros.png

cat > dist/AppDir/AppRun <<'EOS'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
BUNDLE="$HERE/usr/bin/Windcros"
if [ -d "$BUNDLE/_internal" ]; then
  export LD_LIBRARY_PATH="$BUNDLE/_internal:$BUNDLE/_internal/PyQt6/Qt6/lib:$BUNDLE${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  export QT_PLUGIN_PATH="$BUNDLE/_internal/PyQt6/Qt6/plugins${QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}"
  if [ -x "$BUNDLE/_internal/PyQt6/Qt6/libexec/QtWebEngineProcess" ]; then
    export QTWEBENGINEPROCESS_PATH="$BUNDLE/_internal/PyQt6/Qt6/libexec/QtWebEngineProcess"
  elif [ -x "$BUNDLE/_internal/PyQt6/Qt6/bin/QtWebEngineProcess" ]; then
    export QTWEBENGINEPROCESS_PATH="$BUNDLE/_internal/PyQt6/Qt6/bin/QtWebEngineProcess"
  fi
  export QTWEBENGINE_RESOURCES_PATH="$BUNDLE/_internal/PyQt6/Qt6/resources"
  export QTWEBENGINE_LOCALES_PATH="$BUNDLE/_internal/PyQt6/Qt6/translations/qtwebengine_locales"
fi
exec "$BUNDLE/Windcros" "$@"
EOS
chmod +x dist/AppDir/AppRun

if [ ! -x build/appimagetool ]; then
  curl -L -o build/appimagetool \
    "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${ARCH}.AppImage"
  chmod +x build/appimagetool
fi

# FUSE may be unavailable in minimal containers; extract-and-run avoids it.
./build/appimagetool --appimage-extract-and-run dist/AppDir "dist-artifacts/Windcros-${VERSION}-${ARCH}.AppImage"
chmod +x "dist-artifacts/Windcros-${VERSION}-${ARCH}.AppImage"

# Direct-download portable archive: extract and run ./Windcros/Windcros —
# no chmod/installer step needed (tar preserves the executable bit).
tar -czf "dist-artifacts/Windcros-${VERSION}-linux-portable.tar.gz" -C dist Windcros
ls -lh dist-artifacts

#!/bin/bash
# build_app.sh — costruisce Spese.app e la installa in /Applications.
# Rilanciare questo script per reinstallare/aggiornare l'app.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="/Applications/Spese.app"

# 1. Icona: PNG -> iconset -> icns
/opt/anaconda3/bin/python3 "$HERE/make_icon.py"
ICONSET="$HERE/spese.iconset"
rm -rf "$ICONSET" && mkdir "$ICONSET"
for sz in 16 32 128 256 512; do
    sips -z $sz $sz "$HERE/spese_1024.png" --out "$ICONSET/icon_${sz}x${sz}.png" >/dev/null
    sips -z $((sz*2)) $((sz*2)) "$HERE/spese_1024.png" --out "$ICONSET/icon_${sz}x${sz}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$HERE/spese.icns"
rm -rf "$ICONSET" "$HERE/spese_1024.png"

# 2. Bundle
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$HERE/Info.plist" "$APP/Contents/Info.plist"
cp "$HERE/launcher.sh" "$APP/Contents/MacOS/spese"
chmod +x "$APP/Contents/MacOS/spese"
cp "$HERE/spese.icns" "$APP/Contents/Resources/spese.icns"

# 3. Rinfresca la cache icone del Finder per il bundle
touch "$APP"
echo "Installata: $APP"

#!/bin/sh
# Make dist/order-to-label.app and its zip. Needs a Mac and uv (https://docs.astral.sh/uv).
set -e
cd "$(dirname "$0")/.."
# Not in this folder: iCloud adds hidden data to files on the Desktop and signing refuses it.
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
# uv's own Python works on any Mac. One from Homebrew needs Homebrew there too.
uv run --no-project --managed-python --python 3.12 --with pyinstaller==6.22.3 pyinstaller \
  --noconfirm --clean --log-level WARN --windowed --name order-to-label --icon "$PWD/mac/icon.icns" \
  --osx-bundle-identifier io.github.martin-rosende.order-to-label --add-data "$PWD/pages:pages" \
  --specpath "$out" --workpath "$out/work" --distpath "$out/dist" order_to_label.py
app=$out/dist/order-to-label.app
# The page is the window, so there is no Dock icon.
plutil -replace LSUIElement -bool true "$app/Contents/Info.plist"
# A Mac opens an app only once, so a second double click would do nothing. This small script
# starts the program and ends, so each double click runs and shows the page again.
mv "$app/Contents/MacOS/order-to-label" "$app/Contents/MacOS/program"
printf '#!/bin/sh\n"$(dirname "$0")/program" >/dev/null 2>&1 </dev/null &\n' > "$app/Contents/MacOS/order-to-label"
chmod +x "$app/Contents/MacOS/order-to-label"
codesign --force --deep --sign - "$app"
mkdir -p dist
rm -rf dist/order-to-label.app
ditto "$app" dist/order-to-label.app
ditto -c -k --keepParent "$app" dist/order-to-label-mac.zip

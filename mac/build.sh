#!/bin/sh
# Make dist/order-to-label.app and its zip. Needs a Mac with Xcode's tools and uv (https://docs.astral.sh/uv).
set -e
cd "$(dirname "$0")/.."
# Not in this folder: iCloud adds hidden data to files on the Desktop and signing refuses it.
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
# uv's own Python works on any Mac. One from Homebrew needs Homebrew there too.
uv run --no-project --managed-python --python 3.12 --with pyinstaller==6.22.3 pyinstaller \
  --noconfirm --clean --log-level WARN --windowed --name order-to-label --icon "$PWD/mac/icon.icns" \
  --osx-bundle-identifier io.github.martin-rosende.order-to-label --add-data "$PWD/app/pages:app/pages" \
  --specpath "$out" --workpath "$out/work" --distpath "$out/dist" order_to_label.py
app=$out/dist/order-to-label.app
# The window is a small Swift program. It starts the Python one, which is next to it.
mv "$app/Contents/MacOS/order-to-label" "$app/Contents/MacOS/program"
swiftc -O -target "$(uname -m)-apple-macos13" mac/window.swift -o "$app/Contents/MacOS/order-to-label"
plutil -replace NSAppTransportSecurity -json '{"NSAllowsLocalNetworking": true}' "$app/Contents/Info.plist"
plutil -replace LSMinimumSystemVersion -string 13.0 "$app/Contents/Info.plist"
plutil -replace CFBundleShortVersionString -string 1.0 "$app/Contents/Info.plist"
codesign --force --deep --sign - "$app"
mkdir -p dist
rm -rf dist/order-to-label.app
ditto "$app" dist/order-to-label.app
ditto -c -k --keepParent "$app" dist/order-to-label-mac.zip

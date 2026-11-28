#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

uuid="raindrop-clock@tos-kamiya.github.com"
zip="${uuid}.shell-extension.zip"

# digits.json and digits-OFL.txt link to the Python package's data;
# copy the files they point to, since the zip would keep only the links
src="$(mktemp -d)"
trap 'rm -rf "$src"' EXIT
cp -rL metadata.json extension.js prefs.js sim.js glyph.js render.js digits.json digits-OFL.txt schemas "$src/"

gnome-extensions pack "$src" --force --out-dir=. \
    --extra-source=sim.js --extra-source=glyph.js --extra-source=render.js \
    --extra-source=digits.json --extra-source=digits-OFL.txt
gnome-extensions install --force "$zip"
rm -f "$zip"

cat <<MSG
Installed ${uuid}.

On Wayland, log out and back in after the first install, then enable it:
  gnome-extensions enable ${uuid}
MSG

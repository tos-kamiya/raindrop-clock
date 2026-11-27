#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

uuid="raindrop-clock@tos-kamiya.github.com"
zip="${uuid}.shell-extension.zip"

gnome-extensions pack --force --extra-source=sim.js --extra-source=glyph.js --extra-source=render.js
gnome-extensions install --force "$zip"
rm -f "$zip"

cat <<MSG
Installed ${uuid}.

On Wayland, log out and back in after the first install, then enable it:
  gnome-extensions enable ${uuid}
MSG

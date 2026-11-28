# raindrop-clock Release Notes

## 0.5.1 - 2026-11-28

- The digits use the old-style figures of Alegreya Sans SC: 5 sits low and 6
  stands tall, so 5 and 6, and 8 and 9, are easier to tell apart in water.
- The digits are bundled as images of their shapes instead of a font file,
  so no font is needed to draw them.
- The experimental GNOME Shell extension draws the same digits as the app
  (it used Inter, when installed). Install it again with
  `gnome-shell-extension/install.sh` to update it.

## 0.5.0 - 2026-11-28

- The digits are drawn in a bundled font, a digit subset of Alegreya Sans SC
  (SIL Open Font License), so they look the same on every system and 5 and
  6, and 8 and 9, are easier to tell apart once they turn into water.
  Before, the clock used a bold sans-serif font installed on the system,
  such as DejaVu Sans Bold.
- A web version runs in the browser:
  https://tos-kamiya.github.io/raindrop-clock/ (scene theme only).
- The experimental GNOME Shell extension draws the digits in Inter Medium
  when it is installed, with the open forms of 6 and 9.

## 0.4.1 - 2026-11-28

- All text in the user interface is now in English: the right-click menu
  (Theme, Full Screen, Pause, Debug Overlay, Quit), the `--help` text, and
  the messages printed on the command line.

## 0.4.0 - 2026-11-28

- The default window is wider and shorter: `--window-size` now defaults to
  `960,360` (was `960,540`), and the digits are larger, spanning up to 85%
  of the window width (was 75%). Menu entries added with
  `--install-desktop` without `--window-size` also start at the new size.
- New option `--render-px N` sets the size of the grid used to shade the
  droplets, in pixels (default 2). It must divide `--cell`. Larger values
  are lighter, but droplet edges become coarser.
- An experimental GNOME Shell extension in `gnome-shell-extension/` shows
  the clock on the desktop, with a panel menu and a preferences window
  (tested on GNOME Shell 50). Install it with
  `gnome-shell-extension/install.sh`. It runs inside GNOME Shell and is still
  heavy, so it is not yet recommended for everyday use.

## 0.3.0 - 2026-11-28

- **Breaking:** The project is renamed from waterclock2 to raindrop-clock.
  Start it with `raindrop-clock` or `python -m raindrop_clock`; the
  `waterclock2` command is removed. Uninstall the old package and install
  `raindrop-clock`.
- Install it as an app: `pipx install
  git+https://github.com/tos-kamiya/raindrop-clock`, then
  `raindrop-clock --install-desktop` adds "Raindrop Clock" with an icon to
  the application menu (Linux). Options given together, such as `--theme`
  or `--window-size`, are used when it starts from the menu.
  `--uninstall-desktop` removes the menu entry.
- Add the `raindrop-clock-gui` command for shortcuts and launchers. On
  Windows it starts without opening a console window.
- The window now has an app icon.
- The project URLs in the package metadata point to the GitHub repository.

## 0.2.0 - 2026-11-28

- Add `--background IMAGE` to use an image file (PNG, JPEG, and so on) as
  the scene behind the fogged glass instead of the generated one. The image
  keeps its aspect ratio, is scaled to cover the window, and is cropped
  around its center. An unreadable file is an error. The option applies to
  the `scene` theme only; with a transparent theme it is ignored with a
  warning.
- Add `--window-size W,H` (for example `--window-size 800,600`; `800x600`
  is also accepted). `--size` keeps working as an alias.
- `--seed` also reproduces the generated background scene.

## 0.1.0 - 2026-11-28

- First release. A desktop clock that shows the time (`HH:MM`) with water on
  slanted glass: raindrops land at random places, mostly stay still and
  occasionally slide down, and water collects on the digits. When the minute
  changes, the old digits bead up and drip away while the new ones fill in.
  Random variations make every minute look different.
- The water is simulated on a grid where one cell is the smallest droplet;
  droplets move one cell at a time. The load does not depend on the window
  size (the simulation runs at about 960x540 and is scaled to the window).
- Frameless window by default: drag to move, drag the bottom-right corner to
  resize, right-click for the menu, double-click or F11 for full screen.
  Use `--window-frame window` for a normal window frame.
- Themes: `scene` (a bright scene behind fogged glass, default) and
  `transparent-10` .. `transparent-90` (fogged glass in front of the desktop;
  the number is the fog opacity, `transparent` means `transparent-40`). The
  theme can also be changed from the right-click menu. The transparent themes
  need a desktop environment that supports translucent windows.
- Options: `--size`, `--fullscreen`, `--cell` (droplet size, default 8 px),
  `--fps` (updates per second, default 15), `--warmup` (seconds simulated
  before the window appears so the time is readable at once, default 40),
  `--seed`, `--debug`, and `--screenshot` to save a PNG without showing a
  window.
- Keys: Space to pause, D for the debug view, Esc or Q to quit.
- Requires Python 3.11 or later, PySide6, and NumPy. Start with
  `waterclock2` or `python -m waterclock2`.

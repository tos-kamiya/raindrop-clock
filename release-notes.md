# waterclock2 Release Notes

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

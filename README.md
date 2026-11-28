# raindrop-clock

[日本語版 README](README_ja-JP.md)

A desktop clock that tells the time (`HH:MM`) with water on slanted glass. Raindrops land on the glass, slide down, and gather on the digits.

![raindrop-clock web version in a browser](screenshot-web.png)

**Try it in your browser: <https://tos-kamiya.github.io/raindrop-clock/>**

- The water is simulated on a grid of cells. One cell is the smallest droplet, and droplets move one cell at a time.
- Raindrops land at random places on the glass. Most of the time they stay still, and now and then they slide down.
- Water clings to the digits (they are hydrophilic), and the water gathered there forms the time. When the minute changes, the old digits bead up and drip away while the new digits fill in.
- Positions and shapes vary randomly every time, so the same picture never appears twice.

## Try It in a Browser

A web version runs at <https://tos-kamiya.github.io/raindrop-clock/>. It has the `scene` theme only and fills the browser window. Double-click it or press F for full screen, and press Space to pause.

## Requirements

- Python 3.11 or later
- PySide6 and NumPy (installed automatically)
- Linux desktop (X11 or Wayland). Developed and tested on Ubuntu with Wayland.

## Installation

Install it from [PyPI](https://pypi.org/project/raindrop-clock/) as a command with [pipx](https://pipx.pypa.io/):

```console
pipx install raindrop-clock
```

Then add it to your desktop's application menu (it appears as "Raindrop Clock"):

```console
raindrop-clock --install-desktop
```

This writes a desktop entry and an icon under `~/.local/share` (or `$XDG_DATA_HOME`). Options given together are used when it starts from the menu, for example `raindrop-clock --install-desktop --theme transparent-70 --window-size 800,600`. Run it again to change them.

You can also start it from a terminal with `raindrop-clock [options]`.

`raindrop-clock-gui` is the same program for starting from a shortcut or launcher: on Windows it starts without opening a console window (Windows is not tested). `--install-desktop` is for Linux only.

To uninstall:

```console
raindrop-clock --uninstall-desktop
pipx uninstall raindrop-clock
```

## GNOME Shell Extension (Experimental)

`gnome-shell-extension/` contains a version of the clock that runs as a GNOME Shell extension. It shows the clock on the desktop just above the wallpaper (or in front of windows), and needs no Python. It is experimental: it is tested only on GNOME Shell 50, and because it runs inside GNOME Shell, it uses CPU time of the shell itself (roughly a fifth of a CPU core) and may make animations stutter.

To install, get the source and run the install script (it uses the `gnome-extensions` command that comes with GNOME Shell):

```console
git clone https://github.com/tos-kamiya/raindrop-clock
cd raindrop-clock/gnome-shell-extension
./install.sh
```

On Wayland, log out and back in after the first install. Then enable it, either in the Extensions app or with:

```console
gnome-extensions enable raindrop-clock@tos-kamiya.github.com
```

Drag the clock to move it. Right-click it, or choose Settings from its panel menu, to open the settings (theme, fog opacity, size, in front of windows, reset position). The panel menu also has the theme and size presets (S 480×180, M 720×270, L 960×360).

To update, pull the source, run `./install.sh` again, and log out and back in. To uninstall:

```console
gnome-extensions uninstall raindrop-clock@tos-kamiya.github.com
```

## Controls

| Action | Effect |
|---|---|
| Left drag | Move the window (frameless mode) |
| Drag the bottom-right corner | Resize the window (frameless mode) |
| Right click | Menu (Theme, Full Screen, Pause, Debug Overlay, Quit) |
| Double click / F11 | Toggle full screen |
| Space | Pause |
| D | Debug view (digit mask and fill rate) |
| T | Advance the clock by one minute (only in the debug view) |
| Esc / Q | Quit |

## Options

| Option | Description |
|---|---|
| `--window-frame {frameless,window}` | Frameless window (default) or a normal window frame |
| `--theme scene` | A bright scene behind fogged glass (default) |
| `--theme transparent-N` | Fogged glass in front of the desktop. N is the fog opacity (10 to 90, in steps of 10). `transparent` means `transparent-40` |
| `--window-size W,H` | Window size (default `960,360`). `800x600` is also accepted, and `--size` is an alias |
| `--background IMAGE` | Image file (PNG, JPEG, and so on) to use as the scene for the `scene` theme. It keeps its aspect ratio, is scaled to cover the window, and is cropped around its center. Without it, a scene is generated |
| `--fullscreen` | Start in full screen |
| `--cell N` | Size of a cell (the smallest droplet) in pixels, an even number (default 8). Smaller is finer but heavier |
| `--render-px N` | Size of the grid used to shade the droplets, in pixels (default 2). It must divide `--cell`. Larger is lighter, but droplet edges become coarser |
| `--fps N` | Updates per second (default 15). Lower is lighter |
| `--warmup SEC` | Seconds to simulate before the window appears, so the time is readable right away (default 40) |
| `--seed N` | Random seed. Reproduces the droplet movement and the generated scene |
| `--screenshot PATH` | Save a PNG without showing a window, then exit (`--screenshot-after SEC` runs the simulation longer first) |
| `--install-desktop` | Add it to the application menu, using the other options given together. See [Installation](#installation) |
| `--uninstall-desktop` | Remove it from the application menu |

Examples:

```console
raindrop-clock --theme transparent-70
raindrop-clock --background ~/Pictures/photo.jpg --window-size 800,600
raindrop-clock --window-frame window --fullscreen
```

The amount of computation does not depend on the window size: the simulation runs at a fixed resolution with the area of about 960x540, shaped to the window's aspect ratio, and is scaled to the window.

### Transparent Themes

With `--theme transparent-N`, the background is fogged glass in front of your desktop; wet trails and droplets clear the fog so the desktop shows through. This needs a desktop environment (compositor) that supports translucent windows.

### Troubleshooting

On X11, Qt may fail to start with `Could not load the Qt platform plugin "xcb"`. Install `libxcb-cursor0`:

```console
sudo apt install libxcb-cursor0
```

## Development

```console
git clone https://github.com/tos-kamiya/raindrop-clock
cd raindrop-clock
uv sync --extra dev
uv run raindrop-clock
uv run pytest
```

The web version is in `web/`. It shares the simulation and rendering code (`sim.js`, `render.js`) with the GNOME Shell extension through symbolic links. To try it locally, run `python3 -m http.server -d web` and open <http://localhost:8000/>. Pushing changes to `main` publishes it to GitHub Pages.

`experiments/` contains the experiments made during development (pygame versions). See [AGENTS.md](AGENTS.md) for repository guidelines and [release-notes.md](release-notes.md) for the release history.

## License

`raindrop-clock` is distributed under the terms of the [MIT](https://spdx.org/licenses/MIT.html) license.

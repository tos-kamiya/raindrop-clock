# raindrop-clock

A desktop clock that tells the time (`HH:MM`) with water on slanted glass.
Raindrops land on the glass, slide down, and gather on the digits.

For details on options, themes, and the experimental GNOME Shell extension,
see the [README on GitHub](https://github.com/tos-kamiya/raindrop-clock#readme).
You can also [try it in your browser](https://tos-kamiya.github.io/raindrop-clock/).

<p align="center">
  <a href="https://pypi.org/project/raindrop-clock/">
    <img alt="PyPI version" src="https://img.shields.io/pypi/v/raindrop-clock" />
  </a>
  <a href="https://www.python.org/">
    <img alt="Python 3.11-3.14" src="https://img.shields.io/badge/Python-3.11--3.14-3776AB?logo=python&logoColor=white" />
  </a>
</p>

![raindrop-clock screenshot](https://github.com/tos-kamiya/raindrop-clock/blob/main/screenshot-web.png?raw=True)

- The water is simulated on a grid of cells. One cell is the smallest droplet,
  and droplets move one cell at a time.
- Water clings to the digits, and the water gathered there forms the time.
  When the minute changes, the old digits bead up and drip away while the new
  digits fill in.
- Themes: a bright scene behind fogged glass (default), or fogged glass in
  front of your desktop (`--theme transparent-N`).

## Requirements

- Python 3.11 or later
- PySide6 and NumPy (installed automatically)
- Linux desktop (X11 or Wayland). Developed and tested on Ubuntu with Wayland.

## Installation

Install it as a command with [pipx](https://pipx.pypa.io/):

```console
pipx install raindrop-clock
```

Then add it to your desktop's application menu (it appears as "Raindrop Clock"):

```console
raindrop-clock --install-desktop
```

You can also start it from a terminal with `raindrop-clock [options]`.
Run `raindrop-clock --help` for the complete list of options.

To uninstall:

```console
raindrop-clock --uninstall-desktop
pipx uninstall raindrop-clock
```

## License

raindrop-clock is released under the MIT License.

# Repository Guidelines

## Project Structure
- `src/raindrop_clock/`: Main package.
  - `app.py`: command-line entry point (`raindrop-clock`, `python -m raindrop_clock`).
  - `window.py`: Qt window (frameless / translucent, menu, input).
  - `simulation.py`: cell-based water simulation (NumPy only).
  - `render.py`: renders the simulation to RGBA arrays (NumPy only).
  - `glyph.py`: digit masks, drawn from the digit grids in `data/digits.json` (NumPy only).
  - `config.py`: parameters and their conversion for cell size / update rate.
  - `imaging.py`: noise, blur, and background scene helpers.
  - `desktop.py`: desktop entry and icon for the application menu (`--install-desktop`; no Qt).
  - `data/`: package data (the app icon `raindrop-clock.svg`; `digits.json`, coverage grids of the digits and the colon, with its license `digits-OFL.txt`).
- `gnome-shell-extension/`: experimental GNOME Shell extension (GJS ports of the simulation, rendering and digit masks, `prefs.js`, `install.sh`). `digits.json` and `digits-OFL.txt` are symbolic links to the package data; `install.sh` copies the files they point to. Keep its look in step with the Python package.
- `web/`: web version for GitHub Pages (`scene` theme only). `sim.js`, `render.js` and `glyph.js` are symbolic links to the GNOME Shell extension's files, and `digits.json` and `digits-OFL.txt` to the package data. Deployed by `.github/workflows/pages.yml`.
- `tools/`: `make_digit_grid.py` rasterizes the digits and the colon of Alegreya Sans SC Medium (OFL, old-style figures) into `data/digits.json`. All three versions draw the digits from it, so none needs a font at run time.
- `tests/`: `test_*.py`. Qt runs with `QT_QPA_PLATFORM=offscreen` (see `conftest.py`).
- `experiments/`: development experiments (pygame). Not part of the package.

## Documentation Roles
- `README.md`: user-facing overview, usage, options (English).
- `README_ja-JP.md`: Japanese version of `README.md`. When changing one README, update the other in the same change so both describe the same behavior and options.
- `README-pypi.md`: short README shown on PyPI (package summary, install, links to GitHub). Update it only when the package summary or install-facing text changes. Use absolute URLs for images and links.
- `screenshot-web.png`: screenshot of the web version, shown at the top of both READMEs.
- `screenshot1.png`: screenshot of the desktop app, shown in `README-pypi.md`.
- `release-notes.md`: user-facing public release history. Keep it focused on shipped behavior changes.
- Keep these roles separate; do not put internal design notes or session logs in them.

## Build, Test, and Development Commands
- Set up: `uv sync --extra dev`
- Run: `uv run raindrop-clock [options]`
- Tests: `uv run pytest`
- Screenshot without a window: `uv run raindrop-clock --screenshot out.png [--theme ...]`

## Coding Style
- Python 3.11+, PEP 8, 4-space indentation, type hints where practical.
- Keep `simulation.py` and `render.py` free of Qt so they stay testable and fast.
- Keep per-frame work light; the default is 15 updates per second at a fixed logical resolution.

## Commits
- Use Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`, `refactor:`).
- Subject: imperative, concise, no trailing period (about 50 characters or less). Body: short bullets, wrapped at about 72 characters.
- One logical change per commit.

## Versioning and Release Notes
- The version is in `src/raindrop_clock/__about__.py`.
- When bumping the version, add the corresponding entry to `release-notes.md` in the same commit, unless the bump is purely internal and intentionally undocumented.
- When drafting an entry, review the whole change set back to the previous version-bump commit (`git log <previous-bump>..HEAD`), not only the latest commit.
- Format of `release-notes.md`:
  - Title: `# raindrop-clock Release Notes`.
  - One section per version, newest first: `## X.Y.Z - YYYY-MM-DD`.
  - Bulleted list, written in English, for users: describe what changed in behavior, options, defaults, and requirements. Leave out internal refactoring, tests, and experiments unless they change what users see.
  - Mention new or changed options and defaults by name (for example `--fps`, default 15).
  - Mark incompatible changes with `**Breaking:**` at the start of the bullet and say how to migrate.
- Version numbers follow semantic versioning: patch for fixes, minor for new features or changed defaults, major for incompatible changes (while below 1.0, incompatible changes may bump the minor version, marked as Breaking).

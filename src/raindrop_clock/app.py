# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""コマンドラインの入口."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from .__about__ import __version__
from .config import Config
from .window import OPACITY_STEPS, parse_theme

THEMES = ["scene", "transparent"] + [f"transparent-{v}" for v in OPACITY_STEPS]


def parse_window_size(s: str) -> tuple[int, int]:
    """'800,600' (または '800x600') を (幅, 高さ) にする."""
    parts = s.lower().replace("x", ",").split(",")
    try:
        w, h = (int(v) for v in parts)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected W,H (for example 800,600): {s}") from None
    if w <= 0 or h <= 0:
        raise argparse.ArgumentTypeError(f"width and height must be positive: {s}")
    return w, h


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="raindrop-clock",
        description="A clock whose digits are drawn by raindrops running down a slanted window pane",
    )
    ap.add_argument("--window-frame", choices=["frameless", "window"], default="frameless",
                    help="frameless: no frame (drag to move, drag the bottom-right corner to resize) / window: a normal frame (default: frameless)")
    ap.add_argument("--theme", choices=THEMES, default="scene", metavar="{scene,transparent,transparent-10..90}",
                    help="scene: a bright scene behind fogged glass / transparent-N: fogged glass in front of the desktop, with N%% fog opacity (default: scene)")
    ap.add_argument("--window-size", "--size", dest="window_size", type=parse_window_size, default=(960, 360),
                    metavar="W,H", help="window size, for example 800,600 or 800x600 (default: 960,360)")
    ap.add_argument("--background", metavar="IMAGE",
                    help="image file (PNG, JPEG, ...) to use as the scene of the scene theme; a scene is generated if omitted")
    ap.add_argument("--fullscreen", action="store_true", help="start in full screen")
    ap.add_argument("--cell", type=int, default=8, help="size of a cell, the smallest droplet, in pixels; an even number (default: 8)")
    ap.add_argument("--render-px", type=int, default=2,
                    help="size of the grid used to shade the droplets, in pixels; must divide --cell. Larger is lighter but coarser (default: 2)")
    ap.add_argument("--fps", type=float, default=15, help="updates per second (default: 15)")
    ap.add_argument("--warmup", type=float, default=40, help="seconds to simulate before the window appears (default: 40)")
    ap.add_argument("--seed", type=int, default=None, help="random seed; reproduces the droplet movement and the generated scene")
    ap.add_argument("--debug", action="store_true", help="show debug overlays (digit mask, coverage); the T key advances the time by 1 minute")
    ap.add_argument("--screenshot", metavar="PATH", help="save a PNG without showing a window, then exit")
    ap.add_argument("--screenshot-after", type=float, default=0, metavar="SEC",
                    help="seconds to simulate further before --screenshot (default: 0)")
    ap.add_argument("--install-desktop", action="store_true",
                    help="add it to the application menu (desktop entry and icon); it starts with the other options given together")
    ap.add_argument("--uninstall-desktop", action="store_true", help="remove it from the application menu")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return ap


LAUNCH_OPTIONS = ["window_frame", "theme", "window_size", "background", "fullscreen", "cell", "render_px", "fps",
                  "warmup", "seed"]


def launch_options(ap: argparse.ArgumentParser, args: argparse.Namespace) -> list[str]:
    """既定値から変えた起動オプションを、コマンドラインの形に戻す (メニューからの起動用)."""
    opts: list[str] = []
    for dest in LAUNCH_OPTIONS:
        value = getattr(args, dest)
        if value == ap.get_default(dest):
            continue
        flag = "--" + dest.replace("_", "-")
        if isinstance(value, bool):
            opts.append(flag)
        elif dest == "window_size":
            opts += [flag, f"{value[0]},{value[1]}"]
        elif dest == "background":
            opts += [flag, str(Path(value).expanduser().resolve())]
        else:
            opts += [flag, f"{value:g}" if isinstance(value, float) else str(value)]
    return opts


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.cell < 2 or args.cell % 2:
        print("--cell must be an even number of 2 or more", file=sys.stderr)
        return 2
    if args.render_px < 1 or args.cell % args.render_px:
        print("--render-px must be 1 or more and divide --cell", file=sys.stderr)
        return 2
    if args.install_desktop or args.uninstall_desktop:
        if args.install_desktop and args.uninstall_desktop:
            print("--install-desktop and --uninstall-desktop cannot be used together", file=sys.stderr)
            return 2
        if args.screenshot:
            print("--screenshot cannot be used with --install-desktop or --uninstall-desktop", file=sys.stderr)
            return 2
        if not sys.platform.startswith("linux"):
            print("--install-desktop and --uninstall-desktop are for Linux desktops", file=sys.stderr)
            return 2
        from . import desktop

        if args.uninstall_desktop:
            removed = desktop.uninstall()
            for p in removed:
                print(f"Removed: {p}")
            if not removed:
                print("Not installed")
            return 0
        if args.background and not Path(args.background).expanduser().is_file():
            print(f"Background image not found: {args.background}", file=sys.stderr)
            return 2
        for p in desktop.install(launch_options(ap, args)):
            print(f"Wrote: {p}")
        return 0
    if args.screenshot:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtCore import QLoggingCategory
    from PySide6.QtWidgets import QApplication

    from .window import ClockWindow

    # Wayland の文字入力 (text-input-v3) が、フォーカスのない瞬間に無害な警告を出し続ける
    # (Qt 側の既知の不具合)。この時計は文字入力を使わないので表示しない。
    # 環境変数 QT_LOGGING_RULES で指定した場合はそちらが優先される。
    QLoggingCategory.setFilterRules("qt.qpa.wayland.textinput=false")

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("raindrop-clock")
    # Wayland ではこの名前 (app_id) でデスクトップエントリと結び付き、メニューのアイコンが使われる
    app.setDesktopFileName("raindrop-clock")
    from PySide6.QtGui import QIcon

    from .desktop import ICON_SOURCE

    app.setWindowIcon(QIcon(str(ICON_SOURCE)))
    cfg = replace(Config.create(args.cell, args.fps), render_px=args.render_px, **parse_theme(args.theme))
    background = None
    if args.background:
        from PySide6.QtGui import QImage

        background = QImage(args.background)
        if background.isNull():
            print(f"Cannot load the background image: {args.background}", file=sys.stderr)
            return 2
        if cfg.theme != "scene":
            print("--background is used only with the scene theme; ignored for transparent themes", file=sys.stderr)
    win = ClockWindow(cfg, frameless=args.window_frame == "frameless", warmup=args.warmup, seed=args.seed,
                      debug=args.debug, background=background)
    win.resize(*args.window_size)

    if args.screenshot:
        win.rebuild()
        win.sim.run(args.screenshot_after)
        win.refresh_images()
        ok = win.render_image().save(args.screenshot)
        print(args.screenshot if ok else f"Could not save: {args.screenshot}")
        return 0 if ok else 1

    win.showFullScreen() if args.fullscreen else win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

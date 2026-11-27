# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""コマンドラインの入口."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace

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
        raise argparse.ArgumentTypeError(f"幅,高さ の形で指定してください (例: 800,600): {s}") from None
    if w <= 0 or h <= 0:
        raise argparse.ArgumentTypeError(f"幅と高さは正の数にしてください: {s}")
    return w, h


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="raindrop-clock",
        description="斜めのガラスを流れる水滴が時刻を描く時計",
    )
    ap.add_argument("--window-frame", choices=["frameless", "window"], default="frameless",
                    help="frameless: 枠なし (ドラッグで移動、右下の角でサイズ変更) / window: 通常の枠 (既定: frameless)")
    ap.add_argument("--theme", choices=THEMES, default="scene", metavar="{scene,transparent,transparent-10..90}",
                    help="scene: 曇りガラス越しの景色 / transparent-N: デスクトップの前の曇りガラス (曇りの不透明度 N%%) (既定: scene)")
    ap.add_argument("--window-size", "--size", dest="window_size", type=parse_window_size, default=(960, 540),
                    metavar="W,H", help="ウィンドウの大きさ (例: 800,600。800x600 でも可) (既定: 960,540)")
    ap.add_argument("--background", metavar="IMAGE",
                    help="scene テーマの背景に使う画像ファイル (PNG, JPEG など)。省略すると景色を生成する")
    ap.add_argument("--fullscreen", action="store_true", help="全画面で起動する")
    ap.add_argument("--cell", type=int, default=8, help="セルの大きさ = 最小の水滴の大きさ (px, 偶数) (既定: 8)")
    ap.add_argument("--fps", type=float, default=15, help="1秒あたりの更新回数 (既定: 15)")
    ap.add_argument("--warmup", type=float, default=40, help="起動時に先に進めておく秒数 (既定: 40)")
    ap.add_argument("--seed", type=int, default=None, help="乱数のシード。水滴の動きと生成する景色を再現する")
    ap.add_argument("--debug", action="store_true", help="デバッグ表示 (数字のマスク・埋まり率). T キーで 1 分進む")
    ap.add_argument("--screenshot", metavar="PATH", help="ウィンドウを出さずに PNG を保存して終了する")
    ap.add_argument("--screenshot-after", type=float, default=0, metavar="SEC",
                    help="--screenshot の前に、さらに進める秒数 (既定: 0)")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cell < 2 or args.cell % 2:
        print("--cell は 2 以上の偶数にしてください", file=sys.stderr)
        return 2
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
    cfg = replace(Config.create(args.cell, args.fps), **parse_theme(args.theme))
    background = None
    if args.background:
        from PySide6.QtGui import QImage

        background = QImage(args.background)
        if background.isNull():
            print(f"背景の画像を読み込めません: {args.background}", file=sys.stderr)
            return 2
        if cfg.theme != "scene":
            print("--background は scene テーマでのみ使われます (透過テーマでは無視します)", file=sys.stderr)
    win = ClockWindow(cfg, frameless=args.window_frame == "frameless", warmup=args.warmup, seed=args.seed,
                      debug=args.debug, background=background)
    win.resize(*args.window_size)

    if args.screenshot:
        win.rebuild()
        win.sim.run(args.screenshot_after)
        win.refresh_images()
        ok = win.render_image().save(args.screenshot)
        print(args.screenshot if ok else f"保存できませんでした: {args.screenshot}")
        return 0 if ok else 1

    win.showFullScreen() if args.fullscreen else win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

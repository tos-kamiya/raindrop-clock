# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""Rasterize the digits and the colon of a font into src/raindrop_clock/data/digits.json.

The clock draws its digits from these grids (coverage 0..255), so it needs no
font at run time and looks the same in the Python package, the web version and
the GNOME Shell extension. The grids are made from Alegreya Sans SC Medium,
with its default old-style figures: 5 sits low and 6 stands tall, so 5 and 6,
and 8 and 9, stay apart even once they are blurred into water.

Usage (uses PySide6 from the project environment):

    uv run python tools/make_digit_grid.py /path/to/AlegreyaSansSC-Medium.ttf

The font is at https://github.com/google/fonts/tree/main/ofl/alegreyasanssc

digits.json:
    ref_height  height of "8" above the baseline, in grid pixels; the clock
                scales the digits by it
    glyphs      for each character: advance (pen advance), x and y (top-left
                of the grid relative to the pen position on the baseline,
                y downwards), w and h (grid size), data (w * h bytes, row by
                row, base64)
"""

from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QImage, QPainter  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "src/raindrop_clock/data/digits.json"
TEXT = "0123456789:"
REF_HEIGHT = 96  # grid pixels from the baseline to the top of "8"
SS = 4  # supersampling per axis
MARGIN = 2  # empty grid pixels around each glyph


def rasterize(font: QFont, ch: str, scale: float) -> dict:
    """One character as a coverage grid at `scale` grid pixels per font pixel."""
    fm = QFontMetricsF(font)
    ink = fm.tightBoundingRect(ch)  # font pixels, relative to the pen on the baseline
    x0 = int(np.floor(ink.left() * scale)) - MARGIN
    y0 = int(np.floor(ink.top() * scale)) - MARGIN
    w = int(np.ceil(ink.right() * scale)) + MARGIN - x0
    h = int(np.ceil(ink.bottom() * scale)) + MARGIN - y0
    img = QImage(w * SS, h * SS, QImage.Format.Format_Grayscale8)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setFont(font)
    p.setPen(QColor(255, 255, 255))
    p.scale(SS * scale, SS * scale)
    p.drawText(QPointF(-x0 / scale, -y0 / scale), ch)
    p.end()
    buf = np.frombuffer(img.constBits(), np.uint8, count=img.bytesPerLine() * img.height())
    a = buf.reshape(img.height(), img.bytesPerLine())[:, : w * SS].astype(np.float64)
    cov = a.reshape(h, SS, w, SS).mean(axis=(1, 3))
    return {
        "advance": round(fm.horizontalAdvance(ch) * scale, 3),
        "x": x0,
        "y": y0,
        "w": w,
        "h": h,
        "data": base64.b64encode(np.round(cov).astype(np.uint8).tobytes()).decode("ascii"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("font", type=Path, help="AlegreyaSansSC-Medium.ttf")
    args = parser.parse_args()
    app = QGuiApplication([])  # noqa: F841  (needed for fonts)
    fid = QFontDatabase.addApplicationFont(str(args.font))
    if fid < 0:
        raise SystemExit(f"cannot load {args.font}")
    font = QFont()
    font.setFamilies(QFontDatabase.applicationFontFamilies(fid))
    font.setPixelSize(200)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    font.setKerning(False)
    scale = REF_HEIGHT / -QFontMetricsF(font).tightBoundingRect("8").top()
    data = {
        "source": "Alegreya Sans SC Medium, (c) 2013 The Alegreya Sans Project Authors, "
        "SIL Open Font License 1.1 (see digits-OFL.txt); made by tools/make_digit_grid.py",
        "ref_height": REF_HEIGHT,
        "glyphs": {ch: rasterize(font, ch, scale) for ch in TEXT},
    }
    OUTPUT.write_text(json.dumps(data, indent=1) + "\n")
    print(OUTPUT.relative_to(ROOT), OUTPUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()

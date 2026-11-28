# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""時刻の文字列から、ガラス面の「水が留まりやすい」マップを作る.

文字の描画に Qt を使うので、呼ぶ前に QGuiApplication (または QApplication) が必要。
"""

from __future__ import annotations

from functools import cache
from importlib import resources

import numpy as np
from PySide6.QtCore import QByteArray, QPointF
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter

from .imaging import box_blur, value_noise

BBox = tuple[int, int, int, int]  # (x, y, w, h) 格子単位

# 同梱の "Raindrop Alegreya" は Alegreya Sans SC Medium の数字だけのサブセットで、
# 高さのそろった数字 (lnum) を標準にしてある (tools/make_digit_font.py)。5 と 6、
# 8 と 9 が水になっても見分けやすいように。
FONT_FILE = "fonts/RaindropAlegreya-Medium-digits.ttf"
FONT_FAMILIES = ["Raindrop Alegreya", "Inter", "DejaVu Sans", "Liberation Sans", "Arial", "Helvetica", "Sans Serif"]
FONT_FEATURES = ["cv03", "cv04"]  # 同梱フォントが使えず Inter になったとき、開いた 6 と 9 にする
FONT_WEIGHT = 500  # 文字の太さ (400: 標準, 500: 中太, 700: 太字)


@cache
def load_bundled_font() -> bool:
    """同梱フォントをアプリケーションに登録する (1 回だけ). 登録できたら True."""
    data = resources.files("raindrop_clock").joinpath("data", FONT_FILE).read_bytes()
    return QFontDatabase.addApplicationFontFromData(QByteArray(data)) >= 0


def _image_to_array(img: QImage) -> np.ndarray:
    """Grayscale8 の QImage を (h, w) の uint8 配列にする (行末の詰め物を除く)."""
    w, h = img.width(), img.height()
    buf = np.frombuffer(img.constBits(), np.uint8, count=img.bytesPerLine() * h)
    return buf.reshape(h, img.bytesPerLine())[:, :w].copy()


def _render_char(ch: str, font: QFont, gw: int, gh: int, cx: float, cy: float, angle: float, scale: float) -> np.ndarray:
    """1 文字を、中心 (cx, cy)・回転・拡大つきで描いた (gh, gw) の濃淡画像 (0..255)."""
    img = QImage(gw, gh, QImage.Format.Format_Grayscale8)
    img.fill(0)
    fm = QFontMetricsF(font)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setFont(font)
    p.setPen(QColor(255, 255, 255))
    p.translate(cx, cy)
    p.rotate(angle)
    p.scale(scale, scale)
    # 文字の幅の中央・数字の高さの中央を原点に合わせる
    p.drawText(QPointF(-fm.horizontalAdvance(ch) / 2, fm.capHeight() / 2), ch)
    p.end()
    return _image_to_array(img)


def glyph_map(
    text: str,
    gw: int,
    gh: int,
    rng: np.random.Generator,
    *,
    height_frac: float = 0.5,
    width_frac: float = 0.75,
    char_jitter: float = 1.0,
    edge_noise: float = 0.45,
    interior_var: float = 0.4,
) -> tuple[np.ndarray, list[BBox]]:
    """文字列から留まりやすさマップ h (gh, gw, 0..1) と、各文字 (コロン以外) の bbox を作る.

    呼ぶたびに文字ごとの位置・角度・縁の崩れ方がランダムに変わるので、
    同じ数字でも毎回違う形になる。
    """
    load_bundled_font()
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    for tag in FONT_FEATURES:
        font.setFeature(QFont.Tag(tag), 1)
    font.setWeight(QFont.Weight(FONT_WEIGHT))
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    # 大きさ: 数字の高さが gh * height_frac * 0.72、かつ全体の幅が画面の width_frac に収まるように
    font.setPixelSize(100)
    fm = QFontMetricsF(font)
    by_height = gh * height_frac * 0.72 / fm.capHeight()
    by_width = gw * width_frac / max(1.0, sum(fm.horizontalAdvance(ch) for ch in text))
    font.setPixelSize(max(6, int(100 * min(by_height, by_width))))
    fm = QFontMetricsF(font)
    advances = [fm.horizontalAdvance(ch) for ch in text]
    x = (gw - sum(advances)) / 2
    m = np.zeros((gh, gw), np.float64)
    bboxes: list[BBox] = []
    for ch, adv in zip(text, advances):
        angle = rng.uniform(-2.0, 2.0) * char_jitter
        scale = 1.0 + rng.uniform(-0.04, 0.04) * char_jitter
        dx = rng.uniform(-1, 1) * gw * 0.006 * char_jitter
        dy = rng.uniform(-1, 1) * gh * 0.02 * char_jitter
        a = _render_char(ch, font, gw, gh, x + adv / 2 + dx, gh / 2 + dy, angle, scale)
        np.maximum(m, a / 255.0, out=m)
        if ch != ":":
            ys, xs = np.nonzero(a > 128)  # 文字の実際のインク範囲を bbox にする
            if ys.size:
                bboxes.append((int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)))
        x += adv
    m = box_blur(m, max(1, int(gh * 0.01)))
    # 縁をノイズで崩す
    n1 = value_noise((gh, gw), max(2.0, gh * 0.03), rng)
    n2 = value_noise((gh, gw), max(2.0, gh * 0.012), rng)
    h = np.clip((m + edge_noise * (0.6 * n1 + 0.4 * n2 - 0.5) - 0.35) / 0.3, 0, 1)
    # 内部にも濃淡をつける
    n3 = value_noise((gh, gw), max(2.0, gh * 0.05), rng)
    h *= (1 - interior_var) + interior_var * n3
    return h, bboxes


# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""時刻の文字列から、ガラス面の「水が留まりやすい」マップを作る.

数字とコロンの字形は、同梱の data/digits.json の濃淡グリッドから描く (NumPy のみ)。
グリッドは Alegreya Sans SC Medium のオールドスタイル数字から作ったもので
(tools/make_digit_grid.py)、5 は下に、6 は上に出るので、5 と 6、8 と 9 が
水になっても見分けやすい。Web 版と GNOME Shell 拡張も同じグリッドを使う。
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from functools import cache
from importlib import resources

import numpy as np

from .imaging import box_blur, value_noise

BBox = tuple[int, int, int, int]  # (x, y, w, h) 格子単位
Span = tuple[int, int, int, int]  # (y0, y1, x0, x1) 格子単位

SS = 3  # 1 マスあたりの標本数 (各軸)


@dataclass(frozen=True)
class Glyph:
    advance: float  # 送り幅 (グリッドの画素単位)
    x: int  # グリッド左上の位置 (ベースライン上のペン位置から, y は下向き)
    y: int
    cov: np.ndarray  # (h, w) の濃さ 0..1


@cache
def load_digits() -> tuple[float, dict[str, Glyph]]:
    """同梱のグリッドを読む. (8 のベースラインより上の高さ, 文字 -> Glyph)."""
    data = json.loads(resources.files("raindrop_clock").joinpath("data", "digits.json").read_text())
    glyphs = {}
    for ch, g in data["glyphs"].items():
        a = np.frombuffer(base64.b64decode(g["data"]), np.uint8).reshape(g["h"], g["w"])
        glyphs[ch] = Glyph(float(g["advance"]), int(g["x"]), int(g["y"]), a / 255.0)
    return float(data["ref_height"]), glyphs


def _bilinear(cov: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """グリッド座標 (u: 横, v: 縦, 画素の中心が整数) の濃さ. 外側は 0."""
    h, w = cov.shape
    pad = np.pad(cov, 1)  # 外側を 0 にするための余白
    u = np.clip(u + 1, 0, w + 0.999)
    v = np.clip(v + 1, 0, h + 0.999)
    u0 = np.floor(u).astype(np.intp)
    v0 = np.floor(v).astype(np.intp)
    fu, fv = u - u0, v - v0
    u1 = np.minimum(u0 + 1, w + 1)
    v1 = np.minimum(v0 + 1, h + 1)
    top = pad[v0, u0] * (1 - fu) + pad[v0, u1] * fu
    bottom = pad[v1, u0] * (1 - fu) + pad[v1, u1] * fu
    return top * (1 - fv) + bottom * fv


def _render_char(
    g: Glyph, k: float, ref: float, gw: int, gh: int, cx: float, cy: float, angle: float
) -> tuple[np.ndarray, BBox | None, Span] | None:
    """1 文字を、中心 (cx, cy)・回転 angle (度)・倍率 k (マス / グリッド画素) で描く.

    文字の送り幅の中央と、数字の高さ (ref) の中央を (cx, cy) に合わせる。
    戻り値は (描いた範囲 (y0, y1, x0, x1) の濃さ, インクの bbox); 画面外なら None.
    """
    h, w = g.cov.shape
    # 文字の中心を原点にした、グリッドの四隅
    lx = np.array([g.x, g.x + w, g.x, g.x + w]) - g.advance / 2
    ly = np.array([g.y, g.y, g.y + h, g.y + h]) + ref / 2
    t = np.radians(angle)
    c, s = np.cos(t), np.sin(t)
    px = cx + k * (lx * c - ly * s)
    py = cy + k * (lx * s + ly * c)
    x0, x1 = max(0, int(np.floor(px.min()))), min(gw, int(np.ceil(px.max())))
    y0, y1 = max(0, int(np.floor(py.min()))), min(gh, int(np.ceil(py.max())))
    if x1 <= x0 or y1 <= y0:
        return None
    # 各マスの標本点を、文字の座標に戻して濃さを読む
    offs = (np.arange(SS) + 0.5) / SS
    xs = (np.arange(x0, x1)[:, None] + offs).ravel() - cx
    ys = (np.arange(y0, y1)[:, None] + offs).ravel() - cy
    dx, dy = np.meshgrid(xs, ys)
    u = (dx * c + dy * s) / k + g.advance / 2 - g.x - 0.5
    v = (-dx * s + dy * c) / k - ref / 2 - g.y - 0.5
    a = _bilinear(g.cov, u, v).reshape(y1 - y0, SS, x1 - x0, SS).mean(axis=(1, 3))
    ys_in, xs_in = np.nonzero(a > 0.5)  # 文字の実際のインク範囲を bbox にする
    bbox = None
    if ys_in.size:
        bbox = (x0 + int(xs_in.min()), y0 + int(ys_in.min()), int(xs_in.max() - xs_in.min() + 1), int(ys_in.max() - ys_in.min() + 1))
    return a, bbox, (y0, y1, x0, x1)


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
    ref, glyphs = load_digits()
    chars = [glyphs[ch] for ch in text]
    # 大きさ: 数字の高さが gh * height_frac * 0.72、かつ全体の幅が画面の width_frac に収まるように
    by_height = gh * height_frac * 0.72 / ref
    by_width = gw * width_frac / max(1.0, sum(g.advance for g in chars))
    k = min(by_height, by_width)
    advances = [g.advance * k for g in chars]
    x = (gw - sum(advances)) / 2
    m = np.zeros((gh, gw), np.float64)
    bboxes: list[BBox] = []
    for ch, g, adv in zip(text, chars, advances):
        angle = rng.uniform(-2.0, 2.0) * char_jitter
        scale = 1.0 + rng.uniform(-0.04, 0.04) * char_jitter
        dx = rng.uniform(-1, 1) * gw * 0.006 * char_jitter
        dy = rng.uniform(-1, 1) * gh * 0.02 * char_jitter
        r = _render_char(g, k * scale, ref, gw, gh, x + adv / 2 + dx, gh / 2 + dy, angle)
        if r is not None:
            a, bbox, (y0, y1, x0, x1) = r
            np.maximum(m[y0:y1, x0:x1], a, out=m[y0:y1, x0:x1])
            if ch != ":" and bbox is not None:
                bboxes.append(bbox)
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

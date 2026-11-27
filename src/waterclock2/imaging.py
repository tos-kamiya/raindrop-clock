# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""画像処理の小道具: ノイズ・ぼかし・背景の景色."""

from __future__ import annotations

import numpy as np


def value_noise(shape: tuple[int, int], scale: float, rng: np.random.Generator) -> np.ndarray:
    """滑らかなノイズ (0..1). scale は格子点の間隔 (画素単位)."""
    h, w = shape
    base = rng.random((int(h / scale) + 3, int(w / scale) + 3))
    ys = np.arange(h) / scale
    xs = np.arange(w) / scale
    y0 = ys.astype(int)
    x0 = xs.astype(int)
    fy = (ys - y0)[:, None]
    fx = (xs - x0)[None, :]
    fy = fy * fy * (3 - 2 * fy)
    fx = fx * fx * (3 - 2 * fx)
    a = base[y0][:, x0]
    b = base[y0][:, x0 + 1]
    c = base[y0 + 1][:, x0]
    d = base[y0 + 1][:, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def box_blur(a: np.ndarray, r: int) -> np.ndarray:
    """半径 r の箱型ぼかし (2次元). 端は端の値を延長する."""
    if r <= 0:
        return a
    k = 2 * r + 1
    p = np.pad(a, r, mode="edge")
    c = p.cumsum(axis=0)
    c = np.vstack([np.zeros((1, c.shape[1])), c])
    a = (c[k:] - c[:-k]) / k
    c = a.cumsum(axis=1)
    c = np.hstack([np.zeros((c.shape[0], 1)), c])
    return (c[:, k:] - c[:, :-k]) / k


def blur3(img: np.ndarray, r: int) -> np.ndarray:
    """RGB 画像 (h, w, 3) の箱型ぼかし."""
    return np.stack([box_blur(img[..., c], r) for c in range(3)], axis=-1).astype(np.float32)


def smoothstep(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def scene_background(w: int, h: int, rng: np.random.Generator) -> np.ndarray:
    """明るい屋外の景色 (空・木々・地面) をぼんやりと生成する (h, w, 3) float32."""
    t = np.linspace(0, 1, h)[:, None]
    sky_top = np.array([168, 204, 236], np.float32)
    horizon = np.array([228, 236, 242], np.float32)
    sky = sky_top + (horizon - sky_top) * np.clip(t / 0.6, 0, 1)[..., None]
    n1 = value_noise((h, w), h * 0.35, rng)
    n2 = value_noise((h, w), h * 0.15, rng)
    n3 = value_noise((h, w), h * 0.08, rng)
    green = np.array([128, 168, 118], np.float32)
    warm = np.array([222, 196, 156], np.float32)
    ground = green + (warm - green) * n1[..., None]
    mix = smoothstep(0.55, 0.75, t + 0.2 * (n2 - 0.5))
    img = sky * (1 - mix[..., None]) + ground * mix[..., None]
    # 地平線付近の木々 (柔らかい濃い緑の塊)
    band = smoothstep(0.25, 0.45, t) * (1 - smoothstep(0.65, 0.8, t))
    trees = smoothstep(0.5, 0.7, 0.6 * n3 + 0.4 * n2) * band
    tree_col = np.array([82, 120, 88], np.float32)
    img = img * (1 - 0.75 * trees[..., None]) + tree_col * 0.75 * trees[..., None]
    # 遠くの暖かい光のにじみ
    yy, xx = np.ogrid[0:h, 0:w]
    for _ in range(6):
        cx, cy = rng.uniform(0, w), rng.uniform(0.35, 0.85) * h
        rad = rng.uniform(0.04, 0.09) * h
        g = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * rad * rad))
        img += g[..., None] * np.array([40, 30, 10], np.float32)
    return np.clip(img, 0, 255).astype(np.float32)

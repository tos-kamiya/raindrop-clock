"""実験1: 「ギリギリ読める」埋まり具合を静止画で比較する.

縦: 縁ノイズの強さ / 横: 数字部分の埋まり率。
物理シミュレーションはせず、ランダムな雨 + 確率的な引っかかりで
最終状態を近似して描く。

    uv run python experiments/exp1_readability.py [--seed N] [--text 12:34]
出力: experiments/out/exp1_readability.png
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import numpy as np
import pygame

from glyphlab import background, make_drop_sprite, text_hydro

PANEL_W, PANEL_H = 480, 270
CELL = 3  # 1格子 = 3px
COVERAGES = [0.35, 0.5, 0.65, 0.8]
EDGE_NOISES = [0.2, 0.45, 0.7]


def render_panel(text, coverage, edge_noise, rng, sprites):
    gw, gh = PANEL_W // CELL, PANEL_H // CELL
    h, _ = text_hydro(text, gw, gh, rng, edge_noise=edge_noise)
    target = h > 0.3
    n_target = target.sum()
    covered = np.zeros_like(target)
    drops = []
    # 数字部分: ランダムに降らせ、h に応じた確率で引っかかる
    tries = 0
    while covered[target].sum() < coverage * n_target and tries < 200000:
        tries += 1
        gx, gy = rng.integers(0, gw), rng.integers(0, gh)
        if rng.random() > h[gy, gx]:
            continue
        r = float(np.clip(rng.lognormal(np.log(1.6), 0.45), 0.8, 5.0))  # 格子単位
        drops.append((gx, gy, r))
        y0, y1 = int(max(0, gy - r)), int(min(gh, gy + r + 1))
        x0, x1 = int(max(0, gx - r)), int(min(gw, gx + r + 1))
        yy, xx = np.mgrid[y0:y1, x0:x1]
        covered[y0:y1, x0:x1] |= (yy - gy) ** 2 + (xx - gx) ** 2 <= r * r
    # 背景の散らばった水滴 (数字以外のノイズ)
    for _ in range(int(gw * gh * 0.004)):
        gx, gy = rng.uniform(0, gw), rng.uniform(0, gh)
        r = float(np.clip(rng.lognormal(np.log(1.3), 0.5), 0.6, 4.0))
        drops.append((gx, gy, r))

    bg = background(PANEL_W, PANEL_H)
    # 濡れた膜 (覆われた所を少し明るく)
    wet = covered.astype(float)
    wet = np.kron(wet, np.ones((CELL, CELL)))[:PANEL_H, :PANEL_W]
    img = bg + wet[..., None] * np.array([14, 18, 24])
    surf = pygame.surfarray.make_surface(np.clip(img, 0, 255).astype(np.uint8).transpose(1, 0, 2))
    for gx, gy, r in drops:
        pr = max(1, int(round(r * CELL)))
        sp = sprites.setdefault(pr, make_drop_sprite(pr))
        surf.blit(sp, sp.get_rect(center=(int(gx * CELL), int(gy * CELL))))
    return surf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--text", default="12:34")
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)
    pygame.init()
    pygame.display.set_mode((1, 1))
    font = pygame.font.Font(None, 22)
    margin = 28
    W = margin + len(COVERAGES) * (PANEL_W + 6)
    H = margin + len(EDGE_NOISES) * (PANEL_H + 6)
    sheet = pygame.Surface((W, H))
    sheet.fill((60, 60, 60))
    sprites = {}
    for j, c in enumerate(COVERAGES):
        lab = font.render(f"coverage {int(c * 100)}%", True, (230, 230, 230))
        sheet.blit(lab, (margin + j * (PANEL_W + 6) + 6, 6))
    for i, e in enumerate(EDGE_NOISES):
        lab = font.render(f"edge {e}", True, (230, 230, 230))
        lab = pygame.transform.rotate(lab, 90)
        sheet.blit(lab, (4, margin + i * (PANEL_H + 6) + 80))
        for j, c in enumerate(COVERAGES):
            p = render_panel(args.text, c, e, rng, sprites)
            sheet.blit(p, (margin + j * (PANEL_W + 6), margin + i * (PANEL_H + 6)))
    out = Path(__file__).parent / "out"
    out.mkdir(exist_ok=True)
    path = out / "exp1_readability.png"
    pygame.image.save(sheet, str(path))
    print(path)


if __name__ == "__main__":
    main()

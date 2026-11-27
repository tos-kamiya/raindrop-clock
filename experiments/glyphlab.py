"""実験用の共通部品: 文字マスク生成・ノイズ・水滴スプライト."""

from __future__ import annotations

import numpy as np
import pygame


def value_noise(shape: tuple[int, int], scale: float, rng: np.random.Generator) -> np.ndarray:
    """滑らかなノイズ (0..1). scale はセルの大きさ(格子単位)."""
    h, w = shape
    gh = int(h / scale) + 3
    gw = int(w / scale) + 3
    base = rng.random((gh, gw))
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


def text_hydro(
    text: str,
    gw: int,
    gh: int,
    rng: np.random.Generator,
    *,
    height_frac: float = 0.5,
    char_jitter: float = 1.0,
    edge_noise: float = 0.4,
    interior_var: float = 0.4,
) -> tuple[np.ndarray, list[tuple[int, int, int, int]]]:
    """文字列から「留まりやすさ」マップ h (gh, gw, 0..1) と各文字の bbox を作る.

    毎回ゆらぎが入るので、同じ文字でも異なる形になる。
    """
    if not pygame.font.get_init():
        pygame.font.init()
    size = max(8, int(gh * height_frac * 1.4))
    font = pygame.font.Font(None, size)  # 同梱の freesansbold
    canvas = pygame.Surface((gw, gh))
    canvas.fill((0, 0, 0))
    total_w = sum(font.size(ch)[0] for ch in text)
    x = (gw - total_w) / 2
    bboxes = []
    for ch in text:
        cw, chh = font.size(ch)
        s = font.render(ch, True, (255, 255, 255), (0, 0, 0))
        ang = rng.uniform(-2.0, 2.0) * char_jitter
        sc = 1.0 + rng.uniform(-0.04, 0.04) * char_jitter
        s = pygame.transform.rotozoom(s, ang, sc)
        dx = rng.uniform(-1, 1) * gw * 0.006 * char_jitter
        dy = rng.uniform(-1, 1) * gh * 0.02 * char_jitter
        cx = x + cw / 2 + dx
        cy = gh / 2 + dy
        r = s.get_rect(center=(int(cx), int(cy)))
        canvas.blit(s, r, special_flags=pygame.BLEND_MAX)
        if ch != ":":
            # 文字の実際のインク範囲を bbox にする
            m = pygame.mask.from_threshold(s, (255, 255, 255), (128, 128, 128, 255))
            rects = m.get_bounding_rects()
            if rects:
                u = rects[0].unionall(rects[1:])
                bboxes.append((r.x + u.x, r.y + u.y, u.w, u.h))
        x += cw
    m = pygame.surfarray.array3d(canvas)[:, :, 0].T.astype(float) / 255.0
    stroke = max(1, int(gh * 0.01))
    m = box_blur(m, stroke)
    n1 = value_noise((gh, gw), max(2.0, gh * 0.03), rng)
    n2 = value_noise((gh, gw), max(2.0, gh * 0.012), rng)
    edge = m + edge_noise * (0.6 * n1 + 0.4 * n2 - 0.5)
    h = np.clip((edge - 0.35) / 0.3, 0, 1)
    n3 = value_noise((gh, gw), max(2.0, gh * 0.05), rng)
    h *= (1 - interior_var) + interior_var * n3
    return h, bboxes


def make_drop_sprite(r: int, stretch: float = 1.0, highlight: bool = True) -> pygame.Surface:
    """シンプルな水滴スプライト: 半透明本体・下側の濃い縁・左上ハイライト."""
    w = 2 * r + 2
    hgt = int(2 * r * stretch) + 2
    surf = pygame.Surface((w, hgt), pygame.SRCALPHA)
    cx, cy = w / 2, hgt / 2
    yy, xx = np.mgrid[0:hgt, 0:w].astype(float)
    nx = (xx + 0.5 - cx) / r
    ny = (yy + 0.5 - cy) / (r * stretch)
    d = np.sqrt(nx * nx + ny * ny)
    inside = d <= 1.0
    rgb = np.zeros((hgt, w, 3))
    alpha = np.zeros((hgt, w))
    # 本体: 中心は明るく透明、縁ほど濃い
    body = np.clip(d, 0, 1) ** 3
    base = np.array([150, 175, 200], float)
    dark = np.array([20, 30, 45], float)
    t = np.clip(body * (0.5 + 0.5 * np.clip(ny, 0, 1)), 0, 1)[..., None]
    rgb[:] = base * (1 - t) + dark * t
    alpha[:] = 70 + 150 * body
    # ハイライト
    hl = np.exp(-(((nx + 0.35) / 0.25) ** 2 + ((ny + 0.4) / 0.2) ** 2)) * (1.0 if highlight else 0.0)
    rgb = rgb * (1 - hl[..., None]) + 255 * hl[..., None]
    alpha = np.maximum(alpha, 230 * hl)
    # 縁のアンチエイリアス
    edge = np.clip((1.0 - d) * r, 0, 1)
    alpha *= edge
    alpha[~inside & (edge <= 0)] = 0
    arr = pygame.surfarray.pixels3d(surf)
    arr[:] = rgb.transpose(1, 0, 2).astype(np.uint8)
    del arr
    a = pygame.surfarray.pixels_alpha(surf)
    a[:] = alpha.T.astype(np.uint8)
    del a
    return surf


def background(w: int, h: int) -> np.ndarray:
    """暗い青灰色の縦グラデーション (h, w, 3) float."""
    t = np.linspace(0, 1, h)[:, None, None]
    top = np.array([28, 36, 50], float)
    bot = np.array([12, 16, 24], float)
    return np.broadcast_to(top * (1 - t) + bot * t, (h, w, 3)).copy()

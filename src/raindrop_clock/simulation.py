# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""ガラス面の水のセルシミュレーション.

ガラス面を格子に分け、各セルが水量を持つ (水量 1 = 最小の水滴 = 1 セル)。
水滴の移動もセル単位で、1 ティックに最大 1 セル (下・左下・右下) 進む。
"""

from __future__ import annotations

import numpy as np

from .config import Config
from .glyph import glyph_map
from .imaging import value_noise

MONITOR_COLS = 4  # 埋まり率を監視する区画: 1 文字を 横 4 x 縦 6 に分ける
MONITOR_ROWS = 6


class WaterSim:
    def __init__(self, cfg: Config, rng: np.random.Generator, text: str):
        self.cfg = cfg
        self.rng = rng
        self.gw, self.gh = cfg.W // cfg.CELL, cfg.H // cfg.CELL
        shape = (self.gh, self.gw)
        self.w = np.zeros(shape, np.float32)  # 水量
        self.mv = np.zeros(shape, bool)  # 動いている水滴か
        self.rest = np.zeros(shape, np.float32)  # 再び動けるまでの残り時間 (s)
        self.wet = np.zeros(shape, np.float32)  # 濡れた跡 (曇りが取れる)
        noise = value_noise(shape, max(2.0, cfg.fric_scale), rng)
        self.fric = (1 + cfg.fric_var * (2 * noise - 1)).astype(np.float32)  # ガラスの摩擦ムラ
        r = cfg.cohesion_reach
        offs = [(dy, dx) for dy in range(-r, r + 1) for dx in range(-r, r + 1) if (dy or dx) and dy * dy + dx * dx <= r * r]
        self.offs = np.array(offs)
        self.odist = np.hypot(self.offs[:, 0], self.offs[:, 1]).astype(np.float32)
        self.set_text(text)

    # --- 数字 ---------------------------------------------------------
    def set_text(self, text: str) -> None:
        """表示する文字列を変える. 古い数字の水はそのまま残り、玉になって垂れていく."""
        cfg = self.cfg
        self.text = text
        h, bboxes = glyph_map(text, self.gw, self.gh, self.rng, height_frac=cfg.height_frac, width_frac=cfg.width_frac, edge_noise=cfg.edge_noise)
        self.h = h.astype(np.float32)  # 留まりやすさ (0..1)
        self.g = self.h > 0.3  # 数字 (親水) のセル
        self.capmap = (cfg.cap * self.fric * (1 + cfg.hold * self.h)).astype(np.float32)
        # 監視区画の番号マップ
        self.cid = np.full((self.gh, self.gw), -1, np.int32)
        rects: list[tuple[int, int, int, int]] = []
        for bx, by, bw, bh in bboxes:
            for i in range(MONITOR_ROWS):
                for j in range(MONITOR_COLS):
                    x0, x1 = bx + bw * j // MONITOR_COLS, bx + bw * (j + 1) // MONITOR_COLS
                    y0, y1 = by + bh * i // MONITOR_ROWS, by + bh * (i + 1) // MONITOR_ROWS
                    m = self.g[y0:y1, x0:x1]
                    if m.sum() >= 3:
                        self.cid[y0:y1, x0:x1][m] = len(rects)
                        rects.append((x0, y0, x1, y1))
        self.rects = rects
        self.ncount = np.bincount(self.cid[self.cid >= 0], minlength=len(rects)).astype(np.float32)
        self.cov = np.zeros(len(rects), np.float32)
        self._coverage()

    # --- 1ティック ------------------------------------------------------
    def tick(self) -> None:
        dt = 1.0 / self.cfg.tick_hz
        self._rain(dt)
        self._start(dt)
        self._move(dt)
        self._cohere()
        self._spread()
        self._evaporate(dt)
        self._coverage()

    def run(self, seconds: float) -> None:
        """指定した秒数ぶん、まとめて進める."""
        for _ in range(int(seconds * self.cfg.tick_hz)):
            self.tick()

    def _drop(self, ys: np.ndarray, xs: np.ndarray) -> None:
        """雨粒を着地させる (止まった状態で、しばらく留まる)."""
        cfg, rng = self.cfg, self.rng
        n = ys.size
        if n == 0:
            return
        vol = np.clip(rng.lognormal(np.log(cfg.rain_vol), 0.5, n), 0.5, 8).astype(np.float32)
        empty = self.w[ys, xs] <= 0
        np.add.at(self.w, (ys, xs), vol)
        ye, xe = ys[empty], xs[empty]
        self.mv[ye, xe] = False
        self.rest[ye, xe] = rng.exponential(cfg.rest_mean, ye.size)

    def _rain(self, dt: float) -> None:
        """一様な雨と、埋まりが足りない区画への追加の雨."""
        cfg, rng = self.cfg, self.rng
        n = rng.poisson(cfg.rain_rate * dt)
        self._drop(rng.integers(0, self.gh, n), rng.integers(0, self.gw, n))
        if self.rects:
            deficit = np.clip(cfg.target_cov - self.cov, 0, None) / cfg.target_cov
            k = rng.poisson(cfg.boost_rate * deficit.mean() * dt)
            if k:
                idx = rng.choice(len(self.rects), k, p=deficit / deficit.sum())
                r = np.array([self.rects[i] for i in idx])
                xs = rng.integers(r[:, 0], np.maximum(r[:, 2], r[:, 0] + 1))
                ys = rng.integers(np.maximum(0, r[:, 1] - cfg.boost_above), np.maximum(r[:, 3], r[:, 1] + 1))
                self._drop(np.clip(ys, 0, self.gh - 1), np.clip(xs, 0, self.gw - 1))

    def _start(self, dt: float) -> None:
        """止まっている水滴の滑り出し判定. 数字の上では余った分だけ下へ垂らす."""
        cfg = self.cfg
        w, cap = self.w, self.capmap
        still = (w > 0) & ~self.mv
        self.rest[still] -= dt
        resting = self.rest > 0
        over = still & (w > cap)
        start = over & ~self.g & (~resting | (w > 1.8 * cap))
        rested = still & ~self.g & ~resting & (w > cfg.restart_frac * cap) & (w >= cfg.min_move)
        self.mv |= start | rested
        shed = over & self.g
        if shed.any():
            ys, xs = np.nonzero(shed)
            keep = 0.75 * cap[ys, xs]
            excess = w[ys, xs] - keep
            w[ys, xs] = keep
            ty = ys + 1
            ok = ty < self.gh
            np.add.at(w, (ty[ok], xs[ok]), excess[ok])
            self.mv[ty[ok], xs[ok]] = True

    def _move(self, dt: float) -> None:
        """動いている水滴を 1 セル (下・左下・右下) 進める."""
        cfg, rng = self.cfg, self.rng
        w, mv = self.w, self.mv
        ys, xs = np.nonzero(mv & (w > 0))
        n = ys.size
        if n == 0:
            return
        wv = w[ys, xs]
        cap = self.capmap[ys, xs]
        h = self.h[ys, xs]
        # 止まる: 水が足りない / たまたま引っかかる / 数字に捕まる
        starve = wv < cfg.min_move
        pinned = rng.random(n) < cfg.pin * dt
        caught = rng.random(n) < cfg.capture * h * dt * np.clip(1 - wv / cap, 0, 1)
        stop = starve | pinned | caught
        sy, sx = ys[stop], xs[stop]
        mv[sy, sx] = False
        self.rest[sy, sx] = rng.exponential(cfg.rest_mean, sy.size) * np.clip(cap[stop] / wv[stop], 0.5, 3)

        go = ~stop & (rng.random(n) < cfg.p_move * np.clip(0.6 + 0.4 * wv / cap, 0, 1))
        ys, xs, wv = ys[go], xs[go], wv[go]
        if ys.size == 0:
            return
        # 進む向き: 基本は真下、濡れた筋の方へ寄りやすい
        ty = ys + 1
        tyc = np.minimum(ty, self.gh - 1)
        wl = self.wet[tyc, np.maximum(xs - 1, 0)]
        wr = self.wet[tyc, np.minimum(xs + 1, self.gw - 1)]
        pl = 0.13 + 0.25 * np.clip(wl - wr, 0, 1)
        pr = 0.13 + 0.25 * np.clip(wr - wl, 0, 1)
        u = rng.random(ys.size)
        dx = np.where(u < pl, -1, np.where(u > 1 - pr, 1, 0))
        tx = np.clip(xs + dx, 0, self.gw - 1)
        # 行き先に止まっている水があれば、ぶつかって一旦止まる (合体して、次ティックで再判定)
        inb = ty < self.gh
        tyi = np.minimum(ty, self.gh - 1)
        hit = inb & (w[tyi, tx] > 0) & ~mv[tyi, tx]
        residue = wv * cfg.trail_frac
        w[ys, xs] = residue
        mv[ys, xs] = False
        self.rest[ys, xs] = cfg.rest_mean * 3
        self.wet[ys, xs] = 1.0
        ty, tx, moved, hit = ty[inb], tx[inb], (wv - residue)[inb], hit[inb]
        np.add.at(w, (ty, tx), moved)
        mv[ty, tx] = ~hit
        self.rest[ty[hit], tx[hit]] = 0

    def _cohere(self) -> None:
        """表面張力: 止まっている水は、触れ合っている大きな水滴 (や数字) に吸い寄せられる."""
        cfg, rng = self.cfg, self.rng
        w = self.w
        ys, xs = np.nonzero((w > 0) & ~self.mv & ~self.g)
        n = ys.size
        if n == 0:
            return
        ws = w[ys, xs]
        rs = cfg.unit_r * np.sqrt(ws)
        best = ws.copy()  # 自分より「強い」相手にだけ移る
        by, bx = ys.copy(), xs.copy()
        for (dy, dx), d in zip(self.offs, self.odist):
            ty, tx = ys + dy, xs + dx
            ok = (ty >= 0) & (ty < self.gh) & (tx >= 0) & (tx < self.gw)
            ty, tx = np.clip(ty, 0, self.gh - 1), np.clip(tx, 0, self.gw - 1)
            wt = w[ty, tx]
            gt = self.g[ty, tx]
            touch = ((rs + cfg.unit_r * np.sqrt(wt)) >= d * cfg.CELL * 0.95) & (wt > 0)
            touch |= gt & (d < 1.5)  # 数字のセルは隣接していれば引き寄せる
            score = wt + cfg.attract * gt + rng.random(n) * 1e-3
            better = ok & touch & (score > best)
            best = np.where(better, score, best)
            by = np.where(better, ty, by)
            bx = np.where(better, tx, bx)
        moving = (by != ys) | (bx != xs)
        if moving.any():
            ys, xs, by, bx, ws = ys[moving], xs[moving], by[moving], bx[moving], ws[moving]
            w[ys, xs] = 0
            np.add.at(w, (by, bx), ws)

    def _spread(self) -> None:
        """数字の上 (親水) では、最小の水滴 (水量1) を超えた分が隣の数字セルへ広がる."""
        w = self.w
        gs = self.g & ~self.mv
        k = self.cfg.spread
        for a, b in (((slice(None, -1), slice(None)), (slice(1, None), slice(None))),
                     ((slice(None), slice(None, -1)), (slice(None), slice(1, None)))):
            m = gs[a] & gs[b]
            wa, wb = w[a], w[b]
            d = wa - wb
            # 多い側から少ない側へ。ただし出す側は水量1を下回らない
            f_ab = np.minimum(k * np.clip(d, 0, None), np.clip(wa - 1, 0, None)) * m
            f_ba = np.minimum(k * np.clip(-d, 0, None), np.clip(wb - 1, 0, None)) * m
            f = f_ab - f_ba
            w[a] -= f
            w[b] += f

    def _evaporate(self, dt: float) -> None:
        cfg = self.cfg
        w = self.w
        w -= (cfg.evap * dt * (1 - 0.9 * self.h)) * (w > 0)
        dry = w < 0.05
        w[dry] = 0
        self.mv[dry] = False
        self.wet *= np.float32(np.exp(-dt / cfg.wet_tau))
        np.maximum(self.wet, np.clip(w, 0, 1) * 0.6, out=self.wet)

    def _coverage(self) -> None:
        """監視区画ごとの埋まり率."""
        if not self.rects:
            return
        filled = (self.w > 0.6) & (self.cid >= 0)
        s = np.bincount(self.cid[filled], minlength=len(self.rects)).astype(np.float32)
        self.cov = s / np.maximum(self.ncount, 1)

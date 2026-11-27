"""実験3: 完全なセルシミュレーションによる水滴時計.

ガラス面を格子 (1セル = 最小の水滴の大きさ) に分け、各セルが水量を持つ。
水滴の移動もセル単位 (1ティックに最大1セル) で行う。

    uv run python experiments/exp3_cells.py            # ウィンドウで実行
    uv run python experiments/exp3_cells.py --seed 3
    uv run python experiments/exp3_cells.py --cell 8   # セルの解像度をタテヨコ半分に
    uv run python experiments/exp3_cells.py --fps 10   # 更新回数 (既定 15). 少ないほど軽い

キー:
    T      1分進める
    D      デバッグ表示 (数字マスク・埋まり率)
    Space  一時停止
    F11    全画面 / Esc 終了

ヘッドレス:
    uv run python experiments/exp3_cells.py --headless --shots 59,64,130 --advance-at 60
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

if "--headless" in sys.argv:
    os.environ["SDL_VIDEODRIVER"] = "dummy"
import pygame

from glyphlab import blur3, box_blur, scene_background, text_hydro, value_noise


@dataclass
class P:
    W: int = 960
    H: int = 540
    CELL: int = 4  # 1セル = 4px = 最小の水滴の大きさ (--cell で変更)
    tick_hz: float = 30.0  # シミュレーションの刻み (1ティックで最大1セル移動). 下の値は 30Hz 基準
    unit_r: float = 2.4  # 水量 1 の水滴の半径 (px). 半径 = unit_r * sqrt(水量)

    # 滑り出し・停止
    cap: float = 7.0  # この水量を超えると滑り出す (ガラスの摩擦ムラで変化)
    fric_var: float = 0.35
    hold: float = 1.5  # 数字の上で保持できる水量の倍率
    restart_frac: float = 0.7  # 休み明けに動き出せる水量 (cap に対する比)
    rest_mean: float = 6.0  # 止まってから再び動けるまでの平均時間 (s)
    p_move: float = 0.6  # 動いている水滴が 1 ティックに 1 セル進む確率
    pin: float = 1.0  # 動いている水滴が止まる頻度 (/s)
    capture: float = 6.0  # 数字の上で止まる頻度 (/s, h=1 のとき)
    min_move: float = 1.5  # これより少ない水量では動けない
    trail_frac: float = 0.04  # 1セル進むごとに残す水の割合

    # 表面張力・濡れ
    cohesion_reach: int = 3  # 何セル先の水滴まで吸い寄せを調べるか
    attract: float = 2.0  # 数字のセルが隣の水を引き寄せる強さ (水量換算)
    spread: float = 0.12  # 数字の上で水が広がる速さ

    # 雨
    rain_rate: float = 6.0  # 一様な雨 (個/s)
    rain_vol: float = 2.0  # 雨粒の水量の中央値
    boost_rate: float = 40.0  # 埋まり不足の区画への追加 (個/s, 平均不足率1あたり)
    boost_above: int = 12  # セル単位
    target_cov: float = 0.65

    evap: float = 0.01  # 蒸発 (水量/s)
    wet_tau: float = 25.0  # 濡れた跡が乾く時間 (s)

    # 見た目
    fog: float = 0.5
    refraction: float = 2.0
    kernel_k: float = 3.0  # メタボールの影響範囲 (半径の何倍か). 大きいほど滑らかにつながる
    height_frac: float = 0.5
    edge_noise: float = 0.45
    fric_scale: float = 6.0  # 摩擦ムラの細かさ (セル単位)

    @classmethod
    def for_cell(cls, cell: int, hz: float = 30.0) -> "P":
        """セルの大きさ・更新回数を変えた設定.

        4px セル・30Hz を基準に、px 単位の見た目と px/秒 の速さを保つように換算する.
        """
        p = cls()
        s = cell / p.CELL
        f = p.tick_hz / hz  # 1 ティックが基準の何倍の時間か
        p.CELL = cell
        p.tick_hz = hz
        p.unit_r *= s  # 最小の水滴はセルに比例して大きくなる
        # 1 秒あたりに進む距離 (px) を保つ (1 を超える分は表現できないので頭打ち)
        p.p_move = min(1.0, p.p_move * f / s)
        p.spread = min(0.24, p.spread * f)  # 拡散は 0.25 を超えると不安定になる
        p.boost_above = max(1, round(p.boost_above / s))
        p.fric_scale /= s
        p.rain_rate /= s * s  # 1 粒の面積が s^2 倍になるので数を減らす
        return p


class CellSim:
    def __init__(self, p: P, rng: np.random.Generator, text: str):
        self.p = p
        self.rng = rng
        self.gw, self.gh = p.W // p.CELL, p.H // p.CELL
        shape = (self.gh, self.gw)
        self.w = np.zeros(shape, np.float32)  # 水量
        self.mv = np.zeros(shape, bool)  # 動いている水滴か
        self.rest = np.zeros(shape, np.float32)  # 再び動けるまでの残り時間
        self.wet = np.zeros(shape, np.float32)  # 濡れた跡 (曇りが取れる)
        self.fric = (1 + p.fric_var * (2 * value_noise(shape, max(2.0, p.fric_scale), rng) - 1)).astype(np.float32)
        r = p.cohesion_reach
        offs = [(dy, dx) for dy in range(-r, r + 1) for dx in range(-r, r + 1) if (dy or dx) and dy * dy + dx * dx <= r * r]
        self.offs = np.array(offs)
        self.odist = np.hypot(self.offs[:, 0], self.offs[:, 1]).astype(np.float32)
        self.set_text(text)

    # --- 数字 ---------------------------------------------------------
    def set_text(self, text: str):
        p = self.p
        self.text = text
        h, bboxes = text_hydro(text, self.gw, self.gh, self.rng, height_frac=p.height_frac, edge_noise=p.edge_noise)
        self.h = h.astype(np.float32)
        self.g = self.h > 0.3  # 数字 (親水) のセル
        self.capmap = (p.cap * self.fric * (1 + p.hold * self.h)).astype(np.float32)
        # 監視区画: 各文字を 横4 x 縦6 に分け、区画番号のマップを作る
        self.cid = np.full((self.gh, self.gw), -1, np.int32)
        rects = []
        for bx, by, bw, bh in bboxes:
            for i in range(6):
                for j in range(4):
                    x0, x1 = bx + bw * j // 4, bx + bw * (j + 1) // 4
                    y0, y1 = by + bh * i // 6, by + bh * (i + 1) // 6
                    m = self.g[y0:y1, x0:x1]
                    if m.sum() >= 3:
                        sub = self.cid[y0:y1, x0:x1]
                        sub[m] = len(rects)
                        rects.append((x0, y0, x1, y1))
        self.rects = rects
        self.ncount = np.bincount(self.cid[self.cid >= 0], minlength=len(rects)).astype(np.float32)
        self.cov = np.zeros(len(rects), np.float32)

    # --- 1ティック ------------------------------------------------------
    def tick(self):
        dt_ = 1.0 / self.p.tick_hz
        self._rain(dt_)
        self._start(dt_)
        self._move(dt_)
        self._cohere()
        self._spread()
        self._evaporate(dt_)
        self._coverage()

    def _drop(self, ys: np.ndarray, xs: np.ndarray):
        """雨粒を着地させる (止まった状態で、しばらく留まる)."""
        p, rng = self.p, self.rng
        n = ys.size
        if n == 0:
            return
        vol = np.clip(rng.lognormal(np.log(p.rain_vol), 0.5, n), 0.5, 8).astype(np.float32)
        empty = self.w[ys, xs] <= 0
        np.add.at(self.w, (ys, xs), vol)
        ye, xe = ys[empty], xs[empty]
        self.mv[ye, xe] = False
        self.rest[ye, xe] = rng.exponential(p.rest_mean, ye.size)

    def _rain(self, dt_: float):
        p, rng = self.p, self.rng
        n = rng.poisson(p.rain_rate * dt_)
        self._drop(rng.integers(0, self.gh, n), rng.integers(0, self.gw, n))
        if self.rects:
            deficit = np.clip(p.target_cov - self.cov, 0, None) / p.target_cov
            k = rng.poisson(p.boost_rate * deficit.mean() * dt_)
            if k:
                idx = rng.choice(len(self.rects), k, p=deficit / deficit.sum())
                r = np.array([self.rects[i] for i in idx])
                xs = rng.integers(r[:, 0], np.maximum(r[:, 2], r[:, 0] + 1))
                ys = rng.integers(np.maximum(0, r[:, 1] - p.boost_above), np.maximum(r[:, 3], r[:, 1] + 1))
                self._drop(np.clip(ys, 0, self.gh - 1), np.clip(xs, 0, self.gw - 1))

    def _start(self, dt_: float):
        """止まっている水滴の滑り出し判定. 数字の上では余った分だけ下へ垂らす."""
        p = self.p
        w, cap = self.w, self.capmap
        still = (w > 0) & ~self.mv
        self.rest[still] -= dt_
        resting = self.rest > 0
        over = still & (w > cap)
        start = over & ~self.g & (~resting | (w > 1.8 * cap))
        rested = still & ~self.g & ~resting & (w > p.restart_frac * cap) & (w >= p.min_move)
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

    def _move(self, dt_: float):
        """動いている水滴を 1 セル (下・左下・右下) 進める."""
        p, rng = self.p, self.rng
        w, mv = self.w, self.mv
        ys, xs = np.nonzero(mv & (w > 0))
        n = ys.size
        if n == 0:
            return
        wv = w[ys, xs]
        cap = self.capmap[ys, xs]
        h = self.h[ys, xs]
        starve = wv < p.min_move
        pinned = rng.random(n) < p.pin * dt_
        caught = rng.random(n) < p.capture * h * dt_ * np.clip(1 - wv / cap, 0, 1)
        stop = starve | pinned | caught
        sy, sx = ys[stop], xs[stop]
        mv[sy, sx] = False
        self.rest[sy, sx] = rng.exponential(p.rest_mean, sy.size) * np.clip(cap[stop] / wv[stop], 0.5, 3)

        go = ~stop & (rng.random(n) < p.p_move * np.clip(0.6 + 0.4 * wv / cap, 0, 1))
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
        residue = wv * p.trail_frac
        w[ys, xs] = residue
        mv[ys, xs] = False
        self.rest[ys, xs] = p.rest_mean * 3
        self.wet[ys, xs] = 1.0
        ty, tx, moved, hit = ty[inb], tx[inb], (wv - residue)[inb], hit[inb]
        np.add.at(w, (ty, tx), moved)
        mv[ty, tx] = ~hit
        self.rest[ty[hit], tx[hit]] = 0

    def _cohere(self):
        """表面張力: 止まっている水は、触れ合っている大きな水滴 (や数字) に吸い寄せられる."""
        p, rng = self.p, self.rng
        w = self.w
        ys, xs = np.nonzero((w > 0) & ~self.mv & ~self.g)
        n = ys.size
        if n == 0:
            return
        ws = w[ys, xs]
        rs = p.unit_r * np.sqrt(ws)
        best = ws.copy()  # 自分より「強い」相手にだけ移る
        by, bx = ys.copy(), xs.copy()
        for (dy, dx), d in zip(self.offs, self.odist):
            ty, tx = ys + dy, xs + dx
            ok = (ty >= 0) & (ty < self.gh) & (tx >= 0) & (tx < self.gw)
            ty, tx = np.clip(ty, 0, self.gh - 1), np.clip(tx, 0, self.gw - 1)
            wt = w[ty, tx]
            gt = self.g[ty, tx]
            touch = (rs + p.unit_r * np.sqrt(wt)) >= d * p.CELL * 0.95
            touch &= wt > 0
            touch |= gt & (d < 1.5)  # 数字のセルは隣接していれば引き寄せる
            score = wt + p.attract * gt + rng.random(n) * 1e-3
            better = ok & touch & (score > best)
            best = np.where(better, score, best)
            by = np.where(better, ty, by)
            bx = np.where(better, tx, bx)
        moving = (by != ys) | (bx != xs)
        if moving.any():
            ys, xs, by, bx, ws = ys[moving], xs[moving], by[moving], bx[moving], ws[moving]
            w[ys, xs] = 0
            np.add.at(w, (by, bx), ws)

    def _spread(self):
        """数字の上 (親水) では、最小の水滴 (水量1) を超えた分が隣の数字セルへ広がる."""
        w = self.w
        gs = self.g & ~self.mv
        k = self.p.spread
        for axis in (0, 1):
            a = [slice(None)] * 2
            b = [slice(None)] * 2
            a[axis] = slice(None, -1)
            b[axis] = slice(1, None)
            a, b = tuple(a), tuple(b)
            m = gs[a] & gs[b]
            wa, wb = w[a], w[b]
            d = wa - wb
            # 多い側から少ない側へ。ただし出す側は水量1を下回らない
            f_ab = np.minimum(k * np.clip(d, 0, None), np.clip(wa - 1, 0, None)) * m
            f_ba = np.minimum(k * np.clip(-d, 0, None), np.clip(wb - 1, 0, None)) * m
            f = f_ab - f_ba
            w[a] -= f
            w[b] += f

    def _evaporate(self, dt_: float):
        p = self.p
        w = self.w
        w -= (p.evap * dt_ * (1 - 0.9 * self.h)) * (w > 0)
        dry = w < 0.05
        w[dry] = 0
        self.mv[dry] = False
        self.wet *= np.float32(np.exp(-dt_ / p.wet_tau))
        np.maximum(self.wet, np.clip(w, 0, 1) * 0.6, out=self.wet)

    def _coverage(self):
        if not self.rects:
            return
        filled = (self.w > 0.6) & (self.cid >= 0)
        s = np.bincount(self.cid[filled], minlength=len(self.rects)).astype(np.float32)
        self.cov = s / np.maximum(self.ncount, 1)


def fast_len(n: int) -> int:
    """n 以上で、素因数が 2, 3, 5 だけの最小の数 (FFT が速いサイズ)."""
    while True:
        m = n
        for f in (2, 3, 5):
            while m % f == 0:
                m //= f
        if m == 1:
            return n
        n += 1


def upsample2(a: np.ndarray) -> np.ndarray:
    """2倍に双線形補間で拡大 (セルの中心を保つ)."""
    def ax0(a):
        prev = np.concatenate([a[:1], a[:-1]], 0)
        nxt = np.concatenate([a[1:], a[-1:]], 0)
        out = np.empty((a.shape[0] * 2,) + a.shape[1:], a.dtype)
        out[0::2] = 0.75 * a + 0.25 * prev
        out[1::2] = 0.75 * a + 0.25 * nxt
        return out

    return ax0(ax0(a).T).T


class Renderer:
    def __init__(self, p: P, sim: CellSim):
        self.p = p
        self.MB = 2  # 陰影計算の格子 (px). セルの大きさによらず固定
        self.up = p.CELL // self.MB  # セル 1 つが陰影格子の何画素分か
        # しきい値: 核半径 k*r のとき、単独の水滴の見かけの半径が r になる値
        self.T = float((1 - 1 / p.kernel_k**2) ** 2)
        mw, mh = p.W // self.MB, p.H // self.MB
        scene = scene_background(mw, mh, np.random.default_rng())
        self.clear = blur3(scene, 1)
        fog = blur3(blur3(scene, 6), 6)
        self.fogged = fog * (1 - p.fog) + 245 * p.fog
        k = self.up
        # セル格子の大きさに揃える (画面がセルで割り切れないときは端を切る)
        self.clear_c = blur3(self.clear, k)[::k, ::k][: sim.gh, : sim.gw].copy()
        self.fogged_c = self.fogged[::k, ::k][: sim.gh, : sim.gw].copy()
        # メタボールの場を FFT で一括計算するための準備
        self.rq_step = 0.25  # 半径 (セル単位) の量子化
        self.rmax = 5.0
        self.pad = int(np.ceil(p.kernel_k * self.rmax)) + 1
        # セル格子 (余白付き). FFT が速いように 2,3,5 だけで割り切れるサイズにする
        self.fshape = (fast_len(sim.gh + self.pad), fast_len(sim.gw + self.pad))
        self.mshape = (self.fshape[0] * self.up, self.fshape[1] * self.up)  # 陰影格子
        self.kfft: dict[float, np.ndarray] = {}
        self.font = pygame.font.Font(None, 20)

    # 半径 (セル単位) の区分: 小さい水滴は細かく、大きい水滴は粗く
    LEVELS = np.array([0.35, 0.5, 0.65, 0.8, 1.0, 1.2, 1.45, 1.75, 2.1, 2.5, 3.0, 3.6, 4.3, 5.0], np.float32)

    def _kernel_fft(self, rq: float) -> np.ndarray:
        """半径 rq (セル単位) の核の rFFT (陰影格子の解像度、原点中心で折り返し)."""
        K = self.kfft.get(rq)
        if K is None:
            H, W = self.mshape
            # 水滴はセル (up x up 画素) の左上に置くので、核をずらしてセルの中心に合わせる
            sh = (self.up - 1) / 2
            yy = np.fft.fftfreq(H, 1 / H)[:, None] - sh
            xx = np.fft.fftfreq(W, 1 / W)[None, :] - sh
            R = self.p.kernel_k * rq * self.up  # 核半径 k*r を陰影格子の単位に
            d2 = (xx * xx + yy * yy) / (R * R)
            k = np.clip(1 - d2, 0, None) ** 2
            K = self.kfft[rq] = np.fft.rfft2(k).astype(np.complex64)
        return K

    def fields(self, sim: CellSim):
        """セルの水量から、メタボールの場 f と半径で重み付けした場 fr を作る (陰影格子の解像度)."""
        p = self.p
        H, W = self.fshape
        rc = p.unit_r * np.sqrt(sim.w) / p.CELL  # セル単位の半径
        # 最も近い区分に割り当てる (区分の中点で切る)
        mids = (self.LEVELS[1:] + self.LEVELS[:-1]) / 2
        lv = np.searchsorted(mids, rc)
        lv[sim.w <= 0] = -1
        # セル格子の FFT を縦に up 回並べ、列は k mod W で拾うと、
        # 「up 画素おきに置いた」陰影格子の rFFT になる
        u = self.up
        rows = np.tile(np.arange(H), u)
        cols = np.arange(W * u // 2 + 1) % W
        accf = np.zeros((u * H, W * u // 2 + 1), np.complex64)
        accr = np.zeros_like(accf)
        for li in np.unique(lv[lv >= 0]):
            r = float(self.LEVELS[li])
            ind = np.zeros(self.fshape, np.float32)
            ind[: sim.gh, : sim.gw] = lv == li
            F = np.fft.fft2(ind).astype(np.complex64)[rows][:, cols] * self._kernel_fft(r)
            accf += F
            accr += F * np.float32(r * p.CELL / self.MB)  # 高さは陰影格子単位の半径
        f = np.fft.irfft2(accf, self.mshape)[: sim.gh * u, : sim.gw * u]
        fr = np.fft.irfft2(accr, self.mshape)[: sim.gh * u, : sim.gw * u]
        return f.astype(np.float32), fr.astype(np.float32)

    def water_layer(self, sim: CellSim) -> pygame.Surface:
        p, T, MB = self.p, self.T, self.MB
        f, fr = self.fields(sim)
        mh, mw = f.shape
        rad = fr / np.maximum(f, np.float32(1e-6))
        hgt = rad * np.sqrt(np.clip((f - T) / (1 - T), 0, 1))
        gy = np.zeros_like(hgt)
        gx = np.zeros_like(hgt)
        gy[1:-1] = (hgt[2:] - hgt[:-2]) * 0.5
        gx[:, 1:-1] = (hgt[:, 2:] - hgt[:, :-2]) * 0.5
        m = f > T - 0.04
        ys, xs = np.nonzero(m)
        fm, radm, gxm, gym = f[m], rad[m], gx[m], gy[m]
        inside = np.clip((fm - T) / 0.08 + 0.5, 0, 1)
        nz = 1.0 / np.sqrt(gxm * gxm + gym * gym + 1)
        nx, ny = -gxm * nz, -gym * nz
        rim = np.clip(1 - nz, 0, 1) ** 0.8
        # 凸レンズ: 法線と逆方向の景色を映す
        k = p.refraction * radm
        sy = np.clip((ys - ny * k).astype(np.int32), 0, mh - 1)
        sx = np.clip((xs - nx * k).astype(np.int32), 0, mw - 1)
        rgb = self.clear[sy, sx] * (1 - 0.45 * rim[:, None] ** 1.5)
        rgb = rgb + 35 * np.clip(ny * 2, 0, 1)[:, None] * (1 - rim[:, None])
        rgba = np.zeros((mh, mw, 4), np.uint8)
        rgba[ys, xs, :3] = np.clip(rgb, 0, 255)
        rgba[ys, xs, 3] = np.clip(255 * inside, 0, 255)
        # 陰影格子の解像度のまま返す (背景と重ねてから 1 回だけ画面サイズに拡大する)
        return pygame.image.frombuffer(rgba.tobytes(), (mw, mh), "RGBA")

    def draw(self, screen: pygame.Surface, sim: CellSim, debug: bool, label: str, water: pygame.Surface):
        p = self.p
        wet = box_blur(np.clip(sim.wet, 0, 1), 1)
        c = (np.clip(wet * 1.3, 0, 1) * 0.9)[..., None].astype(np.float32)
        img = self.fogged_c + (self.clear_c - self.fogged_c) * c
        if debug:
            img[..., 0] += sim.h * 60
            img[..., 1:] -= sim.h[..., None] * 30
        img = np.clip(img, 0, 255).astype(np.uint8)
        base = pygame.image.frombuffer(img.tobytes(), (img.shape[1], img.shape[0]), "RGB")
        # 背景と水を陰影格子の解像度で重ね、画面サイズへの拡大は 1 回だけ
        canvas = pygame.transform.smoothscale(base, water.get_size())
        canvas.blit(water, (0, 0))
        screen.blit(pygame.transform.smoothscale(canvas, (p.W, p.H)), (0, 0))
        if debug:
            for (x0, y0, x1, y1), cv in zip(sim.rects, sim.cov):
                col = (40, 160, 70) if cv >= p.target_cov else (220, 80, 40)
                pygame.draw.rect(screen, col, pygame.Rect(x0 * p.CELL, y0 * p.CELL, (x1 - x0) * p.CELL, (y1 - y0) * p.CELL), 1)
            n_drops = int((sim.w > 0).sum())
            info = f"{label}  wet cells={n_drops} moving={int((sim.mv & (sim.w > 0)).sum())} cov={sim.cov.mean():.2f}"
            screen.blit(self.font.render(info, True, (20, 20, 20)), (8, 8))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--shots", default="")
    ap.add_argument("--advance-at", default="")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--cell", type=int, default=4, help="セルの大きさ (px). 8 で解像度タテヨコ半分")
    ap.add_argument("--fps", type=float, default=15, help="更新回数 (シミュレーション・描画とも)")
    args = ap.parse_args()

    seed = args.seed if args.seed is not None else int(time.time())
    print(f"seed={seed}")
    rng = np.random.default_rng(seed)
    p = P.for_cell(args.cell, args.fps)
    pygame.init()
    screen = pygame.display.set_mode((p.W, p.H))
    pygame.display.set_caption("waterclock experiment 3 (cells)")
    offset = dt.timedelta()

    def now_text():
        return (dt.datetime.now() + offset).strftime("%H:%M")

    sim = CellSim(p, rng, now_text())
    ren = Renderer(p, sim)
    out = Path(__file__).parent / "out"
    out.mkdir(exist_ok=True)
    DT = 1.0 / p.tick_hz

    if args.headless:
        shots = sorted(float(s) for s in args.shots.split(",") if s)
        adv = sorted(float(s) for s in args.advance_at.split(",") if s)
        t = 0.0
        t0 = time.perf_counter()
        ticks = 0
        while shots:
            sim.tick()
            ticks += 1
            t += DT
            if adv and t >= adv[0]:
                adv.pop(0)
                offset += dt.timedelta(minutes=1)
                sim.set_text(now_text())
            if t >= shots[0]:
                shots.pop(0)
                ren.draw(screen, sim, args.debug, f"t={t:.0f}s {sim.text}", ren.water_layer(sim))
                path = out / f"exp3_c{p.CELL}_t{int(t):03d}.png"
                pygame.image.save(screen, str(path))
                print(path, f"wet cells={int((sim.w > 0).sum())} cov={sim.cov.mean():.2f}")
        el = time.perf_counter() - t0
        print(f"{ticks} ticks in {el:.1f}s = {ticks / el:.0f} ticks/s")
        return

    debug = args.debug
    paused = False
    clock = pygame.time.Clock()
    water = ren.water_layer(sim)
    dirty = True  # 描き直しが必要か
    busy = 0.0  # 計算に使った時間 (負荷の目安)
    t_report = time.perf_counter()
    load = 0.0
    while True:
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                return
            if e.type == pygame.KEYDOWN:
                dirty = True
                if e.key == pygame.K_t:
                    offset += dt.timedelta(minutes=1)
                elif e.key == pygame.K_d:
                    debug = not debug
                elif e.key == pygame.K_SPACE:
                    paused = not paused
                elif e.key == pygame.K_F11:
                    pygame.display.toggle_fullscreen()
            elif e.type in (pygame.WINDOWEXPOSED, pygame.VIDEOEXPOSE):
                dirty = True
        t0 = time.perf_counter()
        if now_text() != sim.text:
            sim.set_text(now_text())
        # 1 フレーム = 1 ティック. 一時停止中で変化もなければ何もしない
        if not paused:
            sim.tick()
            water = ren.water_layer(sim)
            dirty = True
        if dirty:
            label = f"{sim.text}  fps={clock.get_fps():.0f}  load={load:.0%}"
            ren.draw(screen, sim, debug, label, water)
            pygame.display.flip()
            dirty = False
        busy += time.perf_counter() - t0
        now = time.perf_counter()
        if now - t_report >= 1.0:
            load, busy, t_report = busy / (now - t_report), 0.0, now
        clock.tick(p.tick_hz)  # 残りの時間は休む


if __name__ == "__main__":
    main()

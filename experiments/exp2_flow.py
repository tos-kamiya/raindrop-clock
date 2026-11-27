"""実験2: 斜めのガラスに雨粒が落ち、流れる水滴が数字を形作り、分ごとに更新される.

    uv run python experiments/exp2_flow.py            # ウィンドウで実行
    uv run python experiments/exp2_flow.py --seed 3   # 再現用シード

キー:
    T      1分進める (更新の演出を確認)
    M      メタボール表示の切り替え
    D      デバッグ表示 (留まりやすさマップ・区画ごとの埋まり率)
    Space  一時停止
    F11    全画面 / Esc 終了

ヘッドレス (スクリーンショットだけ撮る):
    uv run python experiments/exp2_flow.py --headless --shots 40,60,75,100 --advance-at 60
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

from glyphlab import (
    background, blur3, box_blur, make_drop_sprite, make_light_drop_sprite, scene_background,
    text_hydro, value_noise,
)


@dataclass
class P:
    """パラメータ (実験で調整する対象)."""

    W: int = 960
    H: int = 540
    CELL: int = 4  # 格子 1 マス = 4px
    gravity: float = 220.0  # 斜面方向の重力 px/s^2 (動くときはスッと動く)
    max_speed: float = 110.0
    drag: float = 2.5
    lateral_noise: float = 25.0
    r_crit: float = 4.8  # この半径(px)を超えると滑り出す
    fric_var: float = 0.35  # ガラスの摩擦ムラ
    hydro_hold: float = 2.8  # 数字部分で滑り出しにくくなる倍率
    wet_ease: float = 0.35  # 濡れた所では滑り出しやすい
    random_pin: float = 1.0  # 動いている水滴が止まる頻度 (/s) → 1回の移動は 1 秒弱
    rest_mean: float = 6.0  # 止まってから再び動き出すまでの平均時間 (s)
    restart_frac: float = 0.75  # 休み明けに動き出せる大きさ (滑り出し半径に対する比)
    capture: float = 9.0  # 数字の上で止まる確率の強さ
    trail_loss: float = 0.011  # 移動で失う体積 (px^2 / px)
    base_rate: float = 5.0  # 一様な雨 (個/s)
    boost_rate: float = 45.0  # 埋まり不足の区画への追加 (個/s, 平均不足率1あたり)
    spawn_r: float = 3.9  # 生まれる水滴の半径の中央値 (px)
    spawn_mode: str = "rain"  # rain: ガラス面のランダムな位置に着地 / top: 上端から流れてくる
    boost_above: int = 12  # rain のとき、不足区画の何マス上まで着地させるか
    shed_keep: float = 0.75  # あふれたとき本体に残す割合 (半径比)
    target_cov: float = 0.65
    wet_tau: float = 25.0  # 濡れた跡が乾く時間 (s)
    wet_tau_glyph: float = 400.0
    drop_evap: float = 0.015  # 静止水滴の蒸発 (px^2/s)
    max_drops: int = 1400
    height_frac: float = 0.5
    edge_noise: float = 0.45
    metaball: bool = True  # 止まっている水滴をメタボールで描く
    highlight: bool = False  # ハイライトを描く
    theme: str = "light"  # light: 曇りガラス越しの明るい景色 / dark: 暗い背景
    fog: float = 0.5  # 曇りの強さ (light のみ)
    refraction: float = 2.0  # 水滴のレンズ効果の強さ (light のみ)


# 比較用プリセット (前回までの「多くて速い」設定)
PRESETS = {
    "slow": {},
    "classic": dict(
        gravity=140.0, max_speed=160.0, lateral_noise=60.0, r_crit=3.6, random_pin=0.08,
        rest_mean=0.0, restart_frac=1.0, base_rate=18.0, boost_rate=150.0, spawn_r=2.9,
        shed_keep=0.7, highlight=True, spawn_mode="top", theme="dark",
    ),
}


class Sim:
    def __init__(self, p: P, rng: np.random.Generator, text: str):
        self.p = p
        self.rng = rng
        self.gw, self.gh = p.W // p.CELL, p.H // p.CELL
        n = p.max_drops
        self.x = np.zeros(n)
        self.y = np.zeros(n)
        self.vx = np.zeros(n)
        self.vy = np.zeros(n)
        self.r2 = np.zeros(n)  # 半径^2 (体積の代わり)
        self.moving = np.zeros(n, bool)
        self.rest = np.zeros(n)  # 再び動き出せるまでの残り時間 (s)
        self.fresh = np.zeros(n, bool)  # 着地したばかり (このフレームだけ合体できる)
        self.alive = np.zeros(n, bool)
        self.wet = np.zeros((self.gh, self.gw))
        self.fric = 1 + p.fric_var * (2 * value_noise((self.gh, self.gw), 6, rng) - 1)
        self.fric_t = 0.0
        self.set_text(text)

    # --- 数字 ---------------------------------------------------------
    def set_text(self, text: str):
        p = self.p
        self.text = text
        self.h, bboxes = text_hydro(
            text, self.gw, self.gh, self.rng, height_frac=p.height_frac, edge_noise=p.edge_noise
        )
        # 監視区画: 各文字を 横4 x 縦6 に分割
        cells = []
        for bx, by, bw, bh in bboxes:
            for i in range(6):
                for j in range(4):
                    x0 = bx + bw * j // 4
                    x1 = bx + bw * (j + 1) // 4
                    y0 = by + bh * i // 6
                    y1 = by + bh * (i + 1) // 6
                    m = self.h[y0:y1, x0:x1] > 0.3
                    if m.sum() >= 3:
                        cells.append((x0, y0, x1, y1))
        self.cells = cells
        self.cov = np.zeros(len(cells))

    # --- 1ステップ -----------------------------------------------------
    def step(self, dt_: float):
        p, rng = self.p, self.rng
        C = p.CELL
        self._spawn(dt_)
        a = np.flatnonzero(self.alive)
        gx = np.clip((self.x[a] / C).astype(int), 0, self.gw - 1)
        gy = np.clip((self.y[a] / C).astype(int), 0, self.gh - 1)
        h = self.h[gy, gx]
        wet = np.clip(self.wet[gy, gx], 0, 1)
        r = np.sqrt(self.r2[a])
        rc = p.r_crit * self.fric[gy, gx] * (1 + p.hydro_hold * h) * (1 - p.wet_ease * wet * (1 - h))

        mv = self.moving[a]
        self.rest[a[~mv]] -= dt_
        # 静止 → 滑り出し: 限界を超えた / 休み明けで十分な大きさ (数字の上以外)
        resting = self.rest[a] > 0
        # 数字の外では、非常に大きな水滴以外は休み時間が終わるまで動かない
        over = ~mv & (r > rc) & (~resting | (r > 1.8 * rc) | (h > 0.3))
        rested = ~mv & (self.rest[a] <= 0) & (r > rc * p.restart_frac) & (h <= 0.3)
        start = over | rested
        # 移動 → 停止 (水が尽きる / 数字に引っかかる)
        speed = np.hypot(self.vx[a], self.vy[a])
        # 滑り出すほど大きい水滴は引っかからない
        cap_p = p.capture * h * dt_ * np.clip(1 - r / rc, 0, 1)
        # 水切れ判定は数字に関係なく (ガラスそのものの摩擦で) 行う
        starve = r < p.r_crit * 0.45 * self.fric[gy, gx]
        pin = rng.random(a.size) < p.random_pin * dt_
        stop = mv & (starve | pin | (rng.random(a.size) < cap_p))
        # 数字の上で限界を超えた水滴は、余った分だけを下へ垂らす (本体は残る)
        shed = over & (h > 0.3)
        if shed.any():
            self._shed(a[shed], rc[shed])
            start &= ~shed
        mv = (mv | start) & ~stop
        self.moving[a] = mv
        self.vx[a[stop]] = 0
        self.vy[a[stop]] = 0
        # 止まったら、しばらく (大きい水滴ほど短く) 留まる
        self.rest[a[stop]] = rng.exponential(p.rest_mean, stop.sum()) * np.clip(rc[stop] / r[stop], 0.5, 3)

        m = a[mv]
        if m.size:
            gxm, gym = gx[mv], gy[mv]
            # 濡れた筋の方へ横に寄る
            gyb = np.clip(gym + 2, 0, self.gh - 1)
            wl = self.wet[gyb, np.clip(gxm - 2, 0, self.gw - 1)]
            wr = self.wet[gyb, np.clip(gxm + 2, 0, self.gw - 1)]
            bias = np.clip(wr - wl, -1, 1) * 80
            self.vx[m] += (rng.normal(0, p.lateral_noise, m.size) + bias - p.drag * 4 * self.vx[m]) * dt_
            self.vy[m] += (p.gravity * (0.6 + 0.4 * np.clip(r[mv] / 8, 0, 1)) - p.drag * self.vy[m]) * dt_
            sp = np.hypot(self.vx[m], self.vy[m])
            k = np.minimum(1, p.max_speed / np.maximum(sp, 1e-6))
            self.vx[m] *= k
            self.vy[m] *= k
            dist = sp * k * dt_
            self.x[m] += self.vx[m] * dt_
            self.y[m] += self.vy[m] * dt_
            # 跡を残して体積が減る
            loss = p.trail_loss * dist * (1 + 2 * h[mv])
            self.r2[m] = np.maximum(self.r2[m] - loss, 0)
            np.add.at(self.wet, (gym, gxm), 0.07 * dist / C)

        # 静止水滴の蒸発 (数字の上ではほぼ蒸発しない)
        s = a[~mv]
        self.r2[s] -= p.drop_evap * dt_ * (1 - 0.9 * h[~mv]) * 10
        # 消滅
        dead = (self.r2 < 0.6) | (self.y > p.H + 20) | (self.x < -20) | (self.x > p.W + 20)
        self.alive &= ~dead

        self._merge()
        self.fresh[:] = False
        self._wet_update(dt_)
        # 埋まり率は雨量の調整に使うだけなので 1 秒に 5 回で十分
        self._cov_t = getattr(self, "_cov_t", 1.0) + dt_
        if self._cov_t >= 0.2:
            self._cov_t = 0.0
            self._coverage()

    def _shed(self, idx: np.ndarray, rc: np.ndarray):
        keep = (self.p.shed_keep * rc) ** 2
        excess = self.r2[idx] - keep
        free = np.flatnonzero(~self.alive)[: idx.size]
        idx, keep, excess = idx[: free.size], keep[: free.size], excess[: free.size]
        self.r2[idx] = keep
        r_new = np.sqrt(excess)
        self.x[free] = self.x[idx] + self.rng.normal(0, 1.5, free.size)
        self.y[free] = self.y[idx] + np.sqrt(keep) + r_new * 0.9
        self.vx[free] = 0
        self.vy[free] = 30
        self.r2[free] = excess
        self.moving[free] = True
        self.rest[free] = 0
        self.alive[free] = True

    def _spawn(self, dt_: float):
        p, rng = self.p, self.rng
        rain = p.spawn_mode == "rain"
        xs, ys = [], []
        n = rng.poisson(p.base_rate * dt_)
        xs.extend(rng.uniform(0, p.W, n))
        ys.extend(rng.uniform(0, p.H, n) if rain else rng.uniform(-10, 0, n))
        # 埋まり不足の区画の真上に追加で降らせる
        if len(self.cells):
            deficit = np.clip(p.target_cov - self.cov, 0, None) / p.target_cov
            k = rng.poisson(p.boost_rate * deficit.mean() * dt_)
            if k:
                idx = rng.choice(len(self.cells), k, p=deficit / deficit.sum())
                for i in idx:
                    x0, y0, x1, y1 = self.cells[i]
                    xs.append(rng.uniform(x0, x1) * p.CELL)
                    # rain: 区画とその少し上のどこかに着地 / top: 上端から
                    ys.append(rng.uniform(y0 - p.boost_above, y1) * p.CELL if rain else rng.uniform(-10, 0))
        if not xs:
            return
        free = np.flatnonzero(~self.alive)[: len(xs)]
        k = free.size
        self.x[free] = np.asarray(xs[:k]) + rng.normal(0, 6, k)
        self.y[free] = np.asarray(ys[:k])
        self.vx[free] = 0
        if rain:
            # 着地: 止まった状態で現れ、しばらくそのまま
            self.vy[free] = 0
            self.rest[free] = rng.exponential(p.rest_mean, k)
            self.fresh[free] = True
        else:
            self.vy[free] = rng.uniform(20, 60, k)
            self.rest[free] = 0
        self.r2[free] = np.clip(rng.lognormal(np.log(p.spawn_r), 0.3, k), p.spawn_r * 0.6, p.spawn_r * 1.7) ** 2
        self.moving[free] = not rain
        self.alive[free] = True

    def _merge(self):
        a = np.flatnonzero(self.alive)
        if a.size < 2:
            return
        x, y, r = self.x[a], self.y[a], np.sqrt(self.r2[a])
        # 空間ハッシュ: 16px ごとのバケツで近傍だけ比較
        B = 16
        key = (x // B).astype(np.int64) * 100000 + (y // B).astype(np.int64)
        order = np.argsort(key)
        merged = set()
        buckets: dict[int, list[int]] = {}
        for i in order:
            buckets.setdefault(int(key[i]), []).append(int(i))
        for kk, lst in buckets.items():
            cand = []
            bx, by = divmod(kk, 100000)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    cand.extend(buckets.get((bx + dx) * 100000 + by + dy, ()))
            for i in lst:
                if i in merged:
                    continue
                for j in cand:
                    if j <= i or j in merged:
                        continue
                    ia_, ja_ = a[i], a[j]
                    if not (self.moving[ia_] or self.moving[ja_] or self.fresh[ia_] or self.fresh[ja_]):
                        continue  # 止まっている水滴同士は合体しない (着地直後は別)
                    if (x[i] - x[j]) ** 2 + (y[i] - y[j]) ** 2 < (0.8 * (r[i] + r[j])) ** 2:
                        ia, ja = a[i], a[j]
                        big, small = (ia, ja) if self.r2[ia] >= self.r2[ja] else (ja, ia)
                        tot = self.r2[big] + self.r2[small]
                        pin_b = not (self.moving[big] or self.fresh[big])
                        pin_s = not (self.moving[small] or self.fresh[small])
                        if pin_s and not pin_b:
                            # 止まっている水滴が水を取り込む (接触線が固定されている)
                            self.x[big] = self.x[small]
                            self.y[big] = self.y[small]
                        elif pin_b == pin_s:
                            w = self.r2[small] / tot
                            self.x[big] += (self.x[small] - self.x[big]) * w
                            self.y[big] += (self.y[small] - self.y[big]) * w
                        self.vy[big] = max(self.vy[big], self.vy[small])
                        self.r2[big] = tot
                        # 静止した水滴とぶつかったら一旦止まる (次フレームで大きさを見て滑り出し判定)
                        self.moving[big] &= self.moving[small]
                        self.alive[small] = False
                        merged.add(i if small == ia else j)
                        r[i if big == ia else j] = np.sqrt(tot)
                        if small == ia:
                            break

    def _wet_update(self, dt_: float):
        p = self.p
        tau = p.wet_tau + (p.wet_tau_glyph - p.wet_tau) * self.h
        self.wet *= np.exp(-dt_ / tau)
        np.minimum(self.wet, 1.5, out=self.wet)
        # 摩擦ムラはゆっくり変化させる
        self.fric_t += dt_
        if self.fric_t > 30:
            self.fric_t = 0
            new = 1 + p.fric_var * (2 * value_noise((self.gh, self.gw), 6, self.rng) - 1)
            self.fric = 0.97 * self.fric + 0.03 * new

    def _coverage(self):
        # 静止水滴が覆っている格子を数える
        C = self.p.CELL
        occ = np.zeros((self.gh, self.gw), bool)
        a = np.flatnonzero(self.alive & ~self.moving)
        for i in a:
            r = np.sqrt(self.r2[i]) / C
            cx, cy = self.x[i] / C, self.y[i] / C
            x0, x1 = int(max(0, cx - r)), int(min(self.gw, cx + r + 1))
            y0, y1 = int(max(0, cy - r)), int(min(self.gh, cy + r + 1))
            if y1 <= y0 or x1 <= x0:  # 画面外 (負の終端はスライスで逆向きに解釈されるので除外)
                continue
            yy, xx = np.ogrid[y0:y1, x0:x1]
            occ[y0:y1, x0:x1] |= (yy + 0.5 - cy) ** 2 + (xx + 0.5 - cx) ** 2 <= r * r
        self.occ = occ
        # 止まった水滴の下は濡れた膜になる (数字が水の膜として残る)
        np.maximum(self.wet, occ * 0.45, out=self.wet)
        for k, (x0, y0, x1, y1) in enumerate(self.cells):
            m = self.h[y0:y1, x0:x1] > 0.3
            filled = occ[y0:y1, x0:x1]
            self.cov[k] = filled[m].mean()


class Renderer:
    def __init__(self, p: P):
        self.p = p
        self.bg = background(p.W, p.H)
        if p.theme == "light":
            mw, mh = p.W // self.MB, p.H // self.MB
            scene = scene_background(mw, mh, np.random.default_rng())
            self.clear = blur3(scene, 1)  # 水越しに透けて見える景色
            fog = blur3(blur3(scene, 6), 6)
            self.fogged = fog * (1 - p.fog) + 245 * p.fog  # 曇りガラス越しの景色
            # 曇りの合成は粗い格子 (CELL) で行う (濡れた跡はもともとぼやけているので十分)
            k = p.CELL // self.MB
            self.clear_c = blur3(self.clear, k)[::k, ::k].copy()
            self.fogged_c = self.fogged[::k, ::k].copy()
        self.sprites: dict[tuple[int, int], pygame.Surface] = {}
        self.font = pygame.font.Font(None, 20)

    def sprite(self, r: float, stretch: float):
        key = (max(1, int(round(r))), int(round(stretch * 10)))
        s = self.sprites.get(key)
        if s is None:
            if self.p.theme == "light":
                s = make_light_drop_sprite(key[0], key[1] / 10)
            else:
                s = make_drop_sprite(key[0], key[1] / 10, highlight=self.p.highlight)
            self.sprites[key] = s
        return s

    MB = 2  # メタボール計算の格子 (px)
    MB_MIN_R = 1.5  # これより小さい水滴はメタボールにせず丸い粒で描く (格子に丸めると四角くなるため)
    T = 0.5625  # しきい値: 核半径 R=2r のとき単独の水滴の見かけ半径が r になる値

    def _kernel(self, r: float, ox: float, oy: float):
        """半径 r (格子単位)、中心のずれ (ox, oy) の水滴の場の核. 0.25 刻みでキャッシュ."""
        key = (max(0.5, round(r * 4) / 4), round(ox * 4) / 4, round(oy * 4) / 4)
        cache = self.__dict__.setdefault("_kcache", {})
        if key not in cache:
            rq, qx, qy = key
            R = int(np.ceil(2 * rq)) + 1
            yy, xx = np.mgrid[-R : R + 1, -R : R + 1].astype(np.float32)
            d2 = ((xx + 0.5 - qx) ** 2 + (yy + 0.5 - qy) ** 2) / (2 * rq) ** 2
            K = (np.clip(1 - d2, 0, None) ** 2).astype(np.float32)
            cache[key] = (K, K * np.float32(rq), R)
        return cache[key]

    def metaball_layer(self, sim: Sim) -> pygame.Surface:
        """止まっている水滴を、くっつき合う水の塊として描いた RGBA レイヤー."""
        p, MB, T = self.p, self.MB, self.T
        still = np.flatnonzero(sim.alive & ~sim.moving & (sim.r2 >= self.MB_MIN_R**2))
        # 止まっている水滴が変わらなければ前回の結果を使う
        # (蒸発で半径は毎フレーム少しずつ変わるので、0.25px 単位に丸めて比較する)
        q = np.stack([sim.x[still].round(), sim.y[still].round(), (np.sqrt(sim.r2[still]) * 4).round()])
        key = hash((still.tobytes(), q.astype(np.int32).tobytes()))
        now = time.perf_counter()
        if hasattr(self, "_mb_surf") and (key == self._mb_key or now - self._mb_time < 1 / 15):
            return self._mb_surf  # 変化なし、または前回から 1/15 秒以内
        self._mb_time = now
        mw, mh = p.W // MB, p.H // MB
        f = np.zeros((mh, mw), np.float32)  # 場の強さ
        fr = np.zeros((mh, mw), np.float32)  # 半径で重み付けした場 (高さ用)
        for i in still:
            r = np.sqrt(sim.r2[i]) / MB
            fx, fy = sim.x[i] / MB, sim.y[i] / MB
            cx, cy = int(np.floor(fx)), int(np.floor(fy))
            K, Kr, R = self._kernel(r, fx - cx, fy - cy)
            x0, y0 = cx - R, cy - R
            x1, y1 = x0 + K.shape[1], y0 + K.shape[0]
            sx0, sy0 = max(0, -x0), max(0, -y0)
            sx1 = K.shape[1] - max(0, x1 - mw)
            sy1 = K.shape[0] - max(0, y1 - mh)
            if sx1 <= sx0 or sy1 <= sy0:
                continue
            f[y0 + sy0 : y0 + sy1, x0 + sx0 : x0 + sx1] += K[sy0:sy1, sx0:sx1]
            fr[y0 + sy0 : y0 + sy1, x0 + sx0 : x0 + sx1] += Kr[sy0:sy1, sx0:sx1]
        # 高さ: 塊の局所的な大きさ × 縁からの盛り上がり
        rad = fr / np.maximum(f, np.float32(1e-6))
        hgt = rad * np.sqrt(np.clip((f - T) / (1 - T), 0, 1))
        gy = np.zeros_like(hgt)
        gx = np.zeros_like(hgt)
        gy[1:-1] = (hgt[2:] - hgt[:-2]) * 0.5
        gx[:, 1:-1] = (hgt[:, 2:] - hgt[:, :-2]) * 0.5
        # 以降は水がある画素だけ計算する
        m = f > T - 0.08
        ys, xs = np.nonzero(m)
        fm, radm, gxm, gym = f[m], rad[m], gx[m], gy[m]
        inside = np.clip((fm - T) / 0.15 + 0.5, 0, 1)  # 縁のアンチエイリアス
        nz = 1.0 / np.sqrt(gxm * gxm + gym * gym + 1)
        nx, ny = -gxm * nz, -gym * nz
        rim = np.clip(1 - nz, 0, 1) ** 0.8  # 縁ほど 1
        if p.theme == "light":
            # 凸レンズ: 法線と逆方向の景色を映す (縁ほど大きくずれる → 上下反転して見える)
            k = p.refraction * radm
            sy = np.clip((ys - ny * k).astype(np.int32), 0, mh - 1)
            sx = np.clip((xs - nx * k).astype(np.int32), 0, mw - 1)
            rgb = self.clear[sy, sx] * (1 - 0.45 * rim[:, None] ** 1.5)
            # 下側の内側に光が集まって少し明るい
            rgb = rgb + 35 * np.clip(ny * 2, 0, 1)[:, None] * (1 - rim[:, None])
            alpha = 255 * inside
        else:
            # 縁ほど濃く (特に下側)、中央は透明
            tdark = np.clip(rim * (0.55 + 0.45 * np.clip(ny, 0, 1)), 0, 1)[:, None]
            base = np.array([150, 175, 200], np.float32)
            dark = np.array([20, 30, 45], np.float32)
            rgb = base * (1 - tdark) + dark * tdark
            alpha = (60 + 170 * rim) * inside
            if p.highlight:
                L = np.array([-0.45, -0.6, 0.66]); L /= np.linalg.norm(L)
                Hh = L + np.array([0, 0, 1.0]); Hh /= np.linalg.norm(Hh)
                spec = np.clip(nx * Hh[0] + ny * Hh[1] + nz * Hh[2], 0, 1) ** 60
                rgb = rgb * (1 - spec[:, None]) + 255 * spec[:, None]
                alpha = np.maximum(alpha, 230 * spec * inside)
        rgba = np.zeros((mh, mw, 4), np.uint8)
        rgba[ys, xs, :3] = np.clip(rgb, 0, 255)
        rgba[ys, xs, 3] = np.clip(alpha, 0, 255)
        layer = pygame.image.frombuffer(rgba.tobytes(), (mw, mh), "RGBA")
        self._mb_key, self._mb_surf = key, pygame.transform.smoothscale(layer, (p.W, p.H))
        return self._mb_surf

    def draw(self, screen: pygame.Surface, sim: Sim, debug: bool, label: str):
        p = self.p
        if p.theme == "light":
            self._draw_light_base(screen, sim, debug)
        else:
            self._draw_dark_base(screen, sim, debug)
        self._draw_drops(screen, sim, debug, label)

    def _draw_light_base(self, screen: pygame.Surface, sim: Sim, debug: bool):
        """曇りガラス: 濡れた所だけ曇りが取れて景色が透ける."""
        p = self.p
        wet = box_blur(np.clip(sim.wet, 0, 1), 1)
        c = (np.clip(wet * 1.3, 0, 1) * 0.9)[..., None].astype(np.float32)
        img = self.fogged_c + (self.clear_c - self.fogged_c) * c
        if debug:
            img[..., 0] += sim.h * 60
            img[..., 1:] -= sim.h[..., None] * 30
        img = np.clip(img, 0, 255).astype(np.uint8)
        surf = pygame.image.frombuffer(img.tobytes(), (img.shape[1], img.shape[0]), "RGB")
        screen.blit(pygame.transform.smoothscale(surf, (p.W, p.H)), (0, 0))

    def _draw_dark_base(self, screen: pygame.Surface, sim: Sim, debug: bool):
        p = self.p
        wet = box_blur(box_blur(np.clip(sim.wet, 0, 1), 1), 1)
        small = np.clip(self.bg[:: p.CELL, :: p.CELL][: sim.gh, : sim.gw] + wet[..., None] * np.array([16, 20, 26]), 0, 255)
        if debug:
            small[..., 0] += sim.h * 90
            small = np.clip(small, 0, 255)
        surf = pygame.surfarray.make_surface(small.astype(np.uint8).transpose(1, 0, 2))
        screen.blit(pygame.transform.smoothscale(surf, (p.W, p.H)), (0, 0))

    def _draw_drops(self, screen: pygame.Surface, sim: Sim, debug: bool, label: str):
        p = self.p
        if p.metaball:
            screen.blit(self.metaball_layer(sim), (0, 0))
            a = np.flatnonzero(sim.alive & (sim.moving | (sim.r2 < self.MB_MIN_R**2)))
        else:
            a = np.flatnonzero(sim.alive)
        for i in a:
            r = np.sqrt(sim.r2[i])
            st = 1.0 + (min(0.5, sim.vy[i] / 300) if sim.moving[i] else 0.0)
            sp = self.sprite(r, st)
            screen.blit(sp, sp.get_rect(center=(int(sim.x[i]), int(sim.y[i]))))
        if debug:
            for (x0, y0, x1, y1), c in zip(sim.cells, sim.cov):
                col = (80, 220, 120) if c >= p.target_cov else (240, 120, 80)
                rect = pygame.Rect(x0 * p.CELL, y0 * p.CELL, (x1 - x0) * p.CELL, (y1 - y0) * p.CELL)
                pygame.draw.rect(screen, col, rect, 1)
            info = f"{label}  drops={int(sim.alive.sum())}  cov={sim.cov.mean() if len(sim.cov) else 0:.2f}"
            col = (20, 20, 20) if p.theme == "light" else (240, 240, 240)
            screen.blit(self.font.render(info, True, col), (8, 8))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--shots", default="", help="ヘッドレス時に撮る時刻(秒)をカンマ区切り")
    ap.add_argument("--advance-at", default="", help="ヘッドレス時に1分進める時刻(秒)をカンマ区切り")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--preset", choices=list(PRESETS), default="slow")
    ap.add_argument("--no-metaball", action="store_true")
    ap.add_argument("--theme", choices=["light", "dark"], default=None)
    args = ap.parse_args()

    seed = args.seed if args.seed is not None else int(time.time())
    print(f"seed={seed}")
    rng = np.random.default_rng(seed)
    p = P(**PRESETS[args.preset])
    if args.no_metaball:
        p.metaball = False
    if args.theme:
        p.theme = args.theme
    pygame.init()
    screen = pygame.display.set_mode((p.W, p.H))
    pygame.display.set_caption("waterclock experiment 2")
    offset = dt.timedelta()

    def now_text():
        return (dt.datetime.now() + offset).strftime("%H:%M")

    sim = Sim(p, rng, now_text())
    ren = Renderer(p)
    debug = args.debug
    paused = False
    fullscreen = False
    clock = pygame.time.Clock()
    out = Path(__file__).parent / "out"
    out.mkdir(exist_ok=True)

    if args.headless:
        shots = sorted(float(s) for s in args.shots.split(",") if s)
        adv = sorted(float(s) for s in args.advance_at.split(",") if s)
        t = 0.0
        DT = 1 / 30
        t0 = time.perf_counter()
        steps = 0
        while shots:
            sim.step(DT)
            steps += 1
            t += DT
            if adv and t >= adv[0]:
                adv.pop(0)
                offset += dt.timedelta(minutes=1)
                sim.set_text(now_text())
            if t >= shots[0]:
                shots.pop(0)
                ren.draw(screen, sim, debug, f"t={t:.0f}s {sim.text}")
                path = out / f"exp2_{args.preset}{'' if p.metaball else '_nomb'}_t{int(t):03d}.png"
                pygame.image.save(screen, str(path))
                print(path, f"drops={int(sim.alive.sum())} cov={sim.cov.mean():.2f}")
        el = time.perf_counter() - t0
        print(f"{steps} steps in {el:.1f}s = {steps / el:.0f} steps/s (描画除く目安)")
        return

    while True:
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                return
            if e.type == pygame.KEYDOWN:
                if e.key == pygame.K_t:
                    offset += dt.timedelta(minutes=1)
                elif e.key == pygame.K_m:
                    p.metaball = not p.metaball
                elif e.key == pygame.K_d:
                    debug = not debug
                elif e.key == pygame.K_SPACE:
                    paused = not paused
                elif e.key == pygame.K_F11:
                    fullscreen = not fullscreen
                    pygame.display.toggle_fullscreen()
        if now_text() != sim.text:
            sim.set_text(now_text())
        dt_ = min(clock.tick(60) / 1000, 1 / 20)
        if not paused:
            sim.step(dt_)
        ren.draw(screen, sim, debug, f"{sim.text}  fps={clock.get_fps():.0f}")
        pygame.display.flip()


if __name__ == "__main__":
    main()

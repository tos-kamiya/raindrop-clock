# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""描画: シミュレーションの状態から RGBA 画像 (numpy 配列) を作る.

画面には 2 枚を重ねて表示する:
  - 背景 (セル解像度): 曇りガラス。濡れた所だけ曇りが取れる
  - 水 (陰影格子 = 2px 解像度): メタボールで描いた水滴・水の膜

どちらも画面サイズへの拡大は表示側 (Qt) に任せる。
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from .config import Config
from .imaging import blur3, box_blur, scene_background
from .simulation import WaterSim

RENDER_PX = 2  # 陰影計算の格子 (px) の既定値. Config.render_px で変えられる

# 水滴の半径 (セル単位) の区分: 小さい水滴は細かく、大きい水滴は粗く
LEVELS = np.array([0.35, 0.5, 0.65, 0.8, 1.0, 1.2, 1.45, 1.75, 2.1, 2.5, 3.0, 3.6, 4.3, 5.0], np.float32)

MIST_RGB = np.array([238, 242, 246], np.float32)  # transparent テーマの曇りの色
RIM_RGB = np.array([55, 70, 85], np.float32)  # transparent テーマの水滴の縁の色

# transparent テーマのハイライト: 左上の手前からの光の映り込み。これがないと、
# 縁が暗く下側だけ明るい水滴は「へこみ」に見える (光は上から来るものと見なされるため)
_L = np.array([-0.35, -0.75, 0.55], np.float32)
_L /= np.linalg.norm(_L)
HIGHLIGHT_H = (_L + np.array([0, 0, 1], np.float32)) / np.linalg.norm(_L + np.array([0, 0, 1], np.float32))
HIGHLIGHT_SHINE = 12.0  # 大きいほど小さく鋭い点になる
HIGHLIGHT_GAIN = 230.0  # ハイライトの強さ (アルファ換算)
LIGHT_XY = _L[:2] / np.linalg.norm(_L[:2])  # 光の来る向き (画面内)
RIM_ASYM = 0.4  # 縁の暗さの偏り: 光の側は明るく、反対側は暗く
CAUSTIC_GAIN = 60.0  # 下側の内側に集まる光の強さ (アルファ換算). 強いと「へこみ」に見える
SHADOW_OFFSET = (2, 1)  # 水滴の影のずれ (陰影格子の画素, 下・右)
SHADOW_ALPHA = 30.0  # 水滴の影の濃さ (濃いと金属の打ち出しのように見える)
SHEEN_GAIN = 0.0  # 光の側の斜面の、広くぼんやりした映り込みの強さ
RIM_GAIN = 150.0  # 縁の暗さ (アルファ換算). 強いと輪郭が硬く、水らしくなくなる
SPEC_INSET = 2.0  # ハイライトを縁から内側へ寄せる度合い (0: 寄せない)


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


class Renderer:
    def __init__(
        self,
        cfg: Config,
        gw: int,
        gh: int,
        rng: np.random.Generator,
        scene: Callable[[int, int], np.ndarray] | None = None,
    ):
        """scene: 背景の景色を返す関数 (幅, 高さ) -> (高さ, 幅, 3) の RGB 配列.
        省略すると景色を生成する. scene テーマでのみ使う.
        """
        self.cfg = cfg
        self.gw, self.gh = gw, gh
        self.up = max(1, cfg.CELL // cfg.render_px)  # セル 1 つが陰影格子の何画素分か
        # しきい値: 核半径 k*r のとき、単独の水滴の見かけの半径が r になる値
        self.T = float((1 - 1 / cfg.kernel_k**2) ** 2)
        mh, mw = gh * self.up, gw * self.up
        if cfg.theme == "scene":
            img = scene(mw, mh) if scene is not None else scene_background(mw, mh, rng)
            img = np.asarray(img, np.float32)
            if img.shape != (mh, mw, 3):
                raise ValueError(f"scene has the wrong shape: {img.shape} (expected {(mh, mw, 3)})")
            self.clear = blur3(img, 1)  # 水越しに透けて見える景色
            fogged = blur3(blur3(img, 6), 6) * (1 - cfg.fog) + 245 * cfg.fog  # 曇りガラス越し
            k = self.up
            self.clear_c = blur3(self.clear, k)[::k, ::k][:gh, :gw].copy()
            self.fogged_c = fogged[::k, ::k][:gh, :gw].copy()
        # メタボールの場を FFT で一括計算するための準備
        pad = int(np.ceil(cfg.kernel_k * LEVELS[-1])) + 1
        self.fshape = (fast_len(gh + pad), fast_len(gw + pad))  # セル格子 (余白付き)
        self.mshape = (self.fshape[0] * self.up, self.fshape[1] * self.up)  # 陰影格子
        self.kfft: dict[float, np.ndarray] = {}

    # --- メタボールの場 -------------------------------------------------
    def _kernel_fft(self, rq: float) -> np.ndarray:
        """半径 rq (セル単位) の核の rFFT (陰影格子の解像度、原点中心で折り返し)."""
        K = self.kfft.get(rq)
        if K is None:
            H, W = self.mshape
            # 水滴はセル (up x up 画素) の左上に置くので、核をずらしてセルの中心に合わせる
            sh = (self.up - 1) / 2
            yy = np.fft.fftfreq(H, 1 / H)[:, None] - sh
            xx = np.fft.fftfreq(W, 1 / W)[None, :] - sh
            R = self.cfg.kernel_k * rq * self.up  # 核半径 k*r を陰影格子の単位に
            k = np.clip(1 - (xx * xx + yy * yy) / (R * R), 0, None) ** 2
            K = self.kfft[rq] = np.fft.rfft2(k).astype(np.complex64)
        return K

    def fields(self, sim: WaterSim) -> tuple[np.ndarray, np.ndarray]:
        """セルの水量から、メタボールの場 f と半径で重み付けした場 fr を作る (陰影格子の解像度)."""
        cfg = self.cfg
        H, W = self.fshape
        rc = cfg.unit_r * np.sqrt(sim.w) / cfg.CELL  # セル単位の半径
        lv = np.searchsorted((LEVELS[1:] + LEVELS[:-1]) / 2, rc)  # 最も近い区分
        lv[sim.w <= 0] = -1
        # セル格子の FFT を縦に up 回並べ、列は k mod W で拾うと、
        # 「up 画素おきに置いた」陰影格子の rFFT になる
        u = self.up
        rows = np.tile(np.arange(H), u)
        cols = np.arange(W * u // 2 + 1) % W
        accf = np.zeros((u * H, W * u // 2 + 1), np.complex64)
        accr = np.zeros_like(accf)
        for li in np.unique(lv[lv >= 0]):
            r = float(LEVELS[li])
            ind = np.zeros(self.fshape, np.float32)
            ind[: sim.gh, : sim.gw] = lv == li
            F = np.fft.fft2(ind).astype(np.complex64)[rows][:, cols] * self._kernel_fft(r)
            accf += F
            accr += F * np.float32(r * u)  # 高さは陰影格子単位の半径
        f = np.fft.irfft2(accf, self.mshape)[: sim.gh * u, : sim.gw * u]
        fr = np.fft.irfft2(accr, self.mshape)[: sim.gh * u, : sim.gw * u]
        return f.astype(np.float32), fr.astype(np.float32)

    # --- 画像 ---------------------------------------------------------
    def water_rgba(self, sim: WaterSim) -> np.ndarray:
        """水滴・水の膜の RGBA 画像 (陰影格子の解像度, uint8, 非乗算アルファ)."""
        cfg, T = self.cfg, self.T
        f, fr = self.fields(sim)
        mh, mw = f.shape
        rad = fr / np.maximum(f, np.float32(1e-6))
        hgt = rad * np.sqrt(np.clip((f - T) / (1 - T), 0, 1))
        gy = np.zeros_like(hgt)
        gx = np.zeros_like(hgt)
        gy[1:-1] = (hgt[2:] - hgt[:-2]) * 0.5
        gx[:, 1:-1] = (hgt[:, 2:] - hgt[:, :-2]) * 0.5
        # 以降は水がある画素だけ計算する
        m = f > T - 0.04
        ys, xs = np.nonzero(m)
        fm, radm, gxm, gym = f[m], rad[m], gx[m], gy[m]
        inside = np.clip((fm - T) / 0.08 + 0.5, 0, 1)  # 縁のアンチエイリアス
        nz = 1.0 / np.sqrt(gxm * gxm + gym * gym + 1)
        nx, ny = -gxm * nz, -gym * nz
        rim = np.clip(1 - nz, 0, 1) ** 0.8  # 縁ほど 1
        caustic = np.clip(ny * 2, 0, 1) * (1 - rim)  # 下側の内側に光が集まる
        if cfg.theme == "scene":
            # 凸レンズ: 法線と逆方向の景色を映す (縁ほど大きくずれる → 上下反転して見える)
            k = cfg.refraction * radm
            sy = np.clip((ys - ny * k).astype(np.int32), 0, mh - 1)
            sx = np.clip((xs - nx * k).astype(np.int32), 0, mw - 1)
            rgb = self.clear[sy, sx] * (1 - 0.45 * rim[:, None] ** 1.5) + 35 * caustic[:, None]
            alpha = 255 * inside
        else:
            # 透明な水滴: 中はデスクトップが透ける。左上から光が当たる見え方にして盛り上がりを出す:
            # 光の側の縁は明るく (ハイライト・映り込み)、反対側の縁は暗く、右下に影を落とす
            hx, hy, hz = HIGHLIGHT_H
            spec = np.clip(nx * hx + ny * hy + nz * hz, 0, 1) ** HIGHLIGHT_SHINE * (1 - rim) ** SPEC_INSET
            # 縁の向き (外向き) が光の側か: -1 (反対側) .. 1 (光の側)
            facing = (nx * LIGHT_XY[0] + ny * LIGHT_XY[1]) / np.maximum(np.sqrt(nx * nx + ny * ny), 1e-6)
            a_rim = RIM_GAIN * rim * np.clip(1 - RIM_ASYM * facing, 0, 2)
            a_light = np.maximum(CAUSTIC_GAIN * caustic, HIGHLIGHT_GAIN * spec)  # 白く光る部分
            if SHEEN_GAIN > 0:
                a_light = np.maximum(a_light, SHEEN_GAIN * np.clip(facing, 0, 1) * rim)
            wr = (a_rim / np.maximum(a_rim + a_light, 1e-6))[:, None]
            rgb = RIM_RGB * wr + 255 * (1 - wr)
            alpha = (12 + np.maximum(a_rim, a_light)) * inside
        out = np.zeros((mh, mw, 4), np.uint8)
        if cfg.theme != "scene" and SHADOW_ALPHA > 0:
            # 水滴の右下にうっすら影を落とす (盛り上がって見えるように)
            dy, dx = SHADOW_OFFSET
            sh = np.zeros_like(f)
            sh[dy:, dx:] = np.clip((f[: mh - dy, : mw - dx] - T) / 0.08 + 0.5, 0, 1)
            sh *= ~m
            out[..., :3] = RIM_RGB.astype(np.uint8)
            out[..., 3] = np.clip(SHADOW_ALPHA * sh, 0, 255).astype(np.uint8)
        out[ys, xs, :3] = np.clip(rgb, 0, 255)
        out[ys, xs, 3] = np.clip(alpha, 0, 255)
        return out

    def base_rgba(self, sim: WaterSim, debug: bool = False) -> np.ndarray:
        """曇りガラスの RGBA 画像 (セル解像度, uint8, 非乗算アルファ). 濡れた所は曇りが取れる."""
        cfg = self.cfg
        clear = (np.clip(box_blur(np.clip(sim.wet, 0, 1), 1) * 1.3, 0, 1) * 0.9).astype(np.float32)
        out = np.empty((sim.gh, sim.gw, 4), np.float32)
        if cfg.theme == "scene":
            out[..., :3] = self.fogged_c + (self.clear_c - self.fogged_c) * clear[..., None]
            out[..., 3] = 255
        else:
            out[..., :3] = MIST_RGB
            out[..., 3] = 255 * cfg.opacity * (1 - clear)
        if debug:
            out[..., 0] += sim.h * 60
            out[..., 1:3] -= sim.h[..., None] * 30
            out[..., 3] = np.maximum(out[..., 3], sim.h * 120)
        return np.clip(out, 0, 255).astype(np.uint8)

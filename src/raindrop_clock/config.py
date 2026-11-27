# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""パラメータ.

値は「4px セル・30Hz」を基準に書いてあり、Config.create() でセルの大きさと
更新回数に合わせて換算する (画面上の大きさ px と速さ px/秒 を保つ)。
"""

from __future__ import annotations

from dataclasses import dataclass, replace

BASE_CELL = 4
BASE_HZ = 30.0


@dataclass(frozen=True)
class Config:
    W: int = 960  # シミュレーションの論理解像度 (画面にはこれを拡大して表示する)
    H: int = 540
    CELL: int = BASE_CELL  # 1セル = 最小の水滴の大きさ (px)
    tick_hz: float = BASE_HZ  # 1秒あたりのティック数 (1ティックで最大1セル移動)
    unit_r: float = 2.4  # 水量 1 の水滴の半径 (px). 半径 = unit_r * sqrt(水量)

    # 滑り出し・停止
    cap: float = 7.0  # この水量を超えると滑り出す (ガラスの摩擦ムラで変化)
    fric_var: float = 0.35  # 摩擦ムラの大きさ
    fric_scale: float = 6.0  # 摩擦ムラの細かさ (セル単位)
    hold: float = 1.5  # 数字の上で保持できる水量の倍率
    restart_frac: float = 0.7  # 休み明けに動き出せる水量 (cap に対する比)
    rest_mean: float = 6.0  # 止まってから再び動けるまでの平均時間 (s)
    p_move: float = 0.6  # 動いている水滴が 1 ティックに 1 セル進む確率
    pin: float = 1.0  # 動いている水滴が止まる頻度 (/s)
    capture: float = 6.0  # 数字の上で止まる頻度 (/s, 留まりやすさ 1 のとき)
    min_move: float = 1.5  # これより少ない水量では動けない
    trail_frac: float = 0.04  # 1セル進むごとに残す水の割合

    # 表面張力・濡れ
    cohesion_reach: int = 3  # 何セル先の水滴まで吸い寄せを調べるか
    attract: float = 2.0  # 数字のセルが隣の水を引き寄せる強さ (水量換算)
    spread: float = 0.12  # 数字の上で水が広がる速さ (1ティックあたり)

    # 雨
    rain_rate: float = 6.0  # 一様な雨 (個/s)
    rain_vol: float = 2.0  # 雨粒の水量の中央値
    boost_rate: float = 40.0  # 埋まり不足の区画への追加 (個/s, 平均不足率1あたり)
    boost_above: int = 12  # 不足区画の何セル上まで追加の雨を落とすか
    target_cov: float = 0.65  # 数字の埋まり率の目標

    evap: float = 0.01  # 蒸発 (水量/s)
    wet_tau: float = 25.0  # 濡れた跡が乾く時間 (s)

    # 数字の形
    height_frac: float = 1.0  # 数字の高さの上限 (画面の高さ * height_frac * 0.72)
    width_frac: float = 0.85  # 文字列全体の幅の上限 (画面の幅に対する比)
    edge_noise: float = 0.45

    # 見た目
    theme: str = "scene"  # scene: 曇りガラス越しの景色 / transparent: デスクトップの前の曇りガラス
    opacity: float = 0.4  # transparent のときの曇りの不透明度 (0..1)
    fog: float = 0.5  # 曇りの強さ (scene)
    refraction: float = 2.0  # 水滴のレンズ効果の強さ
    kernel_k: float = 3.0  # メタボールの影響範囲 (半径の何倍か)
    render_px: int = 2  # 陰影計算の格子 (px). セルの大きさを割り切れる値

    @classmethod
    def create(cls, cell: int = 8, hz: float = 15.0, size: tuple[int, int] = (960, 540), **overrides) -> "Config":
        """セルの大きさ・更新回数・論理解像度を指定して、換算済みの設定を作る."""
        base = replace(cls(), **overrides)
        s = cell / BASE_CELL
        f = BASE_HZ / hz  # 1 ティックが基準の何倍の時間か
        return replace(
            base,
            W=size[0],
            H=size[1],
            CELL=cell,
            tick_hz=hz,
            unit_r=base.unit_r * s,  # 最小の水滴はセルに比例して大きくなる
            # 1 秒あたりに進む距離 (px) を保つ (1 を超える分は表現できないので頭打ち)
            p_move=min(1.0, base.p_move * f / s),
            spread=min(0.24, base.spread * f),  # 拡散は 0.25 を超えると不安定になる
            boost_above=max(1, round(base.boost_above / s)),
            fric_scale=base.fric_scale / s,
            rain_rate=base.rain_rate / (s * s),  # 1 粒の面積が s^2 倍になるので数を減らす
        )

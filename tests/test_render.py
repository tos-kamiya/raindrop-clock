# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
from dataclasses import replace

import numpy as np
import pytest

from raindrop_clock.config import Config
from raindrop_clock.render import RENDER_PX, Renderer, fast_len
from raindrop_clock.simulation import WaterSim


def test_fast_len():
    assert fast_len(251) == 256
    assert fast_len(146) == 150
    assert fast_len(7) == 8
    assert fast_len(90) == 90


def make(cell: int, theme: str = "scene", render_px: int = RENDER_PX) -> tuple[WaterSim, Renderer]:
    cfg = replace(Config.create(cell, 15), theme=theme, render_px=render_px)
    rng = np.random.default_rng(0)
    sim = WaterSim(cfg, rng, "12:34")
    return sim, Renderer(cfg, sim.gw, sim.gh, rng)


@pytest.mark.parametrize("cell,render_px", [(4, 2), (8, 2), (8, 4)])
@pytest.mark.parametrize("vol", [1.0, 4.0, 9.0])
def test_single_drop_has_expected_radius_and_position(cell: int, render_px: int, vol: float):
    """FFT で描いた水滴 1 つが、正しい大きさ・位置になる."""
    sim, ren = make(cell, render_px=render_px)
    sim.w[:] = 0
    cy, cx = sim.gh // 2, sim.gw // 3
    sim.w[cy, cx] = vol
    f, _ = ren.fields(sim)
    inside = f > ren.T
    r_expect = sim.cfg.unit_r * np.sqrt(vol) / render_px  # 陰影格子の単位
    r_actual = np.sqrt(inside.sum() / np.pi)
    assert r_actual == pytest.approx(r_expect, rel=0.2, abs=1.0)
    ys, xs = np.nonzero(inside)
    center = ((cy + 0.5) * ren.up - 0.5, (cx + 0.5) * ren.up - 0.5)  # セルの中心 (画素中心の座標)
    assert ys.mean() == pytest.approx(center[0], abs=0.6)
    assert xs.mean() == pytest.approx(center[1], abs=0.6)


@pytest.mark.parametrize("theme", ["scene", "transparent"])
def test_image_shapes(theme: str):
    sim, ren = make(8, theme)
    sim.run(5)
    water = ren.water_rgba(sim)
    base = ren.base_rgba(sim)
    assert water.shape == (sim.gh * ren.up, sim.gw * ren.up, 4) and water.dtype == np.uint8
    assert base.shape == (sim.gh, sim.gw, 4) and base.dtype == np.uint8
    assert water[..., 3].max() > 0  # 水が描かれている


def test_transparent_fog_clears_where_wet():
    sim, ren = make(8, "transparent")
    sim.wet[:] = 0
    sim.wet[10:20, 10:20] = 1.0
    a = ren.base_rgba(sim)[..., 3].astype(int)
    assert a[0, 0] == round(255 * sim.cfg.opacity)  # 乾いた所は設定どおりの曇り
    assert a[15, 15] < a[0, 0] // 3  # 濡れた所は曇りが取れて透ける


def test_scene_base_is_opaque():
    sim, ren = make(8, "scene")
    assert (ren.base_rgba(sim)[..., 3] == 255).all()

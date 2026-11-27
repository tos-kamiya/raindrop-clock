# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
import numpy as np
import pytest

from raindrop_clock.simulation import WaterSim


def test_state_stays_valid_while_running(sim: WaterSim):
    sim.run(20)
    assert np.isfinite(sim.w).all()
    assert (sim.w >= 0).all()
    assert not (sim.mv & (sim.w <= 0)).any()  # 水のないセルは「動いている」にならない


def test_digits_fill_up_with_water(sim: WaterSim):
    sim.run(60)
    assert sim.cov.mean() > 0.5


def test_spread_conserves_water_and_keeps_one_unit(sim: WaterSim):
    sim.w[:] = 0
    ys, xs = np.nonzero(sim.g)
    y, x = ys[len(ys) // 2], xs[len(xs) // 2]
    sim.w[y, x] = 10.0
    for _ in range(50):
        sim._spread()
    assert sim.w.sum() == pytest.approx(10.0, rel=1e-5)
    assert (sim.w[~sim.g] == 0).all()  # 数字の外には広がらない
    assert (sim.w > 0).sum() > 1  # 広がっている


def test_cohesion_merges_touching_drops_and_conserves_water(sim: WaterSim):
    sim.w[:] = 0
    sim.mv[:] = False
    # 数字から離れた所 (左上の角) に、隣り合う 2 つの水滴
    assert not sim.g[2:6, 2:6].any()
    sim.w[3, 3] = 3.0
    sim.w[3, 4] = 1.0
    sim._cohere()
    assert sim.w.sum() == pytest.approx(4.0)
    assert sim.w[3, 3] == pytest.approx(4.0)  # 小さい方が大きい方に吸い寄せられる


def test_moving_drop_goes_down_one_cell_per_tick_and_leaves_a_trail(sim: WaterSim):
    sim.w[:] = 0
    sim.mv[:] = False
    sim.cfg = type(sim.cfg)(**{**sim.cfg.__dict__, "p_move": 1.0, "pin": 0.0, "capture": 0.0})
    x = 2  # 数字のない列
    assert not sim.g[:, x - 1 : x + 2].any()
    vol = 30.0  # 進む確率は水量にも比例するので、限界を十分超える水量にする
    sim.w[5, x] = vol
    sim.mv[5, x] = True
    sim._move(1 / sim.cfg.tick_hz)
    assert sim.w.sum() == pytest.approx(vol)
    ys, xs = np.nonzero(sim.mv)
    assert list(ys) == [6] and abs(int(xs[0]) - x) <= 1
    assert sim.w[5, x] == pytest.approx(vol * sim.cfg.trail_frac)  # 跡に少し残る


def test_changing_text_keeps_the_water(sim: WaterSim):
    sim.run(10)
    total = sim.w.sum()
    sim.set_text("56:78")
    assert sim.text == "56:78"
    assert sim.w.sum() == pytest.approx(total)

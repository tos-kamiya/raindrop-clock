# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
import pytest

from raindrop_clock.config import BASE_CELL, BASE_HZ, Config


def speed_px_per_s(c: Config) -> float:
    return c.p_move * c.CELL * c.tick_hz


@pytest.mark.parametrize("cell,hz", [(8, 15), (8, 10), (6, 20), (4, 30)])
def test_create_keeps_speed_and_sizes_in_px(cell, hz):
    base = Config()
    c = Config.create(cell, hz)
    assert c.CELL == cell and c.tick_hz == hz
    assert speed_px_per_s(c) == pytest.approx(speed_px_per_s(base))
    # 最小の水滴はセルに比例
    assert c.unit_r / c.CELL == pytest.approx(base.unit_r / BASE_CELL)
    # 雨粒の総面積 (px^2/s) を保つ
    assert c.rain_rate * c.CELL**2 == pytest.approx(base.rain_rate * BASE_CELL**2)


def test_create_caps_values_that_cannot_be_represented():
    c = Config.create(4, 10)  # 4px セルで 10Hz だと 1 ティックに 1 セル以上進む必要がある
    assert c.p_move == 1.0
    assert c.spread <= 0.24


def test_create_applies_overrides_before_conversion():
    c = Config.create(8, BASE_HZ, theme="transparent", opacity=0.7)
    assert (c.theme, c.opacity) == ("transparent", 0.7)

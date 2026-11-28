# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
import numpy as np

from raindrop_clock.glyph import glyph_map

GW, GH = 120, 67


def test_map_shape_range_and_one_bbox_per_digit():
    h, bboxes = glyph_map("12:34", GW, GH, np.random.default_rng(0))
    assert h.shape == (GH, GW)
    assert 0 <= h.min() and h.max() <= 1
    assert 0.03 < (h > 0.3).mean() < 0.4  # 数字の部分がそれなりの割合ある
    assert len(bboxes) == 4  # コロンは含まない
    for x, y, w, hh in bboxes:
        assert 0 <= x and 0 <= y and x + w <= GW and y + hh <= GH


def test_digits_are_left_to_right_and_fit_in_the_grid():
    _, bboxes = glyph_map("88:88", GW, GH, np.random.default_rng(1))
    xs = [b[0] for b in bboxes]
    assert xs == sorted(xs)
    assert bboxes[0][0] > 0 and bboxes[-1][0] + bboxes[-1][2] < GW  # はみ出さない


def test_same_seed_same_map_different_seed_different_map():
    a, _ = glyph_map("12:34", GW, GH, np.random.default_rng(5))
    b, _ = glyph_map("12:34", GW, GH, np.random.default_rng(5))
    c, _ = glyph_map("12:34", GW, GH, np.random.default_rng(6))
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)  # 毎回ゆらぎが入る



def test_bundled_digit_grids_cover_the_clock_text():
    from raindrop_clock.glyph import load_digits

    ref, glyphs = load_digits()
    assert set(glyphs) == set("0123456789:")
    assert ref > 0
    for g in glyphs.values():
        assert g.cov.ndim == 2 and 0 <= g.cov.min() and g.cov.max() <= 1
        assert g.cov.max() > 0.9  # 字形が入っている


def test_six_stands_taller_than_five():
    """オールドスタイル数字: 5 は下に、6 は上に出る."""
    _, b5 = glyph_map("55:55", GW, GH, np.random.default_rng(0), char_jitter=0)
    _, b6 = glyph_map("66:66", GW, GH, np.random.default_rng(0), char_jitter=0)
    assert b6[0][1] < b5[0][1]  # 6 の上端が高い
    assert b5[0][1] + b5[0][3] > b6[0][1] + b6[0][3]  # 5 の下端が低い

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


def test_bundled_digit_font_is_used():
    from PySide6.QtGui import QFont, QFontInfo

    from raindrop_clock.glyph import FONT_FAMILIES, load_bundled_font

    assert load_bundled_font()
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    assert QFontInfo(font).family() == "Raindrop Alegreya"

# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
from pathlib import Path

import pytest
from PySide6.QtGui import QImage

from waterclock2.app import build_parser, main
from waterclock2.window import LOGICAL_AREA, logical_size, parse_theme


@pytest.mark.parametrize("w,h", [(960, 540), (1920, 1080), (400, 800), (2000, 500)])
def test_logical_size_keeps_aspect_and_area(w, h):
    lw, lh = logical_size(w, h)
    assert lw * lh == pytest.approx(LOGICAL_AREA, rel=0.01)
    assert lw / lh == pytest.approx(w / h, rel=0.02)


def test_logical_size_clamps_extreme_aspect():
    lw, lh = logical_size(3000, 300)  # 10:1 は 5:1 に制限する
    assert lw / lh == pytest.approx(5.0, rel=0.02)


def test_parse_theme():
    assert parse_theme("scene") == {"theme": "scene"}
    assert parse_theme("transparent") == {"theme": "transparent", "opacity": 0.4}
    assert parse_theme("transparent-70") == {"theme": "transparent", "opacity": 0.7}
    with pytest.raises(ValueError):
        parse_theme("transparent-75")


def test_parser_defaults():
    a = build_parser().parse_args([])
    assert (a.window_frame, a.theme, a.cell, a.fps) == ("frameless", "scene", 8, 15)


@pytest.mark.parametrize("theme", ["scene", "transparent-40"])
def test_screenshot(tmp_path: Path, theme: str):
    out = tmp_path / "shot.png"
    assert main(["--screenshot", str(out), "--theme", theme, "--warmup", "10", "--seed", "1", "--size", "480x270"]) == 0
    img = QImage(str(out))
    assert (img.width(), img.height()) == (480, 270)


def test_odd_cell_is_rejected():
    assert main(["--cell", "7", "--screenshot", "x.png"]) == 2

# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
from pathlib import Path

import pytest
from PySide6.QtGui import QImage

import argparse

import numpy as np
from PySide6.QtGui import QColor

from raindrop_clock.app import build_parser, main, parse_window_size
from raindrop_clock.config import Config
from raindrop_clock.window import LOGICAL_AREA, ClockWindow, image_to_scene, logical_size, parse_theme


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
    assert main(["--screenshot", str(out), "--theme", theme, "--warmup", "10", "--seed", "1", "--window-size", "480,270"]) == 0
    img = QImage(str(out))
    assert (img.width(), img.height()) == (480, 270)


def test_odd_cell_is_rejected():
    assert main(["--cell", "7", "--screenshot", "x.png"]) == 2


@pytest.mark.parametrize("render_px", ["0", "3"])
def test_render_px_must_divide_cell(render_px: str):
    assert main(["--cell", "8", "--render-px", render_px, "--screenshot", "x.png"]) == 2


def test_render_px_sets_the_shading_grid(tmp_path: Path):
    out = tmp_path / "shot.png"
    assert main(["--screenshot", str(out), "--render-px", "4", "--warmup", "5", "--seed", "1",
                 "--window-size", "480,270"]) == 0
    assert QImage(str(out)).width() == 480


def test_context_menu_builds_and_actions_work():
    from raindrop_clock.config import Config
    from raindrop_clock.window import ClockWindow

    win = ClockWindow(Config.create(8, 15), warmup=0, seed=0)
    win.resize(480, 270)
    win.rebuild()
    menu = win.build_menu()
    acts = {a.text(): a for a in menu.actions() if a.text()}
    assert {"Theme", "Full Screen (F11)", "Pause (Space)", "Debug Overlay (D)", "Quit (Esc)"} <= acts.keys()
    # チェック付きの項目
    assert acts["Pause (Space)"].isCheckable() and not acts["Pause (Space)"].isChecked()
    acts["Pause (Space)"].trigger()
    assert win.paused
    # テーマのサブメニュー: 今のテーマにチェックが付き、選ぶと切り替わる
    themes = {a.text(): a for a in acts["Theme"].menu().actions()}
    assert themes["Scene"].isChecked()
    themes["Transparent 70%"].trigger()
    assert (win.cfg.theme, win.cfg.opacity) == ("transparent", 0.7)
    assert win.build_menu() is not None  # 切り替え後も作れる


def test_parse_window_size():
    assert parse_window_size("800,600") == (800, 600)
    assert parse_window_size("800x600") == (800, 600)
    for bad in ["800", "800,600,1", "a,b", "0,600", "-1,600"]:
        with pytest.raises(argparse.ArgumentTypeError):
            parse_window_size(bad)


def test_window_size_option_and_size_alias():
    p = build_parser()
    assert p.parse_args(["--window-size", "800,600"]).window_size == (800, 600)
    assert p.parse_args(["--size", "640x480"]).window_size == (640, 480)  # 0.1.0 の書き方も使える
    assert p.parse_args([]).window_size == (960, 360)


def _solid_image(path: Path, w: int, h: int, color: QColor) -> Path:
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(color)
    assert img.save(str(path))
    return path


def test_image_to_scene_covers_and_crops_center():
    # 左 1/4 が赤、中央が緑、右 1/4 が青の横長の画像
    img = QImage(400, 100, QImage.Format.Format_RGB32)
    img.fill(QColor(0, 255, 0))
    for x in range(100):
        for y in range(100):
            img.setPixelColor(x, y, QColor(255, 0, 0))
            img.setPixelColor(399 - x, y, QColor(0, 0, 255))
    a = image_to_scene(img, 50, 50)  # 正方形を覆うので、左右が切り落とされて中央の緑だけになる
    assert a.shape == (50, 50, 3) and a.dtype == np.float32
    assert (a[..., 1] > 200).all() and (a[..., 0] < 50).all() and (a[..., 2] < 50).all()


def test_background_image_is_used_for_the_scene(tmp_path: Path):
    bg = _solid_image(tmp_path / "red.png", 64, 48, QColor(220, 30, 30))
    out = tmp_path / "shot.png"
    args = ["--screenshot", str(out), "--background", str(bg), "--warmup", "0", "--seed", "1", "--window-size", "480,270"]
    assert main(args) == 0
    c = QImage(str(out)).pixelColor(5, 5)  # 角は乾いた曇りガラス越しの背景
    assert c.red() > c.green() + 60 and c.red() > c.blue() + 60


def test_unreadable_background_is_an_error(tmp_path: Path):
    bad = tmp_path / "not-an-image.png"
    bad.write_text("hello")
    assert main(["--screenshot", str(tmp_path / "x.png"), "--background", str(bad)]) == 2
    assert main(["--screenshot", str(tmp_path / "x.png"), "--background", str(tmp_path / "missing.png")]) == 2


def test_background_survives_theme_switch(tmp_path: Path):
    bg = QImage(str(_solid_image(tmp_path / "blue.png", 32, 32, QColor(20, 40, 230))))
    win = ClockWindow(Config.create(8, 15), warmup=0, seed=0, background=bg)
    win.resize(480, 270)
    win.rebuild()
    win.set_theme("transparent-50")
    win.set_theme("scene")
    assert win.renderer.clear[..., 2].mean() > win.renderer.clear[..., 0].mean() + 100


def test_same_seed_gives_the_same_generated_scene():
    def scene(seed):
        win = ClockWindow(Config.create(8, 15), warmup=0, seed=seed)
        win.resize(480, 270)
        win.rebuild()
        return win.renderer.clear

    assert np.array_equal(scene(123), scene(123))
    assert not np.array_equal(scene(123), scene(124))

# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from raindrop_clock.config import Config
from raindrop_clock.simulation import WaterSim


@pytest.fixture(scope="session", autouse=True)
def qapp():
    """文字の描画 (数字のマスク) とウィンドウに Qt のアプリケーションが必要."""
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def cfg() -> Config:
    return Config.create(cell=8, hz=15)


@pytest.fixture
def sim(cfg: Config) -> WaterSim:
    return WaterSim(cfg, np.random.default_rng(0), "12:34")

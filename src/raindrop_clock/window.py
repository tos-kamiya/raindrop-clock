# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""時計のウィンドウ (Qt).

- 枠なし (frameless) / 通常の枠 (window) を選べる
- 背景の透過: transparent テーマでは曇りガラス越しにデスクトップが透ける
- 枠なしのときは、左ドラッグで移動、右下の角のドラッグでサイズ変更
- 右クリックでメニュー
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QImage, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QMenu, QWidget

from .config import Config
from .render import Renderer
from .simulation import WaterSim

LOGICAL_AREA = 960 * 540  # シミュレーションの論理解像度の面積 (ウィンドウの縦横比に合わせて形を変える)
GRIP = 18  # 右下のサイズ変更つかみの大きさ (px)
OPACITY_STEPS = tuple(range(10, 100, 10))


def theme_name(cfg: Config) -> str:
    return "scene" if cfg.theme == "scene" else f"transparent-{round(cfg.opacity * 100)}"


def parse_theme(name: str) -> dict:
    """'scene' / 'transparent' / 'transparent-40' を Config の項目にする."""
    if name == "scene":
        return {"theme": "scene"}
    if name == "transparent":
        return {"theme": "transparent", "opacity": 0.4}
    if name.startswith("transparent-"):
        v = int(name.split("-", 1)[1])
        if v not in OPACITY_STEPS:
            raise ValueError(f"expected transparent-10 .. transparent-90 in steps of 10: {name}")
        return {"theme": "transparent", "opacity": v / 100}
    raise ValueError(f"unknown theme: {name}")


def logical_size(w: int, h: int) -> tuple[int, int]:
    """ウィンドウの縦横比で、面積がおよそ LOGICAL_AREA になる論理解像度."""
    aspect = max(0.2, min(5.0, w / max(1, h)))
    lw = int(round(math.sqrt(LOGICAL_AREA * aspect)))
    return lw, int(round(LOGICAL_AREA / lw))


def _checkable_action(menu: QMenu, text: str, checked: bool, slot) -> QAction:
    """チェック付きのメニュー項目を追加する."""
    act = QAction(text, menu)
    act.setCheckable(True)
    act.setChecked(checked)
    act.triggered.connect(slot)
    menu.addAction(act)
    return act


def image_to_scene(img: QImage, w: int, h: int) -> np.ndarray:
    """画像を (w, h) を覆うように縦横比を保って拡大縮小し、中央を切り出して RGB 配列 (h, w, 3) にする."""
    s = img.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    s = s.copy((s.width() - w) // 2, (s.height() - h) // 2, w, h).convertToFormat(QImage.Format.Format_RGB888)
    bpl = s.bytesPerLine()
    buf = np.frombuffer(s.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)[:, : w * 3]
    return buf.reshape(h, w, 3).astype(np.float32)


def to_qimage(a: np.ndarray) -> QImage:
    """(h, w, 4) uint8 の RGBA 配列を QImage にする (メモリは QImage 側にコピーする)."""
    h, w = a.shape[:2]
    a = np.ascontiguousarray(a)
    return QImage(a.data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()


class ClockWindow(QWidget):
    def __init__(
        self,
        cfg: Config,
        *,
        frameless: bool = True,
        warmup: float = 40.0,
        seed: int | None = None,
        debug: bool = False,
        background: QImage | None = None,
    ):
        """background: scene テーマの背景に使う画像. 省略すると景色を生成する."""
        super().__init__()
        self.cfg = cfg
        self.frameless = frameless
        self.warmup = warmup
        self.rng = np.random.default_rng(seed)
        self.background = background
        self.debug = debug
        self.paused = False
        self.offset = dt.timedelta()  # 時刻のずらし (デバッグ用の早送り)
        self.sim: WaterSim | None = None
        self.renderer: Renderer | None = None
        self.base_img = QImage()
        self.water_img = QImage()
        self._hover_grip = False

        self.setWindowTitle("raindrop-clock")
        if frameless:
            self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint)
        # 背景は自前で描く (transparent テーマでは半透明)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, False)  # 文字入力は使わない
        self.setMouseTracking(True)
        self.setMinimumSize(240, 135)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.step)
        self.timer.start(int(1000 / cfg.tick_hz))
        # サイズ変更中は作り直さず、止まってから作り直す
        self.rebuild_timer = QTimer(self)
        self.rebuild_timer.setSingleShot(True)
        self.rebuild_timer.timeout.connect(self.rebuild)

    # --- 状態 ---------------------------------------------------------
    def now_text(self) -> str:
        return (dt.datetime.now() + self.offset).strftime("%H:%M")

    def rebuild(self) -> None:
        """ウィンドウの縦横比に合わせてシミュレーションを作り直し、先に少し進めておく."""
        size = logical_size(self.width(), self.height())
        self.cfg = replace(Config.create(self.cfg.CELL, self.cfg.tick_hz, size), theme=self.cfg.theme, opacity=self.cfg.opacity,
                           render_px=self.cfg.render_px)
        self.sim = WaterSim(self.cfg, self.rng, self.now_text())
        self.sim.run(self.warmup)  # 起動直後から読めるように、雨が降り続いた状態にしておく
        self.renderer = self._make_renderer()
        self.refresh_images()

    def _make_renderer(self) -> Renderer:
        bg = self.background
        scene = (lambda w, h: image_to_scene(bg, w, h)) if bg is not None and not bg.isNull() else None
        return Renderer(self.cfg, self.sim.gw, self.sim.gh, self.rng, scene=scene)

    def set_theme(self, name: str) -> None:
        self.cfg = replace(self.cfg, **parse_theme(name))
        if self.sim is not None:
            self.sim.cfg = replace(self.sim.cfg, **parse_theme(name))
            self.renderer = self._make_renderer()
            self.refresh_images()

    def refresh_images(self) -> None:
        if self.sim is None or self.renderer is None:
            return
        self.base_img = to_qimage(self.renderer.base_rgba(self.sim, self.debug))
        self.water_img = to_qimage(self.renderer.water_rgba(self.sim))
        self.update()

    def step(self) -> None:
        if self.sim is None:
            return
        if self.now_text() != self.sim.text:
            self.sim.set_text(self.now_text())
        if not self.paused:
            self.sim.tick()
            self.refresh_images()

    # --- 描画 ---------------------------------------------------------
    def paint_to(self, p: QPainter, rect: QRect) -> None:
        """時計の絵を rect に描く (画面表示・スクリーンショット共通)."""
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(rect, Qt.GlobalColor.transparent)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if not self.base_img.isNull():
            p.drawImage(QRectF(rect), self.base_img)
        if not self.water_img.isNull():
            p.drawImage(QRectF(rect), self.water_img)
        if self.debug and self.sim is not None:
            self._paint_debug(p, rect)

    def _paint_debug(self, p: QPainter, rect: QRect) -> None:
        sim = self.sim
        sx = rect.width() / sim.gw
        sy = rect.height() / sim.gh
        for (x0, y0, x1, y1), c in zip(sim.rects, sim.cov):
            p.setPen(QPen(QColor(40, 160, 70) if c >= self.cfg.target_cov else QColor(220, 80, 40), 1))
            p.drawRect(QRectF(x0 * sx, y0 * sy, (x1 - x0) * sx, (y1 - y0) * sy))
        info = (
            f"{sim.text}  {theme_name(self.cfg)}  cell={self.cfg.CELL}px  render={self.cfg.render_px}px  grid={sim.gw}x{sim.gh}  "
            f"wet={int((sim.w > 0).sum())}  moving={int((sim.mv & (sim.w > 0)).sum())}  cov={sim.cov.mean():.2f}"
        )
        p.setPen(QColor(20, 20, 20))
        p.fillRect(QRect(4, 4, p.fontMetrics().horizontalAdvance(info) + 8, p.fontMetrics().height() + 4), QColor(255, 255, 255, 180))
        p.drawText(8, 4 + p.fontMetrics().ascent() + 2, info)

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        self.paint_to(p, self.rect())
        if self.frameless and self._hover_grip:
            # サイズ変更のつかみ (右下の斜線)
            p.setPen(QPen(QColor(80, 90, 100, 160), 1.5))
            r = self.rect()
            for i in (4, 9, 14):
                p.drawLine(r.right() - i, r.bottom() - 2, r.right() - 2, r.bottom() - i)
        p.end()

    def render_image(self) -> QImage:
        """今の絵を QImage にする (スクリーンショット用)."""
        img = QImage(self.size(), QImage.Format.Format_ARGB32_Premultiplied)
        p = QPainter(img)
        self.paint_to(p, img.rect())
        p.end()
        return img

    # --- イベント -------------------------------------------------------
    def showEvent(self, event) -> None:
        if self.sim is None:
            self.rebuild()
        super().showEvent(event)

    def resizeEvent(self, event) -> None:
        if self.sim is not None:
            self.rebuild_timer.start(300)
        super().resizeEvent(event)

    def _in_grip(self, pos: QPoint) -> bool:
        return pos.x() >= self.width() - GRIP and pos.y() >= self.height() - GRIP

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.frameless and event.button() == Qt.MouseButton.LeftButton:
            wh = self.windowHandle()
            if wh is not None:
                if self._in_grip(event.position().toPoint()):
                    wh.startSystemResize(Qt.Edge.BottomEdge | Qt.Edge.RightEdge)
                else:
                    wh.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.frameless:
            hover = self._in_grip(event.position().toPoint())
            if hover != self._hover_grip:
                self._hover_grip = hover
                self.setCursor(Qt.CursorShape.SizeFDiagCursor if hover else Qt.CursorShape.ArrowCursor)
                self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hover_grip:
            self._hover_grip = False
            self.unsetCursor()
            self.update()
        super().leaveEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.toggle_fullscreen()

    def contextMenuEvent(self, event) -> None:
        self.build_menu().exec(event.globalPos())

    def build_menu(self) -> QMenu:
        """右クリックのメニューを作る."""
        menu = QMenu(self)
        themes = menu.addMenu("Theme")
        group = QActionGroup(themes)
        for name in ["scene"] + [f"transparent-{v}" for v in OPACITY_STEPS]:
            label = "Scene" if name == "scene" else f"Transparent {name.split('-')[1]}%"
            act = _checkable_action(themes, label, theme_name(self.cfg) == name, lambda _=False, n=name: self.set_theme(n))
            group.addAction(act)
        menu.addSeparator()
        act = menu.addAction("Full Screen (F11)")
        act.triggered.connect(self.toggle_fullscreen)
        _checkable_action(menu, "Pause (Space)", self.paused, self.toggle_pause)
        _checkable_action(menu, "Debug Overlay (D)", self.debug, self.toggle_debug)
        menu.addSeparator()
        menu.addAction("Quit (Esc)").triggered.connect(self.close)
        return menu

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Escape, Qt.Key.Key_Q):
            self.close()
        elif key == Qt.Key.Key_F11:
            self.toggle_fullscreen()
        elif key == Qt.Key.Key_Space:
            self.toggle_pause()
        elif key == Qt.Key.Key_D:
            self.toggle_debug()
        elif key == Qt.Key.Key_T and self.debug:
            self.offset += dt.timedelta(minutes=1)  # デバッグ表示中のみ: 1 分進める
        else:
            super().keyPressEvent(event)

    def toggle_fullscreen(self) -> None:
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def toggle_pause(self) -> None:
        self.paused = not self.paused

    def toggle_debug(self) -> None:
        self.debug = not self.debug
        self.refresh_images()

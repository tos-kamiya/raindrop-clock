# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""アプリのメニューに載せるデスクトップエントリ (.desktop) とアイコンの登録・削除 (Qt を使わない)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_ID = "raindrop-clock"
ICON_SOURCE = Path(__file__).with_name("data") / f"{APP_ID}.svg"


def data_home() -> Path:
    """XDG_DATA_HOME (既定は ~/.local/share)."""
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def desktop_file_path() -> Path:
    return data_home() / "applications" / f"{APP_ID}.desktop"


def icon_path() -> Path:
    return data_home() / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg"


def quote_exec_arg(arg: str) -> str:
    """Desktop Entry 仕様の Exec 用に引数をクォートする."""
    if arg and not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`%'):
        return arg
    escaped = "".join("\\" + c if c in '"`$\\' else c for c in arg)
    return '"' + escaped.replace("%", "%%") + '"'


def launch_command(options: list[str]) -> list[str]:
    """メニューから起動するときのコマンド. 今のインタープリタを絶対パスで使い、PATH に依存しない."""
    return [sys.executable, "-m", "raindrop_clock", *options]


def desktop_entry(options: list[str]) -> str:
    exec_line = " ".join(quote_exec_arg(a) for a in launch_command(options))
    exec_line = exec_line.replace("\\", "\\\\")  # 値の文字列としてのエスケープ (\\ -> \)
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=Raindrop Clock",
        "Comment=A desktop clock drawn by water droplets running down slanted glass",
        "Comment[ja]=斜めのガラスを流れる水滴が時刻を描く時計",
        f"Exec={exec_line}",
        f"Icon={APP_ID}",
        "Terminal=false",
        "Categories=Utility;Clock;",
        f"StartupWMClass={APP_ID}",
        "",
    ])


def install(options: list[str]) -> list[Path]:
    """デスクトップエントリとアイコンを書き込み、書いたファイルを返す."""
    desktop, icon = desktop_file_path(), icon_path()
    desktop.parent.mkdir(parents=True, exist_ok=True)
    icon.parent.mkdir(parents=True, exist_ok=True)
    icon.write_bytes(ICON_SOURCE.read_bytes())
    desktop.write_text(desktop_entry(options), encoding="utf-8")
    return [desktop, icon]


def uninstall() -> list[Path]:
    """デスクトップエントリとアイコンを削除し、削除したファイルを返す."""
    removed = []
    for p in (desktop_file_path(), icon_path()):
        if p.exists():
            p.unlink()
            removed.append(p)
    return removed

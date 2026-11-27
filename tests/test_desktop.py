# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
import shlex
import sys

import pytest

from raindrop_clock import desktop
from raindrop_clock.app import build_parser, launch_options, main


@pytest.fixture
def xdg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    return tmp_path


def exec_line(text: str) -> str:
    return next(line for line in text.splitlines() if line.startswith("Exec="))[len("Exec="):]


def test_icon_is_packaged():
    assert desktop.ICON_SOURCE.is_file()


@pytest.mark.parametrize("arg", ["plain", "with space", 'q"uote', "back\\slash", "50%"])
def test_quote_exec_arg_round_trips(arg):
    # 値のエスケープ (\\ -> \) を戻したあとの Exec は、sh と同じ規則で元の引数に戻る (% は %% になる)
    line = desktop.quote_exec_arg(arg)
    assert shlex.split(line) == [arg.replace("%", "%%")]


def test_quote_exec_arg_escapes_dollar_and_backtick():
    assert desktop.quote_exec_arg("a$b`c") == '"a\\$b\\`c"'


def test_launch_options_keep_only_changed_values(tmp_path):
    img = tmp_path / "bg.png"
    img.write_bytes(b"")
    ap = build_parser()
    assert launch_options(ap, ap.parse_args([])) == []
    args = ap.parse_args(["--theme", "transparent-70", "--size", "800x600", "--fullscreen",
                          "--fps", "10", "--background", str(img)])
    assert launch_options(ap, args) == ["--theme", "transparent-70", "--window-size", "800,600",
                                        "--background", str(img.resolve()), "--fullscreen", "--fps", "10"]


def test_install_and_uninstall(xdg, capsys):
    assert main(["--install-desktop", "--theme", "transparent-70"]) == 0
    entry = xdg / "applications" / "raindrop-clock.desktop"
    icon = xdg / "icons" / "hicolor" / "scalable" / "apps" / "raindrop-clock.svg"
    assert icon.read_bytes() == desktop.ICON_SOURCE.read_bytes()
    text = entry.read_text(encoding="utf-8")
    assert "Icon=raindrop-clock" in text
    assert "Terminal=false" in text
    assert shlex.split(exec_line(text).replace("\\\\", "\\")) == [
        sys.executable, "-m", "raindrop_clock", "--theme", "transparent-70"]

    assert main(["--uninstall-desktop"]) == 0
    assert not entry.exists() and not icon.exists()
    assert main(["--uninstall-desktop"]) == 0
    assert "Not installed" in capsys.readouterr().out


def test_install_rejects_missing_background(xdg):
    assert main(["--install-desktop", "--background", str(xdg / "missing.png")]) == 2
    assert not (xdg / "applications" / "raindrop-clock.desktop").exists()


def test_install_rejects_screenshot(xdg):
    assert main(["--install-desktop", "--screenshot", str(xdg / "a.png")]) == 2


def test_install_is_linux_only(xdg, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert main(["--install-desktop"]) == 2
    assert not (xdg / "applications").exists()

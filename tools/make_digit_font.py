# SPDX-FileCopyrightText: 2026-present Toshihiro Kamiya <kamiya@mbj.nifty.com>
#
# SPDX-License-Identifier: MIT
"""Make the digit subset of Alegreya Sans SC Medium bundled with the app and the web version.

The subset holds only the digits and the colon. Its lining figures (lnum) are
made the default digits, in place of the old-style figures, so that all digits
have the same height. Alegreya's digits keep 5 and 6, and 8 and 9, apart even
once they are blurred into water.

Usage (needs fontTools and brotli, for example through uv):

    uv run --no-project --with fonttools,brotli python tools/make_digit_font.py \
        /path/to/AlegreyaSansSC-Medium.ttf

The source is at https://github.com/google/fonts/tree/main/ofl/alegreyasanssc
"""

from __future__ import annotations

import argparse
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
FAMILY = "Raindrop Alegreya"
PS_NAME = "RaindropAlegreya-MediumDigits"
TEXT = "0123456789:"
# character -> feature that holds the wanted alternate
ALTERNATES = {d: "lnum" for d in "0123456789"}
OUTPUTS = [
    (ROOT / "src/raindrop_clock/data/fonts/RaindropAlegreya-Medium-digits.ttf", None),
    (ROOT / "web/fonts/RaindropAlegreya-Medium-digits.woff2", "woff2"),
]


def single_substitution(font: TTFont, tag: str, glyph: str) -> str:
    """The glyph that feature `tag` puts in place of `glyph`."""
    gsub = font["GSUB"].table
    for rec in gsub.FeatureList.FeatureRecord:
        if rec.FeatureTag != tag:
            continue
        for index in rec.Feature.LookupListIndex:
            for st in gsub.LookupList.Lookup[index].SubTable:
                st = getattr(st, "ExtSubTable", st)
                mapping = getattr(st, "mapping", None) or {}
                if glyph in mapping:
                    return mapping[glyph]
    raise SystemExit(f"feature {tag} does not substitute {glyph}")


def make(source: Path) -> TTFont:
    font = TTFont(source)
    cmap = font.getBestCmap()
    # point the digits at the alternates, so they are the default without any feature
    for ch, tag in ALTERNATES.items():
        alt = single_substitution(font, tag, cmap[ord(ch)])
        for table in font["cmap"].tables:
            if table.isUnicode() and ord(ch) in table.cmap:
                table.cmap[ord(ch)] = alt
    options = subset.Options()
    options.layout_features = []  # the substitutions are baked in; drop the rest
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
    options.notdef_outline = True
    sub = subset.Subsetter(options)
    sub.populate(text=TEXT)
    sub.subset(font)
    # rename it (a modified version), so it never stands in for an installed Alegreya
    name = font["name"]
    for rec in list(name.names):
        if rec.nameID in (16, 17, 21, 22):
            name.removeNames(nameID=rec.nameID)
    name.setName(FAMILY, 1, 3, 1, 0x409)
    name.setName("Regular", 2, 3, 1, 0x409)
    name.setName(f"{FAMILY} Medium Digits", 4, 3, 1, 0x409)
    name.setName(PS_NAME, 6, 3, 1, 0x409)
    name.setName(PS_NAME, 3, 3, 1, 0x409)
    name.names = [r for r in name.names if r.platformID == 3]
    font["OS/2"].usWeightClass = 500
    if "CFF " in font:
        cff = font["CFF "].cff
        cff.fontNames = [PS_NAME]
        cff[0].FamilyName = FAMILY
        cff[0].FullName = f"{FAMILY} Medium Digits"
    return font


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path, help="AlegreyaSansSC-Medium.ttf")
    args = parser.parse_args()
    for path, flavor in OUTPUTS:
        font = make(args.source)
        font.flavor = flavor
        path.parent.mkdir(parents=True, exist_ok=True)
        font.save(path)
        print(path.relative_to(ROOT), path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()

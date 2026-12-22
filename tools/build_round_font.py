"""Builds assets/fonts/YesBD2Round-*.ttf from Chiron GoRound TC (圓體, OFL).

The full font is 51 MB; the tool needs three weights and the characters a
player can meet: Regular with GB2312, Big5 level 1, JIS level 1 and the usual
Korean syllables, SemiBold (titles) with the same characters, ExtraLight with digits and Latin letters only (the big numbers).  Everything
else falls through to the Windows font of the app language.

    pip install fonttools
    python tools/build_round_font.py "ChironGoRoundTC[wght].ttf"

Then run tools/hint_round_font.py, or small text gets uneven strokes on Windows.

Source: https://github.com/google/fonts/tree/main/ofl/chirongoroundtc
The family is renamed so it never mixes with an installed copy of the
original in another version.
"""

from __future__ import annotations

import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = Path(__file__).resolve().parents[1]
FAMILY = "YES-BD2 Round"
LATIN = set(range(0x20, 0x180)) | set(range(0x2010, 0x2028)) | {0x20AC, 0x2122, 0x2212, 0xD7, 0xF7}
MARKS = (
    set(range(0x2190, 0x2200)) | set(range(0x2460, 0x2474)) | set(range(0x25A0, 0x2600))
    | {0x2605, 0x2606, 0x2713, 0x2717} | set(range(0x3000, 0x3100)) | set(range(0x31F0, 0x3200))
    | set(range(0xFF00, 0xFFF0))
)


def coded(encoding: str, leads: range) -> set[int]:
    found = set()
    for lead in leads:
        for trail in range(0x40, 0xFF):
            try:
                text = bytes([lead, trail]).decode(encoding)
            except UnicodeDecodeError:
                continue
            if len(text) == 1:
                found.add(ord(text))
    return found


def own_words() -> set[int]:
    """Every character in the tool's sources, data and translations."""
    found: set[int] = set()
    folders = (("src", "*.py"), ("src", "*.json"), ("i18n", "*.po"), ("assets", "*.json"))
    for folder, pattern in folders:
        for path in (ROOT / folder).rglob(pattern):
            found |= {ord(c) for c in path.read_text(encoding="utf-8", errors="ignore")}
    return found


def build(source: str, style: str, weight: int, codes: set[int]) -> Path:
    font = TTFont(source)
    options = subset.Options(layout_features=["kern", "mark", "mkmk", "ccmp", "locl", "tnum"])
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14, 16, 17]
    options.notdef_outline = True
    options.drop_tables += ["VVAR", "vhea", "vmtx", "STAT", "BASE"]
    cutter = subset.Subsetter(options)
    cutter.populate(unicodes=codes)
    cutter.subset(font)
    font = instancer.instantiateVariableFont(font, {"wght": weight})
    font["OS/2"].usWeightClass = weight
    # The source leaves 1810/1050 here, room for the tallest mark of any script;
    # Windows may lay lines out by it and set the words off centre.
    font["OS/2"].usWinAscent = font["hhea"].ascent
    font["OS/2"].usWinDescent = -font["hhea"].descent
    names = font["name"]
    full = f"{FAMILY} {style}"
    names.names = [n for n in names.names if n.nameID in (0, 13, 14)]
    plain = style == "Regular"
    for name_id, text in (
        (1, FAMILY if plain else full),
        (2, "Regular"),
        (3, f"{full} 1"),
        (4, full),
        (5, "Version 1.0"),
        (6, full.replace(" ", "")),
        (16, FAMILY),
        (17, style),
    ):
        names.setName(text, name_id, 3, 1, 0x409)
    target = ROOT / "assets" / "fonts" / f"YesBD2Round-{style}.ttf"
    font.save(target)
    print(target.name, len(font.getGlyphOrder()), "glyphs", target.stat().st_size // 1024, "KB")
    return target


def main() -> None:
    source = sys.argv[1]
    words = own_words()
    wide = (
        coded("gb2312", range(0xB0, 0xF8)) | coded("big5", range(0xA4, 0xC7))
        | coded("shift_jis", range(0x88, 0x99)) | coded("euc_kr", range(0xB0, 0xC9))
    )
    build(source, "Regular", 400, LATIN | MARKS | wide | words)
    # The same characters as Regular: a title with one missing would show that
    # one thin (「自动搓粉」 did, 2026-12-22).
    build(source, "SemiBold", 600, LATIN | MARKS | wide | words)
    build(source, "ExtraLight", 200, LATIN)


if __name__ == "__main__":
    main()

"""Fits assets/fonts/YesBD2Round-*.ttf to the pixel grid at small sizes.

Chiron GoRound TC carries no hinting: on a real Windows screen at 100-150 %
its horizontal strokes came out one pixel thick in one character and two in
the next (2K check 2026-12-22).  Chlorophytum, the hinter made for Chinese
characters, writes the missing instructions; the outlines stay as they are.
Its strokes may be 1.4 px thick with one crisp edge, which Windows' small text
turns into 1 or 2; Regular (the small text) therefore gets whole pixels, the
one up to 24 px, two above it where there is room (hint_round_font.patch).
SemiBold is only used for titles of 18 px and up and keeps Chlorophytum's own
way.  Latin and Korean letters stay unhinted: made for Chinese characters, it shuts the tail of a 「g」
and makes 춤 a 줌.  Where it loses a stroke of a character at some size, that
size keeps the plain form too (hint_round_check.py).
Only the characters of the tool's own sources and translations are done:
it takes about 15 minutes per weight, and the rest are names players type.
ExtraLight is only used for the big numbers and needs none.

Run after tools/build_round_font.py, in an empty folder outside the repo:

    pip install fonttools freetype-py numpy scipy
    npm install @chlorophytum/cli@0.50 @chlorophytum/hm-ideograph@0.50 \\
        @chlorophytum/font-format-ttf@0.50 @chlorophytum/hint-store-provider-file@0.50
    python <repo>/tools/hint_round_font.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.ttProgram import Program

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_round_font import ROOT, own_words  # noqa: E402
from hint_round_check import spoilt_sizes  # noqa: E402

# Thickness of a horizontal stroke, in ems.
STROKES = {"Regular": 0.076, "SemiBold": 0.108}
# The sizes in pixels a screen at 100-200 % asks for: text of 12-16, titles of 18-27.
SCALES = (1, 1.25, 1.5, 1.75, 2)
SIZES = {
    "Regular": sorted({*range(12, 33), *(px * by for px in range(12, 17) for by in SCALES)}),
    "SemiBold": sorted({*range(18, 55), *(px * by for px in range(18, 28) for by in SCALES)}),
}
BLOCKS = ((0x3000, 0xA000), (0xFF00, 0xFFA0))
PROGRAMS = ("fpgm", "prep", "cvt ")
LIMITS = (
    "maxZones", "maxTwilightPoints", "maxStorage", "maxFunctionDefs", "maxInstructionDefs",
    "maxStackElements", "maxSizeOfInstructions",
)


def small_copy(font_path: Path, target: Path) -> None:
    font = TTFont(font_path)
    known = font.getBestCmap()
    codes = {c for c in own_words() if c in known and any(a <= c < b for a, b in BLOCKS)}
    options = subset.Options(layout_features=[], glyph_names=True, notdef_outline=True)
    cutter = subset.Subsetter(options)
    cutter.populate(unicodes=codes)
    cutter.subset(font)
    font.save(target)


def whole_pixels(on: bool) -> None:
    changes = Path(__file__).with_suffix(".patch")
    command = ["patch", "-p1", "-d", "node_modules/@chlorophytum", "-i", str(changes)]
    subprocess.run(command if on else [*command, "-R"], check=True)


def hint(style: str, stroke: float) -> Path:
    config = Path(f"{style}.json")
    config.write_text(json.dumps({
        "fontFormat": "@chlorophytum/font-format-ttf",
        "hintStoreProvider": "@chlorophytum/hint-store-provider-file",
        "hintPlugin": "@chlorophytum/hm-ideograph",
        "hintOptions": {"CANONICAL_STEM_WIDTH": stroke},
        "jobs": 4,
    }), encoding="utf-8")
    plain, hints, done = f"in-{style}.ttf", f"{style}.hint.gz", Path(f"out-{style}.ttf")
    tool = ["npx", "chlorophytum"]
    subprocess.run([*tool, "hint", "-c", str(config), plain, hints], check=True)
    if style == "Regular":
        whole_pixels(True)
    try:
        subprocess.run([*tool, "instruct", "-c", str(config), plain, hints, str(done)], check=True)
    finally:
        if style == "Regular":
            whole_pixels(False)
    return done


def unless(sizes: list[int], code: bytes) -> bytes:
    """The instructions, skipped at these sizes: 「if not (size = a or size = b)」."""
    push, size, equal, either, turn, begin, end = 0xB0, 0x4B, 0x54, 0x5B, 0x5C, 0x58, 0x59
    test = [push, 0]
    for one in sizes:
        test += [size, push, one, equal, either]
    return bytes([*test, turn, begin]) + code + bytes([end])


def take_over(font_path: Path, hinted_path: Path, sizes) -> int:
    """Puts the hinted glyphs' instructions into the full font."""
    font, hinted = TTFont(font_path), TTFont(hinted_path)
    names, source = font.getBestCmap(), hinted.getBestCmap()
    codes = [code for code in sorted(source) if any(a <= code < b for a, b in BLOCKS)]
    spoilt = spoilt_sizes(str(hinted_path), codes, sizes)
    count = longest = 0
    for code in codes:
        glyph, new = font["glyf"][names[code]], hinted["glyf"][source[code]]
        if new.numberOfContours <= 0 or not hasattr(new, "program"):
            continue
        old_points = list(glyph.getCoordinates(font["glyf"])[0])
        if old_points != list(new.getCoordinates(hinted["glyf"])[0]):
            raise ValueError(f"the outline of {chr(code)} changed")
        glyph.program = new.program
        if code in spoilt:
            glyph.program = Program()
            glyph.program.fromBytecode(unless(spoilt[code], new.program.getBytecode()))
        longest = max(longest, len(glyph.program.getBytecode()))
        count += 1
    for table in PROGRAMS:
        if table in hinted:
            font[table] = hinted[table]
    for field in LIMITS:
        setattr(font["maxp"], field, getattr(hinted["maxp"], field))
    font["maxp"].maxStackElements += 3
    font["maxp"].maxSizeOfInstructions = longest
    font.save(font_path)
    print(len(spoilt), "characters keep their plain form at some sizes")
    return count


def main() -> None:
    for style, stroke in STROKES.items():
        font_path = ROOT / "assets" / "fonts" / f"YesBD2Round-{style}.ttf"
        small_copy(font_path, Path(f"in-{style}.ttf"))
        print(style, take_over(font_path, hint(style, stroke), SIZES[style]), "characters hinted")


if __name__ == "__main__":
    main()

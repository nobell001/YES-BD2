"""Build assets/game_text/en.json: English client words -> 简中 client words.

The English twin of build_tw_game_text.py; src/utils/game_text_en.py reads the
result.  Sources, English -> 简中:
- names: souseha BD2DB (maps, cartridges, hunting grounds, materials,
  collections, dishes) and the characters, costumes and skills already in
  src/tasks/fiend_hunt/data/characters.json.
- ui, patterns, context, home_labels: tools/i18n/en_client_ui.json, read off the English
  client itself.  Only wordings seen in a real frame go there (Leo 2026-11-06:
  the clients are not literal translations of each other).

Run: python tools/i18n/build_en_game_text.py  (needs node).
Offline: add --offline to keep the names already in the table and add the
characters, costumes and skills it does not have yet.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from src.utils.game_text_en import fold  # noqa: E402

OUT = REPO / "assets" / "game_text" / "en.json"
CHARACTERS = REPO / "src" / "tasks" / "fiend_hunt" / "data" / "characters.json"
UI = HERE / "en_client_ui.json"


def souseha_pairs() -> list[tuple[str, str]]:
    from tools.i18n.build_tw_game_text import souseha_rows

    raw = souseha_rows()
    pairs = [(row.get("name_en", ""), row.get("name_CN", "")) for row in raw["maps"]]
    for row in raw["packs"]:
        pairs.append((row.get("packTitle_en", ""), row.get("packTitle_CN", "")))
        pairs.append((row.get("huntingGround_en", ""), row.get("huntingGround_CN", "")))
    for key in ("materials", "recipes", "collections"):
        pairs += [(row.get("item_en", ""), row.get("item_CN", "")) for row in raw[key]]
    return pairs


def character_pairs() -> list[tuple[str, str]]:
    pairs = []
    known = json.loads(CHARACTERS.read_text(encoding="utf-8"))
    # Summoned units stand on the board too (Bunny Spectre, 塔洛斯 stage 6).
    for summon in known.get("summons") or []:
        pairs.append((summon.get("name_en", ""), summon.get("name_zh_cn", "")))
    for character in known["characters"]:
        pairs.append((character.get("name_en", ""), character.get("name_zh_cn", "")))
        for costume in character.get("costumes") or []:
            pairs.append((costume.get("name_en", ""), costume.get("name_zh_cn", "")))
            pairs.append((costume.get("skill_en", ""), costume.get("skill_zh_cn", "")))
    return pairs


def table(pairs: list[tuple[str, str]]) -> tuple[dict[str, str], list[str]]:
    """The pairs by what OCR comparison sees, and the English names that stand
    for two 简中 ones (the first pair wins)."""
    words: dict[str, str] = {}
    seen: dict[str, str] = {}
    clashes = []
    for english, cn in pairs:
        english, cn = str(english or "").strip(), str(cn or "").strip()
        key = fold(english)
        if len(key) < 2 or not cn or english == cn:
            continue
        if key in seen:
            if seen[key] != cn:
                clashes.append(f"{english}: {seen[key]} / {cn}")
            continue
        seen[key] = cn
        words[english] = cn
    return dict(sorted(words.items())), clashes


def main() -> int:
    ui = json.loads(UI.read_text(encoding="utf-8"))
    if "--offline" in sys.argv[1:]:
        current = json.loads(OUT.read_text(encoding="utf-8")).get("names") or {}
        names, clashes = table([*current.items(), *character_pairs()])
    else:
        names, clashes = table(souseha_pairs() + character_pairs())
    data = {
        "about": "English game client word -> 简中 client word; built by tools/i18n/build_en_game_text.py",
        "home_labels": ui.get("home_labels") or [],
        "ui": dict(sorted((ui.get("ui") or {}).items())),
        "patterns": dict(sorted((ui.get("patterns") or {}).items())),
        "context": ui.get("context") or [],
        "names": names,
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{OUT}: {len(data['ui'])} ui words, {len(data['patterns'])} patterns, {len(names)} names")
    for clash in clashes:
        print(f"one English name, two 简中 ones: {clash}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

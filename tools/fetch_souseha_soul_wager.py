"""Refresh src/tasks/soul_wager/data/items.json from souseha's BD2DB.

    python tools/fetch_souseha_soul_wager.py            downloads the site's modules
    python tools/fetch_souseha_soul_wager.py FOLDER     reads saved soul-wager-*.js instead

死魂之盘 (https://browndust2-db.souseha.com/cn/soul-wager): the units, tiles
and gear, their price, the cells they cover, the cells their skill looks at
what an upgrade costs and what the skill does, as numbers
(tools/soul_wager_effects.py).  The skill texts stay on the site.  The shipped
tool reads the saved file and never goes online.  Dev tool only; needs node.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from soul_wager_effects import parse  # noqa: E402

SITE = "https://browndust2-db.souseha.com"
OUT = ROOT / "src" / "tasks" / "soul_wager" / "data" / "items.json"
LANGUAGES = ("cn", "tw", "en")
MODULES = ("items", "unit-details", "equipment-details")

NODE_DUMP = """
const out = {};
for (const url of process.argv.slice(2)) {
  out[url.replace(/.*\\/|\\.mjs$/g, "")] = (await import(url)).default;
}
console.log(JSON.stringify(out));
"""


def get(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "bd2-auto soul wager snapshot"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8")


def download_modules(folder: Path) -> None:
    page = get(f"{SITE}/cn/soul-wager")
    main = re.search(r'src="/assets/(main-[\w-]+\.js)"', page)
    if main is None:
        raise SystemExit("souseha changed its pages: main-*.js not found")
    entry = re.search(r"assets/(SoulWager-[\w-]+\.js)", get(f"{SITE}/assets/{main.group(1)}"))
    if entry is None:
        raise SystemExit("souseha changed its pages: SoulWager-*.js not found")
    page_js = get(f"{SITE}/assets/{entry.group(1)}")
    for name in MODULES:
        module = re.search(rf"\./(soul-wager-{name}-[\w-]+\.js)", page_js)
        if module is None:
            raise SystemExit(f"souseha changed its pages: soul-wager-{name}-*.js not found")
        time.sleep(1)
        text = get(f"{SITE}/assets/{module.group(1)}")
        (folder / module.group(1)).write_text(text, encoding="utf-8")


def evaluate(folder: Path) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        urls = []
        for name in MODULES:
            saved = sorted(folder.glob(f"soul-wager-{name}-*.js"))
            if not saved:
                raise SystemExit(f"soul-wager-{name}-*.js is not in {folder}")
            copy = Path(tmp) / f"{name}.mjs"  # node needs .mjs to read it as a module
            copy.write_text(saved[-1].read_text(encoding="utf-8"), encoding="utf-8")
            urls.append(copy.as_uri())
        script = Path(tmp) / "dump.mjs"
        script.write_text(NODE_DUMP, encoding="utf-8")
        result = subprocess.run(
            ["node", str(script), *urls],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
    return json.loads(result.stdout)


def _cells(cells) -> list[list[int]]:
    return [[int(cell["x"]), int(cell["y"])] for cell in cells or []]


def _stats(stats: dict) -> list[float]:
    """Seconds between two actions, damage from, to, hit chance %, stamina, 1 near / 2 far."""
    fights = bool(stats.get("maxDamage"))
    return [
        int(stats.get("coolTimeMs") or 0) / 1000,
        int(stats.get("minDamage") or 0),
        int(stats.get("maxDamage") or 0),
        int(stats.get("hitRate") or 100) if fights else 100,
        int(stats.get("useStamina") or 0) / 1000,
        int(stats.get("damageType") or 0) if fights else 0,
    ]


def _skills(level: dict, unread: set[str]) -> list:
    parts = []
    for effect in level.get("effects") or []:
        read, rest = parse(effect["text"]["cn"])
        parts += read
        unread.update(rest)
    return parts


def _packed(per_level: list) -> list:
    """One entry when every level says the same."""
    return per_level[:1] if all(one == per_level[0] for one in per_level) else per_level


def snapshot(raw: dict) -> dict:
    items = []
    unread: set[str] = set()
    for key, item in raw["items"].items():
        entry = {
            "id": int(key),
            "kind": item["kind"],
            "name": {lang: item["name"][lang].strip() for lang in LANGUAGES},
            "grade": int(item["gradeId"]),
            "price": int(item["price"]),
            "tags": item.get("tagIds") or [],
            "cells": _cells(item.get("shape")),
        }
        if item["kind"] == "unit":
            levels = raw["unit-details"][str(item["typeTableId"])]["levels"]
            first = levels[0]
            kinds = first.get("effectRangeSlotTypes") or []
            entry.update(
                range=[
                    [*cell, int(kind)]
                    for cell, kind in zip(_cells(first.get("effectRange")), kinds, strict=True)
                ],
                range_tags=first.get("rangeActiveTagIds") or [],
                sockets=_cells(first.get("socketCells")),
                upgrades=[int(level.get("upgradePrice") or 0) for level in levels[1:]],
            )
            entry["stats"] = _packed([_stats(level.get("stats") or {}) for level in levels])
            entry["skills"] = _packed([_skills(level, unread) for level in levels])
        elif item["kind"] == "equipment":
            entry["fits"] = int(raw["equipment-details"][str(item["typeTableId"])]["targetTagId"])
        items.append(entry)
    for line in sorted(unread):
        print(f"没读懂的技能说明：{line}（tools/soul_wager_effects.py 要加）")
    items.sort(key=lambda entry: entry["id"])
    return {
        "source": f"{SITE}/cn/soul-wager",
        "fetched": date.today().isoformat(),
        "note": "死魂之盘 units, tiles, gear; refresh with tools/fetch_souseha_soul_wager.py",
        "items": items,
    }


def write(data: dict) -> str:
    """One item per line, so a refresh shows what changed."""
    head = {key: value for key, value in data.items() if key != "items"}
    lines = [json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in data["items"]]
    return (
        json.dumps(head, ensure_ascii=False, indent=1)[:-2]
        + ',\n "items": [\n  '
        + ",\n  ".join(lines)
        + "\n ]\n}\n"
    )


def main() -> None:
    if len(sys.argv) > 1:
        raw = evaluate(Path(sys.argv[1]))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            download_modules(Path(tmp))
            raw = evaluate(Path(tmp))
    data = snapshot(raw)
    if not data["items"]:
        raise SystemExit("souseha returned no items; the saved file is kept")
    old_ids: set[int] = set()
    if OUT.exists():
        old = json.loads(OUT.read_text(encoding="utf-8"))
        old_ids = {item["id"] for item in old["items"]}
        if old["items"] == data["items"]:
            data["fetched"] = old["fetched"]  # nothing changed: keep the date
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(write(data), encoding="utf-8")
    added = [item["name"]["cn"] for item in data["items"] if item["id"] not in old_ids]
    print(f"死魂之盘：{len(data['items'])} 件" + (f"，新增 {len(added)} 件" if added else ""))


if __name__ == "__main__":
    main()

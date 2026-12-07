"""Build the steal walk's base maps (assets/steal_maps/<id>.png) from
souseha BD2DB's area-map pictures (https://image-bd2db.souseha.com/maps/
map_<id>.webp, 512x512, the game's own area map, north up).

Only what the walk needs is kept, as one grey PNG per map: bit 1 (value
85) = floor the minimap is matched on (``minimap_nav.floor_mask``), bit 2
(170) = floor the planner may walk (``walkable_from_area_map``); 255 both.

    python tools/dev/steal_maps.py <folder with map_<id>.webp>
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.tasks.steal.map_walk import MAP_DIR, STEAL_MAP_IDS  # noqa: E402
from src.utils import minimap_nav as nav  # noqa: E402


def build(source: Path) -> None:
    MAP_DIR.mkdir(parents=True, exist_ok=True)
    for map_id in STEAL_MAP_IDS:
        picture = cv2.imread(str(source / f"map_{map_id}.webp"))
        if picture is None:
            raise SystemExit(f"missing map_{map_id}.webp in {source}")
        floor = nav.floor_mask(picture) > 0
        walk = nav.walkable_from_area_map(picture) > 0
        packed = floor.astype(np.uint8) * 85 + walk.astype(np.uint8) * 170
        cv2.imwrite(str(MAP_DIR / f"{map_id}.png"), packed, [cv2.IMWRITE_PNG_COMPRESSION, 9])
        print(map_id, picture.shape, int(floor.sum()), int(walk.sum()))


if __name__ == "__main__":
    build(Path(sys.argv[1]))

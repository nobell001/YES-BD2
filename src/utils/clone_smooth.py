"""设置「桌面分身画面更顺」 (Leo 2026-12-24 「桌面分身fps能提升嗎」).

Off unless the player turns it on.  The 桌面分身 window is Windows' Remote
Desktop control showing a session of the same PC.  Normally Windows encodes
each picture of the clone and the window decodes it: measured on Leo's 2K PC
that gave the window about 24 pictures a second with stops of up to 1 s.
With this on the window asks for ``EnableFrameBufferRedirection`` before it
connects, so both sides share the picture's memory: about 30 a second, no
such stops.  Only what the player sees changes; the game in the clone draws
as fast as before, and no Windows setting is touched.

Windows only takes it before connecting, so a change reaches the clone the
next time it is opened.  The setting is kept in configs/ and copied to the
viewer's folder (``VIEWER_FLAG_NAME``) for CloneDesktop.cs, as in tray_mode.
"""

from __future__ import annotations

import json
from pathlib import Path

from ok import Logger

logger = Logger.get_logger(__name__)

ROOT = Path(__file__).resolve().parents[2]
SETTINGS_FILE = ROOT / "configs" / "clone_smooth.json"
SMOOTH_KEY = "smooth_view"
# Read by tools/clone_desktop/CloneDesktop.cs (smoothPath): there while it is on.
VIEWER_FLAG_NAME = "smooth-view.txt"


def enabled() -> bool:
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(saved, dict) and bool(saved.get(SMOOTH_KEY, False))


def set_enabled(on: bool) -> None:
    from src.compat.safe_json import write_text_atomic

    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(SETTINGS_FILE, json.dumps({SMOOTH_KEY: bool(on)}, indent=2))
    except OSError as error:
        logger.warning(f"clone smooth view setting not saved: {error}")
    sync_viewer()


def viewer_flag() -> Path:
    from src.utils.clone_desktop import DATA_DIR

    return DATA_DIR / VIEWER_FLAG_NAME


def sync_viewer() -> None:
    """Tell the 桌面分身 viewer the setting; it reads it when it connects."""
    try:
        flag = viewer_flag()
        if enabled():
            flag.parent.mkdir(parents=True, exist_ok=True)
            flag.write_text("1", encoding="utf-8")
        else:
            flag.unlink(missing_ok=True)
    except Exception as error:
        logger.warning(f"smooth view setting not passed to the 桌面分身 window: {error}")

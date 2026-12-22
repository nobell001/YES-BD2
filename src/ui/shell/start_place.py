"""Where a run goes: this desktop or the 桌面分身.

One choice for the whole tool (Leo 2026-12-22, the 「这台桌面 | 桌面分身」
switch beside every start button), kept in configs/start_place.json.
"""

from __future__ import annotations

import json
from pathlib import Path

from ok import Logger
from PySide6.QtCore import QObject, Signal

logger = Logger.get_logger(__name__)

ROOT = Path(__file__).resolve().parents[3]
SETTINGS_FILE = ROOT / "configs" / "start_place.json"
HERE = "这台桌面"
CLONE = "桌面分身"


class _Changes(QObject):
    changed = Signal(str)


changes = _Changes()


def available() -> bool:
    from src.ui.shell import clone_flow

    return clone_flow.available()


def place() -> str:
    """Where a start goes now (always this desktop where a clone cannot run)."""
    if not available():
        return HERE
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return HERE
    return CLONE if isinstance(saved, dict) and saved.get("place") == "clone" else HERE


def in_clone() -> bool:
    return place() == CLONE


def set_place(value: str) -> None:
    from src.compat.safe_json import write_text_atomic

    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(
            SETTINGS_FILE, json.dumps({"place": "clone" if value == CLONE else "here"})
        )
    except OSError as exc:
        logger.warning(f"start place not saved ({exc})")
    changes.changed.emit(value)


def start(window, task, run_mode: str | None = None) -> bool:
    """Start ``task`` where the player's choice says."""
    from src.ui.shell import actions

    if in_clone():
        return start_in_clone(window, task, run_mode)
    return actions.start(task, window, run_mode, here=True)


def start_in_clone(window, task, run_mode: str | None = None, **chosen) -> bool:
    """Start ``task`` in the 桌面分身; its first-time setup and sign-in fixes
    explain themselves first.  ``chosen``: what the run does there (塔洛斯's
    ``stages``, 一键日常's ``items``), see clone_flow.open_clone."""
    from src.ui.shell import clone_flow

    if clone_flow.ready_to_go():
        return clone_flow.open_clone(window, task, run_mode, **chosen)
    return clone_flow.ask_and_start(window, task, run_mode, **chosen)

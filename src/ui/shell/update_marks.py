"""Whether the player has looked at what the last update changed.

Leo 2026-12-22: 「每次更新完的做一個提醒的標示 點掉的話通知消失」, and how it looks:
「用個鈴鐺圖標做個小橘點就好了」「就是社交媒體一般的那種通知圖案」.  The sidebar has a
bell; after an update it carries an orange dot until the bell is pressed, also
when the tool was closed and opened again in between.
"""

from __future__ import annotations

import json
from pathlib import Path

from ok import Logger

from src.compat.safe_json import write_text_atomic
from src.ui.shell import update_notes

logger = Logger.get_logger(__name__)

ROOT = Path(__file__).resolve().parents[3]
FILE = ROOT / "configs" / "update_marks.json"

class UpdateMarks:
    """``version`` ran last; ``since`` is the version the last update started
    from (None: never updated); ``unread``: the bell was not pressed yet."""

    def __init__(self, path: Path | None = None):
        self._path = path or FILE
        self.version = ""
        self.since: str | None = None
        self.unread = False
        # The launcher's own lines, for a version the notes file does not know.
        self.told: list[str] = []
        self._read()

    def _read(self) -> None:
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(saved, dict):
            return
        self.version = str(saved.get("version") or "")
        self.since = str(saved.get("since") or "") or None
        self.unread = saved.get("unread") is True and self.since is not None
        told = saved.get("told")
        self.told = [str(line) for line in told] if isinstance(told, list) else []

    def _save(self) -> None:
        saved = {
            "version": self.version,
            "since": self.since,
            "unread": self.unread,
            "told": self.told,
        }
        try:
            self._path.parent.mkdir(exist_ok=True)
            write_text_atomic(self._path, json.dumps(saved, ensure_ascii=False, indent=2))
        except OSError as exc:
            logger.warning(f"update marks not saved ({exc})")

    def start(self, current: str, before: str | None = None, told: list[str] | None = None) -> None:
        """The tool opened as ``current``.  ``before`` and ``told`` are the
        launcher's own word on an update, for a tool that kept no mark yet
        and for a version the notes file does not know."""
        now = update_notes.version_key(current)
        if now is None or current == self.version:
            return  # a source checkout, or nothing new
        old = self.version or before
        self.version = current
        was = update_notes.version_key(old)
        if was is None or was >= now:
            # A first install, or an older version picked on purpose.
            self.since, self.unread, self.told = None, False, []
        else:
            # An update nobody looked at yet keeps counting from its own start.
            self.since = self.since if self.unread and self.since else old
            self.unread, self.told = True, list(told or [])
        self._save()

    def notes(self) -> tuple[str, list[str]]:
        """(which versions, what they changed) for the 更新内容 window."""
        lines = update_notes.notes_between(update_notes.load(), self.since, self.version)
        title = f"{self.since} → {self.version}" if self.since else self.version
        return title, self.told if lines is None else lines

    def read(self) -> None:
        """The bell was pressed."""
        if self.unread:
            self.unread = False
            self._save()


def begin(path: Path | None = None) -> UpdateMarks:
    """The marks for the version that just opened."""
    from ok import og

    marks = UpdateMarks(path)
    change = None
    try:
        from ok.ui.qt.util.pyappify_startup import get_startup_version_change

        change = get_startup_version_change()
    except Exception as exc:
        logger.warning(f"no word from the launcher about an update ({exc})")
    config = getattr(og, "config", None)
    version = config.get("version") if isinstance(config, dict) else ""
    marks.start(
        str(version or ""),
        str(getattr(change, "from_version", "") or "") or None,
        update_notes.split_lines(str(getattr(change, "content", "") or "")),
    )
    return marks

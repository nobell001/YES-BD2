"""Keep the tool's own files on a player's PC small (Leo 2026-10-05).

Run once at start.  What is already bounded elsewhere:
- logs/ok-script*.log: ok rotates at midnight and keeps 7 days;
- screenshots/: ok keeps 7 days (cleared above 300 MB); the 今日报表
  pictures under screenshots/run_report keep 7 game days, and so do the
  回报问题 records under screenshots/problem_report (at most 100 MB,
  problem_report.KEEP_BYTES);
- configs/run_log.json keeps 7 game days; configs/map_trade_progress.json
  keeps archived records of 14 days (map_trade.progress.ARCHIVE_KEEP_DAYS).

What only grew, and is trimmed here:
- logs/crash-*.log: one file per start (almost always empty);
- logs/dependency_guard.log: appended on every start;
- probe_outputs/*.png: failure pictures named after the page, so new
  names (each event, each pass) added a 2-4 MB picture each;
- the 启动器's own logs (<安装根>\\logs\\app.YYYY-MM-DD[.txt]): one a day
  since the install, never removed (Leo's PC 2026-12-16: 46 files back to
  10-08; Leo 「不要越存越多东西堆在用户的电脑上」).
"""

from __future__ import annotations

import re
import time
from pathlib import Path

DAY = 86400
CRASH_KEEP = 10
GUARD_LOG_MAX_BYTES = 1024 * 1024
PROBE_KEEP_DAYS = 7
PROBE_MAX_BYTES = 150 * 1024 * 1024
LAUNCHER_LOG_KEEP_DAYS = 14
# Only the launcher's dated day logs: its current log and anything else in
# that folder stay.
LAUNCHER_LOG = re.compile(r"^app\.\d{4}-\d{2}-\d{2}(\.txt)?$", re.IGNORECASE)


def _files(folder: Path, pattern: str) -> list[Path]:
    try:
        return sorted(
            (path for path in folder.glob(pattern) if path.is_file()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return []


def _remove(path: Path) -> int:
    try:
        size = path.stat().st_size
        path.unlink()
        return size
    except OSError:
        return 0


def trim_crash_logs(logs: Path, current: Path | None = None) -> int:
    """Empty crash logs of earlier starts go; of the rest the newest few stay."""
    freed = 0
    kept = 0
    for path in _files(logs, "crash-*.log"):
        if current is not None and path.resolve() == current.resolve():
            continue
        try:
            empty = path.stat().st_size == 0
        except OSError:
            continue
        if empty or kept >= CRASH_KEEP:
            freed += _remove(path)
        else:
            kept += 1
    return freed


def trim_guard_log(logs: Path) -> int:
    """Keep the last part of an over-long dependency_guard.log."""
    path = logs / "dependency_guard.log"
    try:
        size = path.stat().st_size
        if size <= GUARD_LOG_MAX_BYTES:
            return 0
        with open(path, "rb") as file:
            file.seek(size - GUARD_LOG_MAX_BYTES // 2)
            tail = file.read()
        path.write_bytes(tail)
        return size - len(tail)
    except OSError:
        return 0


def trim_probe_outputs(folder: Path, now: float | None = None) -> int:
    """Failure pictures older than a week go, then the oldest past the cap."""
    now = time.time() if now is None else now
    freed = 0
    total = 0
    for path in _files(folder, "*"):
        try:
            stat = path.stat()
        except OSError:
            continue
        if now - stat.st_mtime > PROBE_KEEP_DAYS * DAY or total + stat.st_size > PROBE_MAX_BYTES:
            freed += _remove(path)
        else:
            total += stat.st_size
    return freed


def trim_launcher_logs(working: Path, now: float | None = None) -> int:
    """The launcher's day logs older than LAUNCHER_LOG_KEEP_DAYS go.

    Only for a tool installed by the launcher (<根>\\data\\apps\\<名字>\\working);
    the source checkout has no launcher logs.
    """
    from src.compat.launcher_env import find_install

    found = find_install(working)
    if found is None:
        return 0
    logs = found[0].parent / "logs"
    now = time.time() if now is None else now
    freed = 0
    for path in _files(logs, "app.*"):
        if not LAUNCHER_LOG.match(path.name):
            continue
        try:
            old = now - path.stat().st_mtime > LAUNCHER_LOG_KEEP_DAYS * DAY
        except OSError:
            continue
        if old:
            freed += _remove(path)
    return freed


def clean_up(root: Path | None = None, current_crash_log: Path | None = None) -> int:
    """Bytes freed; never raises (a failed clean-up must not stop the tool)."""
    root = Path.cwd() if root is None else root
    freed = 0
    try:
        freed += trim_crash_logs(root / "logs", current_crash_log)
        freed += trim_guard_log(root / "logs")
        freed += trim_probe_outputs(root / "probe_outputs")
    except Exception:
        pass
    try:
        freed += trim_launcher_logs(root)
    except Exception:
        pass
    return freed

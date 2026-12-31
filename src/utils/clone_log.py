"""When the 桌面分身 opened and closed, for the 一键回报 zip (YES-BD2 #210).

The viewer writes it all in viewer.log, but that file also has the Windows
account, and an e-mail in older ones (YES-BD2 #182), and the zip is put on a
public issue.  So the file never goes in: only lines that match one of KINDS
from end to end, which leave no room for any other text.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

FILE_NAME = "logs/桌面分身.txt"
DAYS = 3
LINES_KEPT = 200
READ_BYTES = 512 * 1024
KINDS = "|".join(
    (
        r"viewer (?:start|exit)",
        r"smooth view: (?:on|off)",
        r"connecting",
        r"manual reconnect",
        r"reconnect \d+",
        r"event: (?:connecting|connected|login complete)",
        r"event: (?:disconnected, reason|fatal error|warning|logon error) -?\d+",
        r"launch: up in the clone, pid \d+",
        r"end asked by the tool in the clone: (?:end|move)",
        r"capture in the clone stopped before the sign-out: (?:True|False)",
        r"signing out child session \d+",
        r"viewer closing \([A-Za-z]{1,30}\)",
    )
)
LINE = re.compile(rf"(\d{{4}}-\d\d-\d\d \d\d:\d\d:\d\d)\.\d{{3}} (?:{KINDS})")
# 「viewer start, user <account>」: the account is cut off before the match.
START = re.compile(r"(\S+ \S+ viewer start), user .*")


def lines_of(text: str, now: datetime) -> list[str]:
    since = f"{now - timedelta(days=DAYS):%Y-%m-%d %H:%M:%S}"
    kept = []
    for line in text.splitlines():
        found = LINE.fullmatch(START.sub(r"\1", line.strip()))
        if found and found.group(1) >= since:
            kept.append(found.group(0))
    return kept[-LINES_KEPT:]


def text(path=None, now: datetime | None = None) -> str:
    """The file's text, "" without a 桌面分身 or without anything to tell."""
    if path is None:
        from src.utils import clone_desktop

        path = clone_desktop.DATA_DIR / "viewer.log"
    try:
        with open(path, "rb") as file:
            size = file.seek(0, 2)
            file.seek(max(0, size - READ_BYTES))
            raw = file.read().decode("utf-8-sig", errors="replace")
    except OSError:
        return ""
    kept = lines_of(raw, now or datetime.now())
    return "\n".join(kept) + "\n" if kept else ""

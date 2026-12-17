"""Where other threads stand, read without holding their frames.

YES-BD2 #131-#135 (2026-12-16, v0.5.50, 5 players): the tool closed by itself
mid-一键日常, every time in the UI thread's paintEvent (sidebar, fluent window,
buttons, accounts list), Windows naming Qt6Gui.dll.  The cause was a watcher
thread reading other threads' stacks with ``sys._current_frames()`` every
10 seconds (hang_watch, since v0.5.42 on 12-12): that call makes a frame object for
EVERY thread, the UI thread included.  When the UI thread was painting at that
moment and finished its paintEvent before the watcher let go of the snapshot,
the paintEvent's QPainter stayed alive inside the frame object (Qt warns
「QBackingStore::endPaint() called with active painter」, seen in every
player's log), and was then destroyed later, on the watcher thread or by the
garbage collector in the middle of another paint: Qt touched a paint device
that was gone or in use, an access violation.  Reproduced in the cloud
(offscreen Qt, PySide6 6.9.1): 3 of 3 runs crashed with the snapshot held
2 ms, 0 of 3 without it or with this module.

``faulthandler`` writes the stacks straight from the interpreter and makes no
frame object, so nothing of another thread is ever kept alive or freed here.
Nothing in src may call ``sys._current_frames()`` (tests/test_thread_stacks_1216.py).
"""

from __future__ import annotations

import faulthandler
import re
import tempfile

_HEADER = re.compile(r"^(?:Current thread|Thread) (0x[0-9a-fA-F]+)")


def stacks() -> dict[int, list[str]]:
    """Every thread's Python stack, outermost call first.

    Keyed by ``threading.get_ident()``; each line reads
    ``File "path", line N in function``."""
    with tempfile.TemporaryFile() as fp:
        faulthandler.dump_traceback(fp, all_threads=True)
        fp.seek(0)
        text = fp.read().decode("utf-8", "replace")
    return parse(text)


def parse(text: str) -> dict[int, list[str]]:
    result: dict[int, list[str]] = {}
    current = None
    for line in text.splitlines():
        header = _HEADER.match(line)
        if header:
            current = int(header.group(1), 16)
            result[current] = []
            continue
        if current is not None and line.strip():
            result[current].append(line.strip())
    for lines in result.values():
        lines.reverse()  # faulthandler prints the innermost call first
    return result

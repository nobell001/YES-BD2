"""Telling the end of a list scrolled with the mouse wheel.

A list whose text reads the same after a scroll is at its end, but one wheel
event can be dropped now and then (Codex on PR #722: the 圣石洞穴 list opened
at its bottom, the first scroll up dropped, 火之洞穴 reported missing).  So the
end counts only after the text stayed the same over two scrolls in a row:
the unchanged scroll is tried once more.
"""

from __future__ import annotations

# Scrolls in a row that left the text unchanged before it is the end.
STILL_SCROLLS_AT_END = 2


class ListEnd:
    """Feed it the list text read after each scroll; True once at the end."""

    def __init__(self, text: str | None = None):
        self.last_text = text
        self.still = 0

    def reached(self, text: str) -> bool:
        if text == self.last_text:
            self.still += 1
            return self.still >= STILL_SCROLLS_AT_END
        self.last_text = text
        self.still = 0
        return False


__all__ = ["ListEnd", "STILL_SCROLLS_AT_END"]

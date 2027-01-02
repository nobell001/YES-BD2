"""One login after a dropped connection, not one after another.

The game drops a connection with 「(-6)」 when the same account logs in
somewhere else.  Two tools (or the tool and the player's phone) that both log
in again at once throw each other out for ever: Leo's 4K and 2K, 2027-01-02
17:38-17:45, four times in seven minutes.  So after a drop the tool logs in
again once.  Dropped again within WINDOW_SECONDS of that login, it leaves the
account to the other side and says so; 开始 begins anew.
"""

from __future__ import annotations

from time import monotonic

WINDOW_SECONDS = 600.0


class ReloginGuard:
    def __init__(self) -> None:
        self.start_over()

    def start_over(self) -> None:
        """开始 pressed: the player wants this PC to have the account."""
        self.lost_at: float | None = None  # dropped, not logged in again yet
        self.again_at: float | None = None  # the last login after a drop
        self.told = False  # the player was told why no login comes

    def lost(self, now: float | None = None) -> None:
        """The notice that the connection is gone was seen."""
        if self.lost_at is None:
            self.lost_at = monotonic() if now is None else now

    def refused(self) -> bool:
        """This login would be the second after a drop within the window."""
        return (
            self.lost_at is not None
            and self.again_at is not None
            and self.lost_at - self.again_at < WINDOW_SECONDS
        )

    def login_pressed(self, now: float | None = None) -> None:
        if self.lost_at is not None:
            self.again_at = monotonic() if now is None else now
            self.lost_at = None

    def logged_in(self) -> None:
        """主页 is there, whoever logged in."""
        self.lost_at = None


guard = ReloginGuard()


def note(error) -> None:
    """A server notice (``known_popups.ServerError`` or None) was met.  The
    network's own timeout is nobody else's login: it never holds one back."""
    if error is not None and error.disconnected and not error.timed_out:
        guard.lost()

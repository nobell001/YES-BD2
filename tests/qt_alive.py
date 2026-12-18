"""Test cleanup for tool dialogs, which delete themselves once closed
(cover.delete_when_closed, YES-BD2 #140)."""

import shiboken6


def close_if_alive(widget) -> None:
    if shiboken6.isValid(widget):
        widget.close()

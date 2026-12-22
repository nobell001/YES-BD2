"""Chips the pages that run one task share on their banner."""

from __future__ import annotations

from src.ui.shell import data
from src.ui.shell.hero import ChipButton


class BatchChip(ChipButton):
    """「加入一键完成日常」: this page's task is one of the daily run's items."""

    def __init__(self, key: str, parent=None):
        super().__init__("加入一键完成日常", "check", checkable=True, parent=parent)
        self._key = key
        self.toggled.connect(self._switched)
        self.refresh()

    @staticmethod
    def _batch():
        return data.task_by_name(data.DAILY_BATCH)

    def _switched(self, on: bool) -> None:
        self.set_icon("check" if on else "plus")
        data.set_included(self._batch(), self._key, bool(on))

    def refresh(self) -> None:
        config = getattr(self._batch(), "config", None)
        known = config is not None and self._key in config
        self.setVisible(known)
        if known:
            on = bool(config[self._key])
            self.set_icon("check" if on else "plus")
            self.set_checked_quietly(on)


class StateChip(ChipButton):
    """How the page's task stands today; hidden while there is nothing to say."""

    ICONS = {"run": "loader-circle", "ok": "check", "warn": "clock"}

    def show_state(self, text: str, tone: str = "") -> None:
        self.setVisible(bool(text))
        if text:
            self.set_icon(self.ICONS.get(tone, "info"))
            self.set_text(text)

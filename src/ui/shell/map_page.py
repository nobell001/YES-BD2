"""跑图: this week's cartridges as pictures, today's skill counts and the run range,
all on one screen."""

from __future__ import annotations

import time

from PySide6.QtCore import QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from src.tasks.steal.with_map_run import STEAL_IN_MAP_RUN_KEY
from src.ui import text_fit
from src.ui.shell import actions, data, icons, map_week_reset, motion, start_place, theme
from src.ui.shell.hero import LOW, ChipButton, Hero, StartBox
from src.ui.shell.page import Page
from src.ui.shell.run_chips import BatchChip, StateChip
from src.ui.shell.trade_assets import StepRow, hold
from src.ui.shell.widgets import (
    Bar,
    Button,
    Card,
    Heading,
    HeadTile,
    IconLabel,
    InfoTip,
    MiniButton,
    Segmented,
    Separator,
    Slider,
    Text,
    attach_hint,
    draw_fitted,
    grid_container,
    hbox,
    set_prop,
    t,
    tf,
    vbox,
)
from src.ui.text_fit import text_px

TASK_NAME = "每周跑图"
BATCH_KEY = "每周跑图"
RANGE_KEY = "跑图章节"
LIMIT_KEY = "本次最多卡带数"
INTERVAL_KEY = "技能间隔秒数"
SKILLS = (("吸收", "magnet"), ("召集", "users-round"), ("压制", "shield"))


def range_text(
    story: list[int],
    character: list[int],
    all_story: list[int],
    all_character: list[int],
    event: list[int] = (),
    all_event: list[int] = (),
) -> str:
    """Selected cards as the task's 跑图章节 text ("全部", "1-7,9", "R1-R2", "E1-E3")."""
    if (
        sorted(story) == sorted(all_story)
        and sorted(character) == sorted(all_character)
        and sorted(event) == sorted(all_event)
    ):
        return "全部"

    def runs(numbers: list[int], prefix: str) -> list[str]:
        parts = []
        numbers = sorted(set(numbers))
        start = previous = None
        for number in numbers + [None]:
            if start is None:
                start = previous = number
                continue
            if number is not None and number == previous + 1:
                previous = number
                continue
            parts.append(
                f"{prefix}{start}" if start == previous else f"{prefix}{start}-{prefix}{previous}"
            )
            start = previous = number
        return parts

    parts = runs(story, "") + runs(character, "R") + runs(list(event), "E")
    return ",".join(parts) if parts else "全部"


class CartridgeTile(QWidget):
    """Cartridge picture, its number and name, and one bar per map."""

    clicked = Signal(str)

    def __init__(self, card: data.CardProgress, parent=None):
        super().__init__(parent)
        self.card = card
        self._pixmap = QPixmap(data.cartridge_picture(card.code) or "")
        self._in_range = True
        self._box: tuple[int, tuple[int, int, int]] | None = None
        self._hover = motion.HoverFade(self, self.update)
        self._on = motion.Tween(self, self.update, 180, 1.0)
        self.setCursor(Qt.PointingHandCursor)
        attach_hint(self, tf("{name} · 点一下设置跑不跑这张", name=t(card.name)))
        policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def set_card(self, card: data.CardProgress, in_range: bool) -> None:
        changed = (card.done_maps, card.complete, in_range) != (
            self.card.done_maps,
            self.card.complete,
            self._in_range,
        )
        self.card = card
        self._in_range = in_range
        self._on.go(1.0 if in_range else 0.0, animate=self.isVisible())
        if changed:
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.card.code)
        super().mouseReleaseEvent(event)

    # The picture's height as a share of its width, then the name's lines and
    # one bar per map.
    COVER = 0.69
    LINE = 17

    def _number(self) -> str:
        return str(self.card.number) if self.card.story else self.card.code

    def _font(self, size: int = 13):
        font = theme.body_font(self.font())
        font.setPixelSize(text_px(size))
        return font

    def _name_box(self, width: float) -> tuple[int, int, int, int]:
        """Where the name starts, how many lines (at most 2) it takes, how wide
        they are and the letters' size: two lines are about equally long, not
        「…戰」 / 「爭」; a long English or Japanese name gets smaller letters."""
        if self._box is not None and self._box[0] == int(width):
            return self._box[1]
        left = QFontMetrics(self._font()).horizontalAdvance(self._number()) + 5
        room = max(20, int(width) - left)
        name = t(self.card.name)

        def lines_in(wide: int, metrics: QFontMetrics) -> int:
            box = metrics.boundingRect(0, 0, wide, 500, Qt.TextWordWrap, name)
            return round(box.height() / metrics.lineSpacing()) if box.width() <= wide else 9

        for size in (13, 12, 11, 10):
            metrics = QFontMetrics(self._font(size))
            lines = lines_in(room, metrics)
            if lines <= 2:
                break
        lines = min(2, lines)
        if lines == 2:
            while room > 24 and lines_in(room - 4, metrics) == 2:
                room -= 4
        self._box = (int(width), (left, lines, room, size))
        return self._box[1]

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        card, width, hover = self.card, float(self.width()), float(self._hover.value)
        shown = float(self._on.value)
        cover = QRectF(0, 0, width, width * self.COVER)
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.color("row_on") if hover > 0.5 else theme.color("inset"))
        corner = float(theme.shape("button"))
        painter.drawRoundedRect(cover, corner, corner)
        painter.setOpacity(0.28 + 0.72 * shown)
        if not self._pixmap.isNull():
            # Hovered: the picture grows a little into its frame.
            pad = 4 - 3 * hover
            inner = cover.adjusted(pad, pad, -pad, -pad)
            draw_fitted(painter, inner, self._pixmap, self.devicePixelRatioF())
        painter.setOpacity(1.0)
        font = self._font()
        painter.setFont(font)
        if card.complete:
            seal = QRectF(cover.right() - 21, cover.bottom() - 19, 21, 19)
            painter.setBrush(theme.color("primary"))
            painter.drawRoundedRect(seal, 6, 6)
            box = QRectF(seal.center().x() - 6.5, seal.center().y() - 6.5, 13, 13)
            icons.paint(painter, box, "check", theme.color("on_primary"), 3.0)
        if not self._in_range:
            words = t("不跑")
            wide = painter.fontMetrics().horizontalAdvance(words) + 14
            tag = QRectF((width - wide) / 2, cover.center().y() - 11, wide, 22)
            painter.setBrush(theme.color("card"))
            painter.drawRoundedRect(tag, 7, 7)
            painter.setPen(theme.color("ink2"))
            text_fit.draw(painter, tag, Qt.AlignCenter, words)
        left, lines, room, size = self._name_box(width)
        top = cover.bottom() + 4
        painter.setPen(theme.color("tag_ink" if self._in_range else "ink3"))
        spot = text_fit.lifted(QRectF(0, top, left, self.LINE), painter.font())
        painter.drawText(spot, Qt.AlignLeft | Qt.AlignVCenter, self._number())
        painter.setPen(theme.color("ink" if self._in_range else "ink3"))
        name = QRectF(left, top, width - left, self.LINE * lines)
        painter.setFont(self._font(size))
        if lines == 1:
            text_fit.draw(painter, name, Qt.AlignLeft | Qt.AlignVCenter, t(card.name))
        else:
            name.setSize(QSizeF(room, self.LINE * lines + 2))
            text_fit.draw(painter, name, Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, t(card.name))
        gap, maps = 3.0, max(1, card.maps)
        bar = (width - gap * (maps - 1)) / maps
        painter.setPen(Qt.NoPen)
        for index in range(card.maps):
            painter.setBrush(theme.color("primary" if index < card.done_maps else "well2"))
            painter.drawRoundedRect(
                QRectF(index * (bar + gap), self.height() - 4, bar, 4), 2, 2
            )

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        _left, lines, _room, _size = self._name_box(width)
        return round(width * self.COVER) + 4 + self.LINE * lines + 4 + 4


class SkillMeter(QWidget):
    """One skill's uses today: icon, name, 「14 / 21」 and a bar."""

    def __init__(self, name: str, icon_name: str, parent=None):
        super().__init__(parent)
        column = vbox(self, (0, 0, 0, 0), 9)
        column.addStretch(1)
        row = hbox(None, (0, 0, 0, 0), 7)
        row.addWidget(IconLabel(icon_name, 16, "tag_ink"))
        row.addWidget(Text(name, "h3", elide=True), 1)
        self.value = Text("", "h3")
        row.addWidget(self.value)
        column.addLayout(row)
        self.bar = Bar(height=6)
        column.addWidget(self.bar)
        column.addStretch(1)

    def show_uses(self, used: int, limit: int) -> None:
        self.bar.set_value(used / max(1, limit), "warn" if used >= limit else "primary")
        self.value.set_text(f"{used} / {limit}")


CARDS_DONE = "张卡带这周跑完"  # after the big number, so only with one


class MapPage(Page):
    interval = 5000

    def __init__(self):
        super().__init__("shellMap", "跑图")
        self.banner = self.set_hero(Hero("这周的跑图进度", "map", LOW))
        self.steal_chip = self.banner.add_chip(ChipButton("顺便偷窃", "hand", checkable=True))
        self.steal_chip.toggled.connect(self._set_steal)
        # A player 2026-11-16: every card still showed last week's done;
        # start this week's records over by hand.
        self.restart_week = self.banner.add_chip(
            ChipButton("这周重新跑", "rotate-ccw", self._restart_week)
        )
        self.batch_chip = self.banner.add_chip(BatchChip(BATCH_KEY))
        self.status = self.banner.add_chip(StateChip())
        self.status.hide()
        self.start_box = self.banner.set_start(
            StartBox("开始跑图", lambda: self._start(False), lambda: self._start(True))
        )
        self.start_button = self.start_box.button
        self._build_skills()
        self._build_cards()
        self.body.addStretch(1)
        self._tiles: dict[str, CartridgeTile] = {}
        self._progress = None
        self._progress_at = 0.0

    def _build_skills(self) -> None:
        card = Card()
        inner, row = hold(
            StepRow, least=(158, 92, 92, 92, 150), share=(0.1, 1.0, 1.0, 1.0, 1.0), spacing=20
        )
        vbox(card, (18, 9, 18, 9), 0).addWidget(inner)
        title = QWidget()
        head = hbox(title, (0, 0, 0, 0), 10)
        head.addWidget(HeadTile("zap"))
        words = vbox(None, (0, 0, 0, 0), 0)
        words.addStretch(1)
        words.addWidget(Text("今天的技能次数", "h2", elide=True))
        self.skill_foot = Text("", "muted", elide=True)
        words.addWidget(self.skill_foot)
        words.addStretch(1)
        head.addLayout(words, 1)
        row.addWidget(title)
        self.meters = {}
        for name, icon_name in SKILLS:
            self.meters[name] = SkillMeter(name, icon_name)
            row.addWidget(self.meters[name])
        # Leo 2026-10-20: the interval beside the counts.
        self.interval_box = QWidget()
        column = vbox(self.interval_box, (0, 0, 0, 0), 0)
        line = hbox(None, (0, 0, 0, 0), 3)
        line.addWidget(Text("技能间隔", "h3", elide=True))
        line.addWidget(
            InfoTip("吸收、召集、压制之间隔几秒再按下一个。电脑或网络较慢、技能常常没按上时调大。")
        )
        line.addStretch(1)
        self.interval_value = Text("", "h3")
        line.addWidget(self.interval_value)
        self.interval_reset = MiniButton(
            "rotate-ccw", "恢复默认", self._reset_interval, 22, "ink3"
        )
        line.addWidget(self.interval_reset)
        column.addLayout(line)
        self.interval_slider = Slider(decimals=1)
        self.interval_slider.box.hide()  # the number stands above, beside the name
        self.interval_slider.setFixedHeight(24)
        self.interval_slider.track.setFixedHeight(24)
        self.interval_slider.valueChanged.connect(self._set_interval)
        column.addWidget(self.interval_slider)
        row.addWidget(self.interval_box)
        self.body.addWidget(card)

    def _build_cards(self) -> None:
        card = Card()
        column = vbox(card, (18, 11, 18, 13), 7)
        head = Heading("gamepad-2", "卡带", "点一下就不跑这张，再点一下恢复")
        self.reset_range = Button("全部都跑", "secondary", size="sm", on_click=self._all_cards)
        head.row.insertWidget(3, self.reset_range)
        self.maps_done = head.add(Text("", "muted", elide=True))
        head.row.addSpacing(8)
        head.add(Text("每次最多", "muted"))
        self.limit = head.add(
            Segmented(
                [str(n) for n in range(0, 8)],
                None,
                labels={"0": "不限", **{str(n): str(n) for n in range(1, 8)}},
            )
        )
        self.limit.changed.connect(self._set_limit)
        column.addWidget(head)
        self.grids = {}
        for kind, title, hint in (
            ("story", "故事", ""),
            ("character", "角色", ""),
            # Leo 2026-10-09: the event cards are still being tuned.
            ("event", "活动", "测试中，可能较不稳定"),
        ):
            if self.grids:
                column.addWidget(Separator())
            line = hbox(None, (0, 0, 0, 0), 0)
            left = QWidget()
            left.setFixedWidth(80)
            names = vbox(left, (0, 6, 4, 0), 2)
            names.addWidget(Text(title, "sub", elide=True))
            if hint:
                names.addWidget(InfoTip(hint))
            names.addStretch(1)
            line.addWidget(left)
            box, grid = grid_container(80, 10, 10)
            line.addWidget(box, 1)
            column.addLayout(line)
            self.grids[kind] = grid
        self.body.addWidget(card)

    def task(self):
        return data.task_by_name(TASK_NAME)

    # ---------------------------------------------------------------- actions

    def _start(self, in_clone: bool) -> None:
        if in_clone:
            start_place.start_in_clone(self.window(), self.task())
        else:
            actions.start(self.task(), self.window(), here=True)
        self.refresh()

    def _set_steal(self, on: bool) -> None:
        task = self.task()
        if task is not None:
            task.config[STEAL_IN_MAP_RUN_KEY] = bool(on)

    def _interval(self) -> float | None:
        task = self.task()
        if task is None or INTERVAL_KEY not in task.config:
            return None
        try:
            return float(task.config.get(INTERVAL_KEY))
        except (TypeError, ValueError):
            return None

    def _show_interval(self) -> None:
        value, task = self._interval(), self.task()
        self.interval_box.setVisible(value is not None)
        if value is None:
            return
        the_type = (getattr(task, "config_type", None) or {}).get(INTERVAL_KEY) or {}
        self.interval_slider.blockSignals(True)
        self.interval_slider.setRange(
            float(the_type.get("min", 0.5)), float(the_type.get("max", 2.0))
        )
        self.interval_slider.setValue(value)
        self.interval_slider.blockSignals(False)
        self.interval_value.set_text(tf("{n} 秒", n=f"{value:.1f}"))
        self.interval_reset.setEnabled(value != self._default_interval())

    def _default_interval(self) -> float:
        defaults = getattr(self.task(), "default_config", None) or {}
        return float(defaults.get(INTERVAL_KEY, 1.2))

    def _reset_interval(self) -> None:
        self._set_interval(self._default_interval())

    def _set_interval(self, value: float) -> None:
        task = self.task()
        if task is not None:
            task.config[INTERVAL_KEY] = round(float(value), 1)
        self._show_interval()

    def _set_limit(self, value: str) -> None:
        task = self.task()
        if task is not None:
            task.config[LIMIT_KEY] = int(value)

    @staticmethod
    def _numbers(progress, category: str) -> list[int]:
        return [c.number for c in progress.cards if c.category == category]

    def _selected(self, progress) -> tuple[list[int], list[int], list[int]]:
        from src.tasks.map_trade.collector import chapter_filter

        task = self.task()
        allowed = chapter_filter(task.config.get(RANGE_KEY, "")) if task is not None else None
        story = [
            c.number
            for c in progress.cards
            if c.category == "story" and (allowed is None or c.number in allowed)
        ]
        character = [
            c.number
            for c in progress.cards
            if c.category == "character" and (allowed is None or f"R{c.number}" in allowed)
        ]
        event = [
            c.number
            for c in progress.cards
            if c.category == "event" and (allowed is None or f"E{c.number}" in allowed)
        ]
        return story, character, event

    def _toggle_card(self, code: str) -> None:
        task = self.task()
        progress = self._progress
        if task is None or progress is None:
            return
        story, character, event = self._selected(progress)
        number = int(code[1:])
        target = {"S": story, "R": character, "E": event}.get(code[:1], story)
        if number in target:
            target.remove(number)
        else:
            target.append(number)
        if not story and not character and not event:
            return  # keep at least one card
        task.config[RANGE_KEY] = range_text(
            story,
            character,
            self._numbers(progress, "story"),
            self._numbers(progress, "character"),
            event,
            self._numbers(progress, "event"),
        )
        self.refresh()

    def _all_cards(self) -> None:
        task = self.task()
        if task is not None:
            task.config[RANGE_KEY] = "全部"
        self.refresh()

    @staticmethod
    def _week_hint() -> str:
        when = tf(
            "每周{weekday} {time} 重新开始 · 每张卡带一周跑一次", **data.weekly_reset_parts()
        )
        return when + "\n" + t("清掉这周的卡带记录，下次跑图会从第一张卡带重新看。")

    def _restart_week(self) -> None:
        if data.busy():
            return
        map_week_reset.ask(self.window())
        self._progress_at = 0.0
        self.refresh()

    # ---------------------------------------------------------------- refresh

    def showEvent(self, event):
        self._progress_at = 0.0
        super().showEvent(event)

    def refresh(self) -> None:
        task = self.task()
        running = task is not None and data.current_task() is task
        self.status.show_state("正在跑" if running else "", "run")
        self.batch_chip.refresh()
        self.start_button.setEnabled(actions.can_start() and task is not None)
        self.restart_week.setEnabled(not data.busy())
        if task is not None:
            self.limit.set_value(str(int(task.config.get(LIMIT_KEY, 0) or 0)))
            self.steal_chip.set_checked_quietly(bool(task.config.get(STEAL_IN_MAP_RUN_KEY, False)))
            hints = getattr(task, "config_description", None) or {}
            self.steal_chip.set_hint(str(hints.get(STEAL_IN_MAP_RUN_KEY) or ""))
        self.restart_week.set_hint(self._week_hint())
        self._show_interval()

        from src.utils import accounts

        account_id = accounts.current_id()
        if (
            time.time() - self._progress_at > 10
            or self._progress is None
            or getattr(self, "_progress_account", "") != account_id
        ):
            self._progress = data.map_progress()
            self._progress_at = time.time()
            self._progress_account = account_id
        progress = self._progress
        if progress is None:
            self.banner.set_number(None)
            self.banner.set_title("这周的跑图进度")
            return
        cards = len(progress.cards)
        self.banner.set_title(CARDS_DONE)
        self.banner.set_number(progress.cards_done, f"/ {cards}")
        self.maps_done.set_text(
            tf("地图跑了 {done} / {total} 张", done=progress.maps_done, total=progress.maps_total)
        )
        left = []
        for name, _icon in SKILLS:
            used = int(progress.used.get(name, 0))
            limit = int(progress.limits.get(name, 1))
            self.meters[name].show_uses(used, limit)
            left.append(limit - used)
        empty = min(left) <= 0
        set_prop(self.skill_foot, "tone", "bad" if empty else "")
        self.skill_foot.set_text(
            "今天的次数用完了" if empty else tf("每天 {time} 重置", time=data.daily_reset_clock())
        )

        story, character, event = self._selected(progress)
        chosen = {"story": story, "character": character, "event": event}
        for card in progress.cards:
            tile = self._tiles.get(card.code)
            if tile is None:
                tile = CartridgeTile(card)
                tile.clicked.connect(self._toggle_card)
                self.grids.get(card.category, self.grids["story"]).addWidget(tile)
                self._tiles[card.code] = tile
            in_range = card.number in chosen.get(card.category, story)
            tile.set_card(card, in_range)
        everything = len(story) + len(character) + len(event) == cards
        self.reset_range.setVisible(not everything)

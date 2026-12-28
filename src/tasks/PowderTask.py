"""自动搓粉: craft the chosen N gear, enhance it and dismantle it for powder.

YES-BD2 #166; Leo 2026-12-22: 「製作裝備同時強化到指定+數 指定數量 然後拆解換成
粉塵」, several recipes at once, and 「要記錄好搓粉進度」.  Its own page in the
sidebar (src/ui/shell/powder_page.py); not part of 一键日常.

The game does all three steps in one press: bag → 装备制作 → the N recipe →
强化设置 with 自动分解 on, the target level and the number of pieces → 强化
(the same dialog the weekly 制作装备 uses, src/tasks/CraftGearTask.py).  It
only ever dismantles the pieces that very press crafted, so the gear already
in the bag is never touched.  Pieces that miss the target level stay in the
bag; they are counted and told to the player, never dismantled here.

「强化」 spends materials and gold: it is pressed once per batch, never again.
Every batch is written down before the press and counted when its result
shows, so a run the tool itself starts again goes on where it was; every press
of 「开始」 on the page begins a new round (src/tasks/powder_plan.py).
"""

from __future__ import annotations

import re

from ok.task.exceptions import FinishedException, TaskDisabledException
from qfluentwidgets import FluentIcon

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.tasks import powder_plan as plan
from src.tasks import powder_screen as screen
from src.tasks import problem_report
from src.tasks.claim_page import BACK_BUTTON_POINT
from src.tasks.CraftGearTask import (
    CRAFT_COUNT_ROW,
    CRAFT_LIST_SCROLL_POINT,
    ENHANCE_SETTINGS_TEXT,
    LIST_VISIBLE_BOTTOM,
    N_FIRST_CELL_DY,
    N_FIRST_CELL_X,
    RECIPE_BUTTONS_ROI,
    RECIPE_TITLE_LINE_Y,
    RECIPE_TITLE_ROI,
    RESULT_CONFIRM_POINT,
    RESULT_CONFIRM_ROI,
    SECTION_HEADER_ROI,
    NGearCraftMixin,
    is_n_recipe,
    n_first_cell,
    parse_craft_result,
)
from src.tasks.enhance_dialog import (
    AUTO_DISMANTLE_SWITCH_POINT,
    COUNT_DIGIT_ROI,
    COUNT_ROW_ROI,
    COUNT_STEP_POINTS,
    RESULT_ROI,
    EnhanceDialogMixin,
    lone_digits,
    row_label_seen,
    row_number,
)
from src.tasks.GearTasks import EQUIPMENT_TITLE_KEYWORDS, DailyRefineTask
from src.utils import click_jitter, player_fix
from src.utils.ocr_utils import normalize_ocr_text
from src.utils.wait_limits import LOADING_MAX_SECONDS, STUCK_SECONDS, StillTimer

LABEL = "自动搓粉"
PLAN_KEY = "搓粉清单"

# The craft list has the bag's grid: 8 columns, 126 px apart (1920x1080).
CELL_STEP = 126
CELL_COLUMNS = 8
R_TO_N_HEADER = 302  # two rows of R recipes lie between the two headers
# 装备制作数量: the buttons under the row (最大, +10, 100 ...), read off the
# screen, so each 强化 makes as many as the game takes (Leo 2026-12-22 「真的要
# 搓粉都是用個幾萬件的」).  The row above it holds the number and − / +.
COUNT_BUTTONS_ROI = (840, 608, 440, 52)
MOST_WORDS = ("最大", "MAX")
LEAST_WORDS = ("最小", "MIN")
COUNT_PRESS_GAP = 0.15
COUNT_ROUNDS = 6
# − / + one at a time at most this often per round; what is left over is made
# by the next 强化.
COUNT_SINGLE_PRESSES = 60
# Both rows have a slider that jumps to where its track is pressed (2K clone,
# 2026-12-28, every level and 17 counts read back): 50 px a level from +1,
# 5 pieces a px from 1 up to 2,000.  The number is read afterwards all the same.
LEVEL_TRACK = (860, 50, 345)  # x of the first, step, y
COUNT_TRACK = (860, 5, 587)  # x of the first, pieces a px, y
COUNT_TRACK_MOST = 2000  # its right end; more than that is asked with 最大
COUNT_TRACK_WORTH = 6  # nearer than this, − / + is as quick
# The recipe page (2K clone, 2026-12-22): the two ores show 「拥有/需要」, the
# 天赋神药 only their total, in the top right corner.
STOCK_ROI = (180, 740, 760, 90)
MEDICINE_ROI = (1560, 30, 260, 55)
SHORT_WORDS = ("不足", "不够")
# The result window's own text, without the recipe page beside it.
RESULT_TEXT_ROI = (625, 260, 670, 390)
# Looking at a few pixels (powder_screen) costs nothing, so it is done often;
# reading text is not.  Whatever is not seen in time is read as before.
LOOK_GAP = 0.03
PAGE_SECONDS = 2.0
ROW_SECONDS = 0.6
READ_GAP = 3.0
# So many pages in a row not told by their pixels: other colours on this PC.
UNSEEN_MOST = 3
UNSEEN_SLEEP = 1.0
SETTLE = 0.12  # a number is drawn on the frame after its press
# What a batch press came to.
CRAFTED, NOT_STARTED, NO_RESULT = "crafted", "not_started", "no_result"


def n_cell_below_r(boxes) -> tuple[int, int] | None:
    """The N section's first cell from the R header above it: the lone thin
    「N」 is not always read (2K clone picture, 2026-12-22).  A wrong place
    only opens a recipe whose name does not match, and is left again."""
    headers = [box for box in boxes if normalize_ocr_text(box.name) == "r"]
    if len(headers) != 1:
        return None
    cy = round(headers[0].y + headers[0].height / 2 + R_TO_N_HEADER + N_FIRST_CELL_DY)
    return (N_FIRST_CELL_X, cy) if cy <= LIST_VISIBLE_BOTTOM else None


def cell_point(first: tuple[int, int], place: int) -> tuple[int, int]:
    """Centre of the ``place``-th cell (0-based) of the N section."""
    return (
        N_FIRST_CELL_X + CELL_STEP * (place % CELL_COLUMNS),
        first[1] + CELL_STEP * (place // CELL_COLUMNS),
    )


def count_shown(row_value: int | None, digit_text: str) -> int | None:
    """装备制作数量 from its two reads of one frame.  Three digits and more
    must read the same twice: a number cut short would craft too many."""
    digits = digit_text.replace(",", "")
    alone = int(digits) if digits.isdecimal() else None
    if row_value is None or alone is None:
        value = alone if row_value is None else row_value
        return value if value is not None and value < 100 else None
    if row_value == alone:
        return alone
    return alone if max(row_value, alone) < 100 else None


def count_buttons(boxes) -> list[tuple[str, int, object]]:
    """(kind, number, box) of the buttons under the count row: "most",
    "least", "by" (+10 / -10) and "to" (a plain number)."""
    found = []
    for box in boxes:
        text = normalize_ocr_text(str(box.name)).upper().replace(",", "").replace("＋", "+")
        text = re.sub("[－–—一]", "-", text)
        if any(word in text for word in MOST_WORDS):
            found.append(("most", 0, box))
        elif any(word in text for word in LEAST_WORDS):
            found.append(("least", 1, box))
        elif re.fullmatch(r"[+-]\d{1,5}", text):
            found.append(("by", int(text), box))
        elif re.fullmatch(r"\d{1,5}", text):
            found.append(("to", int(text), box))
    return found


def recipe_gear(boxes) -> plan.Gear | None:
    """The N recipe named on the title line; None when it is not one for sure."""
    if not is_n_recipe(boxes):
        return None
    low, high = RECIPE_TITLE_LINE_Y
    line = [box for box in boxes if low <= box.y + box.height / 2 <= high]
    return plan.gear_named(" ".join(str(box.name) for box in sorted(line, key=lambda box: box.x)))


class PowderTask(NGearCraftMixin, EnhanceDialogMixin, DailyRefineTask):
    claim_log_name = "powder"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = LABEL
        self.description = (
            "背包 → 装备制作：把选好的 N 装备制作、强化到设置的等级，再自动分解成精炼粉末。"
            "只分解这次做出来的装备，背包里原有的不会动。"
        )
        self.icon = FluentIcon.DEVELOPER_TOOLS
        self.visible = False  # run from the 搓粉 page
        self.default_config.update({PLAN_KEY: {}})
        self.config_description.update({PLAN_KEY: "在搓粉页选的装备，各自的强化等级和件数。"})
        self.progress = plan.Progress()
        self._forget_screens()

    def _forget_screens(self) -> None:
        """What this run has read and need not read again while the pixels
        are the same."""
        self._game_most: int | None = None  # 装备制作数量 the game stopped at
        self._name_picture = None  # (gear id, its name on the recipe page)
        self._level_picture = None  # (level, its row)
        self._count_picture = None  # (pieces, its row)
        self._title_picture = None  # 强化结果
        self._spots = {}  # buttons found by their text
        self._result_up = False  # the result window told by its pixels as well
        self._unseen = 0  # pages not told by their pixels, one after another

    def status_bar_step(self) -> str:
        return "搓粉中"

    # -- entry ------------------------------------------------------------------

    def run_claim(self) -> bool:
        self._why = ""
        self._forget_screens()
        rows = plan.orders(self.config.get(PLAN_KEY))
        if not rows:
            self._note_why("还没选要做的装备，在搓粉页点选至少一件")
            return self._claim_fail("读取搓粉清单")
        self.progress = plan.load_progress()
        self._drop_foreign_pending(rows)
        if self.progress.pending is None and not any(self.progress.left(row) for row in rows):
            # Only a press on the page begins a new round: this spends materials.
            self._show_progress(rows)
            self.log_info(f"{LABEL}：选的装备都已经做满，这次不再做。", notify=True)
            return True
        self._show_progress(rows)
        if not self._crafting_already():
            if not self._open_equipment_bag(grid_view=False):
                return self._claim_fail("打开背包装备页")
            if not self._open_craft_page():  # 有备案：按钮等 5 秒、点三次，每次等标题
                return self._claim_fail("打开装备制作")

        waiting = self.progress.pending
        if waiting is not None:  # its recipe first: was that batch made?
            rows = sorted(rows, key=lambda row: row.gear.id != waiting["id"])
        problems = []
        for row in rows:
            if not self.progress.left(row) and not self._pending_for(row):
                continue
            problem = self._make(row, rows)
            if problem:
                problems.append(f"{row.gear.name}：{problem}")
                if self.progress.pending is not None:
                    break  # what is on screen is not known; the next start looks again
        failed = "；".join(problems)
        if failed:
            self._note_why(failed)
        self._log_summary(rows)
        if screen.page_of(self.capture_frame()) == "recipe":
            self._back_to_list()  # the way back to the bag waits for the bag at every step
        if not self._craft_back_to_bag():
            return self._claim_fail("制作强化" if failed else "返回背包")
        home = self._leave_to_home("背包", EQUIPMENT_TITLE_KEYWORDS)
        return self._claim_fail("制作强化") if failed else home

    def _go_home_before_run(self) -> None:
        """Not from a recipe page: the run begins right there."""
        try:
            if self._crafting_already():
                self._recovery_saw_title = False
                problem_report.forget_give_up()
                self.log_info(f"{LABEL}：已经在装备的制作页，直接从这里开始。")
                return
        except (TaskDisabledException, FinishedException):
            raise
        except Exception as error:
            self.log_info(f"{LABEL}：看不出现在是哪个页面（{error}），先回主页。")
        super()._go_home_before_run()

    def _crafting_already(self) -> bool:
        """The player stands on a recipe, nothing open over it: begin right
        there (Leo 2026-12-28 「假設我已經進這個頁面了」)."""
        if screen.page_of(self.capture_frame()) != "recipe":
            return False
        title = self._title_text()
        return "制作" in title and "装备" in title

    # -- progress ---------------------------------------------------------------

    def _pending_for(self, row: plan.Order) -> bool:
        pending = self.progress.pending
        return pending is not None and pending["id"] == row.gear.id

    def _save_progress(self) -> None:
        plan.save_progress(self.progress)

    def _show_progress(self, rows) -> None:
        self.info_set(
            "搓粉进度",
            "、".join(
                f"{row.gear.name} {min(row.count, self.progress.made(row.gear.id))}/{row.count}"
                for row in rows
            ),
        )

    def _drop_foreign_pending(self, rows) -> None:
        """A batch of a recipe no longer chosen: counted as made, not looked up."""
        pending = self.progress.pending
        if pending is None or pending["id"] in {row.gear.id for row in rows}:
            return
        self.progress.add(pending["id"], self._pending_count(), 0, 0)
        self._save_progress()

    def _pending_count(self) -> int:
        count = (self.progress.pending or {}).get("count")
        return count if isinstance(count, int) and count > 0 else 0

    def _settle_pending(self, row: plan.Order) -> None:
        """The batch the last run was cut off in: made or not, from the
        materials left.  Not certain = counted as made, so none is made twice."""
        pending, count = self.progress.pending, self._pending_count()
        verdict = plan.was_made(pending.get("stock"), self._stock(row.gear), count)
        name = row.gear.name
        if verdict == plan.NOT_MADE:
            self.log_info(f"{LABEL}：上次停在 {name} 的 {count} 件，素材没有少，这一批还没做，接着做。")
            self.progress.pending = None
        elif verdict == plan.MADE:
            self.log_info(f"{LABEL}：上次停在 {name} 的 {count} 件，素材已经扣了，算做完，不重做。")
            self.progress.add(row.gear.id, count, 0, 0)
        else:
            self.log_warning(
                f"{LABEL}：上次停在 {name} 的 {count} 件，看不出做了没有，先算做完，不重做；"
                "没分解的会留在背包里。"
            )
            self.progress.add(row.gear.id, count, 0, 0)
        self._save_progress()

    def _log_summary(self, rows) -> None:
        done = [(row, self.progress.row(row.gear.id)) for row in rows]
        powder = sum(entry["powder"] for _row, entry in done)
        lines = "、".join(f"{row.gear.name} {entry['made']}/{row.count}" for row, entry in done)
        self.log_info(f"{LABEL}：{lines}，得到精炼粉末 {powder}。")
        self.info_set("精炼粉末", powder)

    # -- one recipe -------------------------------------------------------------

    def _make(self, row: plan.Order, rows) -> str:
        """Craft what is left of one row; "" when done, else what stopped it."""
        self.info_set("当前阶段", f"打开 {row.gear.name}")
        if not self._open_recipe(row.gear):
            return "在制作列表里没找到"
        if self._pending_for(row):
            self._settle_pending(row)
            self._show_progress(rows)
        self._game_most = self._count_picture = None
        stock = self._stock(row.gear)
        while self.progress.left(row):
            count = made = self.progress.left(row)
            enough = plan.craftable(stock)
            if enough == 0:
                return self._short_of_materials(row)
            if enough is not None:
                count = min(count, enough)
            problem = self._batch(row, count, stock)
            if problem:
                return problem
            self._show_progress(rows)
            made -= self.progress.left(row)
            if self.progress.left(row):
                stock = self._stock_after(row.gear, stock, made)
        return ""

    def _stock_after(self, gear: plan.Gear, stock, made: int):
        """The materials after ``made`` pieces: worked out while there is
        plenty, read off the page again when it gets near the end."""
        left = tuple((have - need * made, need) for have, need in stock)
        enough = plan.craftable(left)
        if enough is None or enough < 2 * max(made, 1):
            return self._stock(gear)
        return left

    def _short_of_materials(self, row: plan.Order) -> str:
        name = row.gear.name
        player_fix.say(
            self,
            f"做 {name} 的素材或金币不够了，还差 {self.progress.left(row)} 件",
            "请补足素材和金币后再按开始，会从 0 件重新算起",
            no_redo=True,
        )
        return "素材或金币不够"

    def _page_within(self, page: str, seconds: float = PAGE_SECONDS):
        """The first frame with this page up (powder_screen.page_of), or
        None: then it is read, as on a screen with other colours."""
        if self._unseen >= UNSEEN_MOST:
            self.sleep(min(seconds, UNSEEN_SLEEP))
            return None
        end_at = monotonic() + seconds  # 自己等：只看几个像素，没看到就交给调用处读字
        while True:
            frame = self.capture_frame()
            if screen.page_of(frame) == page:
                self._unseen = 0
                return frame
            if monotonic() >= end_at:
                self._unseen += 1
                return None
            self.sleep(LOOK_GAP)

    def _on_recipe(self, gear: plan.Gear) -> bool:
        """The open recipe is ``gear``'s: its name read once, then the same
        pixels again."""
        frame = self._page_within("recipe")
        kept = self._name_picture
        if frame is not None and kept is not None and kept[0] == gear.id:
            if screen.same_text(kept[1], screen.picture(frame, screen.RECIPE_NAME)):
                return True
        page_open, shown = self._recipe_shown()
        if not page_open or shown is not gear:
            return False
        frame = self.capture_frame()
        if screen.page_of(frame) == "recipe":
            self._name_picture = (gear.id, screen.picture(frame, screen.RECIPE_NAME))
        return True

    def _recipe_shown(self) -> tuple[bool, plan.Gear | None]:
        """(a recipe page is open, which N recipe it is for sure)."""
        page_open, end_at = False, monotonic() + 4.0
        while True:
            frame = self.capture_frame()
            buttons = self._reference_boxes(frame, RECIPE_BUTTONS_ROI, "制作按钮")
            if self._box_with(buttons, (ENHANCE_SETTINGS_TEXT,)) is not None:
                page_open = True  # the title can lag behind the buttons
                title = self._reference_boxes(frame, RECIPE_TITLE_ROI, "制作装备名称")
                self.info_set("制作装备", self._boxes_text(title) or "-")
                gear = recipe_gear(title)
                if gear is not None:
                    return True, gear
            if monotonic() >= end_at:
                return page_open, None
            self.sleep(0.4)

    def _n_section(self) -> tuple[int, int] | None:
        """The N section's first cell, with the list scrolled to its end."""
        for _attempt in range(2):
            self.scroll_client(CRAFT_LIST_SCROLL_POINT, -1, count=30, interval=0.03, after_sleep=0.2)
            boxes = self._reference_boxes(self._still_list(), SECTION_HEADER_ROI, "装备分区")
            first = n_first_cell(boxes) or n_cell_below_r(boxes)
            if first is not None:
                return first
        self.log_info(f"{LABEL}：装备制作列表里找不到 N 装备分区。")
        return None

    def _still_list(self):
        """The list once it has stopped rolling (about 1.2 s at most)."""
        frame = self.capture_frame()
        for _look in range(10):
            self.sleep(0.1)
            before, frame = frame, self.capture_frame()
            if screen.same_pixels(*(screen.picture(seen, SECTION_HEADER_ROI) for seen in (before, frame))):
                break
        return frame

    def _places(self, gear: plan.Gear) -> list[int]:
        """Cells to look at: where it was last time, then the ones not known
        to be another recipe, then the rest."""
        known = self.progress.cells
        own = known.get(gear.id)
        taken = {place for gear_id, place in known.items() if gear_id != gear.id}
        places = range(len(plan.GEARS))
        return sorted(places, key=lambda place: (place != own, place in taken, place))

    def _open_recipe(self, gear: plan.Gear) -> bool:
        """Open the recipe with exactly this name; any other is closed again."""
        page_open, shown = self._recipe_shown() if self._recipe_open() else (False, None)
        if shown is gear:
            return True
        if page_open and not self._back_to_list():
            return False
        for place in self._places(gear):
            first = self._n_section()
            if first is None:
                return False
            page_open, shown = False, None
            for _attempt in range(2):
                # Again only while no recipe opened: a retry never lands on
                # the recipe page's own controls.
                self._click_reference(*cell_point(first, place))  # 不用确认：循环里看配方页，没打开再点
                self._page_within("recipe")
                page_open, shown = self._recipe_shown()
                if page_open:
                    break
            if shown is not None and self.progress.cells.get(shown.id) != place:
                self.progress.cells[shown.id] = place
                self._save_progress()
            if shown is gear:
                return True
            if page_open and not self._back_to_list():
                return False
        self.log_info(f"{LABEL}：N 装备里没有认出 {gear.name}，不制作。")
        return False

    def _recipe_open(self) -> bool:
        boxes = self._reference_boxes(self.capture_frame(), RECIPE_BUTTONS_ROI, "制作按钮")
        return self._box_with(boxes, (ENHANCE_SETTINGS_TEXT,)) is not None

    def _back_to_list(self) -> bool:
        for _attempt in range(2):
            self._click_reference(*BACK_BUTTON_POINT, after_sleep=0.4)  # 不用确认：循环两次，还在配方页再按
            if self._wait_until(
                lambda: not self._recipe_open() and "制作" in self._title_text(), 4.0
            ):
                return True
            if not self._recipe_open():
                break  # further back than the list: another press would leave the bag
        self.log_info(f"{LABEL}：没能回到装备制作列表。")
        return False

    def _stock(self, gear: plan.Gear) -> tuple[tuple[int, int], ...]:
        """(owned, needed for one) of the two ores and 天赋神药;
        () unless all three read."""
        *ores, medicine_each = gear.needs
        for attempt in range(2):
            frame = self.capture_frame()
            boxes = self._reference_boxes(frame, STOCK_ROI, "制作素材")
            boxes = sorted(boxes, key=lambda box: box.x)
            pairs = [pair for box in boxes for pair in plan.stock_read(box.name)]
            medicine = plan.amount_read(
                self._boxes_text(self._reference_boxes(frame, MEDICINE_ROI, "天赋神药"))
            )
            if medicine is not None and [need for _have, need in pairs] == ores:
                pairs.append((medicine, medicine_each))
                self.info_set("制作素材", "、".join(f"{have}/{need}" for have, need in pairs))
                return tuple(pairs)
            if attempt == 0:
                self.sleep(0.4)
        return ()

    # -- one batch --------------------------------------------------------------

    def _batch(self, row: plan.Order, count: int, stock) -> str:
        """Craft, enhance and dismantle ``count`` pieces with one press."""
        if not self._on_recipe(row.gear):
            return "制作页和选的装备对不上，没有制作"
        if not self._open_settings():
            return "「强化设置」没有打开"
        count = self._same_settings(row.level, count) or self._new_settings(row.level, count)
        start = self._spot("start", self._enhance_start_box) if count else None
        if start is None:
            self._cancel_settings()
            return "「强化设置」设不好等级或件数，没有制作"
        self.progress.pending = {
            "id": row.gear.id,
            "level": row.level,
            "count": count,
            "stock": [list(pair) for pair in stock],
        }
        self._save_progress()  # before the press: see powder_plan.Progress
        self.info_set("当前阶段", f"{row.gear.name}：制作、强化并分解 {count} 件")
        self._click_reference_box(start, after_sleep=0)  # 不用确认：开始制作会花素材、分解，不重按
        outcome, text = self._wait_result()
        if outcome == NOT_STARTED:
            self.progress.pending = None
            self._save_progress()
            self._cancel_settings()
            return self._short_of_materials(row) if text else "按了「强化」，游戏没有开始制作"
        if outcome == NO_RESULT:
            return "按了「强化」，没等到制作结果"
        if self._result_up:
            # The window is known: closed first, its frame read while it fades.
            self._click_reference(*RESULT_CONFIRM_POINT)  # 不用确认：下面 _close_result 看结果还在就再按
        self._count_result(row, count, text if isinstance(text, str) else self._result_text(text))
        return "" if self._close_result(pressed=self._result_up) else "制作结果的窗口关不掉"

    def _spot(self, name: str, find):
        """A button found by its text, looked for once a run: these windows
        do not move, and every press is made on a page known to be up."""
        if self._spots.get(name) is None:
            self._spots[name] = find()
        return self._spots[name]

    def _find_settings_button(self):
        return self.look_again(
            lambda: self._box_with(
                self._reference_boxes(self.capture_frame(), RECIPE_BUTTONS_ROI, "制作按钮"),
                (ENHANCE_SETTINGS_TEXT,),
            ),
            f"{LABEL}：找「{ENHANCE_SETTINGS_TEXT}」",
        )

    def _open_settings(self) -> bool:
        for _attempt in range(2):  # it only opens a dialog: a dropped press is made again
            button = self._spot("settings", self._find_settings_button)
            if button is None:
                return False
            self._click_reference_box(button, after_sleep=0)  # 不用确认：循环两次，没打开再点
            if self._page_within("settings") is not None or self._wait_dialog():
                return True
        return False

    def _switch_dismantle_on(self) -> bool:
        """自动分解 pressed once; the slower way looks again and may press again."""
        if self._auto_dismantle_on():
            return True
        self._click_reference(*AUTO_DISMANTLE_SWITCH_POINT)  # 不用确认：下面看开关变黄，没变走原来的做法
        return self._wait_until(self._auto_dismantle_on, PAGE_SECONDS, LOOK_GAP)

    def _press_track(self, x: int, y: int) -> None:
        """A slider: a few pixels beside it are another number, so 点击随机偏移
        does not count here."""
        with click_jitter.exact(self):
            self._click_reference(x, y)  # 不用确认：调用处读等级、读件数，不对再补

    def _press_level(self, level: int) -> None:
        x, step, y = LEVEL_TRACK
        self._press_track(x + step * (level - 1), y)  # 不用确认：设完读等级，不对走原来的做法

    def _slide_count(self, wanted: int) -> int | None:
        x, pieces, y = COUNT_TRACK
        self._press_track(x + round((wanted - 1) / pieces), y)  # 不用确认：点完读件数，不对再补
        self.sleep(SETTLE)
        return self._count_shown()

    def _same_settings(self, level: int, wanted: int) -> int:
        """The settings of the round before once more: the same presses, and
        both rows must then be the very same pixels as when they were read.
        Returns the number of pieces, 0 when they have to be read."""
        kept_level, kept_count = self._level_picture, self._count_picture
        if kept_level is None or kept_count is None or kept_level[0] != level:
            return 0
        if min(wanted, self._game_most or wanted) != kept_count[0]:
            return 0
        if not self._switch_dismantle_on():
            return 0
        same = self._row_same
        if not same(screen.LEVEL_ROW, kept_level[1]):
            self._press_level(level)  # 不用确认：下面看等级那一行，不对就读字重设
        if not same(screen.COUNT_ROW, kept_count[1]):
            most = self._spots.get("most")
            if most is None or kept_count[0] not in (self._game_most, COUNT_TRACK_MOST):
                return 0  # not a count 最大 gives
            self._click_reference_box(most, after_sleep=0)  # 不用确认：下面看件数，不对就读字重设
        if self._wait_until(
            lambda: same(screen.LEVEL_ROW, kept_level[1]) and same(screen.COUNT_ROW, kept_count[1]),
            ROW_SECONDS,
            LOOK_GAP,
        ):
            return kept_count[0]
        return 0

    def _row_same(self, row, kept) -> bool:
        return screen.same_text(kept, screen.picture(self.capture_frame(), row))

    def _new_settings(self, level: int, wanted: int) -> int:
        """自动分解 on, the level and the count set and read; the number of
        pieces, 0 when something could not be set."""
        # Only the window's layout with 自动分解 on has the count row, and that
        # row is read below by its label.
        if not self._switch_dismantle_on() and not self._enable_auto_dismantle(LABEL, CRAFT_COUNT_ROW):
            return 0
        kept = self._level_picture
        if not (kept is not None and kept[0] == level and self._row_same(screen.LEVEL_ROW, kept[1])):
            if not self._set_level(level):
                return 0
        count = self._set_batch_count(wanted)
        if count:
            frame = self.capture_frame()
            if screen.page_of(frame) == "settings":
                self._level_picture = (level, screen.picture(frame, screen.LEVEL_ROW))
                self._count_picture = (count, screen.picture(frame, screen.COUNT_ROW))
        return count

    def _set_level(self, level: int) -> bool:
        if self._target_value() == level:  # the game keeps the last one
            self.info_set("目标强化等级", level)
            return True
        self._press_level(level)  # 不用确认：下面读等级，不对走原来的做法
        self.sleep(SETTLE)
        if self._target_value() == level:
            self.info_set("目标强化等级", level)
            return True
        return self._set_target_level(level, LABEL)

    def _count_shown(self) -> int | None:
        row_text = digits = ""
        for attempt in range(3):
            frame = self.capture_frame()
            boxes = self._roi_boxes(frame, COUNT_ROW_ROI, CRAFT_COUNT_ROW)
            row_text = self._boxes_text(boxes)
            digits = self._lone_read(frame, COUNT_DIGIT_ROI, f"{CRAFT_COUNT_ROW}数字")
            if row_label_seen(boxes, CRAFT_COUNT_ROW):
                value = count_shown(row_number(boxes, CRAFT_COUNT_ROW), lone_digits(digits))
                if value is not None:
                    return value
            if attempt < 2:
                self.sleep(0.4)
        self.log_info(f"{LABEL}：读不到{CRAFT_COUNT_ROW}（整行「{row_text}」，数字「{digits}」）。")
        return None

    def _press_count(self, box, times: int = 1) -> int | None:
        for _press in range(times):
            self._click_reference_box(box, after_sleep=COUNT_PRESS_GAP)  # 不用确认：点完读件数，不对再补
        self.sleep(SETTLE)
        return self._count_shown()

    def _set_batch_count(self, wanted: int) -> int:
        """Set 装备制作数量 as near to ``wanted`` as the game lets it, never
        above; returns the number shown at the end, 0 when it could not be
        read.  The game stops the row at its own most and at what the
        materials are enough for."""
        buttons = count_buttons(
            self._reference_boxes(self.capture_frame(), COUNT_BUTTONS_ROI, "件数按钮")
        )
        self.info_set("件数按钮", " ".join(str(box.name) for _kind, _number, box in buttons) or "-")
        shown = self._count_shown()
        most = self._spots["most"] = next((box for kind, _number, box in buttons if kind == "most"), None)
        if self._game_most is not None:
            wanted = min(wanted, self._game_most)
        if shown is not None and wanted < COUNT_TRACK_MOST and abs(wanted - shown) > COUNT_TRACK_WORTH:
            shown = self._slide_count(wanted)  # 不用确认：里面点完读件数，不对下面再补
        if most is not None and shown is not None and wanted - shown > COUNT_TRACK_WORTH:
            before = shown
            for _attempt in range(2):  # a dropped press leaves the number as it was
                shown = self._press_count(most)  # 不用确认：里面点完读件数，没变再点一次
                if shown != before:
                    break
            if shown is not None and before < shown < wanted:
                wanted = self._game_most = shown
            elif shown is not None and shown > wanted:
                shown = self._from_below(buttons, wanted, shown)
        for _round in range(COUNT_ROUNDS):
            if shown is None or shown == wanted:
                break
            before = shown
            shown = self._step_count(buttons, wanted, shown)
            if shown == before and shown < wanted:
                self._game_most = shown  # not tried again for the next batch
                break
        if shown is None or not 1 <= shown <= wanted:
            self.log_info(f"{LABEL}：{CRAFT_COUNT_ROW}设不到 {wanted}（读到 {shown}）。")
            return 0
        self.info_set(CRAFT_COUNT_ROW, shown)
        return shown

    def _from_below(self, buttons, wanted: int, shown: int) -> int | None:
        """最大 went past ``wanted``: back to the lowest when that is nearer."""
        least = next((box for kind, _number, box in buttons if kind == "least"), None)
        return self._press_count(least) if least is not None and wanted < shown - wanted else shown  # 不用确认：里面点完读件数，不对再补

    def _step_count(self, buttons, wanted: int, shown: int) -> int | None:
        """One round nearer to ``wanted``: a fixed number, then +10s, then + / −.
        Past it and back by one is fine: 1 to 100 is +100 and −, not 99 times +
        (87 s, 2K 2026-12-22)."""
        gap = wanted - shown
        nearer = [
            (abs(wanted - number), box)
            for kind, number, box in buttons
            if kind == "to" and number <= wanted and abs(wanted - number) < abs(gap)
        ]
        if nearer:
            return self._press_count(min(nearer, key=lambda found: found[0])[1])  # 不用确认：里面点完读件数，不对再补
        steps = []
        for kind, number, box in buttons:
            if kind == "by" and number * gap > 0 and abs(number) > 1:
                times = max(1, round(gap / number))
                steps.append((times + abs(gap - times * number), times, box))
        if steps:
            presses, times, box = min(steps, key=lambda found: found[0])
            if presses < abs(gap):
                return self._press_count(box, min(times, COUNT_SINGLE_PRESSES))  # 不用确认：里面点完读件数，不对再补
        point = COUNT_STEP_POINTS["plus" if gap > 0 else "minus"]
        for _press in range(min(abs(gap), COUNT_SINGLE_PRESSES)):
            self._click_reference(*point, after_sleep=COUNT_PRESS_GAP)  # 不用确认：点完读件数，不对再补
        self.sleep(SETTLE)
        return self._count_shown()

    def _wait_result(self) -> tuple[str, object]:
        """(what the press came to, the text that says so; the frame of the
        result instead when its window is known by its title's pixels)."""
        begin = monotonic()
        end_at = begin + LOADING_MAX_SECONDS  # 自己等：结果、素材不足、窗口没动三种要分开
        read_at = begin + READ_GAP
        still = StillTimer()
        dialog_left = dialog_up = self._result_up = False
        while True:
            frame = self.capture_frame()
            page, now = screen.page_of(frame), monotonic()
            if page == "result" and self._result_title_shown(frame):
                self._result_up = True
                return CRAFTED, frame
            if page == "result" or now >= read_at:
                text = self._result_text(frame, (RESULT_TEXT_ROI, RESULT_ROI) if page else (RESULT_ROI,))
                if "强化结果" in text or "分解结果" in text:
                    self.info_set("制作结果", text[:80])
                    if page == "result":
                        self._result_up = True  # its 确认 is lit, where it always is
                        self._title_picture = screen.picture(frame, screen.RESULT_TITLE)
                    return CRAFTED, text
                dialog_up = "单个目标强化值" in text
                if not dialog_left and any(word in text for word in SHORT_WORDS):
                    return NOT_STARTED, text
                if not dialog_up:
                    dialog_left = True
                read_at = now + (LOOK_GAP if page == "result" else READ_GAP)
            if still.still_for(frame, monotonic()) >= STUCK_SECONDS:
                return (NOT_STARTED if dialog_up else NO_RESULT), ""
            if monotonic() >= end_at:
                return NO_RESULT, ""
            self.sleep(LOOK_GAP)

    def _result_title_shown(self, frame) -> bool:
        return screen.alike(self._title_picture, screen.picture(frame, screen.RESULT_TITLE))

    def _result_text(self, frame, rois=(RESULT_TEXT_ROI, RESULT_ROI)) -> str:
        """The result window's own lines; the wider crop as well when they do
        not say what was made."""
        text = ""
        for roi in rois:
            text = normalize_ocr_text(self._boxes_text(self._roi_boxes(frame, roi, "强化结果")))
            if parse_craft_result(text) is not None:
                break
        return text

    def _count_result(self, row: plan.Order, count: int, text: str) -> None:
        read = parse_craft_result(text)
        if read is None:
            self.log_info(f"{LABEL}：结果画面读不出件数，按做了 {count} 件、全部分解来算。")
        crafted, dismantled = read or (count, count)
        if not 0 < crafted <= count or dismantled > crafted:
            crafted, dismantled = count, min(count, dismantled)  # a misread number
        powder = plan.POWDER[row.level] * dismantled
        shown = plan.powder_read(text)
        if shown is not None and powder <= shown <= powder * 3:  # an event may give more
            powder = shown
        self.progress.add(row.gear.id, crafted, dismantled, powder)
        self._save_progress()
        self.log_info(f"{LABEL}：{row.gear.name} 做了 {crafted} 件，分解 {dismantled} 件，精炼粉末 {powder}。")
        if dismantled < crafted:
            self.log_warning(
                f"{LABEL}：{row.gear.name} 有 {crafted - dismantled} 件没强化到 +{row.level}，"
                "游戏没有分解，留在背包里。"
            )

    def _close_result(self, pressed: bool = False) -> bool:
        for attempt in range(6):
            if pressed and self._page_within("recipe") is not None:
                return True
            pressed = False
            frame = self.capture_frame()
            text = self._boxes_text(self._roi_boxes(frame, RESULT_ROI, "强化结果"))
            if "强化结果" not in text and "分解结果" not in text:
                if self._recipe_open():
                    return True
                self.sleep(0.8)
                continue
            boxes = self._reference_boxes(frame, RESULT_CONFIRM_ROI, "确认按钮")
            confirm = self._box_with(boxes, ("确认",))
            if confirm is not None:
                self._click_reference_box(confirm, after_sleep=0)  # 不用确认：循环里结果还在就再按确认
            elif attempt:
                self._click_reference(*RESULT_CONFIRM_POINT)  # 不用确认：循环里结果还在就再按
            else:
                self.sleep(0.6)  # not a frame mid-transition
                continue
            pressed = True
        return False

"""自动采集: mines the 采石场 and fells the 伐木场 of the player's 领地.

Leo 2026-12-30 「能搞个自动家园采矿砍木头之类的吗」.  Its own page in the
sidebar (src/ui/shell/gather_page.py), no item of 一键日常 (Leo 2027-01-02).

What the game does (2K clone 2026-12-30, src/tasks/gather/scene.py):

- each site holds up to nine ores or trees and grows one back a minute, also
  while the player is elsewhere;
- one press of 3 (ore) or 2 (tree) hits what stands in front of the character
  until it is gone; with nothing there it is one empty swing;
- a tree grows about 5 minutes; a small one gives 树枝 only;
- gathering costs nothing.

A player can have two of each site.  The second is found on the way, or by one
look around after the first round.

One round: walk to every place of the sites that is not plainly empty, press
until a press brings nothing, go on.  Then wait for the sites to fill up.
Only WASD, 2, 3 and the way in and out are ever pressed: nothing is built,
sold, upgraded, recruited or moved, and 变更领地 is never opened.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import NamedTuple

import cv2
from qfluentwidgets import FluentIcon

from src.tasks.BaseBD2Task import BaseBD2Task
from src.tasks.claim_page import ClaimPageMixin
from src.tasks.gather import scene
from src.utils import cartridge_collection as collection
from src.utils import player_fix
from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.utils.ocr_utils import normalize_ocr_text
from src.utils.stop_exc import reraise_if_stopping
from src.utils.territory_page import TITLE_ROI, TITLE_WORDS
from src.utils.wait_limits import LOADING_MAX_SECONDS

LABEL = "自动采集"
STOP_KEY = "停止方式"
STOP_NEVER, STOP_HOURS = "一直采", "采几小时"
STOP_CHOICES = (STOP_NEVER, STOP_HOURS)  # Leo 2026-12-30 「只採一輪不用 沒用」
STOP_ONCE = "只采一轮"  # on no page: one round for a test, in the game too
HOURS_KEY = "采几小时"
HOURS_DEFAULT, HOURS_LIMIT = 2, 24
MINE_KEY, CHOP_KEY = "采矿", "砍树"
GROW_KEY = "小树等长大再砍"
HOME_KEY = "停下后回主页"
NOTIFY_KEY = "停下来通知我"
SITE_NAMES = {scene.QUARRY: "采石场", scene.FOREST: "伐木场"}
SITE_KEYS = {scene.QUARRY: MINE_KEY, scene.FOREST: CHOP_KEY}

CARD_COLUMN = 3  # 生活游戏卡带: diner, square, fishing, territory
CARD_WORD = "TERRITORY"
SHELF_SCROLLS = 6
SHELF_SECONDS = 6.0
CARD_PRESS_SECONDS = 3.0

# Walking (39 steps on open grass): px a second, and what is lost at the start.
SPEED_X, LAG_X = 560.0, 0.07
SPEED_Y, LAG_Y = 320.0, 0.04
STEP_LONGEST = 1.2
NEAR_X, NEAR_Y = 28, 18  # this near is there
WALK_STEPS = 14
HELD_OFF = 50  # stopped by the ore itself this near the place: that is there too
STUCK_SHARE = 0.25  # a step that got less of its way than this ran into something
SETTLE_SECONDS = 0.25  # the character stops and the picture stands still
# A press only finds what is in front of the character (2K clone, 130 presses):
# an ore up to 160 px ahead, a tree (a thin trunk) up to 115, 70 to either side.
REACH = {scene.QUARRY: 155, scene.FOREST: 110}
REACH_ASIDE = 75
STAND_BESIDE = {scene.QUARRY: 90, scene.FOREST: 62}  # px left or right of it
STAND_UP = 20  # level with an ore the feet are this much higher on the screen
FACE_SECONDS = 0.05  # turns the character, moves it 15 px at most
UNDER_FEET = 30  # nothing stands where the character stands

PRESS_SECONDS = 0.08
GAIN_SECONDS = 5.8  # the longest seen, a full-grown tree, took 4.8 s
GAIN_LOOK = 0.2
GAIN_LINES_SECONDS = 0.35  # the lines slide in one after another: read again
GAIN_READS = 2
GAIN_COVERS = 4.0  # after they are counted: the lines may still lie over a place
GAIN_STAYS = 2.3  # after they are counted: a fading line read again is not new
VISITS = 2  # this many visits that brought nothing, and the place is left alone
VISITS_AT_MOST = 3  # a press may take the neighbour: what still stands is visited again
BLIND_WALKS = 2
STILL_SMALL = 3  # that many looks in a row: small, whatever a full tree before it made of it earlier
SURE_LOOKS = 4  # one look in so many called it bare or small: it is looked at again
PRESSES_AT_PLACE = 4  # places next to each other come within one reach
LEVEL_UP_WORDS = ("点击画面关闭", "touchtoclose", "taptoclose")
LEVEL_UP_ROI = (560, 560, 800, 500)
LEVEL_UP_POINT = (960, 540)
MENU_AWAY = (700, 700)  # beside the U menu: closes one page of it a click
VAIN_PLACES = 4  # so many filled places in a row that brought nothing: something is in the way
CLEARINGS = 2  # this often in one run it clears the way and starts the site again

# Nothing in sight: the land is looked over field by field, the nearest not seen
# yet first.  A board shows from 850 px to either side, 560 above and 400 below.
FIELD_X, FIELD_Y = 1200, 750
FIELD_NEAR = 0.4  # looked from this near its middle, a field is seen
FIELD_STEPS = 6  # to reach the next one; the edge of the land lies aslant
SEARCH_STEPS = 250  # about six minutes, enough for a land with twice the width and depth of
# Leo's (60 steps); it ends by itself once every field was looked at
# How far off a place on the map may be, px.  A step read off the ground is right
# within 6 (2K clone, 118 steps); a turned board far off was 100 px off, which
# pulled the character's place along until the measured steps counted for more.
DOUBT_STEP, DOUBT_BLIND = 6, 0.3  # a step; without a picture that tells, each px walked
DOUBT_BOARD, DOUBT_FAR = 8, 0.1  # a board; each px it is away
DOUBT_MOST = 4  # further off than this many times the doubt: the board is right
# Nine places, one a minute, counted from the round's start: a site begins to
# grow back with its first ore or tree gone.  The 1-hour run (2K 12-30) waited 9
# minutes after each round's end and made 6 rounds of 12 minutes.
REFILL_SECONDS = 10 * 60
REFILL_LEAST = 60


MOST_OF_A_KIND = 2  # the game's build list: 采石场 1/2, 伐木场 1/2


class Step(NamedTuple):
    key: str
    seconds: float


class Slot(NamedTuple):
    """One site on the map: the first or the second of its kind."""

    site: str
    number: int


def stop_mode(value) -> str:
    return value if value in (*STOP_CHOICES, STOP_ONCE) else STOP_NEVER


def gather_hours(value) -> int:
    try:
        return max(1, min(HOURS_LIMIT, int(value)))
    except (TypeError, ValueError):
        return HOURS_DEFAULT


def items_text(gathered) -> str:
    """「铁矿石 42、树枝 68」: words, for the 桌面分身 hands them on as words."""
    return "、".join(f"{name} {count}" for name, count in gathered.items())


def read_items(text) -> dict[str, int]:
    """:func:`items_text` back to numbers."""
    return {name: int(count) for name, count in re.findall(r"([^\s、]+) (\d+)", str(text or ""))}


def steps_for(dx: float, dy: float) -> list[Step]:
    """The keys that walk ``dx``, ``dy`` ground pixels, each for its time."""
    steps = []
    if abs(dx) > NEAR_X:
        steps.append(Step("d" if dx > 0 else "a", min(STEP_LONGEST, LAG_X + abs(dx) / SPEED_X)))
    if abs(dy) > NEAR_Y:
        steps.append(Step("s" if dy > 0 else "w", min(STEP_LONGEST, LAG_Y + abs(dy) / SPEED_Y)))
    return steps


def walked(steps) -> tuple[float, float]:
    """Where those keys lead when nothing is in the way."""
    way = {"a": (-1, 0), "d": (1, 0), "w": (0, -1), "s": (0, 1)}
    x = y = 0.0
    for key, seconds in steps:
        sx, sy = way[key]
        x += sx * max(0.0, seconds - LAG_X) * SPEED_X
        y += sy * max(0.0, seconds - LAG_Y) * SPEED_Y
    return x, y


def steady_lines(reads) -> Counter:
    """One press's lines out of several readings: for each thing the amount read
    most often, the later one when even (a line sliding in read ×3 for ×1)."""
    seen: dict[str, list] = {}
    for read in reads:
        by_name: dict[str, list] = {}
        for (name, number), times in sorted(read.items()):
            by_name.setdefault(name, []).append((number, times))
        for name, amounts in by_name.items():
            seen.setdefault(name, []).append(tuple(amounts))
    lines = Counter()
    for name, options in seen.items():
        latest_first = options[::-1]
        for number, times in max(latest_first, key=latest_first.count):
            lines[(name, number)] = times
    return lines


class GatherTask(ClaimPageMixin, BaseBD2Task):
    recover_home_on_failure = False
    start_from_home = False  # it goes on from where it stands in the 领地
    goes_on_after_login = True  # it walks in from 主页 too
    _looked_around = False  # for a second site: once for as long as the tool is open

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "自动采集"  # LABEL
        self.description = "进领地，把采石场和伐木场采光，等长回来再采。"
        self.icon = FluentIcon.GAME
        self.group_name = "小游戏"
        self.group_icon = FluentIcon.GAME
        self.visible = False  # run from its own page
        self._init_vision_state()
        self.default_config.update(self._claim_default_config())
        self.default_config.update(
            {
                STOP_KEY: STOP_NEVER,
                HOURS_KEY: HOURS_DEFAULT,
                MINE_KEY: True,
                CHOP_KEY: True,
                GROW_KEY: True,
                HOME_KEY: True,
                NOTIFY_KEY: False,
            }
        )
        self.config_description.update(
            {
                STOP_KEY: "一直采＝采到你按停止；采几小时＝时间到就停。",
                HOURS_KEY: "选「采几小时」时采多久。",
                MINE_KEY: "去采石场采矿。",
                CHOP_KEY: "去伐木场砍树。",
                GROW_KEY: "小树只给树枝，留到下一轮长大再砍，才拿得到坚硬木材。",
                HOME_KEY: "停下后从领地回主页。",
                NOTIFY_KEY: "自己停下来时（时间到、卡住）发一个通知。",
            }
        )
        self.config_type.update(
            {
                STOP_KEY: {"type": "drop_down", "options": list(STOP_CHOICES)},
                HOURS_KEY: {"min": 1, "max": HOURS_LIMIT, "step": 1},
            }
        )
        self._reset()

    def _reset(self) -> None:
        self.gathered = Counter()
        self._counted, self._counted_at = Counter(), float("-inf")
        self.done = 0  # ores and trees
        self.rounds = 0
        self._began = monotonic()
        self._why = ""
        self._blocked = False  # nothing walks or nothing comes: the run ends as failed
        self._clearings = 0
        self._been: set[Slot] = set()  # sites gathered this round
        self._growing: set[int] = set()  # places of trees left to grow
        self._vain = 0  # filled places of this round that brought nothing
        self._lose_place()

    def _lose_place(self) -> None:
        """Entering anew: the map begins at the character's feet."""
        self._at = (0.0, 0.0)
        self._boards: dict[Slot, tuple[float, float]] = {}
        self._signs: dict[int, Counter] = defaultdict(Counter)  # what the looks said of each place
        self._hit_at = None  # (place aimed at, others that stood) until it shows which was taken
        self._others: set[int] = set()
        self._unsure: set[int] = set()  # brought something, does not look bare: once more
        self._again = False  # on the second way to those one look had left out
        self._taken: set[int] = set()  # places of this site that brought something
        self._boards_doubt: dict[Slot, float] = {}  # px its place may be off
        self._doubt = 0.0  # px the character's place may be off
        self._turned: dict[Slot, bool] = {}  # the mirror picture of itself
        self._reckoned = 0.0  # walked without a picture or a board to tell how far
        self._before = None  # the picture before the steps, and where they should lead
        self._guess = (0.0, 0.0)
        self._looks: list[tuple[float, float]] = []  # where it has looked from
        self._no_way: set[tuple[int, int]] = set()  # fields it cannot get to

    # ---- the run ------------------------------------------------------

    def run(self):
        self._reset()
        self.info_set("采到", 0)
        self.info_set("这次采到", "")
        if not self._sites():
            return self._stop(self._nothing_ticked())
        self._over()
        if not self.enter():
            return self._stop(self._why)
        known: set[str] = set()  # found at least once
        missing: set[str] = set()  # never found: not looked for again
        lost_at = 0  # what it had when it last lost its way: once for each gain
        while True:
            sites = [site for site in self._sites() if site not in missing]
            if not sites:
                ticked = self._sites()
                return self._stop(self._no_site(ticked) if ticked else self._nothing_ticked())
            self.rounds += 1
            round_at = monotonic()
            self.info_set("第几轮", self.rounds)
            self.info.pop("下一轮", None)
            before, self._vain = self.done, 0
            self._been.clear()
            self._look()
            found = [site for site in sorted(sites, key=self._how_far) if not self._blocked and self.gather_kind(site)]
            # Not found at first, seen on the way since.
            found += [site for site in sites if site not in found and self._slots(site) and not self._blocked and self.gather_kind(site)]
            if found and not self._blocked:
                self._second_sites(found)
            if not self._blocked and self.done == before and self._vain >= VAIN_PLACES and not self._over():
                self._blocked = True
                self._why = player_fix.text("看起来有矿和树，走过去按了却一个都没采到", "看看游戏里是不是有窗口挡着，或角色能不能动，再开始")
                self._save_flow_diagnostic("gather_nothing_came")
            if self._blocked:
                return self._stop(self._why)
            if not found:
                if known.intersection(sites) and self.done > lost_at:
                    # It was there: begin again where the 领地 is entered.
                    lost_at = self.done
                    self.log_info(f"{LABEL}：走丢了，回主页重新进领地。")
                    if self._enter_anew():
                        continue
                    return self._stop(self._why)
                return self._stop(self._no_site(sites))
            known.update(found)
            for site in sites:
                if site not in known and not self._over():
                    missing.add(site)
                    player_fix.say(self, f"在领地里没找到{SITE_NAMES[site]}", f"还没盖就先在游戏里盖好；不想采就把「{SITE_KEYS[site]}」的勾拿掉")
            if self._mode() == STOP_ONCE or self._over():
                break
            if not self._wait_for_refill(round_at):
                break
            if not self.in_territory(self.capture_frame()) and not self.enter():
                return self._stop(self._why)
        self.info_set("状态", self._summary("采完了"))
        self.log_completion(self._summary("采完了"))
        self._leave()
        self._tell()
        return True

    @staticmethod
    def _no_site(sites) -> str:
        names = "和".join(SITE_NAMES[site] for site in sites)
        return player_fix.text(f"在领地里走了一圈都没看到{names}", f"请先在游戏里盖好{names}再开始")

    # The settings are read as it goes: a change on the page counts at once
    # (Leo 2026-12-23 「能不能直接生效」, on the fishing page).
    def _sites(self) -> list[str]:
        return [site for site in scene.SITES if self.config.get(SITE_KEYS[site], True)]

    @staticmethod
    def _nothing_ticked() -> str:
        return player_fix.text("采矿和砍树都没有勾", "请在自动采集页至少勾一个")

    def _mode(self) -> str:
        return stop_mode(self.config.get(STOP_KEY))

    def _over(self) -> bool:
        """The hours the player chose are up."""
        if self._mode() != STOP_HOURS:
            self.info.pop("到几点", None)
            return False
        left = self._began + gather_hours(self.config.get(HOURS_KEY)) * 3600 - monotonic()
        clock = self._clock(left)
        if self.info.get("到几点") != clock:
            self.info_set("到几点", clock)
        return left <= 0

    @staticmethod
    def _clock(seconds: float) -> str:
        return (datetime.now() + timedelta(seconds=max(0.0, seconds))).strftime("%H:%M")

    def _summary(self, start: str) -> str:
        items = items_text(self.gathered)
        return f"{LABEL}：{start}，{self.rounds} 轮共采 {self.done} 个" + (f"（{items}）" if items else "")

    def _stop(self, why: str) -> bool:
        self._why = why  # failure_reason reads it
        message = self._summary(f"{why.rstrip('。')}，停在这里")
        self.info_set("状态", message)
        self.log_warning(message)
        self._save_flow_diagnostic("gather_stopped")
        self._leave()
        self._tell()
        return False

    def _tell(self) -> None:
        if self.config.get(NOTIFY_KEY, False):
            self.notification(str(self.info.get("状态") or LABEL), title=LABEL, tray=True)

    def _leave(self) -> None:
        if self.config.get(HOME_KEY, True):
            from src.tasks.recovery import recover_to_home

            self.info_set("当前阶段", "回主页")
            if not recover_to_home(self):
                self.log_warning(f"{LABEL}：没能回到主页，停在现在的画面。")

    def _wait_for_refill(self, round_at: float) -> bool:
        """Stand still until the places are full again; False: it is to stop."""
        wait = max(REFILL_LEAST, round_at + REFILL_SECONDS - monotonic())
        next_at = monotonic() + wait  # 自己等：九个位置一分钟长一个，等满再采
        self.info_set("当前阶段", "等矿和树长回来")
        self.info_set("下一轮", self._clock(wait))
        self.log_info(f"{LABEL}：第 {self.rounds} 轮采完，{self._clock(wait)} 采下一轮。")
        while True:
            if self._over() or self._mode() == STOP_ONCE:
                return False
            if monotonic() >= next_at:
                return True
            self.sleep(1.0)

    # ---- the way in ---------------------------------------------------

    def _words(self, frame, roi, name: str) -> str:
        try:
            boxes = self._reference_boxes(frame, roi, name)
        except Exception as exc:
            reraise_if_stopping()
            self.info_set("OCR 错误", str(exc))
            return ""
        return normalize_ocr_text(self._boxes_text(boxes))

    def in_territory(self, frame) -> bool:
        words = self._words(frame, TITLE_ROI, "领地标题")
        return any(word in words for word in TITLE_WORDS)

    def _until(self, check, seconds: float, step: float = 0.25):
        end_at = monotonic() + seconds  # 自己等：每个调用处给自己的秒数，至少看一次
        while True:
            seen = check()
            if seen or monotonic() >= end_at:
                return seen
            self.sleep(step)

    def enter(self) -> bool:
        """The 领地, from wherever the game is."""
        self.info_set("当前阶段", "进领地")
        if self.in_territory(self.capture_frame()):
            return True
        self._lose_place()
        from src.tasks.recovery import recover_to_home

        if not recover_to_home(self):
            self._why = "回不到主页，进不了领地"
            return False

        def shelf() -> bool:
            words = self._words(self.capture_frame(), collection.COLLECTION_TITLE_ROI, "游戏卡珍藏集")
            return any(word in words for word in collection.COLLECTION_TITLE_PATTERNS)

        self._click_reference(*collection.HOME_CARTRIDGE_MACHINE_POINT)  # 不用确认：下一行看珍藏集开了没有，没开就按 P
        if not self._until(shelf, SHELF_SECONDS):
            self.log_info(f"{LABEL}：点了主页卡带机没看到游戏卡珍藏集，改按快捷键 P。")
            if not self.tap_key(collection.COLLECTION_KEY) or not self._until(shelf, SHELF_SECONDS):
                self._why = "点了主页卡带机也按了 P，没看到游戏卡珍藏集"
                return False
        point = self._card_point()
        if point is None:
            self._why = "游戏卡珍藏集里没找到「生活游戏卡带」那一排的领地卡带"
            return False
        self._click_reference(*point)  # 不用确认：下面还停在珍藏集就再点一次，再等领地标题
        if not self._until(lambda: not shelf(), CARD_PRESS_SECONDS):
            self.log_info(f"{LABEL}：点了领地卡带还停在游戏卡珍藏集，再点一次。")
            self._click_reference(*point)  # 不用确认：下面等领地标题
        if not self._until(lambda: self.in_territory(self.capture_frame()), LOADING_MAX_SECONDS):
            self._why = "点了领地卡带，没进到领地"
            return False
        self.sleep(1.0)  # the buttons slide in
        return True

    def _enter_anew(self) -> bool:
        from src.tasks.recovery import recover_to_home

        self._lose_place()
        if not recover_to_home(self):
            self._why = "回不到主页，进不了领地"
            return False
        return self.enter()

    def _card_point(self) -> tuple[int, int] | None:
        """The FANTASIA TERRITORY card on the shelf's last row."""
        for turn in range(SHELF_SCROLLS + 1):
            if turn:
                self.scroll_client(collection.COLLECTION_SCROLL_POINT, -collection.COLLECTION_SCROLL_NOTCHES, after_sleep=0.6)
            first = self._life_row()
            if first is None:
                continue
            self.sleep(0.3)
            second = self._life_row()
            if second is None or not collection.headers_agree(first[0], second[0]):
                continue
            header, boxes = second
            point = collection.row_card_point(header, CARD_COLUMN)
            if point is None:
                continue
            for box in boxes:
                y = box.y + box.height / 2
                if CARD_WORD in str(box.name).upper() and header.middle + 40 <= y <= header.middle + 260:
                    return round(box.x + box.width / 2), point[1]
            return point
        return None

    def _life_row(self):
        boxes = self._reference_boxes(self.capture_frame(), (0, 0, 1920, 1080), "游戏卡珍藏集")
        header = collection.find_row_header(boxes, collection.LIFE_ROW_PATTERNS, (1920, 1080))
        return None if header is None else (header, boxes)

    # ---- where the character is ---------------------------------------

    def _picture(self):
        frame = self.capture_frame()
        if frame.shape[1] != 1920 or frame.shape[0] != 1080:
            frame = cv2.resize(frame, (1920, 1080), interpolation=cv2.INTER_AREA)
        return frame

    def _look(self):
        """One 1920x1080 picture, and the place put right by the boards in it."""
        frame = self._picture()
        told = self._step_made(scene.step_picture(frame))
        boards = [board for site in scene.SITES for board in scene.find_boards(frame, site)]
        seen = self._place_by(boards)
        for board in boards:
            if board in seen.values():
                continue
            slot = self._new_slot(board)
            if slot is not None:
                seen[slot] = board
                self._measure(slot, board)
                which = "第二座" if slot.number else ""
                turned = "，翻转过的" if board.mirrored else ""
                self.log_info(f"{LABEL}：看到{which}{SITE_NAMES[slot.site]}的告示牌（相似 {board.score:.2f}{turned}）。")
        self._told = told or bool(seen)
        self._looks.append(self._at)
        return frame, seen

    def _step_made(self, now) -> bool:
        """How far the last steps really led, by the ground in the two pictures."""
        way = None
        if self._guess != (0.0, 0.0):
            way = None if self._before is None else scene.moved(self._before, now, self._guess)
            if way is None:
                self._reckoned += scene.distance(*self._guess)
                self._doubt += scene.distance(*self._guess) * DOUBT_BLIND
            else:
                self._doubt += DOUBT_STEP
                self._at = (self._at[0] - self._guess[0] + way[0], self._at[1] - self._guess[1] + way[1])
        self._before, self._guess = now, (0.0, 0.0)
        return way is not None

    def _same_kind(self, slot: Slot, board) -> bool:
        return slot.site == board.site and self._turned[slot] == board.mirrored

    def _off(self, slot: Slot, board) -> float:
        """How far the board stands from where the map has that site."""
        x, y = self._boards[slot]
        return scene.distance(self._at[0] + board.x - x, self._at[1] + board.y - y)

    def _place_by(self, boards) -> dict[Slot, scene.Board]:
        """Which sites of the map these boards are; the nearest one says where
        the character is: the picture is squeezed far away."""
        pairs = [(slot, board) for slot in self._boards for board in boards if self._same_kind(slot, board)]
        if not pairs:
            return {}
        sure = [pair for pair in pairs if self._off(*pair) <= scene.APART]
        if sure:
            anchor, board = min(sure, key=lambda pair: scene.distance(pair[1].x, pair[1].y))
        else:
            # Walked by reckoning until nothing fits: the likeliest, unless no
            # step missed on the way explains it.
            anchor, board = min(pairs, key=lambda pair: self._off(*pair))
            if not self._full(anchor.site) and self._off(anchor, board) > self._reckoned + scene.APART:
                return {}
        doubt = self._board_doubt(board) + self._boards_doubt[anchor]
        if not sure or doubt < self._doubt or self._off(anchor, board) > DOUBT_MOST * (doubt + self._doubt):
            home = self._boards[anchor]
            self._at, self._doubt = (home[0] - board.x, home[1] - board.y), doubt
        self._reckoned = 0.0
        seen = {anchor: board}
        self._measure(anchor, board)
        for other in boards:
            slots = [slot for slot in self._boards if self._same_kind(slot, other) and slot not in seen]
            slot = min(slots, key=lambda item: self._off(item, other), default=None)
            if other is not board and slot is not None and self._off(slot, other) <= scene.APART:
                seen[slot] = other
                self._measure(slot, other)
        return seen

    @staticmethod
    def _board_doubt(board) -> float:
        return DOUBT_BOARD + DOUBT_FAR * scene.distance(board.x, board.y)

    def _measure(self, slot: Slot, board) -> None:
        """Put a site on the map, again when its place is surer now."""
        doubt = self._board_doubt(board) + self._doubt
        if slot not in self._boards or doubt < self._boards_doubt[slot]:
            self._boards[slot] = (self._at[0] + board.x, self._at[1] + board.y)
            self._boards_doubt[slot], self._turned[slot] = doubt, board.mirrored

    def _slots(self, site: str) -> list[Slot]:
        return [slot for slot in self._boards if slot.site == site]

    def _full(self, site: str) -> bool:
        return len(self._slots(site)) >= MOST_OF_A_KIND

    def _new_slot(self, board) -> Slot | None:
        """A site not on the map yet; None when both of the kind are."""
        if self._full(board.site):
            return None
        if any(self._off(slot, board) <= scene.APART for slot in self._boards if self._same_kind(slot, board)):
            return None
        taken = {slot.number for slot in self._slots(board.site)}
        return Slot(board.site, min(set(range(MOST_OF_A_KIND)) - taken))

    def _how_far(self, site: str) -> float:
        """To the nearest of that kind on the map."""
        return min((scene.distance(*self._board(slot)[1:3]) for slot in self._slots(site)), default=float("inf"))

    def _forget(self, slot: Slot) -> None:
        for known in (self._boards, self._boards_doubt, self._turned):
            known.pop(slot, None)

    def _board(self, slot: Slot) -> scene.Board | None:
        """The site's board from where the character stands, seen or not."""
        if slot not in self._boards:
            return None
        x, y = self._boards[slot][0] - self._at[0], self._boards[slot][1] - self._at[1]
        sx, sy = scene.screen(x, y)
        return scene.Board(slot.site, x, y, (round(sx), round(sy)), 1.0, self._turned[slot])

    def _walk(self, steps) -> bool:
        """The keys, and the place moved on by what they should have done."""
        if not steps:
            return True
        if not self.hold_keys(steps, after_sleep=SETTLE_SECONDS):
            self._why = "游戏窗口不在最前面，走不了"
            return False
        dx, dy = walked(steps)
        self._at = (self._at[0] + dx, self._at[1] + dy)
        self._guess = (self._guess[0] + dx, self._guess[1] + dy)
        return True

    def _find_site(self, site: str) -> bool:
        """One of that kind is on the map, if need be after a walk around."""
        self._look()
        if self._slots(site) or self._search(site, lambda _seen: bool(self._slots(site))):
            return True
        self.log_warning(f"{LABEL}：走了一圈都没看到{SITE_NAMES[site]}。")
        self._save_flow_diagnostic("gather_site_not_found")
        return False

    def _search(self, site: str, found) -> bool:
        """Over the part of the land not looked at yet, until ``found`` likes
        what it sees; False when all of it was seen."""
        self.info_set("当前阶段", f"找{SITE_NAMES[site]}")
        steps, middle, again = 0, self._at, False
        while steps < SEARCH_STEPS and not self._over():
            field = self._next_field(middle)
            if field is None:
                if again or not self._no_way or self._slots(site):
                    break
                # Nothing of the kind yet: once more to those with something in
                # the way, from where it stands now.
                self._no_way, again = set(), True
                continue
            slow = 0
            for _step in range(FIELD_STEPS):
                dx, dy = field[0] * FIELD_X - self._at[0], field[1] * FIELD_Y - self._at[1]
                way = steps_for(dx, dy)
                if not way:
                    break
                if not self._walk(way):
                    return False
                steps += 1
                _frame, seen = self._look()
                if found(seen):
                    return True
                if self._field_seen(field):
                    break
                left = scene.distance(field[0] * FIELD_X - self._at[0], field[1] * FIELD_Y - self._at[1])
                if self._told and left > scene.distance(dx, dy) - STUCK_SHARE * scene.distance(*walked(way)):
                    slow += 1
                    if not (self._close_level_up() or self._close_menu()) and slow > 1:
                        break
            if not self._field_seen(field):
                self._no_way.add(field)
        return False

    def _field_seen(self, field: tuple[int, int]) -> bool:
        return any(
            abs(field[0] * FIELD_X - x) <= FIELD_X * FIELD_NEAR and abs(field[1] * FIELD_Y - y) <= FIELD_Y * FIELD_NEAR
            for x, y in self._looks
        )

    def _next_field(self, middle) -> tuple[int, int] | None:
        """One not seen yet beside one it has been to, in rings around where the
        search began; None: all seen."""
        been = {(round(x / FIELD_X), round(y / FIELD_Y)) for x, y in self._looks}
        beside = {(i + di, j + dj) for i, j in been for di, dj in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))}
        open_ones = [field for field in beside - self._no_way if not self._field_seen(field)]

        def order(field):
            x, y = field[0] * FIELD_X, field[1] * FIELD_Y
            ring = round(scene.distance(x - middle[0], y - middle[1]) / FIELD_X)
            return ring, scene.distance(x - self._at[0], y - self._at[1]), field

        return min(open_ones, key=order, default=None)

    def _second_sites(self, sites) -> None:
        """Look once at the rest of the land for the second one of each kind,
        and gather each that was seen too late for its turn."""
        alone = [site for site in sites if not self._full(site)]
        if alone and not self._looked_around and not self._over():
            self._search(alone[0], lambda _seen: all(self._full(site) for site in sites))
            self._looked_around = not self._over()
        for site in sites:
            if not self._blocked and self._slots(site):
                self.gather_kind(site)

    def _go_to(self, x: float, y: float, until_seen: Slot | None = None) -> bool:
        """Walk to a place of the map, or until that site's board is in the
        picture; False when something stays in the way."""
        blocked = 0
        for _step in range(WALK_STEPS):
            dx, dy = x - self._at[0], y - self._at[1]
            steps = steps_for(dx, dy)
            if not steps:
                return True
            before = self._at
            if not self._walk(steps):
                return False
            _frame, seen = self._look()
            if until_seen in seen:
                return True
            want = walked(steps)
            if not self._told:
                continue  # nothing tells how far it came: on by reckoning
            moved = ((self._at[0] - before[0]) * want[0] + (self._at[1] - before[1]) * want[1]) / max(1.0, want[0] ** 2 + want[1] ** 2)
            if moved >= STUCK_SHARE:
                continue
            if self._close_level_up() or self._close_menu():
                self._look()
                continue
            if scene.distance(x - self._at[0], y - self._at[1]) <= HELD_OFF:
                return True
            blocked += 1
            if blocked > 3:
                break
            # Around it: across the way it went, the other side each time.
            across = "ws" if abs(want[0]) >= abs(want[1]) else "ad"
            if not self._walk([Step(across[blocked % 2], 0.35 + 0.15 * blocked)]):
                return False
            self._look()
        return scene.distance(x - self._at[0], y - self._at[1]) <= HELD_OFF

    # ---- gathering ----------------------------------------------------

    def gather_kind(self, site: str) -> bool:
        """Every 采石场 or 伐木场 on the map, the nearest first; False when none
        is there."""
        if not self._find_site(site):  # 有备案：里面走了一整圈，每一段都看过
            return False
        found = False
        while not self._blocked and not self._over():
            todo = [slot for slot in self._slots(site) if slot not in self._been]
            if not todo:
                break
            slot = min(todo, key=lambda item: scene.distance(*self._board(item)[1:3]))
            self._been.add(slot)
            found = self.gather_site(slot) or found
        return found or self._over()

    def _there(self, slot: Slot) -> bool:
        """The site's board shows, if need be after a walk around.  One that is
        nowhere is taken off the map: it was the other one, or it was moved."""
        if slot in self._look()[1]:
            return True
        self._looks, self._no_way = [self._at], set()
        if self._search(slot.site, lambda seen: slot in seen):
            return True
        if not self._over():
            self._forget(slot)
            self.log_info(f"{LABEL}：走到了却没看到{SITE_NAMES[slot.site]}的告示牌，下一轮再找。")
        return False

    def gather_site(self, slot: Slot) -> bool:
        """Every ore or tree of one site; False when the site is not there."""
        site = slot.site
        self.info_set("当前阶段", "采矿" if site == scene.QUARRY else "砍树")
        self._close_menu()
        left = set(range(len(scene.PLACES[site])))
        visits = Counter()  # those that brought nothing
        chosen = Counter()
        before = self.done
        blind, there, self._again = 0, False, False
        self._signs.clear()
        self._taken.clear()
        self._unsure.clear()
        self._hit_at = None
        vain = still = 0  # places in a row that brought nothing; without one step
        while not self._over():
            frame, seen = self._look()
            board = seen.get(slot) or self._board(slot)
            bare = self._read_places(slot, frame, seen, range(len(scene.PLACES[site])))[0]
            left -= bare - self._still_standing(site) if self._again else bare
            if not left:
                left = set() if self._again else {n for n in self._still_standing(site) if visits[n] < VISITS}
                self._again = True
                if not left:
                    break
                self.log_info(f"{LABEL}：{SITE_NAMES[site]}还有 {len(left)} 个位置没看准，再去看一次。")
            place = min(left, key=lambda n: (visits[n], scene.distance(*self._stand(site, n, board))))
            if slot not in seen and blind >= BLIND_WALKS and not there:
                if not self.in_territory(self.capture_frame()):
                    there, vain = True, VAIN_PLACES  # another page lies over it: put it away below
                    continue
                there = self._there(slot)
                if not there:
                    return self.done > before
                continue
            if slot not in seen and blind < BLIND_WALKS:
                # Reckoned from far away: come nearer first, then choose again.
                blind += 1
                dx, dy = self._stand(site, place, board)
                self._go_to(self._at[0] + dx, self._at[1] + dy, until_seen=slot)
                continue
            visits[place] += 1
            chosen[place] += 1
            if visits[place] >= VISITS or chosen[place] >= VISITS_AT_MOST or place in self._unsure:
                left.discard(place)
            dx, dy = self._stand(site, place, board, again=chosen[place] > 1)
            if vain >= VAIN_PLACES:
                vain_still, vain, still = still, 0, 0
                why, self._why = self._why, ""
                if self._clear_way():
                    left, blind = set(range(len(scene.PLACES[site]))), 0
                    visits.clear()
                    chosen.clear()
                    if slot not in self._boards:  # entered anew: the map is empty
                        if not self._find_site(site):  # 有备案：里面走了一整圈
                            return False
                        slot = self._slots(site)[0]
                    continue
                if len(self._slots(site)) > 1 and self.done == before and not self._why:
                    self._forget(slot)
                    self.log_info(f"{LABEL}：这一座{SITE_NAMES[site]}一个都没采到，先采别的。")
                    return False
                self._blocked = bool(self._why)  # it left the 领地 and could not go back
                if vain_still >= VAIN_PLACES and not self._blocked:
                    self._blocked = True
                    self._why = why or player_fix.text("角色走不动", "看看游戏里是不是开着选单或别的窗口，关掉再开始")
                    self._save_flow_diagnostic("gather_cannot_walk")
                if self._blocked:
                    return False
            from_here = self._at
            if not self._go_to(self._at[0] + dx, self._at[1] + dy):
                vain += 1
                self._vain += 1
                gone = scene.distance(self._at[0] - from_here[0], self._at[1] - from_here[1])
                still = still + 1 if gone < NEAR_X else 0
                self.log_info(f"{LABEL}：{SITE_NAMES[site]}第 {place + 1} 个位置走不过去，先采别的。")
                continue
            still = 0
            tried = set()
            self._growing.clear()
            before_visit = self.done
            for _press in range(PRESSES_AT_PLACE):
                near = self._in_reach(slot, place, tried, left)
                if near is None or self._over():
                    break
                tried.add(near[0])
                if not self._face(site, *near[1:]):
                    return True
                count = self.done
                if not self._hit(site):
                    visits[near[0]] += 1
                elif self.done > count:  # not a window put away, the press lost to it
                    self._hit_at = (near[0], self._others)
            if self.done > before_visit:
                visits[place] -= 1
                vain = 0
            elif tried:
                vain += 1
                self._vain += 1
            left -= self._growing
        self.log_info(f"{LABEL}：{SITE_NAMES[site]}采了 {self.done - before} 个。")
        return True

    def _read_places(self, slot: Slot, frame, seen, places, near=()) -> tuple[set[int], set[int]]:
        """Which of the places are bare, and where a tree still grows: read when
        the board shows, otherwise what most of the earlier looks said (a place
        that is only reckoned may be looked for a little beside it).  How big a
        tree is takes 0.04 s to tell: a few times each, and for those ``near``."""
        if slot not in seen:
            signs = self._signs
            return (
                {n for n in places if signs[n]["bare"] * 2 > signs[n]["looks"]},
                {n for n in places if signs[n]["growing"] * 2 > signs[n]["sized"]},
            )
        board, bare, growing = seen[slot], set(), set()
        lines = monotonic() - self._counted_at < GAIN_COVERS
        grow = self.config.get(GROW_KEY, True)
        for place in places:
            if not scene.in_sight(board, place) or lines and scene.under_gain_lines(board, place):
                continue
            signs = self._signs[place]
            signs["looks"] += 1
            if scene.surely_empty(frame, board, place):
                bare.add(place)
                signs["bare"] += 1
            elif grow and slot.site == scene.FOREST and (place in near or signs["sized"] < SURE_LOOKS):
                signs["sized"] += 1
                if scene.still_growing(frame, board, place):
                    growing.add(place)
                    signs["growing"] += 1
                    signs["growing_now"] += 1
                else:
                    signs["growing_now"] = 0
        self._which_was_taken(slot.site, bare)
        return bare, growing

    def _which_was_taken(self, site: str, bare: set[int]) -> None:
        """A press may take the neighbour of the place it was aimed at: the one
        that is bare now (2K clone: two ores in front were left standing)."""
        if self._hit_at is None:
            return
        (place, others), self._hit_at = self._hit_at, None
        spots = scene.PLACES[site]
        gone = sorted(others & bare, key=lambda n: scene.distance(spots[n][0] - spots[place][0], spots[n][1] - spots[place][1]))
        if place in bare:
            self._taken.add(place)
        elif gone:
            self._taken.add(gone[0])
        else:
            self._unsure.add(place)

    def _still_standing(self, site: str) -> set[int]:
        """Places left out after one look that most other looks speak against:
        smoke drifts over an ore, and it looks bare for a second."""
        standing, most = set(), 2 if site == scene.QUARRY else SURE_LOOKS  # trees hide bare places behind them
        for place in set(range(len(scene.PLACES[site]))) - self._taken:
            signs = self._signs[place]
            if SURE_LOOKS <= signs["looks"] >= signs["bare"] * most and signs["sized"] >= signs["growing"] * 2 and signs["growing_now"] < STILL_SMALL:
                standing.add(place)
        return standing

    def _in_reach(self, slot: Slot, first: int, tried, left) -> tuple[int, float, float] | None:
        """The next place to press at from here, ``first`` before the others:
        (place, way to it).  None: nothing more stands near enough.
        A place seen bare earlier in the round is not in ``left``: the character
        or the pet may stand before it now.  Trees still small go into
        ``_growing``: they are left for the next round."""
        site = slot.site
        frame, seen = self._look()
        board = seen.get(slot) or self._board(slot)
        ways = {}
        for place, (x, y) in enumerate(scene.places(board)):
            dx, dy = board.x + x, board.y + y - STAND_UP
            ahead, aside = sorted((abs(dx), abs(dy) / scene.DEPTH), reverse=True)
            if place != first and place not in left:
                continue
            if place in tried or not UNDER_FEET < ahead <= REACH[site] or aside > REACH_ASIDE:
                continue
            ways[place] = (place != first, ahead + aside, place, dx, dy)
        bare, growing = self._read_places(slot, frame, seen, range(len(scene.PLACES[site])), near=ways)
        growing &= set(ways)
        if self._again:
            standing = self._still_standing(site)
            bare, growing = bare - standing, growing - standing
        self._growing |= growing - bare
        near = [way for place, way in ways.items() if place not in bare | growing]
        if not near:
            return None
        _order, _far, place, dx, dy = min(near)
        self._others = set(range(len(scene.PLACES[site]))) - bare - self._taken - {place}
        return place, dx, dy

    def _face(self, site: str, dx: float, dy: float) -> bool:
        """Turn to what stands ``dx``, ``dy`` away, and step up to it when it is
        far: a press only hits what is in front."""
        if abs(dx) >= abs(dy) / scene.DEPTH:
            key, far, speed = "d" if dx > 0 else "a", abs(dx) - STAND_BESIDE[site], SPEED_X
        else:
            key, far, speed = "s" if dy > 0 else "w", abs(dy) - STAND_BESIDE[site] * scene.DEPTH, SPEED_Y
        return self._walk([Step(key, FACE_SECONDS + max(0.0, far) / speed)])

    def _stand(self, site: str, place: int, board, again: bool = False) -> tuple[float, float]:
        """The way to the nearer side of that place, clear of the others;
        ``again``: to its other side, the first brought nothing."""
        places = scene.places(board)
        x, y = places[place]
        y -= STAND_UP
        beside = STAND_BESIDE[site]
        sides = [(x - beside, y), (x + beside, y)]
        clear = [
            side
            for side in sides
            if all(scene.distance(side[0] - other[0], side[1] - other[1]) >= 60 for n, other in enumerate(places) if n != place)
        ]
        ways = [(board.x + side[0], board.y + side[1]) for side in clear or sides]
        return (max if again else min)(ways, key=lambda way: scene.distance(*way))

    def _gain_lines(self) -> Counter:
        boxes = self._reference_boxes(self.capture_frame(), scene.GAINS_ROI, "采到的东西")
        return Counter(line for line in (scene.gain(box.name) for box in boxes) if line)

    def _still_shown(self) -> Counter:
        """The lines counted a moment ago, also when this picture misses one."""
        return self._counted if monotonic() - self._counted_at < GAIN_STAYS else Counter()

    def _not_counted(self, lines: Counter) -> Counter:
        """Without the names counted a moment ago: a fading line can read as
        another amount."""
        names = {name for name, _number in self._still_shown()}
        return Counter({line: times for line, times in lines.items() if line[0] not in names})

    def _hit(self, site: str) -> bool:
        """Press the tool once and wait for what it brings."""
        shown = self._gain_lines() | self._still_shown()
        if not self._press(scene.KEYS[site]):
            return False
        end_at = monotonic() + GAIN_SECONDS  # 自己等：敲到消失最久看过 4.8 秒，之后左边出现采到的东西
        while True:
            self.sleep(GAIN_LOOK)
            lines = self._gain_lines()
            new = self._not_counted(lines - shown)
            if new:
                reads = [new]
                for _read in range(GAIN_READS):  # the lines that were still coming in
                    self.sleep(GAIN_LINES_SECONDS)
                    reads.append(self._not_counted(self._gain_lines() - shown))
                new = steady_lines(reads)
                self._counted, self._counted_at = lines | new, monotonic()
                self._count(new)
                return True
            shown = lines | self._still_shown()
            if monotonic() >= end_at:
                break
        if self._close_level_up() or self._close_menu():
            # The keys were taken by the window: the press before may be lost.
            return True
        return False

    def _press(self, key: str) -> bool:
        if self._send_game_key(ord(key), PRESS_SECONDS):
            return True
        self.log_warning(f"{LABEL}：游戏窗口不在最前面，没有按下 {key}。")
        return False

    def _count(self, new: Counter) -> None:
        self.done += 1
        for (item, number), times in new.items():
            self.gathered[item] += number * times
        self.info_set("采到", self.done)
        self.info_set("这次采到", items_text(self.gathered))

    def _close_level_up(self) -> bool:
        """LEVEL UP and NEW ITEM take every key until they are clicked away."""

        def shown() -> bool:
            words = re.sub(r"\s", "", self._words(self.capture_frame(), LEVEL_UP_ROI, "升级提示"))
            return any(word in words for word in LEVEL_UP_WORDS)

        closed = False
        for _window in range(3):
            if not shown():
                break
            self._click_reference(*LEVEL_UP_POINT, after_sleep=0.8)  # 不用确认：循环回来再看还在不在
            closed = True
        return closed

    def _clear_way(self) -> bool:
        """What stops the character: a window, the menu, or another page over
        the 领地.  True when something was put away."""
        if self._clearings >= CLEARINGS:
            return False
        closed = self._close_level_up() or self._close_menu()
        if not closed and not self.in_territory(self.capture_frame()):
            self.log_info(f"{LABEL}：画面不在领地，重新进去。")
            closed = self.enter()
        self._clearings += closed
        return closed

    def _close_menu(self) -> bool:
        """The menu of the U key and the page in it, one click each beside it."""
        closed = False
        for _page in range(3):
            if not scene.menu_open(self._picture()):
                break
            self._click_reference(*MENU_AWAY, after_sleep=0.8)  # 不用确认：循环回来再看还在不在
            closed = True
        return closed


__all__ = ["GatherTask"]

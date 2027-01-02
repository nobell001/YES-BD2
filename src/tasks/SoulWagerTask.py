"""魂之盘 / 死魂之盘 (Leo 2026-12-25 「現在有人會做自動魂之盤…你能開發嗎」).

主页 → P → 游戏卡珍藏集 → the sixth card of 战斗玩法 → the lobby.  A run: 25
coins and a small board, before every stage a shop with four offers, then a
fight the game plays by itself.  A lost fight costs one of the run's five
tries and is played again with 10 more coins; without tries the run starts
over.  It uses no stamina and no 钻石, only coins that exist inside the run.

What to buy and where it goes is planner.py's; reading the pages is
screen.py's.  Every move is made alone and looked at before the next: a
bought offer turns 「SOLD OUT」, an upgrade changes the 「+n」 on the card, a
sale and a refresh change the coins.

Never pressed: 「放弃」.  A run under way that this tool did not build is the
player's own: it is left as it is and the report says so.  Gear is not bought.

All presses and drags are posted to the game's window (4K clone 2026-12-25).
Not seen live: the 繁中 client.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from itertools import count
from types import SimpleNamespace

import cv2
from qfluentwidgets import FluentIcon

from src.tasks import story_skip
from src.tasks.RewardClaimTasks import _ClaimTaskBase
from src.tasks.soul_wager import missions, planner, run_state, screen, token_shop
from src.tasks.soul_wager.board import SIZE, Piece, cells_at, turned_cells
from src.tasks.soul_wager.builds import build_for
from src.tasks.soul_wager.items import item
from src.tasks.soul_wager.judge import Judge
from src.tasks.soul_wager.run_state import Run
from src.tasks.soul_wager.teams import closest_board, known_board, season
from src.utils import cartridge_collection as collection
from src.utils import player_fix
from src.utils.press_confirm import wait_for
from src.utils.wait_limits import CHANGED_LOAD_SECONDS, MOVING_MAX_SECONDS, STUCK_SECONDS, loads_on

LABEL = "魂之盘"
COLLECTION_LABEL = "游戏卡珍藏集"
RUNS_KEY, BOARD_KEY = "每盘最多打几局", "打哪一盘"
AGAIN_KEY = "通关过的盘也重打"
AGAIN_HINT = (
    "选了某一盘、它又已经通关时才用得到。"
    "重打会先清掉那一盘的通关记录，从第 1 关打起；关着就不动它。"
)
SHOP_KEY, WARES_KEY = "打完去商店换道具", "换哪些道具"
SHOP_HINT = (
    "打完后进魂之盘商店，用通关拿到的筹码换选中的道具，照图上的数字顺序换到筹码用完。"
    "只用魂之盘的筹码，不花钻石。"
)
# The lobby's two buttons, bottom right, when a run is under way.
OWN_RUN_TODO = "请先进魂之盘，点右下角的「挑战」自己打完，或者点「放弃」，再重新开始"
NEXT_BOARD = "还没通关的"
BOARD_CHOICES = [NEXT_BOARD, *(f"第 {n} 盘" for n in range(1, len(season()["boards"]) + 1))]
# A run of the three hardest boards is cleared 4 to 9 times in 10, says the model;
# it gave 79 live fights 62 wins, and 62 were won (4K clone 2026-12-26).
DEFAULT_RUNS = 10

SHELF_SCROLLS = 3
CARD_SECONDS = 3.0
MOVE_SECONDS = 3.0  # an offer sold, a level up, coins changed: under 1 s live
DRAG_SECONDS = 0.5
TURN_SECONDS = 0.6  # until a held piece shows the cells it would take
MORE_TURNS = 8  # twice round: a right click is sometimes not taken
MOVES_MAX = 80  # one stage's shop
FAILED_MOVES_MAX = 6  # of one stage: then the board is not what we think
# Bought, and one after another left beside the board: every one costs coins and
# none fights.  A player's run, 2027-01-01: stage 4 with the first unit alone on
# the board, five units and four tiles in the storage.  Seen about once in 70
# on Leo's PCs (2026-12-26), never twice running.
BESIDE_MAX = 3
BESIDE_WHY = (
    "买的东西连续 {n} 次放不上棋盘，都进了仓库，先停下，没有再买。"
    "可能是游戏画面的颜色被改过（HDR、滤镜、亮度），或运行时鼠标被动过。"
    "仓库里的请自己摆上棋盘，或放弃这一局，再开始；还是这样请按「一键回报」"
)
# Live 8-10 s at the game's x3.0; long ones of the late stages were not seen.
FIGHT_MAX_SECONDS = 300.0
FIGHT_LOOKS = 25  # without a result, about 20 s: then see whether someone speaks
TALK_PRESSES_MAX = 60  # over 11 lines were seen, a press may only finish writing one
TALK_ROUNDS = 3  # it may begin a moment after the shop is there

WON_COINS, LOST_COINS = 16, 10
REFRESH_PRICE_MOST = planner.LAST_REFRESHES // 6 + 1
MISSED_MOST = 2  # presses in vain on one piece, each over all its cells
COINS_MOST = 300  # more than a whole run hands out

LOGIN_WAITS_MAX = 3  # title screens a run goes on after

CLEARED, OUT_OF_TRIES, STOPPED = "cleared", "out of tries", "stopped"


class SoulWagerTask(_ClaimTaskBase):
    claim_log_name = "soul_wager"
    login_wait_label = LABEL  # the auto-login's 「等…」 line while this run waits

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = LABEL
        self.description = (
            "自动打魂之盘：自己买单位、摆棋盘、升级、开战，一盘接一盘打到全部通关。"
            "不消耗体力和钻石。你自己打到一半的盘不会动。"
        )
        self.icon = FluentIcon.GAME
        self._missed: Counter[int] = Counter()  # uid -> presses in vain, this run
        self._beside = 0  # bought and left beside the board, one after another
        self.default_config[BOARD_KEY] = NEXT_BOARD
        self.config_type[BOARD_KEY] = {"type": "drop_down", "options": BOARD_CHOICES}
        self.config_description[BOARD_KEY] = "选「还没通关的」会照顺序一盘接一盘打。"
        self.default_config[RUNS_KEY] = DEFAULT_RUNS
        self.config_description[RUNS_KEY] = "挑战次数用完就重新打这一盘，打满这个局数还没通关就停。"
        self.default_config[AGAIN_KEY] = False
        self.config_description[AGAIN_KEY] = AGAIN_HINT
        self.default_config[SHOP_KEY] = False
        self.config_description[SHOP_KEY] = SHOP_HINT
        self.default_config[WARES_KEY] = token_shop.names()
        self.config_type[WARES_KEY] = {"type": "multi_selection", "options": token_shop.names()}
        self.config_description[WARES_KEY] = "只在上面那一项打开时有用。"

    # -- flow -----------------------------------------------------------------------

    def run(self) -> bool:
        self._start_after_login = False
        self.info_set("状态", f"启动{self.name}。")
        if not self.run_claim():
            return self._start_after_login  # not a failure: it goes on by itself
        self.info_set("状态", f"{self.name}完成。")
        self.log_completion(f"{self.name}：流程完成。")
        return True

    def run_claim(self) -> bool:
        self._unread = 0
        self._misfit_kept = False
        cleared: list[str] = []
        if not self._open_lobby():
            if self._wait_for_login():
                return False
            failed = self._claim_fail(f"打开{LABEL}")
            self.info_set(f"{LABEL}结果", self._why)
            return failed
        done = self._play_boards(cleared)
        names = "、".join(cleared) or ("之前都通关了" if done else "没有")
        self.info_set(f"{LABEL}结果", f"这次通关：{names}")
        words = [f"这次通关：{names}"]
        got = self._take_missions()  # before the shop: what is taken can be spent there
        if got:
            words.append(got)
        if self.config.get(SHOP_KEY):
            words.append(self._exchange())
        self.info_set(f"{LABEL}结果", "；".join(words))
        if not self._go_home():
            self._note_why("打完后没回到主页")
            return self._claim_fail(f"{LABEL}返回主页")
        return done or self._claim_fail(f"打{LABEL}")

    # -- the login: wait for it, then go on (as 自动钓鱼 does) ------------------------

    def _wait_for_login(self) -> bool:
        """The game was only being opened, or is back on its title screen: end
        this run and let the auto-login start it again on 主页.  It cannot log
        in while a run is going on.  Live 2026-12-26: started with the game
        closed, it ended on the title screen, and nothing began after the login."""
        from src.tasks.trigger.AutoLoginTask import AutoLoginTask

        login = self.executor.get_task_by_class(AutoLoginTask)
        if (
            login is None
            or not getattr(login, "_enabled", False)
            or getattr(login, "_finished", False)
        ):
            return False
        waits = getattr(self, "_login_waits", 0)
        if waits >= LOGIN_WAITS_MAX:
            self._why = f"游戏又回到标题画面（登录后已接着打 {waits} 次），先停下来"
            return False
        self._login_waits = waits + 1
        self._start_after_login = True
        message = "等自动登录进到主页，然后自动开始打"
        self.info_set("当前阶段", message)
        self.info_set("状态", f"{LABEL}：{message}。")
        self.log_info(f"{LABEL}：{message}。")
        return True

    def _wait_login_to_go_on(self) -> bool:
        return self._wait_for_login()

    @classmethod
    def release_after_login(cls, executor) -> bool:
        """The auto-login is home: start the run that waited for it."""
        task = executor.get_task_by_class(cls)
        if task is None or not getattr(task, "_start_after_login", False):
            return False
        task._start_after_login = False
        task._enabled = True
        if not executor.enqueue_onetime_task(task):
            return False
        task.log_info(f"{LABEL}：自动登录已完成，开始打。")
        return True

    def cancel_resume(self) -> None:
        """A start by the player, or 停止 while it waits."""
        self._start_after_login = False
        self._login_waits = 0

    def _play_boards(self, cleared: list[str]) -> bool:
        choice = str(self.config.get(BOARD_KEY, NEXT_BOARD))
        only = BOARD_CHOICES.index(choice) if choice in BOARD_CHOICES else 0
        for _ in range(screen.ROWS_MAX):
            lobby = self._choose_board(only) if only else self._next_board()
            if lobby is None:
                return False
            if not lobby.locked:
                run_state.note_board(lobby.board, bool(lobby.cleared))
            if lobby.locked:
                self._note_why(f"「{lobby.selected}」还没开放，要先通关前一盘")
                return False
            if not only and not lobby.to_play:
                self.log_info(f"{LABEL}：这一季的盘都通关了。")
                return True
            if not self._play_board(lobby):
                return False
            run_state.note_board(lobby.board, True)
            cleared.append(lobby.selected)
            if only or lobby.board == len(lobby.names):
                return True
        return True

    def _play_board(self, lobby) -> bool:
        """Runs of one board until it is cleared."""
        runs = max(1, int(self.config.get(RUNS_KEY, DEFAULT_RUNS) or 1))
        for number in range(1, runs + 1):
            if number > 1:
                lobby = self._choose_board(lobby.board)
                if lobby is None:
                    return False
            run = self._start(lobby)
            if run is None:
                return False
            if not known_board(lobby.selected, lobby.stages):
                like = closest_board(lobby.selected, lobby.stages, lobby.board)
                self.log_info(
                    f"{LABEL}：「{lobby.selected}」（{lobby.stages} 关）不在这一版的资料里，"
                    f"可能换季了，照最像的「{like}」来打。"
                )
            self.log_info(f"{LABEL}：{lobby.selected} 第 {number} 局，从第 {run.stage} 关开始。")
            end = self._play_run(run, lobby.selected, lobby.stages)
            if end == CLEARED:
                self.log_info(f"{LABEL}：{lobby.selected} 通关了（第 {number} 局）。")
                return True
            if end == STOPPED:
                return False
            self.log_info(
                f"{LABEL}：{lobby.selected} 第 {number} 局挑战次数用完，停在第 {run.stage} 关。"
            )
        self._note_why(f"「{lobby.selected}」打了 {runs} 局都没通关，最后一局停在第 {run.stage} 关")
        return False

    def _play_run(self, run: Run, name: str, stages: int) -> str:
        self._missed.clear()
        self._beside = 0
        while True:
            self.info_set("当前阶段", f"第 {run.board} 盘 第 {run.stage}/{stages} 关：买东西")
            if not self._shop(run, name, stages):
                return STOPPED
            self.info_set("当前阶段", f"第 {run.board} 盘 第 {run.stage}/{stages} 关：战斗中")
            result = self._fight()
            if result is None:
                return STOPPED
            run_state.note_fight(run, result.won, result.tries)
            self.log_info(
                f"{LABEL}：第 {run.board} 盘 第 {run.stage} 关{'赢' if result.won else '输'}，"
                f"剩 {result.tries} 次；上场：{run.units()}"
            )
            if result.on is None:
                run_state.forget()
                self._press(
                    "离开",
                    result.leave,
                    lambda: self._lobby() or self._past_mode_page(),  # whichever it leaves to
                    self._result,
                )
                return CLEARED if result.won else OUT_OF_TRIES
            if not self._press("下一关", result.on, self._shop_stage, self._result):
                self._note_why("战斗结束后没回到商店")
                self._save_flow_diagnostic("soul_wager_next_failed")
                return STOPPED
            run.tries = result.tries
            run.stage = self._wait(self._shop_stage, STUCK_SECONDS) or run.stage + result.won
            run.coins = self._coins(run.coins + (WON_COINS if result.won else LOST_COINS))
            run.refreshes, run.shown = 0, None
            run_state.save(run)

    # -- ways -----------------------------------------------------------------------

    def _wait(self, check, seconds: float):
        return wait_for(check, seconds, sleep=self.sleep, poll=0.3)

    def _boxes(self, roi, name: str, frame=None) -> list:
        frame = self.capture_frame() if frame is None else frame
        return self._reference_boxes(frame, roi, f"{LABEL}{name}")

    def _press(self, name: str, point, shown, before) -> bool:
        return bool(
            self.press_and_confirm(
                f"{LABEL}{name}",
                lambda: self._click_reference(*point, after_sleep=0.4),
                lambda: self._wait(shown, 0),
                still_before=before,
                timeout=CHANGED_LOAD_SECONDS,
                retry_after=4.0,
            )
        )

    def _open_lobby(self) -> bool:
        if self._lobby() is not None:
            return True
        if (  # started on the page before the lobby
            screen.pve_point(self._boxes(screen.MODE_ROI, "模式选择")) is not None
            and self._wait(self._lobby_past_story, MOVING_MAX_SECONDS) is not None
        ):
            return True
        home = self._wait_for_home_confirmation(f"{LABEL}入口前主页确认", timeout=3.0)
        if not home:  # 有备案：走回主页流程
            from src.tasks.recovery import recover_to_home

            if not recover_to_home(self):
                self._note_why("不在主页，也没能回到主页")
                return False
        self.info_set("当前阶段", f"卡带机 → {LABEL}")
        opened = self.press_and_confirm(
            "主页卡带机",
            lambda: self._click_reference(
                *collection.HOME_CARTRIDGE_MACHINE_POINT, after_sleep=0.8
            ),
            self._shelf_shown,
            still_before=lambda: not self._shelf_shown(),
            timeout=STUCK_SECONDS,
            retry_after=4.0,
        )
        if not opened and not (
            self.tap_key(collection.COLLECTION_KEY) and self._wait(self._shelf_shown, STUCK_SECONDS)
        ):
            self._note_why("点了主页卡带机也按了 P，没看到游戏卡珍藏集")
            self._save_flow_diagnostic("soul_wager_shelf_failed")
            return False
        point = self._card_point()
        if point is None:
            self._note_why(f"{COLLECTION_LABEL}里没找到「战斗玩法游戏卡带」那一排")
            self._save_flow_diagnostic("soul_wager_card_failed")
            return False
        self._click_reference(*point, after_sleep=1.0)  # 不用确认：还停在珍藏集就再点一次，再等大厅
        if not self._wait(lambda: not self._shelf_shown(), 5.0):
            self._click_reference(*point, after_sleep=1.0)  # 不用确认：下面等大厅
        lobby = self._wait(self._lobby_past_story, MOVING_MAX_SECONDS)
        if lobby is None:
            lobby = loads_on(self._lobby_past_story, self.capture_frame, self.sleep)
        if lobby is None:
            self._note_why(f"点了第 {screen.SHELF_COLUMN + 1} 张战斗卡带，没看到{LABEL}的棋盘列表")
            self._save_flow_diagnostic("soul_wager_lobby_failed")
            return False
        return True

    def _lobby_past_story(self):
        """The lobby; the opening story that can play before it is skipped.
        2K clone 2026-12-29: it played again on an account with all five
        boards cleared, and the run waited for the lobby in vain."""
        lobby = self._lobby()
        if lobby is None and story_skip.reading_of(self.capture_frame()) is not None:
            story_skip.leave_story(self, SimpleNamespace(capture=self.capture_frame), LABEL)
            lobby = self._lobby()
        return lobby or self._past_mode_page()

    def _past_mode_page(self):
        """The lobby behind the page that asks 「PVE模式」 or 「PVP模式」 (game
        v2.42.10, 2K clone 2027-01-01: four entries waited there in vain); None
        when that page is not shown.  Only ever the PVE card is pressed."""
        point = screen.pve_point(self._boxes(screen.MODE_ROI, "模式选择"))
        if point is None:
            return None
        self.log_info(f"{LABEL}：游戏先问 PVE 还是 PVP，选 PVE模式。")
        self._click_reference(*point, after_sleep=1.0)  # 不用确认：调用处一直再看，还在这页就再点
        return self._lobby()

    def _shelf_shown(self) -> bool:
        words = "".join(box.name for box in self._boxes(collection.COLLECTION_TITLE_ROI, "珍藏集"))
        return self._title_matches(words, collection.COLLECTION_TITLE_PATTERNS)

    def _card_row(self):
        boxes = self._boxes((0, 0, 1920, 1080), COLLECTION_LABEL)
        return collection.find_row_header(boxes, collection.BATTLE_ROW_PATTERNS, (1920, 1080))

    def _card_point(self) -> tuple[int, int] | None:
        notches = collection.COLLECTION_SCROLL_NOTCHES
        for step in (0, *[notches] * collection.COLLECTION_SCROLLS_UP, *[-notches] * SHELF_SCROLLS):
            if step:
                self.scroll_client(collection.COLLECTION_SCROLL_POINT, step, after_sleep=0.6)
            first = self._card_row()
            if first is None:
                continue
            self.sleep(0.3)
            second = self._card_row()
            if second is None or not collection.headers_agree(first, second):
                continue
            point = collection.row_card_point(second, screen.SHELF_COLUMN)
            if point is not None:
                return point
        return None

    def _go_home(self) -> bool:
        self.info_set("当前阶段", f"{LABEL}：返回主页")
        if self._lobby() is not None:
            self._click_reference(
                *screen.HOME_POINT, after_sleep=1.0
            )  # 不用确认：下一行等主页，没到就走回主页流程
            if self._wait_for_home_confirmation(f"{LABEL}返回主页", timeout=STUCK_SECONDS):
                return True
        from src.tasks.recovery import recover_to_home

        return recover_to_home(self)

    # -- the missions ---------------------------------------------------------------

    def _sized(self, frame=None):
        """The frame at 1920x1080, where the missions' places were measured."""
        frame = self.capture_frame() if frame is None else frame
        if frame is None or frame.shape[:2] == missions.SIZE[::-1]:
            return frame
        return cv2.resize(frame, missions.SIZE, interpolation=cv2.INTER_AREA)

    def _missions_left(self) -> int | None:
        """How many missions wait to be taken, while their page is the one
        shown; else None."""
        frame = self.capture_frame()
        if not missions.on_page(  # 有备案：调用处会一直再看，没打开就再点、再不行记下来接着做
            self._boxes(missions.TITLE_ROI, "任务标题", frame)
        ):
            return None
        if missions.reward_up(self._boxes(missions.REWARD_ROI, "任务奖励", frame)):
            return None  # the page is under it
        return missions.waiting(self._sized(frame))

    def _take_missions(self) -> str:
        """The lobby's clipboard while it carries its red 「!」: 「全部获得」, then
        back.  Returns the report's words, "" when there was nothing to take.
        It costs nothing, so it has no switch; failing here fails nothing."""
        if self._lobby() is None or not missions.badge_lit(self._sized()):
            return ""
        self.info_set("当前阶段", f"{LABEL}：领任务奖励")
        opened = self._press(
            "任务",
            missions.ICON_POINT,
            lambda: self._missions_left() is not None,
            lambda: self._lobby() is not None,
        )
        if not opened:
            self.log_info(f"{LABEL}：点了右上角的任务没打开，这次没领。")
            self._save_flow_diagnostic("soul_wager_missions_failed")
            return "任务奖励没领到"
        self.sleep(0.6)  # the lines drop in
        before = self._wait(self._missions_left, 2.0) or 0
        words = "任务里没有能领的"
        if before:
            chips = token_shop.read_tokens(self._boxes(token_shop.TOKENS_ROI, "筹码"))
            point = missions.all_point(self._boxes(missions.ALL_ROI, "全部获得"))
            self._click_reference(*point, after_sleep=0.8)  # 不用确认：下面看粉色按钮还在不在

            def taken():
                left = self._missions_left()
                if left is None:  # what was got lies over the page: a press beside it
                    self._click_reference(
                        *missions.EMPTY_POINT, after_sleep=0.6
                    )  # 不用确认：下一轮再看页面
                return left == 0

            if self._wait(taken, STUCK_SECONDS):
                after = token_shop.read_tokens(self._boxes(token_shop.TOKENS_ROI, "筹码"))
                known = chips is not None and after is not None and after > chips
                words = (
                    f"领了任务奖励 {after - chips} 筹码" if known else f"领了 {before} 个任务奖励"
                )
            else:
                words = "任务奖励没领到"
                self._save_flow_diagnostic("soul_wager_missions_failed")
            self.log_info(f"{LABEL}：{words}。")
        for _ in range(2):  # 没回大厅就再点一次；_go_home 有回主页的备案
            self._click_reference(*missions.BACK_POINT, after_sleep=0.8)  # 不用确认：下一行等大厅
            if self._wait(self._lobby, STUCK_SECONDS) is not None:
                break
        return words

    # -- the token shop ---------------------------------------------------------------

    def _shop_page(self):
        """(chips, cards) of 魂之盘商店 while it is the page shown, else None."""
        frame = self.capture_frame()
        if not token_shop.on_shop(self._boxes(token_shop.TITLE_ROI, "商店标题", frame)):
            return None
        if token_shop.box_up(self._boxes(token_shop.BOX_ROI, "换道具窗口", frame)):
            return None
        if token_shop.bought_point(self._boxes(token_shop.BOUGHT_ROI, "购买完成", frame)):
            return None
        tokens = token_shop.read_tokens(self._boxes(token_shop.TOKENS_ROI, "筹码", frame))
        wares = token_shop.read_wares(self._boxes(token_shop.GRID_ROI, "商店道具", frame))
        return None if tokens is None or wares is None else (tokens, wares)

    def _window_up(self) -> bool:
        return token_shop.box_up(self._boxes(token_shop.BOX_ROI, "换道具窗口"))

    def _bought_up(self):
        return token_shop.bought_point(self._boxes(token_shop.BOUGHT_ROI, "购买完成"))

    def _close_bought(self) -> bool:
        """Press the 「购买完成」 window's button when it is up; False while it
        stays (it hides three cards and eats the next press)."""
        for _ in range(3):
            point = self._bought_up()
            if point is None:
                return True
            self._click_reference(*point, after_sleep=0.4)  # 不用确认：下一行等窗口关掉
            if self._wait(lambda: self._bought_up() is None, 2.0):
                return True
        return False

    def _amount_box(self, frame=None):
        return token_shop.read_box(self._boxes(token_shop.BOX_ROI, "换道具窗口", frame))

    def _exchange(self) -> str:
        """After the boards: chips for the ticked things.  Returns the report's
        words; a shop that cannot be read buys nothing and fails nothing."""
        wanted = [name for name in self.config.get(WARES_KEY) or [] if name in token_shop.names()]
        if not wanted:
            return "没勾要换的道具"
        self.info_set("当前阶段", f"{LABEL}：去商店换道具")
        if self._lobby() is None or not self._open_shop():
            self.log_info(f"{LABEL}：没进到{LABEL}商店，这次没换道具。")
            return "没进到商店，没换道具"
        got: list[str] = []
        failed = ""  # the thing whose window was not what was expected
        for _ in range(len(token_shop.names())):

            def whole():
                seen = self._shop_page()
                clear = seen is not None and all(
                    one.bought is not None for one in seen[1] if one.name in wanted
                )
                return seen if clear else None

            # A line misread on one look is often read on the next.
            page = self._wait(whole, 3.0) or self._wait(self._shop_page, MOVE_SECONDS)
            if page is None:
                self.log_info(f"{LABEL}：商店页面没读全，停下不换。")
                break
            tokens, wares = page
            unread = [one.name for one in wares if one.bought is None and one.name in wanted]
            if unread:
                self.log_info(f"{LABEL}：商店里{'、'.join(unread)}的次数没读清楚，这一眼先不换它。")
            buys = token_shop.plan(wares, tokens, wanted)
            if not buys:
                break
            ware, amount = buys[0]
            if not self._buy_ware(ware, amount, tokens):
                failed = ware.name
                break
            got.append(f"{ware.name}×{amount}")
        self._leave_shop()
        words = "换了" + "、".join(got) if got else "没有换到道具（筹码不够或都换完了）"
        if failed:
            # Not 「筹码不够」: said so on a run that only misread a window (4K clone 2026-12-27).
            words = ("换了" + "、".join(got) + "；" if got else "") + f"{failed}没换成，停在这里"
        self.log_info(f"{LABEL}：{words}。")
        return words

    def _open_shop(self) -> bool:
        def there():
            frame = self.capture_frame()
            return token_shop.on_shop(self._boxes(token_shop.TITLE_ROI, "商店标题", frame))

        if not self._press("商店", token_shop.BAG_POINT, there, lambda: self._lobby() is not None):
            self._save_flow_diagnostic("soul_wager_token_shop_failed")
            return False
        if self._wait(self._shop_page, MOVE_SECONDS) is not None:
            return True
        # Opened on another shop's tab: ours is in the list on the left.
        tab = token_shop.tab_point(self._boxes(token_shop.TAB_ROI, "商店分页"))
        if tab is None:
            return False
        self._click_reference(*tab, after_sleep=0.6)  # 不用确认：下一行看道具读到没有
        return self._wait(self._shop_page, MOVE_SECONDS) is not None

    def _buy_ware(self, ware, amount: int, tokens: int) -> bool:
        """Card → amount window → the amount → 「购买」, pressed once; counted
        only when the card then shows more bought and the chips went down."""

        def opened():
            box = self._amount_box()
            return box if box is not None and box.name == ware.name else None

        def close():
            self._click_reference(
                *token_shop.CLOSE_POINT, after_sleep=0.4
            )  # 不用确认：下一行等窗口关掉
            self._wait(lambda: not self._window_up(), 2.0)

        self._click_reference(*ware.at, after_sleep=0.5)  # 不用确认：下一行等窗口，没开就再点一次
        box = self._wait(opened, 2.0)
        if box is None:
            self._click_reference(*ware.at, after_sleep=0.5)  # 不用确认：下一行等窗口
            box = self._wait(opened, 2.0)
        if box is None:
            self.log_info(f"{LABEL}：点了{ware.name}没出现换道具的窗口，不换。")
            if self._window_up():  # a window that was not read is still a window
                close()
            return False

        def shows(wanted: int):
            now = opened()
            return now if now is not None and now.amount == wanted else None

        if box.amount != amount:
            if amount == box.most:
                self._click_reference(
                    *token_shop.MAX_POINT, after_sleep=0.3
                )  # 不用确认：下面读数量
            else:
                self._click_reference(
                    *token_shop.MIN_POINT, after_sleep=0.3
                )  # 不用确认：下面读数量
                for _ in range(amount - 1):
                    self._click_reference(
                        *token_shop.MORE_POINT, after_sleep=0.15
                    )  # 不用确认：下面读数量
            box = self._wait(lambda: shows(amount), 2.0)
        total = amount * ware.price
        if box is None or box.amount != amount or box.total != total or total > tokens:
            self.log_info(f"{LABEL}：{ware.name}的窗口不是 {amount} 个 {total} 筹码，不换。")
            close()
            return False
        self._click_reference(
            *token_shop.BUY_POINT, after_sleep=0.6
        )  # 不用确认：只按一次，下面看商店变了没有

        self._wait(self._bought_up, 3.0)  # it comes about half a second after the press
        self._close_bought()

        def paid():
            page = self._shop_page()
            if page is None:
                return None
            after = next((one for one in page[1] if one.name == ware.name), None)
            done = after is not None and after.bought == ware.bought + amount
            return True if done and page[0] == tokens - total else None

        if self._wait(paid, STUCK_SECONDS):
            self.log_info(f"{LABEL}：用 {total} 筹码换了 {ware.name}×{amount}。")
            return True
        if self._window_up():
            close()
        self._close_bought()
        self.log_info(f"{LABEL}：按了购买，商店里{ware.name}的次数没变，当作没换成，停下。")
        self._save_flow_diagnostic("soul_wager_token_buy_failed")
        return False

    def _leave_shop(self) -> None:
        self._close_bought()
        if self._window_up():
            self._click_reference(*token_shop.CLOSE_POINT, after_sleep=0.5)  # 不用确认：下面等大厅
        self._click_reference(
            *token_shop.BACK_POINT, after_sleep=0.8
        )  # 不用确认：没回大厅就再点一次；回主页另有备案
        if self._wait(self._lobby, STUCK_SECONDS) is None:
            self._click_reference(
                *token_shop.BACK_POINT, after_sleep=0.8
            )  # 不用确认：_go_home 有回主页的备案
            self._wait(self._lobby, STUCK_SECONDS)

    # -- lobby ----------------------------------------------------------------------

    def _lobby(self):
        frame = self.capture_frame()
        listed = self._boxes(screen.LIST_ROI, "棋盘列表", frame)
        if not screen.is_lobby(listed):
            return None
        return screen.read_lobby(
            listed,
            self._boxes(screen.PANE_ROI, "关卡阶段", frame),
            self._boxes(screen.BUTTON_ROI, "挑战按钮", frame),
        )

    def _next_board(self):
        """The first board still to clear.  The game opens on the one looked
        at last, which may be a locked one (live 2026-12-25)."""
        lobby = self._choose_board(0)
        if lobby is None or lobby.to_play:
            return lobby
        for board in range(1, len(lobby.names) + 1):
            lobby = self._choose_board(board)
            if lobby is None or lobby.to_play or lobby.locked:
                return lobby
        return lobby

    def _choose_board(self, board: int):
        """The lobby with ``board`` selected; 0: the one the game selects."""

        def ready():
            lobby = self._lobby()
            whole = lobby is not None and lobby.board and (lobby.can_start or lobby.locked)
            return lobby if whole and board in (0, lobby.board) else None

        lobby = self._wait(ready, 2.0 if board else STUCK_SECONDS)
        if lobby is None and board:
            for _ in range(2):
                self._click_reference(
                    *screen.row_point(board), after_sleep=0.8
                )  # 不用确认：下一行看选中的盘，没换再点
                lobby = self._wait(ready, 3.0)
                if lobby is not None:
                    break
        if lobby is None:
            self._note_why(f"没认出{LABEL}大厅里选中的是哪一盘")
            self._save_flow_diagnostic("soul_wager_board_failed")
        elif not lobby.locked:
            # Every board looked at, not only the one played: with all five
            # cleared the page showed the last one alone (4K clone 2026-12-27).
            run_state.note_board(lobby.board, bool(lobby.cleared))
        return lobby

    def _start(self, lobby) -> Run | None:
        """Into the shop of a new run, or of our own one under way."""
        run, taken_over = Run(lobby.board), False
        # Nothing fought yet: the shop shows whether it is as every run begins.
        untouched = lobby.stage == run.stage and lobby.tries == run.tries
        if lobby.under_way:
            saved = run_state.load()
            if (
                saved is None
                or saved.board != lobby.board
                or lobby.stage - saved.stage not in (0, 1)
            ):
                taken_over = untouched
                if not taken_over:
                    self._note_not_ours(lobby)
                    return None
            else:
                run = saved
        begin, before = lobby.start, self._lobby
        if lobby.cleared and not lobby.under_way:
            begin, before = self._ask_to_reset(lobby), self._reset_dialog
            if begin is None:
                return None
        if not lobby.under_way:
            run_state.save(run)  # before the press: stopped after it, the run is known as ours
        if not self._press("挑战", begin, self._shop_stage, before):
            self._note_why("点了「挑战」没进到商店")
            self._save_flow_diagnostic("soul_wager_start_failed")
            return None
        self.sleep(1.0)  # the offers drop in
        if lobby.cleared and not lobby.under_way:
            run_state.note_board(lobby.board, False)  # its record was reset just now
        self._talk_ended()
        coins = self._coins(None)
        if taken_over:
            return self._taken_over(run, lobby, coins)
        ours = self._gone_on_with(run, lobby, coins) if lobby.under_way else run
        if ours is None and untouched and coins == run_state.START_COINS:
            # Given up by the player and begun anew since we noted it down.
            return self._taken_over(Run(lobby.board), lobby, coins)
        if ours is None or not lobby.under_way and coins not in (None, run.coins):
            # Looked at once more from 主页: the coins may have been misread.
            line = player_fix.say(
                self,
                f"魂币是 {coins}，和记下的 {run.coins} 不一样，棋盘可能被动过，没有接着打",
                OWN_RUN_TODO,
            )
            self._note_why(player_fix.strip(line))
            self._save_flow_diagnostic("soul_wager_board_changed")
            return None
        run = ours
        if replace(run, tries=5) == Run(run.board) and not self._starts_as_known(run):
            run_state.forget()
            return None
        run.tries = lobby.tries
        run_state.save(run)
        return run

    def _note_not_ours(self, lobby) -> None:
        """YES-BD2 #224: 「请先自己打完或放弃」 did not say where, and the run was
        done again from 主页 only to meet the same board."""
        player_fix.say(
            self,
            f"「{lobby.selected}」有一局打到第 {lobby.stage} 关，不是工具打的，没有动它",
            OWN_RUN_TODO,
            no_redo=True,
        )

    def _taken_over(self, run: Run, lobby, coins: int | None) -> Run | None:
        """A run we have no note of, when nothing was done in it yet: the coins
        and the unit are those of the start.  YES-BD2 #193 and #194: the player
        only pressed 「挑战」, or we did and stopped at the game's tutorial; every
        later start then left it alone and nothing was played any more."""
        if coins != run.coins:
            self._note_not_ours(lobby)
            return None
        if not self._starts_as_known(run):
            return None
        self.log_info(f"{LABEL}：「{lobby.selected}」开了一局但还没动过，接着打。")
        run_state.save(run)
        return run

    def _gone_on_with(self, run: Run, lobby, coins: int | None) -> Run | None:
        """Our own run as the game has it now, ``coins`` being what it shows;
        None when somebody else played on.  It can have been stopped in the
        middle of a move, or in a fight before its end was written down.  Live
        2026-12-26: ended 2.5 s after a refresh, the board had a coin less
        than written down and was never gone on with."""
        then, run = run.then, replace(run, then=None)

        def shows(number: int | None) -> bool:
            return coins == number or (coins is None and number in (0, 1))  # a lone one is not read

        before = shows(run.coins) or shows(run.shown)
        won = lobby.stage > run.stage
        fewer = lobby.tries < run.tries or (then is None and not before)
        if won or (fewer and coins == run.coins + LOST_COINS):
            more = WON_COINS if won else LOST_COINS
            run = replace(run, stage=lobby.stage, coins=run.coins + more, refreshes=0, shown=None)
            return run if coins in (None, run.coins) else None
        same = run if before or coins is None else None  # nothing more was done
        if then is None:
            return same
        if then.pieces == run.pieces:  # a refresh
            made = coins is not None and 0 < run.coins - coins <= REFRESH_PRICE_MOST
            return replace(then, coins=coins) if made and not before else same
        had = {one.uid for one in run.pieces}
        bought = [one for one in then.pieces if one.uid not in had]
        if bought:
            if (shows(then.coins) or coins is None) and self._look_for(then, bought[0]):
                return then
            if shows(then.coins) and not before:
                return replace(then, pieces=run.pieces)  # paid, but beside the board
            return same
        if same is None and not shows(then.coins):
            return None
        # The coins do not tell a sale or an upgrade, the unit does.
        piece = next(one for one in run.pieces if one not in then.pieces)
        card = self._look_for(run, piece)
        sale = len(then.pieces) < len(run.pieces)
        made = card is None if sale else card is not None and card.level > piece.level
        return then if made else run

    def _look_for(self, run: Run, piece: Piece) -> screen.Card | None:
        found = self._find_piece(run, piece)
        self._close_card()
        self._missed.clear()
        return found and found[1]

    def _reset_dialog(self) -> tuple[int, int] | None:
        return screen.reset_confirm(self._boxes(screen.RESET_ROI, "重置窗口"))

    def _ask_to_reset(self, lobby) -> tuple[int, int] | None:
        """「重新挑战」 of a cleared board asks 「重置通关记录」 first: its record is
        gone from 「确认」 on (live 2026-12-26), so only when the player said so.
        Where that 「确认」 is."""
        if not self.config.get(AGAIN_KEY):
            self._note_why(
                f"「{lobby.selected}」已经通关了，没有重打。要重打请打开「{AGAIN_KEY}」，"
                "那会先清掉这一盘的通关记录"
            )
            return None
        if not self._press("重新挑战", lobby.start, self._reset_dialog, self._lobby):
            self._note_why("点了「重新挑战」没出现重置通关记录的窗口")
            self._save_flow_diagnostic("soul_wager_again_failed")
            return None
        self.log_info(f"{LABEL}：「{lobby.selected}」重打，先清掉它的通关记录。")
        return self._reset_dialog()

    def _starts_as_known(self, run: Run) -> bool:
        """The unit a run starts with is where data/season.json says: a new
        season may start otherwise, and then nothing may be dragged about."""
        units = [piece for piece in run.pieces if piece.item.is_unit]
        there = talked = False
        for _ in range(TALK_ROUNDS):
            found = [self._find_piece(run, piece) for piece in units]
            self._missed.clear()  # not found here is no reason to leave it out of the run
            self._close_card()
            there = all(one and one[1].level == piece.level for one, piece in zip(found, units))
            talked = not there and self._talk_ended()
            if not talked:
                break
        if not there:
            if talked:
                self._note_why("游戏的教学对话一直没点完，没有买东西，请自己把它点完再开始")
            elif all(found):
                player_fix.say(
                    self,
                    "开局的单位已经升过级，这一局不是工具打的，没有动它",
                    OWN_RUN_TODO,
                    no_redo=True,
                )
            else:
                self._note_why(
                    "开局的单位和这一版的资料不一样，可能换季了，没有买东西，请更新工具后再试"
                )
            self._save_flow_diagnostic("soul_wager_start_changed")
        return there

    def _talk_ended(self) -> bool:
        """Click through the tutorial the game gives in somebody's first shop;
        whether there was one.  Every press anywhere only turns to its next
        line, neither H nor Esc closes it (YES-BD2 #193, 2026-12-27)."""

        def talks() -> bool:
            frame = self.capture_frame()
            return screen.talks(self._boxes((0, 0, 1920, 1080), "教学对话", frame))

        if not talks():
            return False
        self.log_info(f"{LABEL}：游戏在教怎么玩，先把对话点完。")
        for _ in range(TALK_PRESSES_MAX):
            self._click_reference(
                *screen.CLOSE_CARD_POINT, after_sleep=0.5
            )  # 不用确认：点的是空地，下一行看对话还在不在
            if not talks():
                self.sleep(0.6)  # between two lines there may be none for a moment
                if not talks():
                    break
        return True

    # -- shop -----------------------------------------------------------------------

    def _shop_stage(self) -> int | None:
        frame = self.capture_frame()
        return screen.shop_stage(
            self._boxes(screen.SHOP_TITLE_ROI, "商店", frame),
            self._boxes(screen.SHOP_BUTTONS_ROI, "开战按钮", frame),
        )

    def _coins(self, expected: int | None) -> int | None:
        """The coins on screen; what they should be when they cannot be read.
        Another number than that counts only when it is read three times: one
        「4」 for 13 (live 2026-12-26) made a refresh look as if it had failed."""
        reads: list[int] = []
        self._coins_read = True
        for _ in range(6):
            read = screen.read_coins(self._boxes(screen.COINS_ROI, "魂币"))
            if read is not None and read > (COINS_MOST if expected is None else expected + 20):
                read = None  # 「826」 for 26 (live 2026-12-25): the chip read as a digit
            if expected is not None and read != expected and str(expected).endswith(str(read)):
                read = None  # 「4」 three times for 14 (live 2026-12-26): its first digit was lost
            if read is not None:
                reads.append(read)
                if read == expected or reads.count(read) >= (2 if expected is None else 3):
                    return read
            self.sleep(0.25)
        self._coins_read = False
        return expected

    def _coins_became(self, wanted: int) -> bool:
        def there() -> bool:
            return screen.read_coins(self._boxes(screen.COINS_ROI, "魂币")) == wanted

        return bool(self._wait(there, MOVE_SECONDS))

    def _tags(self) -> tuple[screen.Tag, ...]:
        frame = self.capture_frame()
        return screen.read_tags(
            *(self._boxes(roi, f"价格{row}", frame) for row, roi in enumerate(screen.PRICE_ROIS, 1))
        )

    def _shop(self, run: Run, name: str, stages: int) -> bool:
        """Spend the stage's coins, one move at a time."""
        # A board of a new season is played against the known one most like it.
        like = closest_board(name, stages, run.board)
        build, judge = build_for(like), Judge(like, run.stage)
        self._talk_ended()
        offers = self._read_offers()
        failed = 0
        stuck: set[int] = set()
        for _ in range(MOVES_MAX):
            state = planner.State(
                coins=run.coins,
                offers=tuple(offers),
                pieces=run.pieces,
                refreshes=run.refreshes,
                last=run.stage == stages,
                tries=run.tries,
                capped=run.capped,
                stuck=frozenset(stuck),
            )
            move = planner.next_move(state, build, judge)
            if move.kind == planner.BATTLE:
                if known_board(name, stages):
                    self.log_info(
                        f"{LABEL}：第 {run.stage} 关估计胜率 {judge.chance(run.pieces):.0%}。"
                    )
                return True
            self.log_info(f"{LABEL}：第 {run.stage} 关 {run.coins} 币，{move.kind}：{move.why}")
            run.then = self._once_done(run, move, state)
            run_state.save(run)
            coins = run.coins
            if move.kind == planner.REFRESH:
                paid = self._refresh(run, state.refresh_price)
                # Read anew also when the coins say no: buying from a list that
                # is no longer there takes something else (live 2026-12-26).
                before, offers = offers, self._read_offers()
                changed = [one.item_id for one in before] != [one.item_id for one in offers]
                run.refreshes = run.refreshes + 1 if paid or changed else planner.LAST_REFRESHES
            elif move.kind == planner.BUY:
                offer = offers[move.slot]
                if not self._buy(run, offer, move.piece):
                    failed += 1
                # Either way it is not asked for again.
                offers[move.slot] = replace(offer, sold=True)
                if getattr(self, "_beside", 0) >= BESIDE_MAX:
                    run.then = None
                    run_state.save(run)
                    why = BESIDE_WHY.format(n=self._beside)
                    self._note_why(why)
                    self.no_redo(why)  # from 主页 again it would only buy more
                    self._save_flow_diagnostic("soul_wager_beside_board")
                    return False
            elif move.kind == planner.RESERVE:
                self._reserve(move.slot)
                offers[move.slot] = replace(offers[move.slot], reserved=True)
            elif not (self._upgrade if move.kind == planner.UPGRADE else self._sell)(
                run, move.piece
            ):  # 升级, 卖; nothing of ours lies in storage
                failed += 1
                stuck.add(move.piece.uid)  # one bad piece must not eat the whole stage
            run.then = None
            if move.kind in (planner.UPGRADE, planner.SELL):
                run.shown = coins if run.shown is None else run.shown
            elif run.coins != coins:
                run.shown = None
            run_state.save(run)
            if failed >= FAILED_MOVES_MAX:
                self._note_why("好几步没有照预期生效，棋盘和记下的可能不一样")
                self._save_flow_diagnostic("soul_wager_moves_failed")
                return False
        return True

    @staticmethod
    def _once_done(run: Run, move: planner.Move, state: planner.State) -> Run | None:
        """The run as it will be when ``move`` goes as planned."""
        then, piece = replace(run, then=None), move.piece
        then.shown = None
        if move.kind == planner.REFRESH:
            then.coins -= state.refresh_price
            then.refreshes += 1
        elif move.kind == planner.BUY:
            then.coins -= state.offers[move.slot].price
            then.add(piece)
        elif move.kind == planner.UPGRADE:
            then.coins -= piece.item.upgrades[piece.level]
            then.set_level(piece.uid, piece.level + 1)
            then.shown = run.coins if run.shown is None else run.shown
        elif move.kind == planner.SELL:
            then.coins += (piece.item.price + 1) // 2
            then.remove(piece.uid)
            then.shown = run.coins if run.shown is None else run.shown
        else:
            return None  # 预约 costs nothing
        return then

    def _read_offers(self) -> list[planner.Offer]:
        offers = []
        for slot, tag in enumerate(self._tags()):
            card = None if tag.sold else self._open_card(screen.OFFER_POINTS[slot])
            if card is None and not tag.sold and self._talk_ended():
                card = self._open_card(screen.OFFER_POINTS[slot])
            if card is None:
                if not tag.sold:
                    self._unread += 1
                    self.log_info(f"{LABEL}：第 {slot + 1} 个商品没认出名字，跳过。")
                    if self._unread == 1:
                        self._save_flow_diagnostic("soul_wager_offer_unread_failed")
                offers.append(planner.Offer(slot, run_state.START[0].item_id, 0, sold=True))
                continue
            price = item(card.item_id).price
            if tag.sale is not None and tag.sale < price:
                price = tag.sale
            offers.append(planner.Offer(slot, card.item_id, price, reserved=tag.reserved))
        self._close_card()
        self.log_info(
            f"{LABEL}：商品 "
            + "、".join(f"{one.item.name} {one.price}" for one in offers if not one.sold)
        )
        return offers

    def _open_card(self, point) -> screen.Card | None:
        """Press a figure and read its card, the same on two looks."""
        for _ in range(2):
            self._click_reference(*point, after_sleep=0.35)  # 不用确认：下面读卡片，没开再点一次
            last = []

            def read():
                card = self._card()
                same = card is not None and card in last
                last.append(card)
                return card if same else None

            card = self._wait(read, CARD_SECONDS)
            if card is not None:
                return card
        return None

    def _card(self) -> screen.Card | None:
        frame = self.capture_frame()
        for roi in screen.CARD_ROIS:
            card = screen.read_card(self._boxes(roi, "卡片", frame))
            if card is not None:
                return card
        return None

    def _close_card(self) -> None:
        for _ in range(3):
            self._click_reference(
                *screen.CLOSE_CARD_POINT, after_sleep=0.3
            )  # 不用确认：下一行看卡片还在不在
            if self._card() is None:
                return

    def _drag(self, start, end, turns: int = 0, before_drop=None) -> None:
        height, width = self.capture_frame().shape[:2]
        scale = (width / 1920, height / 1080)
        self._post_drag(
            (round(start[0] * scale[0]), round(start[1] * scale[1])),
            (round(end[0] * scale[0]), round(end[1] * scale[1])),
            DRAG_SECONDS,
            right_clicks=turns,
            stay=True,
            **({"before_drop": before_drop} if before_drop else {}),
        )
        self.sleep(0.4)

    def _piece_left_in_hand(self) -> bool:
        words = "".join(box.name for box in self._boxes(screen.SELL_ROI, "出售区"))
        return screen.SELL_WORD in words

    def _buy(self, run: Run, offer: planner.Offer, piece: Piece) -> bool:
        end = screen.cell_point(piece.at)
        fits: list[bool] = []
        # The head of a unit hides the cell above the one it stands on.
        heads = {
            (x, y - 1) for x, y in (one.at for one in run.pieces if one.item.is_unit and one.at)
        }
        for _ in range(2):
            refused = bool(fits)  # let go over it, and the game did not take it
            fits.clear()
            frame = self.capture_frame()
            before, unseen = screen.lit_cells(frame), heads | screen.glowing_cells(frame)
            self._drag(
                screen.OFFER_POINTS[offer.slot],
                end,
                piece.turns,
                before_drop=lambda turn, before=before, unseen=unseen, refused=refused: (
                    self._turned_right(piece, turn, fits, before, unseen, refused)
                ),
            )
            sold = self._wait(lambda: self._tags()[offer.slot].sold, MOVE_SECONDS)
            if not sold:
                # A piece dropped beside its place is bought all the same, and
                # its card lies over the shop (live 2026-12-26).
                self._close_card()
                sold = self._tags()[offer.slot].sold
            if sold:
                run.coins = self._coins(run.coins - offer.price)
                if not fits:
                    self.log_info(
                        f"{LABEL}：{offer.item.name} 买了，但没站到 {piece.at}，留在棋盘外。"
                    )
                    self._close_card()  # of that piece: it can lie over the next move
                    self._beside = getattr(self, "_beside", 0) + 1
                    return False
                self._beside = 0
                run.add(piece)
                return True
        self.log_info(f"{LABEL}：{offer.item.name} 没放上去（{piece.at}，转 {piece.turns} 次）。")
        return False

    def _turned_right(
        self,
        piece: Piece,
        turn,
        fits: list[bool],
        before=((), ()),
        unseen=frozenset(),
        refused=False,
    ) -> bool:
        """The held piece lies over the cells it was meant for: seen by the
        green under it, and turned on until it does.  The game sometimes takes
        no notice of a right click; the piece then took other cells, and what
        was bought later had no room (4K clone 2026-12-26, a lost run).

        ``before``: the green and red cells while nothing was held.  Clothes,
        not light: 鲁－小红帽's cloak made two cells red (live 2026-12-26).
        ``unseen``: cells whose light can not be told, behind the head of
        another unit or on a glowing tile.
        ``refused``: the same was let go a moment ago and not taken."""
        wanted = cells_at(piece.item_id, piece.at, piece.turns)
        hidden = {piece.at, (piece.at[0], piece.at[1] - 1)}  # behind the figure
        if piece.item.is_tile:
            # A held tile hangs a row above the cells it will take (live
            # 2026-12-26: 诅咒地块 covered the light of one of its own).
            hidden |= {(x, y - 1) for x, y in wanted}
        # Where it could stand at all, however it is turned.
        reach = {(x, y) for x in range(SIZE) for y in range(SIZE)} & {
            (piece.at[0] + x, piece.at[1] + y)
            for a, b in ((one[0] - piece.at[0], one[1] - piece.at[1]) for one in wanted)
            for x, y in ((a, b), (-b, a), (-a, -b), (b, -a))
        }
        looks: list[tuple[frozenset, frozenset]] = []
        clothes, red_clothes = frozenset(before[0]), frozenset(before[1])
        # Whether these are lit can not be seen: 达非－机智恋人 was not let go
        # over a cell behind another unit's head (live 2026-12-26).
        covered = hidden | set(unseen) | clothes | red_clothes
        turned = 0
        if refused:
            self._turn_by_all_four(piece, turn, covered)

        def fitting(dark: frozenset | set = frozenset()) -> bool:
            """Nothing speaks against this turn, and all its cells are lit but
            those of ``dark``.  Red counts as lit: it may be the figure's own
            clothes, and what may not stand there no turn would help."""
            green, red = looks[-1]
            red = (red & reach) - green - red_clothes
            # After a right click too many, red behind the figure is taken
            # for light: 拉德尔－孤独生还者 was let go half off the floor
            # (live 2026-12-26).
            astray = red - wanted - (set() if turned else hidden)
            # The light of a cell can run over into the one below (live
            # 2026-12-26); it counts where another turn would light that one.
            over = {(x, y + 1) for x, y in wanted & green} - reach
            beside = green - clothes - wanted - over - (hidden if dark else set())
            return not astray and not beside and wanted <= green | red | dark

        def look() -> bool:
            looks.append(screen.lit_cells(self.capture_frame()))
            return fitting()

        # Of its cells, those no turn next to this one would light.
        own = wanted.difference(
            *(
                {(piece.at[0] + x, piece.at[1] + y) for x, y in turned_cells(piece, turns)}
                for turns in (piece.turns + 1, piece.turns + 3)
            )
        )
        for turned in range(MORE_TURNS + 1):
            before_this = len(looks)

            def shown_once(before_this=before_this) -> bool:
                """Figures move, and hide now one cell and now another:
                帕莱特－惊悚之梦 lay right and was never let go, no single look
                saw all three (live 2026-12-27)."""
                return any(own & green - clothes for green, _red in looks[before_this:])

            # The right clicks are nearly always taken: the planned turn may
            # be hidden whole, any after it has to be seen.
            if self._wait(look, TURN_SECONDS) or (
                fitting(covered) and (not turned or not wanted <= covered or shown_once())
            ):
                fits.append(True)
                if turned:
                    self.log_info(f"{LABEL}：{piece.item.name} 多转了 {turned} 次才对上。")
                return True
            if turned < MORE_TURNS:
                turn()
        shown = "；".join(sorted({f"绿 {sorted(green)} 红 {sorted(red)}" for green, red in looks}))
        self.log_info(f"{LABEL}：{piece.item.name} 对不上 {sorted(wanted)}，看到的是{shown}。")
        if not self._misfit_kept:
            self._misfit_kept = True
            self._save_flow_diagnostic("soul_wager_drag_misfit")
        return False

    def _turn_by_all_four(self, piece: Piece, turn, covered: frozenset) -> None:
        """Turn the held piece to ``piece.turns`` by its light in all four.

        About one in 25 is picked up turned already.  布莱德－使徒 was, once, on
        a cell where the only light to be seen is green in both turns: let go
        half off the board, twice, and not bought (live 2026-12-27)."""

        def differ(ahead: int, seen: frozenset, clicks: int) -> int:
            turns = piece.turns + ahead + clicks
            light = {(piece.at[0] + x, piece.at[1] + y) for x, y in turned_cells(piece, turns)}
            dark = {(x, y - 1) for x, y in light} if piece.item.is_tile else set()
            on_board = {(x, y) for x, y in light if 0 <= x < SIZE and 0 <= y < SIZE}
            return len((on_board ^ seen) - covered - dark)

        looks = []
        for clicks in range(4):
            if clicks:
                turn()
            self.sleep(TURN_SECONDS)
            looks.append(frozenset().union(*screen.lit_cells(self.capture_frame())))
        # Where they do not tell: once ahead, the way it was seen.
        ahead = min(
            (1, 2, 3, 0),
            key=lambda ahead: sum(differ(ahead, seen, n) for n, seen in enumerate(looks)),
        )
        self.log_info(f"{LABEL}：{piece.item.name} 拿起来时多转了 {ahead} 次，转回来再放。")
        for _ in range((1 - ahead) % 4):  # three clicks were made
            turn()
        self.sleep(TURN_SECONDS)

    def _reserve(self, slot: int) -> None:
        self._click_reference(
            *screen.LOCK_POINTS[slot], after_sleep=0.6
        )  # 不用确认：没预约到只是少一个想要的商品

    def _refresh(self, run: Run, price: int) -> bool:
        before = run.coins
        self._click_reference(*screen.REFRESH_POINT, after_sleep=1.0)  # 不用确认：下面看魂币变少
        run.coins = self._coins(before - price)
        return run.coins < before

    def _find_piece(self, run: Run, piece: Piece):
        """Where a press opens the card of ``piece``, and the card."""
        cells = sorted(
            cells_at(piece.item_id, piece.at, piece.turns), key=lambda c: (c == piece.at, -c[1])
        )
        for cell in cells[:4]:
            point = screen.grab_point(cell)
            card = self._open_card(point)
            if card is not None and card.item_id == piece.item_id:
                return point, card
        self.log_info(f"{LABEL}：在 {piece.at} 没点到 {piece.item.name}。")
        self._missed[piece.uid] += 1
        if self._missed[piece.uid] >= MISSED_MOST:
            self._not_there(run, piece)
        return None

    def _not_there(self, run: Run, piece: Piece) -> None:
        """Do not count on it any more: its cells are free for others."""
        self.log_info(f"{LABEL}：{piece.item.name} 不在 {piece.at} 上，不再算它。")
        run.remove(piece.uid)
        del self._missed[piece.uid]  # the next one bought may get its number

    def _upgrade(self, run: Run, piece: Piece) -> bool:
        found = self._find_piece(run, piece)
        if found is None:
            return False
        _point, card = found
        run.set_level(piece.uid, card.level)
        cost = piece.item.upgrades[min(card.level, len(piece.item.upgrades) - 1)]
        if card.upgrade is None or not screen.upgrade_lit(self.capture_frame(), card.upgrade):
            coins = self._coins(None)
            if card.upgrade is not None and (coins is None or coins < cost):
                # A lone 「0」 is not read: we had fewer coins than we thought.
                run.coins = min(cost - 1, run.coins if coins is None else coins)
                self._close_card()
                return True
            self.log_info(f"{LABEL}：{piece.item.name} 升到 +{card.level} 就不能再升了。")
            self._close_card()
            run.capped |= {piece.item_id}
            return True
        self._click_reference(*card.upgrade, after_sleep=0.4)  # 不用确认：下面看等级有没有加

        def raised():
            now = self._card()
            return now if now is not None and now.level > card.level else None

        now = self._wait(raised, MOVE_SECONDS)
        self._close_card()
        before = run.coins
        run.coins = self._coins(before - cost if now is not None else before)
        if now is None and run.coins > before - cost:
            return False
        # Paid, but no 「+5」 read after the last one (live 2026-12-25).
        run.set_level(piece.uid, card.level + 1 if now is None else now.level)
        return True

    def _sell(self, run: Run, piece: Piece) -> bool:
        found = self._find_piece(run, piece)
        self._close_card()
        if found is None:
            return False
        before = run.coins

        def held(_turn) -> bool:
            self._wait(self._piece_left_in_hand, TURN_SECONDS)
            self.sleep(0.2)  # it follows the pointer a little behind
            return True  # let go either way: the word may be another in some language

        self._drag(found[0], screen.SELL_POINT, before_drop=held)
        self._wait(lambda: not self._piece_left_in_hand(), MOVE_SECONDS)
        run.coins = self._coins(before + (piece.item.price + 1) // 2)
        if run.coins <= before or not self._coins_read:
            card = self._open_card(found[0])
            self._close_card()
            if card is not None and card.item_id == piece.item_id:
                run.coins = min(run.coins, before)  # still there: nothing was paid
                return False
            if run.coins <= before:
                # It can end beside the board, and fights no more (live 2026-12-26).
                self._not_there(run, piece)
                return False
        run.remove(piece.uid)
        del self._missed[piece.uid]
        return True

    # -- fight ----------------------------------------------------------------------

    def _result(self):
        frame = self.capture_frame()
        buttons = self._boxes(screen.RESULT_BUTTONS_ROI, "结果按钮", frame)
        if not any(screen.LEAVE_WORD in box.name for box in buttons):
            return None
        return screen.read_result(self._boxes(screen.RESULT_ROI, "战斗结果", frame), buttons)

    def _fight(self):
        self._close_card()
        if not self._press(
            "开战", screen.BATTLE_POINT, lambda: not self._shop_stage(), self._shop_stage
        ):
            self._note_why("点了 BATTLE，商店还在，没进到战斗")
            self._save_flow_diagnostic("soul_wager_battle_failed")
            return None

        looks = count(1)

        def over():
            first = self._result()
            if first is None:
                if next(looks) % FIGHT_LOOKS == 0:
                    self._talk_ended()  # it would hold up the first fight for good
                return None
            self.sleep(0.5)  # the buttons slide in
            second = self._result()
            return second if second == first else None

        result = wait_for(over, FIGHT_MAX_SECONDS, sleep=self.sleep, poll=0.8)
        if result is None:
            self._note_why("战斗打了很久没看到结果页")
            self._save_flow_diagnostic("soul_wager_result_failed")
        return result


__all__ = ["SoulWagerTask"]

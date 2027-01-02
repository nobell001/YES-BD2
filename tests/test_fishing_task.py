"""自动钓鱼 run (Leo 2026-12-09): from 主页/码头 to the scene, cast → bite →
minigame → result card, selling, back home; what stops it; both clients.

The game is simulated on a fake clock and behaves as the live 2K 桌面分身
did (diag/fishing-1209): the result card shows 2.5 s after the last hit and
presses before that are lost, a cast while the card fades out or the HUD
slides in is lost, a hit freezes the bar 0.45 s and throws the cursor back.
What OCR reads on each screen is the real read of that screen, 繁中 and 简中
(tests/fixtures/fishing/ocr_screens.json), passed through the word table as
the tool does; the bite 「!」 and the 全选 toggle are real crops.
"""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

from src.tasks import FishingTask as task_file
from src.tasks import daily_settle
from src.tasks.fishing import planner, scene
from src.utils import game_text
from src.utils.press_confirm import wait_for
from tests.test_fishing_bar import bar_frame

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "fishing"
SCREENS = json.loads((FIXTURES / "ocr_screens.json").read_text(encoding="utf-8"))


def _embed(name, roi):
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[:] = (90, 60, 20)
    crop = cv2.imread(str(FIXTURES / name))
    x, y = roi[0], roi[1]
    frame[y : y + crop.shape[0], x : x + crop.shape[1]] = crop
    return frame


def screen_lines(name, keep=lambda x, y: True):
    return [line for line in SCREENS[name] if keep(line[0], line[1])]


TW = {
    "idle": screen_lines("14_idle_before_T2b"),
    "hud_in": screen_lines("07_after_sail_6s"),
    "line_out": screen_lines("14_idle_before_T2b", lambda x, y: x < 600),
    "result": screen_lines("09_result_card"),
    "dock": screen_lines("30_back_at_dock"),
    "map": screen_lines("05_start_fishing_map"),
    "bag": screen_lines("20_bag_I"),
    "select": screen_lines("21_sell_all_dialog"),
    "selected": screen_lines("22_select_all"),
    "sell_confirm": screen_lines("23_sell_confirm"),
    "anchor": screen_lines("29_after_anchor_H"),
    "settle": screen_lines("32_daily_settlement"),
}
CN = {
    # No settled 简中 idle frame without a dialog: the anchor one minus it.
    "idle": screen_lines("cn10_back_to_dock", lambda x, y: not 380 <= y <= 680),
    "hud_in": screen_lines("cn04_scene"),
    "line_out": screen_lines("cn10_back_to_dock", lambda x, y: x < 600),
    "result": screen_lines("cn_s1_minigame_result"),
    "dock": screen_lines("cn02_dock"),
    "map": screen_lines("cn03_map"),
    "bag": screen_lines("cn05_bag"),
    "select": screen_lines("cn06_sell_select"),
    "selected": screen_lines("cn06_sell_select"),
    "sell_confirm": screen_lines("cn07_sell_confirm"),
    "anchor": screen_lines("cn10_back_to_dock"),
    # The 每日结算 row as the 简中 client words it.
    "settle": [
        [x, y, "Lv.3 渔笼收获情况" if "魚籠" in text else text] for x, y, text in screen_lines("32_daily_settlement")
    ],
}

# The spots as each client names them, in scene.SPOTS order.
SPOT_TW = ("濃霧湖", "淺海沿岸", "冰霜海峽", "深淵岔口", "亞特蘭蒂斯", "天空島")
SPOT_CN = tuple(name for name, _words, _pin in scene.SPOTS)

# 冰凍 on live 4K 寒霜海峡 (713f6c3): the countdown ring and the ice crystal
# with its 「3」, x600-840 y860-990.
ICE = cv2.imread(str(FIXTURES / "skills" / "ice_frost_3.png"))
# The countdown ring (live 2K 繁中), x600-750 y860-980.
RING = cv2.imread(str(FIXTURES / "timer_tw_on.jpg"))

BITE = _embed("bite_tw_yes.jpg", scene.BITE_ROI)
WATER = _embed("bite_tw_no.jpg", scene.BITE_ROI)
TOGGLE_ROI = (1500, 985)
# The charge ring, real crops (2K 天空島/亞特蘭蒂斯): full, nearly empty, empty.
RING_FULL = _embed("charge_on.png", scene.CHARGE_ROI)
RING_LOW = _embed("charge_low.png", scene.CHARGE_ROI)
RING_EMPTY = _embed("charge_off_idle.png", scene.CHARGE_ROI)
# The fishing bag's grid (live 2K 繁中 12-10, round4/ui, x440-1760 y150-1000):
# 筛选 全体 (8 locked MAX 美人鱼, a 482 cm 传说, 稀有, 一般), 一般 (the list
# under it), 稀有, nothing left; "_picked" = after 全选 of 一键出售.
GRID_XY = (440, 150)


def _grid(name):
    frame = np.full((1080, 1920, 3), 235, np.uint8)
    crop = cv2.imread(str(FIXTURES / "bag" / f"{name}.jpg"))
    if crop is None:
        crop = cv2.imread(str(FIXTURES / "bag" / f"{name}.png"))
    x, y = GRID_XY
    frame[y : y + crop.shape[0], x : x + crop.shape[1]] = crop
    return frame


GRIDS = {name: _grid(name) for name in ("grid_all", "grid_all_picked", "grid_normal", "grid_normal_picked", "grid_rare", "grid_empty")}


def _rare_picked():
    # No live frame of 稀有 alone after 全选: the bag's cells with the wash's
    # bright blue in every shell corner (a06's picked 稀有 read 0/555-577/0).
    frame = np.full((1080, 1920, 3), 235, np.uint8)
    (ox, oy), (px, py), _size = scene.GRID_ORIGIN, scene.GRID_PITCH, scene.GRID_SIZE
    bx, by, bw, bh = scene.SHELL_BOX
    for i in range(10):
        for j in range(3):
            x, y = ox + px * i + bx, oy + py * j + by
            frame[y : y + bh, x : x + bw] = (255, 160, 40)  # BGR: H~105, bright
    return frame


GRIDS["grid_rare_picked"] = _rare_picked()


def _legend_grid(picked):
    # No live frame of 传说 alone: rainbow shells (pink/yellow, a06's 传说
    # read 10/14/60), and after 全选 the wash's part-blue corner (0/240/0).
    frame = np.full((1080, 1920, 3), 235, np.uint8)
    (ox, oy), (px, py), _size = scene.GRID_ORIGIN, scene.GRID_PITCH, scene.GRID_SIZE
    bx, by, bw, bh = scene.SHELL_BOX
    for i in range(4):
        x, y = ox + px * i + bx, oy + by
        if picked:
            frame[y : y + 6, x : x + bw] = (255, 160, 40)
        else:
            frame[y : y + 8, x : x + bw] = (180, 80, 250)  # pink
    return frame


GRIDS["grid_legend"] = _legend_grid(False)
GRIDS["grid_legend_picked"] = _legend_grid(True)


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def near(point, x, y, slack=40):
    return abs(point[0] - x) <= slack and abs(point[1] - y) <= slack


class FakeGame:
    """The fishing screens on a fake clock (see the module doc)."""

    SPEED = 300.0
    FILTER_YS = (186, 247, 310)
    BLUE = ((850, 1020), (1120, 1180))
    YELLOW = ((1022, 1118),)

    def __init__(self, clock, traditional=True, start="idle", bite_after=1.0, hp=3, countdown=34.0,
                 bag_full_after=None, unlocked=5, no_bar=False, delay=planner.PRESS_DELAY, yellow=None, speed=None, bird_at=None, move_dialog=False, frame_gap=0.03, zones=None,
                 stuck_after_fish=(), cast_after_fish=(), stuck_cast=False, sail_minutes=None, ignore_taps=0, spot=0, pin_dy=0, holds=(), ice_at=None,
                 rare=0, legend=0, filter_stuck=False, baits=None, game_auto=False, hide=None, deaf=0.0,
                 ghost_bite=None, repeat_every=0, buy_ask=False, silver=1_000_000, buy_ignored=False, ice_flash=None, splash=None, first_extra=0.03,
                 refused_fish=(), notice_hud_gone=False, notice_then=None, card_taps=1, spot_unread=0, edge=None, edge_blocked=()):
        self.clock = clock
        # Every Nth minigame screenshot is the one before again (live 2K
        # round 9: ~15 % of looks).
        self.repeat_every = repeat_every
        self._shots = 0
        self._last_shot = None
        self.traditional = traditional
        self.words = TW if traditional else CN
        self.state = start
        self.until = 0.0  # when a timed state moves on
        self.bite_after = bite_after
        self.hp_full = hp
        self.countdown = countdown
        self.bag_full_after = bag_full_after
        self.bag_toast_until = 0.0
        # YES-BD2 #174: a big boat; every sail starts at (0, 0), its middle,
        # and a cast is refused with a toast until the character stands
        # ``edge`` s of walking from there.  edge_blocked: keys that lead
        # into something in the way.
        self.edge = edge
        self.edge_blocked = tuple(edge_blocked)
        self.place = [0.0, 0.0]
        self.walks = []
        self.edge_toasts = []
        self.unlocked = unlocked
        self.no_bar = no_bar
        self.delay = delay  # from the key to the game taking it
        # Until a fish's first HIT the game takes a press this much later
        # (live 4K long1: 0.078 s against 0.047 s after it).
        self.first_extra = first_extra
        self.hit_yet = False
        self.bird_at = bird_at  # a white bird over the float once, s after the cast
        # (from, seconds) after the cast a 「!」-like look that is no bite
        # (live 2K round 7 V1b f14, 1.83 s).
        self.ghost_bite = ghost_bite
        self.move_dialog = move_dialog  # sailing from the scene asks first
        if yellow is not None:
            # A weaker rod: a narrow yellow inside the blue.
            a, b = yellow
            self.YELLOW = ((a, b),)
            self.BLUE = ((a - 120, a), (b, b + 60))
        if zones is not None:
            self.BLUE, self.YELLOW = zones
        if speed is not None:
            self.SPEED = speed
        self.frame_gap = frame_gap  # s per screenshot (live 20-60 a second)
        # Live 天空島: after these fish (1 = first) the game went into a cast
        # charge instead of the result card; stuck_cast: the first cast's
        # Space stuck as held.  ignore_taps: presses a stuck charge ignores.
        self.stuck_after_fish = set(stuck_after_fish)
        # Live 4K 天空 12-13 fish 54: after these fish the last press became
        # a cast, no card: the line flies out ~1.5 s later and waits for a
        # bite.  A press with the line out reels it in (back to idle).
        self.cast_after_fish = set(cast_after_fish)
        # 2K 天空 12-14 s3 f97: the last hit as the countdown reached 0, the
        # server refused the catch: a notice with a lone 確認 over the boat,
        # no card; H and Space do nothing under it.
        self.refused_fish = set(refused_fish)
        self.notices_closed = 0
        # ... and after its 確認 the boat stayed without its HUD: H, Space
        # and taps do nothing, Esc opens 返回碼頭 (2K 12-14 13:37-13:51).
        self.notice_hud_gone = notice_hud_gone
        # YES-BD2 #184: what the game goes on with once the notice is closed
        # ("card": the fish counts after all, "bar": it is still on).
        self.notice_then = notice_then
        # Presses the first result card takes to go (#184 12-24 23:30: 7).
        self.card_taps = card_taps
        # Minutes of the sail left when the run starts (None: the fixtures' text).
        self.sail_minutes = sail_minutes
        self.sail_from = clock()
        self.sails = 0
        self.reeled = 0
        self.stuck_cast = stuck_cast
        self.ignore_taps = ignore_taps
        self.charge_releases = 0
        self.toggle_on = not traditional  # the 简中 frame had it on already
        self.casts = self.landed = self.escaped = self.sold = 0
        self.lost_presses = self.misses = self.frozen_presses = self.green_presses = 0
        self.hits = {"blue": 0, "yellow": 0, "green": 0}
        # 維持命中區: ((left square), (right square)); down in the square the
        # cursor reaches first, up past it before the other one (巴哈).
        self.HOLDS = tuple(holds)
        self.taps_on_hold = 0
        self.watched_holds = []  # how long each watched hold kept the key down
        # 冰凍: this long into the first bar the cursor freezes in ice that
        # three presses break; until then the bar shows the real ice crop.
        self.ice_at = ice_at
        # 游标看不到: (from, seconds) into the first bar the cursor is not
        # drawn (it runs on); the ring and the zones stay.
        self.hide = hide
        self.hidden_presses = 0
        # Live 2K round 4 (L1 f225): a cast ~1 s after the coin pill slid in
        # did nothing (no charge ring), ~1 in 5.  Casts this soon after the
        # scene went idle are ignored.
        self.deaf = deaf
        self.idle_since = 0.0
        self.deaf_casts = []  # when an ignored cast came
        self.cast_times = []
        self.iced = False
        self.ice_taps = 0
        # (from, seconds) into each bar something that looks like the ice
        # shows and goes (live 4K round 10: a 龍捲風, a hit's splash).
        self.ice_flash = ice_flash
        self.splash = splash  # (from, to) s after each hit the bar looks iced
        self.trap_link_clicks = 0
        # The spot: where the boat is, which one the map's side panel shows,
        # how far the map was dragged (pins are only where SPOTS says once at
        # the bottom-right end) and whether the map came from the scene.
        # pin_dy: the pins sit that much lower (live: 14-24 px higher once).
        self.spot = self.map_spot = spot
        self.drags = 0
        self.map_from_scene = False
        # The scene's spot name unread this many times (2K 12-15 09:30: 「-」).
        self.spot_unread = spot_unread
        self.map_backs = 0
        self.grey_moves = 0
        self.pin_dy = pin_dy
        self.pin_clicks = 0
        # The bag (live 2K 12-10): unlocked 一般 / 稀有 fish, the 筛选 pick
        # (kept between visits), its drop-down; filter_stuck: picks ignored.
        self.rare = rare
        self.legend = legend  # unlocked 传说 (the 8 MAX 美人鱼 are locked)
        self.filter = "all"
        self.filter_open = False
        self.filter_scroll = 0  # 1: dragged up, 传说 shows, 全体 does not
        self.filter_stuck = filter_stuck
        self.sold_kinds = []
        self.legend_sold = 0
        # 面鱼饵: how many (None = the key does nothing), the effect's end.
        self.baits = baits
        self.bait_until = 0.0
        self.baits_used = 0
        self.bait_toast_until = 0.0
        self.bait_clicks_after = 0
        self.game_auto = game_auto
        # The shop (live 2K 繁中 round 9f shop/): T → 贩售 page → 购买 tab →
        # 面鱼饵 → the buy box (starts at 1, MIN → 0, +10 → next ten, MAX
        # 100).  buy_ask: a 「是否购买」 ask after 购买 (not seen live yet);
        # buy_ignored: 购买 does nothing.
        self.buy_ask = buy_ask
        self.buy_ignored = buy_ignored
        self.silver = silver
        self.buy_qty = 1
        self.bought = 0
        self.buy_presses = 0

    # ---- time ----------------------------------------------------------

    def tick(self, seconds):
        self.clock.t += seconds
        now = self.clock()
        if self.state == "waiting" and now - self.cast_at >= self.bite_after:
            self.state = "bite"
        if self.state == "bar" and self.ice_at is not None and now - self.bar_start >= self.ice_at:
            self.ice_at, self.iced = None, True
        if self.state == "bar" and now - self.bar_start >= self.countdown:
            self.state, self.until = "escape_anim", now + 0.5
        timed = {
            "loading_dock": "dock",
            "loading_scene": "hud_in",
            "hud_in": "idle",
            "landing": "result",
            "fade": "hud_in",
            "escape_anim": "idle",
            "loading_home": "home",
        }
        while self.state in timed and now >= self.until:
            nxt = timed[self.state]
            if self.state == "loading_scene":
                self.sails += 1
                self.place = [0.0, 0.0]
                self.sail_from, self.sail_minutes = now, 360 if self.sail_minutes is not None else None
            self.state = nxt
            if nxt == "idle":
                self.idle_since = self.until
            self.until = now + {"hud_in": 0.5, "result": 0.0}.get(nxt, 0.0)

    def go(self, state, after):
        self.state, self.until = state, self.clock() + after

    # ---- the bar -------------------------------------------------------

    def cursor(self, at=None):
        t = (self.clock() if at is None else at)
        run_from, run_x = self.run_from, self.run_x
        if t < self.taken_at:
            # The key is still on its way: the cursor runs as before.
            run_from, run_x = self.before
        elif t < self.frozen_until:
            return self.frozen_x
        left, right = planner.CURSOR_LEFT, planner.CURSOR_RIGHT
        span = right - left
        d = ((t - run_from) * self.SPEED + (run_x - left)) % (2 * span)
        return left + d if d < span else right - (d - span)

    def frame(self):
        # A screenshot shows the game half way through the grab (the tool
        # counts a frame's age as half the grab, live 20-60 a second).
        self.tick(self.frame_gap / 2)
        shot = self._shot()
        if self.repeat_every and self.state == "bar":
            self._shots += 1
            if self._shots % self.repeat_every == 0 and self._last_shot is not None:
                shot = self._last_shot.copy()
            self._last_shot = shot
        self.tick(self.frame_gap / 2)
        return shot

    def _shot(self):
        if self.state == "bite":
            return BITE.copy()
        if self.state == "waiting":
            if self.bird_at is not None and abs(self.clock() - self.cast_at - self.bird_at) < 0.02:
                return BITE.copy()
            if self.ghost_bite is not None:
                start, seconds = self.ghost_bite
                if 0 <= self.clock() - self.cast_at - start < seconds:
                    return BITE.copy()
            return WATER.copy()
        if self.state == "bar" and self.iced:
            frame = bar_frame(cursor=None, blue=self.BLUE, yellow=self.YELLOW, holds=self.HOLDS)
            frame[860:990, 600:840] = ICE
            return frame
        if self.state == "bar" and self.ice_flash and 0 <= self.clock() - self.bar_start - self.ice_flash[0] < self.ice_flash[1]:
            frame = bar_frame(cursor=int(self.cursor()), blue=self.BLUE, yellow=self.YELLOW, holds=self.HOLDS)
            frame[860:990, 600:840] = ICE
            return frame
        if self.state == "bar" and self.splash and self.taken_at and self.splash[0] <= self.clock() - self.taken_at < self.splash[1]:
            frame = bar_frame(cursor=None, blue=self.BLUE, yellow=self.YELLOW, holds=self.HOLDS)
            frame[860:990, 600:840] = ICE
            return frame
        if self.state == "bar" and self._hidden():
            frame = bar_frame(cursor=None, blue=self.BLUE, yellow=self.YELLOW, holds=self.HOLDS)
            frame[860 : 860 + RING.shape[0], 600 : 600 + RING.shape[1]] = RING
            return frame
        if self.state == "bar":
            return bar_frame(cursor=int(self.cursor()), blue=self.BLUE, yellow=self.YELLOW, holds=self.HOLDS)
        if self.state == "charging":
            # The arc fills and empties about twice a second.
            phase = (self.clock() * 2.0) % 1.0
            return (RING_EMPTY if phase < 0.15 else RING_LOW if phase < 0.35 else RING_FULL).copy()
        if self.state in ("bag", "select"):
            return self._bag_shot()
        return WATER.copy()

    def _hidden(self, at=None):
        if self.hide is None:
            return False
        t = (self.clock() if at is None else at) - self.bar_start
        return self.hide[0] <= t < self.hide[0] + self.hide[1]

    def on_screen(self):
        """Unlocked fish the 筛选 shows."""
        return {"all": self.unlocked + self.rare + self.legend, "normal": self.unlocked, "rare": self.rare, "legend": self.legend}[self.filter]

    def _bag_shot(self):
        picked = self.state == "select" and self.toggle_on
        left = self.on_screen()
        if self.filter == "all":
            name = "grid_all"  # the 美人鱼 are always there
        else:
            name = f"grid_{self.filter}" if left else "grid_empty"
        if picked and name != "grid_empty":
            name += "_picked"
        frame = GRIDS[name].copy()
        if self.state == "select":
            toggle = cv2.imread(str(FIXTURES / ("toggle_tw_on.png" if self.toggle_on else "toggle_tw_off.png")))
            x, y = TOGGLE_ROI
            frame[y : y + toggle.shape[0], x : x + toggle.shape[1]] = toggle
        return frame

    # ---- OCR -----------------------------------------------------------

    def lines(self):
        if self.state in ("waiting", "bite", "bar", "landing", "escape_anim", "charging"):
            return self.words["line_out"]
        if self.state == "move":
            if self.traditional:
                return [[960, 410, "移動到釣魚地點"], [960, 493, "淺海沿岸"], [960, 531, "確定要前往已選擇的釣魚地點嗎？移動時，目前套用的"], [960, 646, "確認"]]
            # Live 4K 简中 2026-12-09 (深渊巨口 → 天空岛).
            return [[960, 410, "前往钓鱼地区"], [960, 493, "天空岛"], [960, 531, "是否前往所选钓鱼地区？移动时，当前使用的钓鱼消耗品将全部失效。"], [958, 645, "确认"]]
        if self.state in ("bag", "select") and self.filter_open:
            # Live 2K 繁中: OCR read 「一般」 as 「般」 3 times of 3.
            names = ("全體", "般", "稀有", "傳說") if self.traditional else ("全体", "一般", "稀有", "传说")
            base = self.words["selected" if self.state == "select" and self.toggle_on else self.state]
            shown = names[self.filter_scroll : self.filter_scroll + 3]
            return base + [[1648, y, name] for y, name in zip(self.FILTER_YS, shown)]
        if self.state == "select" and self.toggle_on:
            return self.words["selected"]
        if self.state == "bait":
            if self.traditional:
                return [[960, 328, "注意"], [960, 410, "是否使用1個面魚餌？"], [960, 648, "效果將持續15分鐘。"], [849, 726, "取消"], [1069, 726, "確認"]]
            return [[960, 328, "注意"], [960, 410, "是否使用1个面鱼饵？"], [960, 648, "效果将持续15分钟。"], [849, 726, "取消"], [1069, 726, "确认"]]
        if self.state == "bait_shop":
            # Not seen live: no bait left might offer the shop instead.
            return [[960, 328, "注意"], [960, 410, "道具不足，是否前往商店購買？" if self.traditional else "道具不足，是否前往商店购买？"], [849, 726, "取消"], [1069, 726, "確認" if self.traditional else "确认"]]
        if self.state == "idle" and self.game_auto:
            # Live 2K T3: no coin pill / HUD while the game fishes itself.
            x, y, w, h = scene.IDLE_COINS_ROI
            hud = [line for line in self.words["idle"] if not (x <= line[0] <= x + w and y <= line[1] <= y + h)]
            return hud + [[1764, 996, "結束自動釣魚" if self.traditional else "结束自动钓鱼"]]
        if self.state == "idle" and self.clock() < self.bait_toast_until:
            # Live 2K T2: 「已使用1個面魚餌」 shows a moment after 确认.
            return self.words["idle"] + [[960, 420, "已使用1個面魚餌" if self.traditional else "已使用1个面鱼饵"]]
        if self.state in ("shop_sell", "shop_buy", "buy_box", "buy_ask"):
            tw = self.traditional
            out = [[317, 52, "商店"], [237, 138, "販售" if tw else "出售"], [237, 236, "購買" if tw else "购买"], [1808, 54, "10/10"]]
            if self.state != "shop_sell":
                # Live 4K 简中 round 10: the shop calls it 饵团.
                out += [[517, 268, "面魚餌" if tw else "饵团"], [523, 298, "300"], [860, 268, "調節呼吸" if tw else "调节呼吸"], [860, 298, "購買完成" if tw else "购买完成"]]
            if self.state in ("buy_box", "buy_ask"):
                q = self.buy_qty
                out += [
                    [553, 353, "面魚餌" if tw else "饵团"],
                    [700, 632, f"{q}個" if tw else f"{q}个"],
                    [783, 632, f"{q * scene.BAIT_PRICE:,}"],
                    [1253, 690, "可購買1個" if tw else "可购买1个"],
                    [1254, 734, "購買" if tw else "购买"],
                ]
            if self.state == "buy_ask":
                out += [[960, 410, "是否購買？" if tw else "是否购买？"], [849, 660, "取消"], [1069, 660, "確認" if tw else "确认"]]
            return out
        if self.state == "notice":
            if self.traditional:
                return [[960, 516, "魚的體力尚未耗盡。，error:150402"], [960, 593, "確認"]]
            return [[960, 516, "鱼的体力尚未耗尽。，error:150402"], [960, 593, "确认"]]
        if self.state == "auto_result":
            return self.words["idle"] + [[960, 316, "自動釣魚結果" if self.traditional else "自动钓鱼结果"]]
        if self.state == "idle" and self.edge_toasts and self.clock() - self.edge_toasts[-1] < 2.0:
            text = "目前位置無法拋竿，請到船邊再試一次。" if self.traditional else "当前位置无法抛竿。请移至船边重新尝试。"
            return self.spot_named(self.words["idle"] + [[955, 238, text]], self.spot)
        if self.state == "idle" and self.clock() < self.bag_toast_until:
            text = "背包已滿，請清理背包。" if self.traditional else "背包已满，请清理背包。"
            return self.spot_named(self.words["idle"] + [[960, 235, text]], self.spot)
        if self.state == "map":
            return self.spot_named(self.words["map"], self.map_spot)
        lines = self.spot_named(self.words.get(self.state, []), self.spot)
        if self.state == "idle" and self.spot_unread > 0:
            self.spot_unread -= 1
            name = (SPOT_TW if self.traditional else SPOT_CN)[self.spot]
            lines = [line for line in lines if name not in line[2]]
        return lines

    def spot_named(self, lines, spot):
        # The fixtures were read on 濃霧湖/烟波湖 (the map panel read 濃雾湖).
        name = (SPOT_TW if self.traditional else SPOT_CN)[spot]
        out = []
        for x, y, text in lines:
            for base in ("濃霧湖", "濃雾湖", "烟波湖"):
                text = text.replace(base, name)
            out.append([x, y, text])
        return out

    def boxes(self, _frame, roi, _name):
        self.tick(0.02)
        out = []
        for x, y, text in self.lines():
            if text == "匯109" and self.baits is not None:
                text = f"匯{self.baits}"  # the bait pill right of the coins
            if roi is not None and not (roi[0] <= x <= roi[0] + roi[2] and roi[1] <= y <= roi[1] + roi[3]):
                continue
            if self.sail_minutes is not None and scene.minutes_left(text) is not None:
                left = max(0, int(self.sail_minutes - (self.clock() - self.sail_from) / 60))
                h, m = divmod(left, 60)
                text = f"剩下{h}小時{m}分鐘" if self.traditional else f"还剩{h}小时{m}分钟"
            width = 18.0 * len(text.strip())
            out.append(
                SimpleNamespace(
                    name=game_text.to_tool_text(text, self.traditional), x=x - width / 2, y=y - 15, width=width, height=30
                )
            )
        return out

    # ---- input ---------------------------------------------------------

    def key(self, code, seconds, until=None):
        if chr(code) in "WASD":
            self.walk(chr(code).lower(), seconds, until)
            return True
        if until is not None:
            # Held while the tool watches the screen: each look is a frame.
            down = self.clock()
            wait_for(until, seconds, sleep=lambda _s: None, poll=0.0, clock=self.clock)
            self.watched_holds.append(self.clock() - down)
            seconds = self.clock() - down
        else:
            self.tick(seconds)
        if code == task_file.SPACE:
            # The game takes the key as it goes down (a held one too).
            self.space(held=seconds)
        elif code == scene.BAG_KEY and self.state in ("idle", "bag_full"):
            self.state = "bag"
        elif code == scene.ANCHOR_KEY and self.state == "idle":
            self.state = "anchor"
        elif code == scene.BAIT_KEY and self.state == "idle" and self.baits is not None:
            if self.clock() >= self.bait_until:
                self.state = "bait" if self.baits > 0 else "bait_shop"
        elif code == scene.SHOP_KEY and self.state == "idle":
            self.state = "shop_sell"
        elif code == task_file.ESC and self.state == "nohud":
            self.state = "anchor"
        elif code == task_file.ESC and self.state == "idle" and self.game_auto:
            self.game_auto = False
            self.state = "auto_result"
        return True

    def walk(self, key, seconds, until=None):
        """A step each look: the cast button is watched while the key is down."""
        axis, sign = {"w": (1, 1), "s": (1, -1), "a": (0, -1), "d": (0, 1)}[key]
        self.facing = key
        gone = 0.0
        while gone < seconds - 1e-9:
            step = min(0.05, seconds - gone)
            self.tick(step)
            gone += step
            if self.edge is not None and key not in self.edge_blocked and self.state == "idle":
                self.place[axis] = max(-self.edge, min(self.edge, self.place[axis] + sign * step))
            if until is not None and until():
                break
        self.walks.append((key, round(gone, 2)))

    def _buy(self):
        cost = self.buy_qty * scene.BAIT_PRICE
        if not self.buy_ignored and self.buy_qty > 0 and self.silver >= cost:
            self.baits += self.buy_qty
            self.bought += self.buy_qty
            self.silver -= cost
        self.state = "shop_buy"

    def at_edge(self):
        return self.edge is None or max(map(abs, self.place)) >= self.edge - 0.01

    def space(self, held=0.0):
        now = self.clock()
        s = self.state
        if self.game_auto:
            return  # the game fishes by itself
        if s == "charging":
            if self.ignore_taps > 0:
                self.ignore_taps -= 1
                return
            # The held Space let go: the line goes out.
            self.casts += 1
            self.charge_releases += 1
            self.state, self.cast_at = "waiting", now
            return
        if s == "idle":
            if not self.at_edge():
                self.edge_toasts.append(now)
                return
            if self.bag_full_after is not None and self.casts >= self.bag_full_after:
                # Live 2K 12-10: no cast, a toast top middle for ~2 s.
                self.bag_toast_until = now + 2.0
                return
            if self.stuck_cast:
                self.stuck_cast = False
                self.state = "charging"
                return
            if now - self.idle_since < self.deaf:
                self.deaf_casts.append(now)
                return
            self.casts += 1
            self.cast_times.append(now)
            self.state, self.cast_at = "waiting", now
        elif s == "bite":
            # no_bar: True every cast, a number for the first that many.
            if self.no_bar is True or (self.no_bar and self.casts <= self.no_bar):
                self.go("hud_in", 0.5)
                return
            self.state = "bar"
            self.bar_start = self.run_from = now
            self.run_x = planner.CURSOR_LEFT + 6
            self.frozen_until = self.taken_at = 0.0
            self.hp = self.hp_full
            self.hit_yet = False
        elif s == "bar" and self.iced:
            self.ice_taps += 1
            if self.ice_taps >= 3:
                # Broken: the cursor runs again from the left end.
                self.iced = False
                self.run_from, self.run_x = now, planner.CURSOR_LEFT + 6
                self.frozen_until = self.taken_at = 0.0
        elif s == "bar":
            at = now - held + self.delay + (0.0 if self.hit_yet else self.first_extra)
            if at < self.frozen_until:
                self.frozen_presses += 1
                return
            if self._hidden(now - held):
                self.hidden_presses += 1
            x = self.cursor(at)
            kind = None
            for (a, b), (c, d) in self.HOLDS:
                if not a <= x < d:
                    continue
                up_at = now + self.delay
                x_up = self.cursor(up_at)
                # Down in the first square, up in the other one (live 4K
                # 8fc9615: up in the band was a MISS).
                if self.cursor(at + 0.005) > x:
                    good = a <= x < b and c <= x_up < d
                else:
                    good = c <= x < d and a < x_up <= b
                if not good:
                    self.taps_on_hold += 1
                    self.misses += 1
                    return
                self.hits["green"] += 1
                self.hp -= 2
                if self.hp <= 0:
                    self.landed += 1
                    self.go("landing", 2.5)
                    return
                self.before, self.taken_at = (self.run_from, self.run_x), up_at
                self.frozen_until, self.frozen_x = up_at + 0.45, x_up
                self.run_from, self.run_x = up_at + 0.45, planner.CURSOR_LEFT + 6
                return
            if any(a <= x < b for a, b in self.YELLOW):
                kind = "yellow"
            elif any(a <= x < b for a, b in self.BLUE):
                kind = "blue"
            if kind is None:
                self.misses += 1
                return
            self.hits[kind] += 1
            self.hit_yet = True
            self.hp -= 2 if kind == "yellow" else 1
            if self.hp <= 0:
                self.landed += 1
                if self.landed in self.stuck_after_fish:
                    self.state = "charging"
                    return
                if self.landed in self.cast_after_fish:
                    self.casts += 1
                    self.state, self.cast_at = "waiting", now + 1.5
                    return
                if self.landed in self.refused_fish:
                    self.refused_fish.discard(self.landed)
                    self.landed -= 1
                    self.go("notice", 0.0)
                    return
                self.go("landing", 2.5)
                return
            # Freeze from when the game takes the key, then the cursor starts
            # again from the left end.
            self.before, self.taken_at = (self.run_from, self.run_x), at
            self.frozen_until, self.frozen_x = at + 0.45, x
            self.run_from, self.run_x = at + 0.45, planner.CURSOR_LEFT + 6
        elif s == "result":
            self.go("fade", 0.6)
        elif s == "waiting":
            self.lost_presses += 1
            self.reeled += 1
            self.go("hud_in", 0.5)
        else:
            self.lost_presses += 1

    def pin_at(self, p):
        for index, (_name, _words, (px, py)) in enumerate(scene.SPOTS):
            if near(p, px, py + self.pin_dy, slack=10):
                return index
        return None

    def drag(self, start, end, duration=0.7, after_sleep=0.0):
        self.tick(duration + after_sleep)
        if self.state == "map" and start[0] < 1350 and end[0] > start[0] and end[1] > start[1]:
            self.drags += 1
        if self.state in ("bag", "select") and self.filter_open and start[0] > 1430:
            self.filter_scroll = 1 if end[1] < start[1] else 0
        return True

    def click(self, x, y, after_sleep=0.0):
        self.tick(0.02 + after_sleep)
        p = (x, y)
        s = self.state
        if s == "result":
            self.card_taps -= 1
            if self.card_taps <= 0:
                self.go("fade", 0.6)
        elif s == "notice" and near(p, 960, 593, 40):
            self.notices_closed += 1
            if self.notice_hud_gone:
                self.state = "nohud"
            elif self.notice_then == "card":
                self.landed += 1
                self.go("landing", 1.7)
            elif self.notice_then == "bar":
                self.hp, self.state = 1, "bar"
                self.bar_start = self.clock()
            else:
                self.go("fade", 0.6)
        elif s == "settle" and 500 <= x <= 540 and 835 <= y <= 875:
            self.trap_link_clicks += 1
            self.go("loading_dock", 1.0)
        elif s == "dock" and near(p, 1757, 1018):
            # From the 码头 the map opens at its top-left end on 烟波湖.
            self.state, self.map_spot, self.drags, self.map_from_scene = "map", 0, 0, False
        elif s == "idle" and near(p, *scene.CHANGE_SPOT_POINT, slack=20):
            self.state, self.map_spot, self.drags, self.map_from_scene = "map", self.spot, 0, True
        elif s == "map" and x < 1350 and self.drags >= scene.MAP_DRAGS and self.pin_at(p) is not None:
            self.pin_clicks += 1
            self.map_spot = self.pin_at(p)
        elif s == "dock" and near(p, *scene.DOCK_HOME_POINT, slack=20):
            self.go("loading_home", 1.0)
        elif s == "map" and near(p, *scene.MAP_BACK_POINT, slack=20):
            self.map_backs += 1
            self.state = "idle" if self.map_from_scene else "dock"
        elif s == "map" and near(p, 1653, 1018) and self.map_from_scene and self.map_spot == self.spot:
            self.grey_moves += 1  # 移动 is grey on the boat's own spot
        elif s == "map" and near(p, 1653, 1018):
            if self.move_dialog or (self.map_from_scene and self.map_spot != self.spot):
                self.state = "move"
            else:
                self.spot = self.map_spot
                self.go("loading_scene", 5.0)
        elif s == "move" and near(p, 960, 646, 30):
            self.spot = self.map_spot
            self.go("loading_scene", 5.0)
        elif s == "idle" and near(p, *scene.ANCHOR_POINT, slack=20):
            self.state = "anchor"
        elif s == "anchor" and (near(p, 1069, 626, 30) or near(p, 1068, 645, 30)):
            self.go("loading_dock", 4.0)
        elif s in ("idle", "bag_full") and near(p, *scene.BAG_POINT, slack=20):
            self.state = "bag"
        elif s in ("bag", "select") and near(p, *scene.FILTER_POINT, slack=15):
            self.filter_open = not self.filter_open
        elif s in ("bag", "select") and self.filter_open and any(near(p, 1648, y, 25) for y in self.FILTER_YS):
            row = min(range(3), key=lambda i: abs(self.FILTER_YS[i] - y))
            kind = ("all", "normal", "rare", "legend")[row + self.filter_scroll]
            self.filter = self.filter if self.filter_stuck else kind
        elif s == "bait" and near(p, 1069, 726, 30):
            self.baits -= 1
            self.baits_used += 1
            self.bait_until = self.clock() + 900.0
            self.bait_toast_until = self.clock() + 3.0
            self.state = "idle"
        elif s == "idle" and near(p, 1069, 726, 30):
            self.bait_clicks_after += 1  # 确认 pressed again on the scene
        elif s in ("bait", "bait_shop") and near(p, 849, 726, 30):
            self.state = "idle"
        elif s == "bait_shop" and near(p, 1069, 726, 30):
            self.state = "shop"
        elif s in ("shop_sell", "shop_buy") and near(p, *scene.SHOP_TAB_POINT, slack=20):
            self.state = "shop_buy"
        elif s == "shop_buy" and near(p, *scene.BAIT_CELL_POINT, slack=30):
            self.state, self.buy_qty = "buy_box", 1
        elif s in ("shop_sell", "shop_buy") and near(p, *scene.SHOP_BACK_POINT, slack=20):
            self.go("hud_in", 0.0)
        elif s == "buy_box" and near(p, *scene.BUY_MIN_POINT, slack=20):
            self.buy_qty = 0
        elif s == "buy_box" and near(p, *scene.BUY_PLUS10_POINT, slack=20):
            self.buy_qty = min(100, (self.buy_qty // 10 + 1) * 10)
        elif s == "buy_box" and near(p, *scene.BUY_PLUS_POINT, slack=15):
            self.buy_qty = min(100, self.buy_qty + 1)
        elif s == "buy_box" and near(p, *scene.BUY_MINUS_POINT, slack=15):
            self.buy_qty = max(0, self.buy_qty - 1)
        elif s == "buy_box" and near(p, *scene.BUY_CLOSE_POINT, slack=20):
            self.state = "shop_buy"
        elif s == "buy_box" and near(p, *scene.BUY_POINT, slack=30):
            self.buy_presses += 1
            if self.buy_ask:
                self.state = "buy_ask"
            else:
                self._buy()
        elif s == "buy_ask" and near(p, 1069, 660, 30):
            self._buy()
        elif s == "auto_result" and near(p, *scene.GAME_AUTO_RESULT_CLOSE, slack=20):
            self.state = "idle"
        elif s == "bag" and self.filter_open:
            pass  # 一键出售 does nothing with the drop-down open
        elif s == "bag" and near(p, 1682, 1004):
            self.state = "select"
        elif s == "bag" and near(p, *scene.BAG_BACK_POINT, slack=20):
            self.go("hud_in", 0.0)
        elif s == "select" and near(p, *scene.SELECT_ALL_POINT, slack=15):
            self.toggle_on = not self.toggle_on
        elif s == "select" and near(p, *scene.SELECT_OK_POINT, slack=15) and self.toggle_on and self.on_screen():
            self.state = "sell_confirm"
        elif s == "select" and near(p, *scene.SELECT_CANCEL_POINT, slack=15):
            self.state = "bag"
        elif s == "sell_confirm" and (near(p, 1079, 677, 30) or near(p, 1078, 639, 30)):
            self.sold_kinds.append(self.filter)
            if self.filter == "all":
                self.legend_sold += 1  # the unlocked 482 cm 传说 goes too
            if self.filter in ("all", "normal"):
                self.sold += self.unlocked
                self.unlocked = 0
            if self.filter in ("all", "rare"):
                self.sold += self.rare
                self.rare = 0
            if self.filter == "legend":
                self.legend_sold += self.legend
                self.legend = 0
            self.bag_full_after = None
            self.toggle_on = False
            self.state = "bag"


def fake_task(game, clock, count=3, sell=True, home=True, spot=None, **options):
    task = object.__new__(task_file.FishingTask)
    task.config = {task_file.SELL_KEY: sell, task_file.HOME_KEY: home, **options}
    task.rounds_limit = count
    task._start_after_login = False
    task.notes = []
    task.notification = lambda message, **_k: task.notes.append(message)
    if spot is not None:
        task.config[task_file.SPOT_KEY] = spot
    task.drag_client = game.drag
    task.capture_frame = game.frame
    task.next_frame = game.frame
    task._boxes = game.boxes
    task._send_game_key = game.key
    task._click_reference = game.click
    task.cast_lit = lambda _frame: game.at_edge()
    task._screen_black = lambda _frame: game.state == "black"  # the made-up frames are mostly black
    task.sleep = lambda seconds: game.tick(max(0.0, float(seconds)))
    task.info = {}
    task.info_set = lambda key, value: task.info.__setitem__(key, value)
    task.log_info = lambda *_a, **_k: None
    task.log_warning = lambda *_a, **_k: None

    def home(_name, timeout=None, **_k):
        game.tick(min(timeout or 3.0, 3.0) if game.state == "loading_home" else 0.1)
        return game.state == "home"

    task._wait_for_home_confirmation = home

    def open_settle():
        if game.state != "home":
            return False
        game.state = "settle"
        return True

    task._open_daily_settle = open_settle
    task._find_settle_row = lambda row: 834.0 if game.state == "settle" else None
    task._settle_list_boxes = lambda: game.boxes(None, daily_settle.LIST_ROI, "list")
    def recover_home():
        # The general recovery (recovery.recover_to_home): back on 主页.
        game.recovered_home = getattr(game, "recovered_home", 0) + 1
        game.state = "home"
        return True

    task._recover_home = recover_home
    task._reset_counts()
    return task


class FishingRunTest(unittest.TestCase):
    def run_task(self, count=3, sell=True, home=True, want_spot=None, options=None, **kw):
        clock = Clock()
        game = FakeGame(clock, **kw)
        task = fake_task(game, clock, count=count, sell=sell, home=home, spot=want_spot, **(options or {}))
        with mock.patch.object(task_file, "monotonic", clock):
            result = task.run()
        return result, task, game

    def test_from_home_fishes_and_goes_home_on_both_clients(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=3, traditional=traditional, start="home")
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(1, game.trap_link_clicks)
                self.assertEqual((3, 3, 3), (task.rounds, task.caught, game.landed))
                self.assertEqual(0, game.misses)
                self.assertEqual(0, game.frozen_presses)
                self.assertEqual("home", game.state)

    def test_hours_are_up(self):
        """Leo 2026-12-22: no number of casts; 「钓几小时」 ends after the fish it is on."""
        options = {task_file.STOP_KEY: task_file.STOP_HOURS, task_file.HOURS_KEY: 1}
        with mock.patch.object(task_file, "fish_hours", return_value=0.5 / 60):  # half a minute
            ok, task, game = self.run_task(count=None, options=options)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertGreater(task.rounds, 1)
        self.assertEqual(task.rounds, task.info["钓鱼"])
        self.assertRegex(task.info["收竿"], r"^\d\d:\d\d$")
        self.assertEqual("home", game.state)
        self.assertEqual([task.info["状态"]], task.notes)

    def test_stops_when_the_bag_is_full(self):
        options = {task_file.STOP_KEY: task_file.STOP_FULL, task_file.NOTIFY_KEY: False}
        ok, task, game = self.run_task(count=None, bag_full_after=2, options=options)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((2, 0), (task.rounds, task.sales))
        self.assertIn("背包满了", task.info["状态"])
        self.assertEqual("home", game.state)
        self.assertEqual([], task.notes)  # 停下来通知我 is off

    def test_the_hours_go_on_after_a_login(self):
        task = fake_task(FakeGame(Clock()), Clock(), count=0)
        task.config[task_file.STOP_KEY] = task_file.STOP_HOURS
        task._carry_counts, task._fish_until = (5, 4, 1, 0), 777.0
        task._enter_with_retry = lambda: False
        task._wait_for_login = lambda keep_counts: True
        with mock.patch.object(task_file, "monotonic", lambda: 500.0):
            task._run()
        self.assertEqual((5, 777.0), (task.rounds, task._fish_until))

    def test_never_presses_before_the_card_or_while_it_fades(self):
        # Live bug A: taps 1.2 s after the last hit were lost, the next cast
        # too, and the run waited 40 s on the card.
        ok, task, game = self.run_task(count=5)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(5, game.landed)
        self.assertEqual(5, game.casts)
        self.assertEqual(0, game.lost_presses)

    def test_no_press_into_the_frozen_bar(self):
        # Live bug B: a look 0.2 s after a hit saw the frozen cursor still on
        # blue and pressed again into a MISS.
        ok, task, game = self.run_task(count=3, hp=6)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.frozen_presses)
        self.assertEqual(0, game.misses)
        self.assertGreater(game.hits["yellow"], 0)

    def test_fast_cursor_never_presses_into_the_freeze(self):
        # A speed-up skill (live 冰霜/亞特蘭蒂斯 up to ~700 px/s): the cursor
        # still runs while the key travels, which read as "ran on after a
        # MISS" before the freeze, and the frozen cursor got a second press.
        ok, task, game = self.run_task(count=3, hp=6, speed=650.0, frame_gap=0.05, delay=0.13, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.frozen_presses)
        self.assertEqual(0, game.misses)

    def test_presses_again_soon_after_each_hit(self):
        # Leo 12-09 「打不完通常是不夠穩不夠快」: a big fish (12 HP), the yellow
        # far right of the first blue.  Waiting ~1.1 s for it every time (two
        # damage per 1.7 s cycle) loses to a blue per ~0.65 s; it waited.
        far = (((800, 950), (1190, 1225)), ((1150, 1190),))
        ok, task, game = self.run_task(count=1, hp=12, zones=far, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.misses)
        gaps = sorted(task.press_gaps)
        self.assertGreater(len(gaps), 6)
        self.assertLess(gaps[len(gaps) // 2], 0.8)
        self.assertIn("间隔中位", task.info.get("拉竿节奏", ""))

    def test_thin_yellow_line_of_an_old_rod(self):
        # Live 4K 舊釣竿 天空島: an 8 px yellow line apart from the blue (read
        # as the cursor's glow and dropped before: laps went by with no
        # press, 2 s each).
        # Only a 15 px blue tail left: the line is all there is to hit.  This
        # PC's first press is not late (first_extra 0): one MISS a fish at
        # most until that is learned.
        thin = (((1200, 1215),), ((1000, 1008),))
        ok, task, game = self.run_task(count=2, hp=8, zones=thin, speed=420.0, first_extra=0.0, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        # A 19 ms window at 420 px/s: the first presses come before the key
        # delay is learned from a hit.
        self.assertLessEqual(game.misses, 2)
        self.assertGreaterEqual(game.hits["yellow"], 6)

    def test_lone_yellow_line_with_a_blue_hits_the_blue(self):
        # Live 4K 天空島 經典竿: lone lines (12-15 px hit 74-85 %) cost a 3 s
        # MISS each time; 9/10 caught when they were left alone, 5/10 not.
        zones = (((880, 1000),), ((1100, 1115),))
        ok, task, game = self.run_task(count=2, hp=8, zones=zones, speed=350.0, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.misses)
        self.assertEqual(0, game.hits["yellow"])

    def test_prefers_yellow(self):
        ok, task, game = self.run_task(count=3, hp=4)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertGreater(game.hits["yellow"], game.hits["blue"])

    def test_narrow_yellow_of_a_weak_rod(self):
        # Leo 12-09 「我希望一碰到黃色區塊就可以釣起 現在好釣是因為我的釣竿是最好的」:
        # a 16 px yellow at 345 px/s, the key slower than assumed (130 ms):
        # the delay is learned from the frozen cursor and the yellow is hit.
        ok, task, game = self.run_task(count=6, hp=4, yellow=(1060, 1076), speed=345.0, delay=0.13, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.misses)
        # What is learned is the delay as seen from our own cursor estimate
        # (half a frame of age included), so close to, not exactly, 0.13.
        self.assertAlmostEqual(task.timing.delay, 0.13, delta=0.035)
        # The delay climbs 5 ms a hit (round 9c: a fast climb to a wrong
        # 112 ms pressed early), and only after three slow reads in a row
        # (round 9f), so the first few go to blue; a fish's first hit does
        # not teach it (judged ~30 ms later, live long1).
        self.assertGreaterEqual(game.hits["yellow"], 0.25 * (game.hits["yellow"] + game.hits["blue"]))

    def test_first_press_of_a_fish_allows_for_the_later_judging(self):
        # Live 4K long1: until a fish's first HIT the game takes a press ~30
        # ms later; with one delay the first presses went ~10 px far (3.3 %
        # MISS against 0.8 %).  A 16 px yellow at 360 px/s: 30 ms is 11 px.
        ok, task, game = self.run_task(count=6, hp=4, yellow=(1060, 1076), speed=360.0, delay=0.05, first_extra=0.03, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.misses)
        # The late first hits do not pull the common delay up.
        self.assertAlmostEqual(task.timing.delay, 0.05, delta=0.02)
        self.assertAlmostEqual(task.timing.first_extra, 0.03, delta=0.02)

    def test_a_pc_whose_first_press_is_not_late_learns_that(self):
        ok, task, game = self.run_task(count=6, hp=4, speed=360.0, delay=0.06, first_extra=0.0, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertLess(task.timing.first_extra, 0.015)
        self.assertLessEqual(game.misses, 2)

    def test_a_bird_over_the_float_is_not_a_bite(self):
        # Live 深渊岔口: white sea birds read as the 「!」 ~1 s after the cast.
        ok, task, game = self.run_task(count=2, bite_after=3.0, bird_at=1.0, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.lost_presses)
        self.assertEqual(2, game.landed)

    def test_a_stuck_cast_charge_is_let_go(self):
        # Live 2K: the game took Space as held, the charge ring cycling.
        ok, task, game = self.run_task(count=1, start="charging", home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(1, game.landed)

    def test_charge_stuck_after_the_minigame_is_let_go(self):
        # Live 天空島 a22e8c3 fish 7: the minigame closed straight into a
        # cast charge, no card; the next tap did not let it go and the run
        # waited 40 s for a bite.
        ok, task, game = self.run_task(count=3, stuck_after_fish=(1,), ignore_taps=1, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(1, game.charge_releases)
        self.assertEqual(1, task.unread)
        self.assertEqual(3, task.rounds)
        self.assertEqual(0, game.lost_presses)
        self.assertLess(game.clock() - 100.0, 60.0)

    def test_a_last_press_that_cast_the_line_goes_on_fishing(self):
        # Live 4K S2 天空 12-13 10:57 fish 54: a green hold ran over the end
        # of the fight and its rest cast the line, no card.  The run went
        # home by H (nothing happens with the line out) and stopped.
        ok, task, game = self.run_task(count=3, cast_after_fish=(1,), home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((3, 1), (task.rounds, task.unread))
        self.assertEqual(3, game.landed)
        self.assertEqual(0, task.recoveries)
        self.assertEqual(0, game.reeled)
        self.assertLess(game.clock() - 100.0, 60.0)

    def test_results_lost_twice_in_a_row_go_home(self):
        ok, task, game = self.run_task(count=4, cast_after_fish=(1, 2), home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(1, task.recoveries)
        # Left by the anchor (the line reeled in or its bite played first),
        # not by the general recovery.
        self.assertEqual(0, getattr(game, "recovered_home", 0))

    def test_a_refused_catch_notice_is_closed_and_fishing_goes_on_on_both_clients(self):
        # 2K 天空 12-14 13:34 s3 f97 (~6200 cm): the last hit as the
        # countdown reached 0 → 「魚的體力尚未耗盡。，error:150402」, no card.
        # The run waited 40 s for a bite under it, H did nothing, it stopped.
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=3, refused_fish=(1,), home=False, traditional=traditional)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(1, game.notices_closed)
                self.assertEqual((3, 2, 1), (task.rounds, task.caught, task.escaped))
                self.assertEqual(0, task.recoveries)
                self.assertLess(game.clock() - 100.0, 60.0)

    def test_a_boat_left_without_its_buttons_after_a_notice_sails_out_again(self):
        # 2K 12-14 13:37-13:51: after the 150402 notice the boat showed only
        # its top-left panel; H and taps did nothing, two segments stopped.
        # Esc opened 返回碼頭: 確認 → 碼頭 → sail out again.
        ok, task, game = self.run_task(count=3, refused_fish=(1,), notice_hud_gone=True, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((3, 2, 1), (task.rounds, task.caught, task.escaped))
        self.assertEqual(1, task.recoveries)
        self.assertGreaterEqual(game.sails, 1)
        # No 40 s wait for a bite on a line that is not out.
        self.assertLess(game.clock() - 100.0, 60.0)

    def test_a_notice_left_over_the_boat_is_closed_before_fishing(self):
        clock = Clock()
        game = FakeGame(clock, start="notice")
        task = fake_task(game, clock)
        with mock.patch.object(task_file, "monotonic", clock):
            self.assertEqual("idle", task.settle_idle())
        self.assertEqual(1, game.notices_closed)

    def test_going_home_reels_in_a_line_left_out(self):
        clock = Clock()
        game = FakeGame(clock, start="waiting", bite_after=999)
        game.cast_at = clock()
        task = fake_task(game, clock)
        with mock.patch.object(task_file, "monotonic", clock):
            self.assertTrue(task.leave_to_home())
        self.assertEqual(1, game.reeled)
        self.assertEqual("home", game.state)

    def test_a_sail_running_out_sails_out_again_to_the_same_spot_on_both_clients(self):
        # Leo 12-14 「左上角使用時間如果到了 工具會處理嗎」: 6 h a sail.
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=12, sail_minutes=11, spot=5, home=False, traditional=traditional)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(1, task.sail_renewals)
                self.assertEqual(1, game.sails)
                self.assertEqual(5, game.spot)  # 天空岛 again, not 烟波湖 from the 码头
                self.assertEqual(12, game.landed)
                self.assertEqual(0, task.recoveries)

    def test_a_sail_of_its_own_is_timed_not_read(self):
        # Leo 12-14 「進圖後，釣個固定時間再退出」: the run's own clock from its
        # sail (here a 11-minute sail; the scene's text still says 5 h 59).
        with mock.patch.object(task_file, "SAIL_SECONDS", 11 * 60):
            ok, task, game = self.run_task(count=12, start="dock", want_spot="天空岛", home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(1, task.sail_renewals)
        self.assertEqual(2, game.sails)
        self.assertEqual(5, game.spot)
        self.assertEqual(12, game.landed)

    def test_plenty_of_sail_left_goes_on(self):
        ok, task, game = self.run_task(count=6, sail_minutes=300, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((0, 0), (task.sail_renewals, game.sails))

    def test_charge_stuck_on_the_cast_is_let_go(self):
        ok, task, game = self.run_task(count=1, stuck_cast=True, ignore_taps=1, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(1, game.charge_releases)
        self.assertEqual(1, game.landed)
        self.assertLess(game.clock() - 100.0, 30.0)

    def test_sailing_to_another_spot_confirms_the_move_on_both_clients(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=1, start="map", move_dialog=True, traditional=traditional, home=False)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(1, game.landed)

    def test_picks_the_set_spot_from_the_dock_on_both_clients(self):
        for traditional in (True, False):
            for index, (name, _words, _pin) in enumerate(scene.SPOTS):
                with self.subTest(traditional=traditional, spot=name):
                    ok, task, game = self.run_task(
                        count=1, start="dock", traditional=traditional, home=False, want_spot=name
                    )
                    self.assertTrue(ok, task.info.get("状态"))
                    self.assertEqual(index, game.spot)
                    self.assertEqual(1, game.landed)
                    self.assertEqual(0 if index == 0 else 1, game.pin_clicks)

    def test_moves_from_another_spot_in_the_scene_on_both_clients(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(
                    count=1, start="idle", spot=1, traditional=traditional, home=False, want_spot="天空岛"
                )
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(5, game.spot)
                self.assertEqual(1, game.landed)

    def test_already_on_the_set_spot_stays(self):
        ok, task, game = self.run_task(count=1, start="idle", spot=5, home=False, want_spot="天空岛")
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((5, 0, 0), (game.spot, game.drags, game.pin_clicks))

    def test_an_unread_spot_name_on_the_right_spot_goes_back_to_the_boat_on_both_clients(self):
        # 2K 12-15 09:30 s14: the name read 「-」, the map opened on 天空島
        # (the boat's spot), its 移动 grey: pressed twice, failed, and every
        # segment after failed on that map for 3 h.
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(
                    count=1, start="idle", spot=5, home=False, want_spot="天空岛", spot_unread=50, traditional=traditional,
                )
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual((5, 1, 0), (game.spot, game.map_backs, game.grey_moves))
                self.assertEqual(1, game.landed)

    def test_no_spot_set_stays_where_it_is(self):
        ok, task, game = self.run_task(count=1, start="idle", spot=3, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((3, 0), (game.spot, game.drags))

    def test_pins_a_little_off_are_found(self):
        ok, task, game = self.run_task(count=1, start="dock", home=False, want_spot="深渊巨口", pin_dy=-18)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(3, game.spot)

    def test_a_pin_that_never_takes_stops_with_why(self):
        ok, task, game = self.run_task(count=1, start="dock", home=False, want_spot="浅岸", pin_dy=60)
        self.assertFalse(ok)
        self.assertIn("浅岸", task.info.get("状态", "") + str(task.info))
        self.assertEqual(0, game.casts)

    @mock.patch.object(planner, "HOLD_ENABLED", False)
    def test_green_hold_zone_is_left_alone_when_off(self):
        hold = ((960, 1000), (1050, 1090))
        ok, task, game = self.run_task(count=1, hp=3, home=False, zones=(((800, 860),), ()), holds=(hold,))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((0, 0), (game.hits["green"], game.taps_on_hold))
        self.assertEqual(0, game.misses)

    def test_green_hold_is_held_to_the_far_square(self):
        # 維持命中區 only (no yellow that time): every hit a hold from one
        # square to the other, no taps on it.
        hold = ((960, 1000), (1050, 1090))
        ok, task, game = self.run_task(count=2, hp=6, home=False, zones=(((800, 840),), ()), holds=(hold,))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(2, game.landed)
        self.assertGreater(game.hits["green"], 0)
        self.assertEqual(0, game.taps_on_hold)
        self.assertLessEqual(game.misses, 1)
        self.assertTrue(game.watched_holds)

    def test_green_hold_lets_go_by_the_cursor_when_the_speed_read_is_low(self):
        # Live 2K round 6 深淵 經典竿: the three MISSed holds were planned on
        # a speed read ~20 % low (236-310 px/s), held 0.29-0.40 s, and came
        # up with the cursor at or past the far square's end.  The key now
        # comes up by watching the cursor run while held.
        hold = ((900, 940), (1020, 1060))
        real = planner.Speed.value.fget
        low = property(lambda speed: 0.8 * real(speed))
        for traditional in (True, False):
            with self.subTest(traditional=traditional), mock.patch.object(planner.Speed, "value", low):
                ok, task, game = self.run_task(
                    count=2, hp=6, home=False, traditional=traditional, zones=(((800, 840),), ()), holds=(hold,)
                )
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(2, game.landed)
                self.assertGreater(game.hits["green"], 0)
                self.assertEqual(0, game.taps_on_hold)
                self.assertEqual(0, game.misses)

    def test_ice_is_broken_with_three_presses(self):
        # Live 4K 寒霜海峡 經典竿: never pressed, the ice held 13.6 s and the
        # fish got away.
        ok, task, game = self.run_task(count=1, hp=4, home=False, ice_at=1.0)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(1, game.landed)
        self.assertGreaterEqual(game.ice_taps, 3)
        self.assertEqual(1, task.ice_breaks)
        self.assertEqual(0, game.misses)

    def test_a_hits_splash_is_not_tapped_as_ice(self):
        # 4K s76 f108 17:30:47: 0.73 s after a hit, 3 taps, 2 MISS, the fish got away.
        ok, task, game = self.run_task(count=1, hp=4, home=False, splash=(0.0, 0.85))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, task.ice_breaks)
        self.assertEqual(1, game.landed)

    def test_an_ice_look_alike_for_a_moment_is_not_tapped(self):
        # Live 4K round 10 (天空 f4): a 龍捲风 read as the ice for 0.2 s, 3 taps.
        ok, task, game = self.run_task(count=2, hp=4, home=False, ice_flash=(0.3, 0.2))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, task.ice_breaks)
        self.assertEqual(2, game.landed)

    def test_a_long_splash_away_from_the_running_cursor_is_not_tapped(self):
        # 2K s52 芙拉薇亞 f58 12.09 s: a hit's blue-white splash read as the
        # ice 0.44 s in one place while the cursor ran on: 3 taps, 2 MISS.
        ok, task, game = self.run_task(count=2, hp=4, home=False, ice_flash=(0.1, 3.0))  # the fake cursor runs ~200 px off the splash
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, task.ice_breaks)
        self.assertEqual(2, game.landed)

    def test_hidden_cursor_is_pressed_where_it_must_be(self):
        # Live 4K 寒霜海峡 裸海蝶 / 亞特蘭蒂斯 shells: the cursor unseen ~0.3-3 s
        # while it runs on; never pressed, a whole lap = FAIL (2 s).  Now one
        # press where its last speed puts it, well inside a zone.
        for hide in ((0.12, 1.4), (0.2, 0.9)):
            with self.subTest(hide=hide):
                ok, task, game = self.run_task(count=1, hp=6, home=False, hide=hide)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(1, game.landed)
                self.assertEqual(1, task.blind_presses)
                self.assertEqual(1, game.hidden_presses)
                self.assertEqual(0, game.misses)

    @unittest.skipUnless(planner.BLIND_TIMED, "timed blind presses are off (live 4K H1: 3 MISS of 7 judged)")
    def test_hidden_cursor_crossing_a_wide_blue_is_pressed_in_its_middle(self):
        # 4K long1 天空 芙拉薇亞 f107: hidden under ink while it crossed a
        # zone; a look never fell deep enough inside, FAIL.  Now the press
        # is timed for the middle from the speed (blues ≥30 px only: 2K
        # flavia_blind.md, 19 of 20 would have landed; yellows 15 of 35).
        ok, task, game = self.run_task(count=1, hp=2, home=False, hide=(0.12, 0.8), zones=(((940, 1010),), ()))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(1, game.landed)
        self.assertGreaterEqual(task.blind_presses, 1)
        self.assertGreaterEqual(game.hidden_presses, 1)
        self.assertEqual(0, game.misses)

    def test_a_short_plan_is_pressed_on_time_when_the_cursor_hides(self):
        # 4K long1 天空 芙拉薇亞 (90 lost laps labelled): 「0.17-0.29s 后到
        # yellow」, then ink over the cursor and no press, while the frames
        # show it inside the yellow at the planned moment.  Kept only at
        # the fish's own measured speed (known after two runs): the third
        # approach hides.
        ok, task, game = self.run_task(count=1, hp=8, home=False, hide=(3.05, 0.45), zones=((), ((1000, 1030),)))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(1, game.landed)
        self.assertGreaterEqual(game.hidden_presses, 1)
        self.assertEqual(0, game.misses)

    def test_hidden_cursor_never_seen_is_not_pressed(self):
        # Hidden from the start: no speed to follow, so no blind press.
        ok, task, game = self.run_task(count=1, hp=3, home=False, hide=(0.0, 1.0))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, task.blind_presses)
        self.assertEqual(0, game.hidden_presses)
        self.assertEqual(0, game.misses)

    def test_cast_the_game_ignored_is_pressed_again_soon(self):
        # Live 2K round 4: 46 of 236 casts right after the HUD came back did
        # nothing; seen only after 2.5 s, each cost ~3 s.  Still idle with no
        # charge ring CAST_RETRY_SECONDS after the press: cast again.
        ok, task, game = self.run_task(count=3, home=False, start="hud_in", deaf=1.2)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(3, game.landed)
        self.assertTrue(game.deaf_casts)
        for ignored in game.deaf_casts:
            taken = min(t for t in game.cast_times if t > ignored)
            self.assertLess(taken - ignored, task_file.CAST_RETRY_SECONDS + task_file.CAST_HOLD_AGAIN_RANGE[1] + 0.3)

    def test_a_fish_that_gets_away_is_not_counted_caught(self):
        # Live bug C: 25 s for a 34 s minigame, then taps on the bar.
        ok, task, game = self.run_task(count=1, hp=10**6, countdown=34.0, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((1, 0, 1), (task.rounds, task.caught, task.escaped))
        self.assertEqual(0, game.landed)

    def test_starts_on_the_dock(self):
        ok, task, game = self.run_task(count=1, start="dock", home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(1, game.landed)
        self.assertEqual(0, game.trap_link_clicks)

    def test_starts_on_a_result_card(self):
        ok, task, game = self.run_task(count=2, start="result", home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(2, game.landed)
        self.assertEqual(0, game.lost_presses)

    def test_stay_spot_is_read_at_idle_before_anything_covers_it(self):
        # 4K 12-19: 「不换」 on 天空岛, the bag covered the scene, the
        # recovery read no spot name and sailed back to 烟波湖.  The spot is
        # now read at the first idle, on both clients.
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=2, spot=5, home=False, traditional=traditional)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(5, task._stay_spot)

    def test_somewhere_else_goes_home_first(self):
        # 4K 12-19: started on another page it stopped with 「请先回主页」;
        # now the general way home first, then fishing.
        clock = Clock()
        game = FakeGame(clock, start="elsewhere")
        task = fake_task(game, clock, count=2, home=False)
        with mock.patch.object(task_file, "monotonic", clock):
            self.assertTrue(task.run(), task.info.get("状态"))
        self.assertEqual(1, game.recovered_home)
        self.assertEqual(2, game.landed)

    def test_somewhere_else_and_no_way_home_presses_nothing(self):
        clock = Clock()
        game = FakeGame(clock, start="elsewhere")
        task = fake_task(game, clock)
        task._recover_home = lambda: False
        with mock.patch.object(task_file, "monotonic", clock):
            self.assertFalse(task.run())
        self.assertEqual(0, game.casts)
        self.assertIn("不是钓鱼场景、码头或主页", task.info["状态"])

    def test_no_bite_stops_with_why(self):
        # Leo 12-11 「程式要穩定 不要會中斷」: home and back in first, RECOVER_MAX times.
        ok, task, game = self.run_task(bite_after=999, home=False)
        self.assertFalse(ok)
        self.assertIn("没看到鱼上钩", task.info["状态"])
        self.assertIn(f"回主页重进了 {task_file.RECOVER_MAX} 次", task.info["状态"])
        self.assertEqual(1 + task_file.RECOVER_MAX, game.casts)
        self.assertEqual(task_file.RECOVER_MAX, task.recoveries)

    def test_no_bar_three_times_stops(self):
        ok, task, game = self.run_task(no_bar=True, count=10, home=False)
        self.assertFalse(ok)
        self.assertIn("没出现拉竿进度条", task.info["状态"])
        self.assertEqual(task_file.NO_BAR_ROUNDS_MAX * (1 + task_file.RECOVER_MAX), game.casts)

    def test_a_stuck_spell_is_left_and_the_run_goes_on(self):
        # Three casts with no bar (a stuck screen): home, sail out again, fish on.
        ok, task, game = self.run_task(no_bar=task_file.NO_BAR_ROUNDS_MAX, count=3, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(1, task.recoveries)
        self.assertEqual(3, game.landed)
        self.assertIn("回主页重进 1 次", task.info["状态"])

    def test_a_failed_sale_is_tried_again_after_going_back_in(self):
        ok, task, game = self.run_task(count=5, bag_full_after=1, filter_stuck=True, home=False)
        self.assertFalse(ok)
        self.assertEqual(task_file.RECOVER_MAX, task.recoveries)
        self.assertEqual(0, game.legend_sold)

    def test_bag_full_sells_and_goes_on_both_clients(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=4, bag_full_after=2, traditional=traditional, home=False)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(5, game.sold)
                self.assertEqual(4, game.landed)

    def test_bag_full_without_selling_stops(self):
        ok, task, game = self.run_task(count=5, bag_full_after=2, sell=False, home=False)
        self.assertFalse(ok)
        self.assertIn("背包满了", task.info["状态"])
        self.assertEqual(2, task.caught)
        self.assertEqual(0, game.sold)
        # The run's failure reason (failure_reason) is the stop's own words,
        # not 「原因没有记录到」 (live 2K a1fde42).
        from src.tasks import failure_reason
        self.assertIn("背包满了", failure_reason.reason_for(task, 0.0, task.info["状态"]))

    def test_a_sale_takes_only_normal_fish_on_both_clients(self):
        # Leo 12-10 「我有一些max的美人魚千萬不要把它賣掉」: 全选 under 全体
        # took a 482 cm 传说 too (live 2K), so 筛选 一般 first.
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=3, bag_full_after=1, rare=4, traditional=traditional, home=False)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(["normal"], game.sold_kinds)
                self.assertEqual(0, game.legend_sold)
                self.assertEqual(4, game.rare)
                self.assertEqual("all", game.filter)  # put back for the player
                self.assertFalse(game.filter_open)

    def test_rare_fish_only_with_their_switch(self):
        options = {task_file.SELL_RARE_KEY: True}
        ok, task, game = self.run_task(count=3, bag_full_after=1, rare=4, home=False, options=options)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(["normal", "rare"], game.sold_kinds)
        self.assertEqual(0, game.legend_sold)
        self.assertEqual(0, game.rare)

    def test_legend_fish_only_with_their_switch(self):
        # Leo 12-10 「傳說魚也可能是會滿出來的 你應該開放讓用戶選擇」「且上鎖的不要去動就好」.
        ok, task, game = self.run_task(count=3, bag_full_after=1, rare=2, legend=3, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.legend_sold)
        self.assertEqual(3, game.legend)
        options = {task_file.SELL_RARE_KEY: True, task_file.SELL_LEGEND_KEY: True}
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=3, bag_full_after=1, rare=2, legend=3, traditional=traditional, home=False, options=options)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(["normal", "rare", "legend"], game.sold_kinds)
                self.assertEqual(3, game.legend_sold)  # the unlocked ones; locked 美人鱼 stay
                self.assertEqual("all", game.filter)  # scrolled back up for 全体
                self.assertEqual(0, game.filter_scroll)

    def test_no_sale_when_the_filter_does_not_take(self):
        # The 筛选 stays on 全体 (美人鱼, 传说 on screen): nothing is sold.
        ok, task, game = self.run_task(count=5, bag_full_after=1, filter_stuck=True, home=False)
        self.assertFalse(ok)
        self.assertIn("卖鱼没有完成", task.info["状态"])
        self.assertEqual([], game.sold_kinds)
        self.assertEqual(0, game.legend_sold)

    def test_clear_the_bag_first(self):
        options = {task_file.CLEAR_FIRST_KEY: True}
        ok, task, game = self.run_task(count=2, home=False, options=options)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(["normal"], game.sold_kinds)
        self.assertEqual(2, game.landed)

    def test_bait_once_while_its_effect_lasts_on_both_clients(self):
        options = {task_file.BAIT_KEY: True}
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=4, baits=3, traditional=traditional, home=False, options=options)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(1, game.baits_used)
                self.assertEqual(1, task.baits_used)
                self.assertEqual(4, game.landed)
                self.assertEqual(0, game.bait_clicks_after)

    def test_bait_left_off_by_default(self):
        ok, task, game = self.run_task(count=2, baits=3, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.baits_used)

    def test_no_bait_left_never_confirms_another_ask(self):
        options = {task_file.BAIT_KEY: True}
        ok, task, game = self.run_task(count=3, baits=0, home=False, options=options)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertNotEqual("shop", game.state)
        self.assertEqual(3, game.landed)
        self.assertTrue(task._bait_off)

    def buy_options(self, low=20, high=50, use=True):
        return {task_file.BUY_BAIT_KEY: True, task_file.BAIT_MIN_KEY: low, task_file.BAIT_MAX_KEY: high, task_file.BAIT_KEY: use}

    def test_bait_is_bought_up_to_the_most_on_both_clients(self):
        # Leo 12-11 「可以設定成自動買魚餌 最大量 最少量」: 5 left, fewer than 20 → buy 45.
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=3, baits=5, traditional=traditional, home=False, options=self.buy_options())
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(45, game.bought)
                self.assertEqual(45, task.baits_bought)
                self.assertEqual(1, game.buy_presses)
                self.assertEqual(1_000_000 - 45 * scene.BAIT_PRICE, game.silver)
                self.assertEqual(1, game.baits_used)
                self.assertEqual(3, game.landed)
                self.assertNotIn(game.state, ("shop_sell", "shop_buy", "buy_box"))
                self.assertIn("买了鱼饵 45 份", task.info["状态"])

    def test_enough_bait_buys_nothing(self):
        ok, task, game = self.run_task(count=2, baits=30, home=False, options=self.buy_options())
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.buy_presses)

    def test_buying_is_off_by_default(self):
        ok, task, game = self.run_task(count=2, baits=0, home=False, options={task_file.BAIT_KEY: True})
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.buy_presses)

    def test_one_purchase_is_at_most_a_hundred(self):
        ok, task, game = self.run_task(count=2, baits=0, home=False, options=self.buy_options(low=10, high=500, use=False))
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(100, game.bought)
        self.assertEqual(1, game.buy_presses)

    def test_an_ask_after_buy_is_confirmed(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=2, baits=3, buy_ask=True, traditional=traditional, home=False, options=self.buy_options(use=False))
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual(47, game.bought)
                self.assertEqual(1, game.buy_presses)

    def test_a_purchase_that_does_not_add_up_stops_buying_not_fishing(self):
        # 「程式要穩定 不要會中斷」: the run fishes on; 购买 is pressed once only.
        ok, task, game = self.run_task(count=3, baits=2, buy_ignored=True, home=False, options=self.buy_options())
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(1, game.buy_presses)
        self.assertTrue(task._buy_off)
        self.assertEqual(3, game.landed)

    def test_the_games_own_auto_fishing_is_ended(self):
        # F5 = the game's 自动钓鱼 (round4/ui e01-e06): the coin pill shows.
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_task(count=2, game_auto=True, traditional=traditional, home=False)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertFalse(game.game_auto)
                self.assertEqual(2, game.landed)

    def test_nothing_unlocked_to_sell_stops_at_once(self):
        # 4K long1 12-12: a full bag of 稀有 (卖稀有 off) and 传说; going home
        # and back in 3 times (~65 s) could not change that.
        ok, task, game = self.run_task(count=5, bag_full_after=1, unlocked=0, rare=4, home=False)
        self.assertFalse(ok)
        self.assertIn("剩下的都是没设置卖的稀有鱼、传说鱼或上锁的鱼", task.info["状态"])
        self.assertIn(task_file.SELL_RARE_KEY, task.info["状态"])
        self.assertEqual(0, task.recoveries)
        self.assertEqual(0, game.sold)


class SceneTest(unittest.TestCase):
    def test_bite_mark_on_real_frames(self):
        for client in ("tw", "cn"):
            with self.subTest(client=client):
                self.assertTrue(scene.bite_mark(_embed(f"bite_{client}_yes.jpg", scene.BITE_ROI)))
                self.assertFalse(scene.bite_mark(_embed(f"bite_{client}_no.jpg", scene.BITE_ROI)))

    def test_sail_time_left_on_both_clients(self):
        for text, minutes in (
            ("剩下5小時48分鐘", 348), ("还剩5小时59分钟", 359), ("下5小時59分", 359), ("还剩5时58分钟", 358),
            ("剩下0小时9分钟", 9), ("还剩9分钟", 9), ("使用时间", None), ("", None),
        ):
            with self.subTest(text=text):
                self.assertEqual(minutes, scene.minutes_left(text))

    def test_spot_names_cut_short_or_spaced(self):
        # Live 2K round 5: 「亞特蘭蒂斯」 was cut to 「亚特兰蒂」 by a narrow read,
        # and a run already there sailed to the same spot (移动 did nothing).
        for text, index in (
            ("亚特兰蒂", 4), ("亚特兰蒂斯 更改", 4), ("烟波湖 更改", 0), ("浓雾湖", 0),
            ("冰霜海", 2), ("寒霜海峡", 2), ("深渊岔", 3), ("浅海沿岸", 1), ("天空 岛", 5),
        ):
            with self.subTest(text=text):
                self.assertEqual(index, scene.spot_of(text))
        self.assertIsNone(scene.spot_of("使用时间"))
        self.assertIsNone(scene.spot_of(""))

    def test_countdown_ring_marks_the_minigame(self):
        on = ("timer_tw_on.jpg", "timer_tw_late.jpg", "timer_cn_on.jpg", "timer_tw_shell.jpg")
        for name in on:
            with self.subTest(name=name):
                self.assertTrue(scene.timer_shown(_embed(name, (600, 860))))
        # Before the bite, and the cast effect that fakes a bar.
        for name in ("timer_tw_off.jpg", "timer_cn_cast_effect.jpg"):
            with self.subTest(name=name):
                self.assertFalse(scene.timer_shown(_embed(name, (600, 860))))

    def test_ice_on_real_frames(self):
        # Where the cursor froze: the left end (Q8), a third along (Q12b),
        # and a second freeze near the right end whose top rim is short
        # (Q20: above 0.36-0.45, missed at the old 0.55).
        for name, x in (
            ("ice_frost_3.png", 790),
            ("ice_frost_3_shells.png", 790),
            ("ice_frost_3_mid_bar.png", 930),
            ("ice_frost_2_right_low.png", 1083),
        ):
            with self.subTest(name=name):
                frame = WATER.copy()
                crop = cv2.imread(str(FIXTURES / "skills" / name))
                frame[860:990, 600 : 600 + crop.shape[1]] = crop
                self.assertAlmostEqual(scene.ice_at(frame), x, delta=20)
                self.assertTrue(scene.timer_shown(frame))
        for frame in (WATER, bar_frame(cursor=790, blue=((800, 900),), yellow=((900, 920),))):
            self.assertFalse(scene.ice_shown(frame))
        # Weak-rod and skill bars (crops from x700 y920): no ice.
        for path in sorted((FIXTURES / "weakrod").glob("*.png")) + sorted((FIXTURES / "skills").glob("[!i]*.png")):
            frame = np.zeros((1080, 1920, 3), np.uint8)
            crop = cv2.imread(str(path))
            frame[920 : 920 + crop.shape[0], 700 : 700 + crop.shape[1]] = crop
            with self.subTest(path=path.name):
                self.assertFalse(scene.ice_shown(frame))

    def test_charge_ring_on_real_frames(self):
        # The ring has no words: the same on both clients.  Lit at full and
        # nearly empty; dark on idle, with the line out and in a minigame.
        # The turtle ones: by day in 深渊岔口 its sunlit shell is behind it.
        for name in ("charge_on.png", "charge_low.png", "charge_on_turtle_day.png"):
            with self.subTest(name=name):
                self.assertTrue(scene.charge_ring(_embed(name, scene.CHARGE_ROI)))
        for name in ("charge_off_idle.png", "charge_off_line_out.png", "charge_off_minigame.png",
                     "charge_off_turtle_day.png", "charge_off_turtle_line_out.png"):
            with self.subTest(name=name):
                self.assertFalse(scene.charge_ring(_embed(name, scene.CHARGE_ROI)))

    def test_select_all_toggle(self):
        self.assertFalse(scene.select_all_on(_embed("toggle_tw_off.png", TOGGLE_ROI)))
        self.assertTrue(scene.select_all_on(_embed("toggle_tw_on.png", TOGGLE_ROI)))
        self.assertTrue(scene.select_all_on(_embed("toggle_cn_on.png", TOGGLE_ROI)))

    def test_idle_coins_only_once_slid_in(self):
        def text(name):
            return " ".join(t for x, y, t in SCREENS[name] if 820 <= x <= 1160 and 30 <= y <= 85)

        self.assertTrue(scene.coins_shown(text("14_idle_before_T2b")))
        self.assertTrue(scene.coins_shown(text("cn10_back_to_dock")))
        self.assertFalse(scene.coins_shown(text("07_after_sail_6s")))  # still sliding in
        self.assertFalse(scene.coins_shown(text("09_result_card")))

    def test_both_clients_words(self):
        def tool(name, traditional):
            return " ".join(game_text.to_tool_text(t, traditional) for _x, _y, t in SCREENS[name])

        has = task_file.FishingTask._has
        pairs = [
            (scene.RESULT_WORDS, "09_result_card", "cn_s1_minigame_result"),
            (scene.SCENE_WORDS, "14_idle_before_T2b", "cn04_scene"),
            (scene.DOCK_TITLE, "30_back_at_dock", "cn02_dock"),
            (scene.START_FISHING_WORDS, "30_back_at_dock", "cn02_dock"),
            (scene.MAP_TITLE, "05_start_fishing_map", "cn03_map"),
            (scene.SAIL_WORDS, "05_start_fishing_map", "cn03_map"),
            (scene.BAG_TITLE_WORDS, "20_bag_I", "cn05_bag"),
            (scene.SELL_ALL_WORDS, "20_bag_I", "cn05_bag"),
            (scene.SELECT_WORDS, "21_sell_all_dialog", "cn06_sell_select"),
            (scene.SELL_DIALOG_WORDS, "23_sell_confirm", "cn07_sell_confirm"),
            (scene.CONFIRM_WORDS, "23_sell_confirm", "cn07_sell_confirm"),
            (scene.RETURN_DOCK_WORDS, "29_after_anchor_H", "cn10_back_to_dock"),
        ]
        for words, tw, cn in pairs:
            with self.subTest(words=words):
                self.assertTrue(has(tool(tw, True), words), tw)
                self.assertTrue(has(tool(cn, False), words), cn)
        self.assertFalse(has(tool("14_idle_before_T2b", True), scene.RESULT_WORDS))
        self.assertTrue(daily_settle.row_title_y(
            [SimpleNamespace(name=game_text.to_tool_text(" LV.3 魚籠捕獲現狀", True), x=300.0, y=840.0)], daily_settle.FISH_TRAP
        ))

    def test_striped_fish_under_the_shell_is_still_common(self):
        # Live 4K 简中 12-11: the yellow stripes of one 一般 fish reached the
        # shell box, one cell read "unknown" and the full bag was never sold.
        frame = _grid("grid_normal_striped")
        cells = scene.bag_cells(frame)
        self.assertEqual(["normal"] * 10, [c for c in cells if c != "empty"])
        self.assertTrue(scene.only_kind(cells, "normal"))

    def test_picked_cells_are_read_at_the_grid_height_seen_before(self):
        # Live 4K 简中 12-12: 70 稀有 after 全选 on the higher grid read 传说 57 /
        # 稀有 13 (the box misses the shells' top) and 4 sales were refused.
        def higher(frame):
            out = np.full_like(frame, 235)
            out[: -scene.GRID_HIGH_SHIFT] = frame[scene.GRID_HIGH_SHIFT :]
            return out

        self.assertFalse(scene.grid_high(GRIDS["grid_rare"]))
        self.assertTrue(scene.grid_high(higher(GRIDS["grid_rare"])))
        self.assertTrue(scene.grid_high(_grid("grid_normal_striped")))
        self.assertIsNone(scene.grid_high(GRIDS["grid_empty"]))
        low = scene.bag_cells(GRIDS["grid_all_picked"], picked=True)
        self.assertEqual(low, scene.bag_cells(higher(GRIDS["grid_all_picked"]), picked=True, high=True))
        # Taken as higher when it is not: fish read as something else, the
        # sale is refused (never a 传说 read as 稀有).
        wrong = scene.bag_cells(GRIDS["grid_all_picked"], picked=True, high=True)
        self.assertNotEqual(low, wrong)
        self.assertLessEqual(wrong.count("rare"), low.count("rare"))

    def test_picked_rare_on_both_grid_heights_live(self):
        # Live 4K 简中 12-12 (diag long1/sell_rare rare2/rare4, lossless): 70
        # 稀有 before and after 全选.  On the higher grid the old reading gave
        # 传说 57 / 稀有 13 and the sale was refused.
        def load(name):
            frame = np.zeros((1080, 1920, 3), np.uint8)
            crop = cv2.imread(str(FIXTURES / "bag" / f"{name}.webp"))
            frame[150 : 150 + crop.shape[0], 440 : 440 + crop.shape[1]] = crop
            return frame

        def higher(frame):
            out = np.zeros_like(frame)
            out[: -scene.GRID_HIGH_SHIFT] = frame[scene.GRID_HIGH_SHIFT :]
            return out

        bag, picked = load("grid_rare_live"), load("grid_rare_live_picked")
        for lift, before, after in ((False, bag, picked), (True, higher(bag), higher(picked))):
            with self.subTest(high=lift):
                high = scene.grid_high(before)
                self.assertEqual(lift, high)
                self.assertEqual(["rare"] * 70, scene.bag_cells(before))
                self.assertEqual(["rare"] * 70, scene.bag_cells(after, picked=True, high=high))
        old = scene.bag_cells(higher(picked), picked=True)
        self.assertNotEqual(["rare"] * 70, old)  # the live failure

    def test_bag_shells_on_real_frames(self):
        # Live 2K 繁中 12-10 (round4/ui): what each 筛选 shows, before and after 全选.
        kinds = {name: scene.bag_cells(frame) for name, frame in GRIDS.items()}
        picked = {name: scene.bag_cells(frame, picked=True) for name, frame in GRIDS.items()}
        self.assertEqual(9, kinds["grid_all"].count("legend"))  # 8 MAX 美人鱼 + 482 cm
        self.assertEqual(7, kinds["grid_all"].count("rare"))
        self.assertFalse(scene.only_kind(kinds["grid_all"], "normal"))
        self.assertTrue(scene.only_kind(kinds["grid_normal"], "normal"))
        self.assertTrue(scene.only_kind(kinds["grid_rare"], "rare"))
        self.assertFalse(scene.only_kind(kinds["grid_empty"], "normal"))
        # After 全选 under 全体 the 传说 and 稀有 show through the wash.
        self.assertEqual(["rare"] * 7 + ["legend"], sorted(scene.others_picked(picked["grid_all_picked"], "normal"), reverse=True))
        self.assertEqual([], scene.others_picked(picked["grid_normal_picked"], "normal"))
        self.assertEqual([], scene.others_picked(picked["grid_rare_picked"], "rare"))
        self.assertTrue(scene.others_picked(picked["grid_all_picked"], "rare"))

    def test_filter_and_bait_words_on_both_clients(self):
        for traditional in (True, False):
            tool = lambda text: game_text.to_tool_text(text, traditional)
            with self.subTest(traditional=traditional):
                self.assertIn(scene.FILTER_ALL_WORDS[0], tool("全體" if traditional else "全体"))
                self.assertIn(scene.FILTER_WORDS["normal"][0], tool("一般"))
                self.assertIn(scene.FILTER_WORDS["rare"][0], tool("稀有"))
                self.assertIn(scene.FILTER_WORDS["legend"][0], tool("傳說" if traditional else "传说"))
                ask = tool("是否使用1個面魚餌？" if traditional else "是否使用1个面鱼饵？")
                self.assertTrue(task_file.FishingTask._has(ask, scene.BAIT_USE_WORDS))
                self.assertTrue(task_file.FishingTask._has(tool("結束自動釣魚" if traditional else "结束自动钓鱼"), scene.GAME_AUTO_WORDS))
                self.assertTrue(task_file.FishingTask._has(tool("自動釣魚結果" if traditional else "自动钓鱼结果"), scene.GAME_AUTO_RESULT_WORDS))

    def test_nothing_selected(self):
        self.assertTrue(scene.nothing_selected("00"))
        self.assertFalse(scene.nothing_selected("12975"))
        self.assertFalse(scene.nothing_selected("1 > 17"))
        self.assertFalse(scene.nothing_selected(""))

    def test_stop_settings_are_kept_in_range(self):
        self.assertEqual(task_file.HOURS_DEFAULT, task_file.fish_hours("x"))
        self.assertEqual(1, task_file.fish_hours(0))
        self.assertEqual(task_file.HOURS_LIMIT, task_file.fish_hours(10**6))
        self.assertEqual(task_file.STOP_NEVER, task_file.stop_mode(None))
        self.assertEqual(task_file.STOP_FULL, task_file.stop_mode(task_file.STOP_FULL))


class ChangedWhileFishingTest(unittest.TestCase):
    """Leo 2026-12-23 「釣魚要調設定的話 現在要停止 再開始 能不能直接生效」."""

    def run_task(self, changes, count=4, want_spot=None, options=None, look=None, **kw):
        """``changes``: fish landed -> the settings the player sets then."""
        clock = Clock()
        game = FakeGame(clock, **kw)
        task = fake_task(game, clock, count=count, home=False, spot=want_spot, **(options or {}))
        task.logs = []
        task.log_info = task.log_warning = lambda text, *_a, **_k: task.logs.append(text)
        spots, once, left = [], task.fish_once, dict(changes)

        def fish_once():
            outcome = once()
            spots.append(game.spot)
            for landed in [n for n in left if game.landed >= n]:
                task.config.update(left.pop(landed))
            if look is not None:
                look(task, game)
            return outcome

        task.fish_once = fish_once
        with mock.patch.object(task_file, "monotonic", clock):
            ok = task.run()
        return ok, task, game, spots

    def test_another_spot_on_both_clients(self):
        for traditional in (False, True):
            with self.subTest(traditional=traditional):
                ok, task, game, spots = self.run_task(
                    {1: {task_file.SPOT_KEY: "天空岛"}, 2: {task_file.SPOT_KEY: task_file.NO_SPOT}},
                    traditional=traditional, spot=1,
                )
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual([1, 5, 5, 5], spots)  # 「不换」 stays there
                self.assertEqual((0, 5), (task.recoveries, task._stay_spot))

    def test_a_spot_it_cannot_get_to_leaves_it_where_it_was(self):
        ok, task, game, spots = self.run_task({1: {task_file.SPOT_KEY: "浅岸"}}, spot=5, pin_dy=60)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual([5, 5, 5, 5], spots)
        self.assertEqual((0, 1), (task.recoveries, game.map_backs))
        self.assertEqual(1, sum("先在原来的钓场接着钓" in note for note in task.notes))

    def test_the_hours(self):
        hours = {task_file.STOP_KEY: task_file.STOP_HOURS, task_file.HOURS_KEY: 2}
        ends = []
        ok, task, _game, _spots = self.run_task(
            {1: hours, 2: {task_file.HOURS_KEY: 5}, 3: {task_file.STOP_KEY: task_file.STOP_NEVER}},
            look=lambda task, _game: ends.append((task_file.monotonic(), task._fish_until)),
        )
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual([None, None], [ends[0][1], task._fish_until])
        picked = ends[1][1]  # 「钓几小时」 picked on the way: from then on
        self.assertAlmostEqual(ends[0][0] + 2 * 3600, picked, delta=5)
        self.assertAlmostEqual(picked + 3 * 3600, ends[2][1])
        self.assertNotIn("收竿", task.info)

    def test_fewer_hours_than_it_has_fished_end_it(self):
        options = {task_file.STOP_KEY: task_file.STOP_HOURS, task_file.HOURS_KEY: 3}
        with mock.patch.object(task_file, "fish_hours", side_effect=lambda value: value / 3600):
            ok, task, _game, spots = self.run_task(
                {2: {task_file.HOURS_KEY: 1}}, count=None, options={**options, task_file.HOURS_KEY: 9000}
            )
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(2, len(spots))

    def test_a_full_bag_ends_it_once_that_is_picked(self):
        ok, task, _game, _spots = self.run_task(
            {1: {task_file.STOP_KEY: task_file.STOP_FULL}}, count=None, bag_full_after=2
        )
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual((2, 0), (task.rounds, task.sales))

    def test_bait_and_rods_are_looked_at_again(self):
        task = fake_task(FakeGame(Clock()), Clock())
        task._seen = task._read_settings()

        def spent():
            task._bait_off = task._buy_off = task._rod_off = True
            task._restock_due = task._rod_due = False
            task._bait_next = 99.0

        def after(**changes):
            spent()
            task.config.update(changes)
            task._take_settings()
            return task._bait_off, task._buy_off, task._rod_off, task._restock_due, task._rod_due

        self.assertEqual((True, True, True, False, False), after())
        self.assertEqual((False, True, True, False, False), after(**{task_file.BAIT_KEY: True}))
        self.assertEqual(0.0, task._bait_next)
        self.assertEqual((False, False, True, True, False), after(**{task_file.BUY_BAIT_KEY: True}))
        self.assertEqual((True, True, True, True, False), after(**{task_file.BAIT_MIN_KEY: 50}))
        self.assertEqual((True, True, False, False, True), after(**{task_file.BUY_ROD_KEY: True}))
        self.assertEqual((True, True, True, False, True), after(**{task_file.ROD_TIER_KEYS[1000]: task_file.NO_ROD}))

    def test_nothing_changed_goes_nowhere(self):
        ok, task, game, spots = self.run_task({}, spot=3)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(([3, 3, 3, 3], 0), (spots, game.map_backs))
        self.assertFalse([text for text in task.logs if "改了设置" in text])

    def test_in_the_clone_the_file_is_read(self):
        # The page the player presses belongs to the tool outside.
        import tempfile

        from src.utils import clone_desktop

        class Settings(dict):
            default = {task_file.BAIT_KEY: False, task_file.SPOT_KEY: task_file.NO_SPOT}

            def verify_config(self, current, default):
                self.update({key: current.get(key, value) for key, value in default.items()})

        with tempfile.TemporaryDirectory() as folder:
            settings = Settings(Settings.default)
            settings.config_file = str(Path(folder) / "FishingTask.json")
            Path(settings.config_file).write_text(json.dumps({task_file.BAIT_KEY: True}), encoding="utf-8")
            task = object.__new__(task_file.FishingTask)
            task.config = settings
            with mock.patch.object(clone_desktop, "in_clone", return_value=False):
                self.assertFalse(task._read_settings()[task_file.BAIT_KEY])
            with mock.patch.object(clone_desktop, "in_clone", return_value=True):
                self.assertTrue(task._read_settings()[task_file.BAIT_KEY])
                Path(settings.config_file).write_text("{", encoding="utf-8")  # half written
                self.assertTrue(task._read_settings()[task_file.BAIT_KEY])


if __name__ == "__main__":
    unittest.main()


class HoldWatchTest(unittest.TestCase):
    """_HoldWatch: a green hold's key comes up by the cursor seen while held."""

    HOLD = ((900, 940), (1020, 1060))

    def watch(self, cursor_at, planned_speed=240.0, planned_hold=0.5):
        clock = Clock()
        decision = planner.Decision(
            "press", kind="green", speed=planned_speed, hold=planned_hold, release_x=1040.0, send_x=915.0
        )

        def frame():
            clock.t += 0.03
            x = cursor_at(clock.t - 100.0)
            return bar_frame(cursor=None if x is None else int(x), holds=(self.HOLD,))

        task = SimpleNamespace(next_frame=frame, sleep=lambda s: setattr(clock, "t", clock.t + s))
        watch = task_file._HoldWatch(task, decision, delay=0.08)
        with mock.patch.object(task_file, "monotonic", clock):
            wait_for(watch, planner.hold_cap(planned_hold), sleep=lambda _s: None, poll=0.0, clock=clock)
            held = watch.held()
        return watch, held

    def test_up_when_the_cursor_will_be_in_the_far_square(self):
        # Read 240 px/s before the press, really 300: up ~0.08 s before the
        # cursor is at 1040 (the key-up's own delay), not after 0.5 s.
        watch, held = self.watch(lambda t: 915 + 300 * t)
        x_up = 915 + 300 * (held + 0.08)
        self.assertTrue(1020 <= x_up < 1060, x_up)
        self.assertIn("看着游标放开", watch.how)

    def test_never_seen_keeps_the_planned_time(self):
        watch, held = self.watch(lambda t: None, planned_hold=0.4)
        self.assertAlmostEqual(0.4, held, delta=0.04)
        self.assertEqual(0, watch.seen)

    def test_lost_from_sight_runs_on_from_the_last_sight(self):
        # Seen for 0.15 s, then a splash covers it: still up on time.
        watch, held = self.watch(lambda t: 915 + 300 * t if t < 0.15 else None)
        x_up = 915 + 300 * (held + 0.08)
        self.assertTrue(1020 <= x_up < 1060, x_up)


class HoldWatchRound7Test(HoldWatchTest):
    def test_seen_speed_far_off_is_kept_near_the_planned_one(self):
        # n157: looks 31 ms apart read 487 px/s for a 365 px/s cursor.  A
        # late frame (the cursor 20 px ahead of its time once) does not let
        # the key up early.
        def at(t):
            x = 915 + 300 * t
            return x + 20 if 0.10 < t < 0.14 else x

        watch, held = self.watch(at, planned_speed=300.0)
        x_up = 915 + 300 * (held + 0.08)
        self.assertTrue(1025 <= x_up < 1060, x_up)

    def test_thrown_back_while_held_lets_go(self):
        # n150: the lap ended under the held key, the cursor at the left end.
        watch, held = self.watch(lambda t: 777, planned_hold=0.5)
        self.assertLess(held, 0.1)
        self.assertIn("跳回", watch.how)


class CastHoldTest(unittest.TestCase):
    run_task = FishingRunTest.run_task

    def test_cast_holds_are_random_and_under_half_the_ring(self):
        # Leo 12-11 「釣魚拋竿時機要隨機 但最多不要超過一半」.
        ok, task, game = self.run_task(count=6, home=False)
        self.assertTrue(ok, task.info.get("状态"))
        holds = task.cast_holds
        self.assertGreaterEqual(len(holds), 6)
        low, high = task_file.CAST_HOLD_RANGE
        self.assertTrue(all(low <= h <= high for h in holds), holds)
        self.assertGreater(len({round(h, 3) for h in holds}), 1)
        # Held 0.30 s the ring stopped at 72 % (live 2K round 7).
        self.assertLess(max(task_file.CAST_HOLD_RANGE + task_file.CAST_HOLD_AGAIN_RANGE), 0.25)
        # Round 8: held under 0.17 s, 45 % did not cast.
        self.assertGreaterEqual(min(task_file.CAST_HOLD_RANGE + task_file.CAST_HOLD_AGAIN_RANGE), 0.19)


class Round7RunTest(unittest.TestCase):
    run_task = FishingRunTest.run_task

    def test_an_early_bite_look_needs_three_looks(self):
        # Two looks of a 「!」 1.7 s after the cast (0.06 s), the real bite at 3 s.
        ok, task, game = self.run_task(count=2, bite_after=3.0, ghost_bite=(1.7, 0.06), home=False)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(0, game.lost_presses)
        self.assertEqual(2, game.landed)


class Round9RunTest(unittest.TestCase):
    run_task = FishingRunTest.run_task

    def test_a_repeated_screenshot_is_taken_as_old(self):
        # Live 2K round 9: 1 look in 7 got the frame before; taken as new,
        # the speed read 180-380 px/s for a 260 px/s cursor and a 「0.10s
        # 后到」 yellow was passed.  A 14 px yellow at 360 px/s.
        ok, task, game = self.run_task(
            count=4, hp=4, speed=360.0, yellow=(1040, 1054), repeat_every=3, frame_gap=0.04, home=False
        )
        self.assertTrue(ok, task.info.get("状态"))
        self.assertGreater(task.stale_frames, 10)
        self.assertEqual(4, game.landed)
        self.assertLessEqual(game.misses, 1)


class AfterPressTest(unittest.TestCase):
    """_after_press: how soon the next press may come."""

    def run_after(self, cursor_at):
        clock = Clock()
        start = clock.t

        def frame():
            clock.t += 0.03
            return bar_frame(cursor=int(cursor_at(clock.t - start)), blue=((1100, 1180),))

        task = SimpleNamespace(next_frame=frame)
        with mock.patch.object(task_file, "monotonic", clock):
            seen, frozen, moved = task_file.FishingTask._after_press(task)
        return clock.t - start, frozen, moved

    def test_a_miss_running_on_is_let_go_soon(self):
        # Live 2K round 7: ~10 px a look; 13 of 24 MISSes waited the whole 1 s.
        took, frozen, moved = self.run_after(lambda t: 900 + 330 * t)
        self.assertIsNone(frozen)
        self.assertIsNotNone(moved)
        self.assertLess(took, 0.35)

    def test_a_hit_still_waits_for_the_throw_back(self):
        # Taken at 0.08 s (cursor 926), frozen 0.45 s, then from the left end.
        def at(t):
            if t < 0.08:
                return 900 + 330 * t
            if t < 0.53:
                return 926
            return 775 + 330 * (t - 0.53)

        took, frozen, moved = self.run_after(at)
        self.assertAlmostEqual(926, frozen, delta=4)
        self.assertLess(moved, 900)
        self.assertGreater(took, 0.5)


class AfterMouthKeyTest(unittest.TestCase):
    """A 大嘴 key does not hold 芙拉薇亞's cursor (4K s58-s79, 89 of 93)."""

    def run_after(self, cursor_at, blue=(), **kw):
        clock = Clock()
        start = clock.t

        def frame():
            clock.t += 0.03
            x = cursor_at(clock.t - start)
            return bar_frame(cursor=None if x is None else int(x), blue=blue)

        task = SimpleNamespace(next_frame=frame)
        with mock.patch.object(task_file, "monotonic", clock):
            seen, frozen, moved = task_file.FishingTask._after_press(task, 0.05, flavia=True, **kw)
        return clock.t - start, frozen, moved

    def test_hidden_with_the_zones_it_is_not_waited_for(self):
        # s79 f54 13.1 s: seen once, then ink over cursor and zones; looked
        # again 0.64 s later, through a yellow meanwhile.
        took, frozen, moved = self.run_after(lambda t: 992 if t < 0.04 else None, mouth=True)
        self.assertLess(took, 0.25)
        self.assertIsNone(frozen)
        self.assertIsNone(moved)
        took, _frozen, _moved = self.run_after(lambda t: 992 if t < 0.04 else None)
        self.assertGreater(took, 0.5)  # (another key: as before)

    def test_held_by_a_hit_under_the_mouth_it_is(self):
        # s74 f28 9.2 s: a zone lay under the mouth, 975 975 975.
        def at(t):
            return 975 if t < 0.2 else None if t < 0.3 else 975 if t < 0.5 else 775 + 370 * (t - 0.5)

        took, frozen, moved = self.run_after(at, blue=((1100, 1180),), mouth=True)
        self.assertAlmostEqual(975, frozen, delta=4)
        self.assertGreater(took, 0.45)


class AfterPressRound9eTest(unittest.TestCase):
    """Live 2K round 9e: the wait after a press."""

    def run_after(self, cursor_at, delay=None):
        clock = Clock()
        start = clock.t

        def frame():
            clock.t += 0.03
            x = cursor_at(clock.t - start)
            return bar_frame(cursor=None if x is None else int(x), blue=((1100, 1180),))

        task = SimpleNamespace(next_frame=frame)
        with mock.patch.object(task_file, "monotonic", clock):
            seen, frozen, moved = task_file.FishingTask._after_press(task, delay)
        return clock.t - start, frozen, moved

    def test_a_held_cursor_hidden_by_lightning_is_waited_for(self):
        # 天空 金框 n189: 865 865 866, then two looks without it, still 865.
        def at(t):
            if t < 0.15:
                return 865
            if t < 0.25:
                return None
            if t < 0.5:
                return 865
            return 775 + 300 * (t - 0.5)

        took, frozen, moved = self.run_after(at)
        self.assertAlmostEqual(865, frozen, delta=3)
        self.assertIsNotNone(moved)
        self.assertLess(moved, 900)
        self.assertGreater(took, 0.5)

    def test_a_miss_is_let_go_sooner_with_the_learned_delay(self):
        # 亞特 n145/n149: 0.35-0.45 s after a MISS, the next blue went by.
        took, frozen, moved = self.run_after(lambda t: 900 + 260 * t, delay=0.05)
        self.assertIsNone(frozen)
        self.assertIsNotNone(moved)
        self.assertLess(took, 0.25)
        old, _, _ = self.run_after(lambda t: 900 + 260 * t)
        self.assertLess(took, old)

    def test_a_hit_is_still_a_hit_with_the_learned_delay(self):
        def at(t):
            if t < 0.07:
                return 900 + 300 * t
            if t < 0.52:
                return 921
            return 775 + 300 * (t - 0.52)

        took, frozen, moved = self.run_after(at, delay=0.05)
        self.assertAlmostEqual(921, frozen, delta=4)
        self.assertLess(moved, 900)
        self.assertGreater(took, 0.5)


class SpeedAfterTest(unittest.TestCase):
    def test_a_miss_runs_on_at_its_speed(self):
        # Round 9d: after a MISS the speed was measured from nothing while the
        # cursor ran through a 67-96 px blue (4 FAILs).
        d = planner.Decision("press", "yellow", speed=300.0, send_x=1000.0)
        self.assertAlmostEqual(300.0, task_file.FishingTask._speed_after(d, None, 1090.0, 0.3))
        # Bounced off the right end on the way: running left.
        self.assertAlmostEqual(-300.0, task_file.FishingTask._speed_after(d, None, 1192.0, 0.9))
        # Not where it should be: unsure.
        self.assertIsNone(task_file.FishingTask._speed_after(d, None, 900.0, 0.3))
        self.assertIsNone(task_file.FishingTask._speed_after(d, None, 1090.0))
        # A hit: thrown back to the left end.
        self.assertEqual(300.0, task_file.FishingTask._speed_after(d, 1020.0, 780.0, 0.5))


class BagSettleTest(unittest.TestCase):
    """Round 9d: right after the 筛选 switch the grid still slid and two
    cells read "unknown" → a whole sale was refused.  Unknowns are waited
    out; another kind is refused at once (the check is not loosened)."""

    def task(self, reads):
        task = object.__new__(task_file.FishingTask)
        task.next_frame = lambda: object()
        task.slept = []
        task.sleep = task.slept.append
        patch = mock.patch.object(scene, "bag_cells", side_effect=list(reads))
        patch.start()
        self.addCleanup(patch.stop)
        return task

    def test_unknown_while_sliding_is_read_again(self):
        sliding = ["normal", "unknown", "unknown", "normal", "empty"]
        settled = ["normal", "normal", "normal", "normal", "empty"]
        task = self.task([sliding, settled])
        cells = task._settled_cells("normal")
        self.assertEqual(settled, cells)
        self.assertTrue(scene.only_kind(cells, "normal"))
        self.assertEqual([task_file.BAG_SETTLE_SECONDS], task.slept)

    def test_still_unknown_after_the_tries_is_refused(self):
        sliding = ["normal", "unknown", "empty"]
        task = self.task([sliding] * task_file.BAG_SETTLE_TRIES)
        cells = task._settled_cells("normal")
        self.assertFalse(scene.only_kind(cells, "normal"))
        self.assertEqual(task_file.BAG_SETTLE_TRIES - 1, len(task.slept))

    def test_another_kind_is_not_waited_for(self):
        legend = ["normal", "unknown", "legend"]
        task = self.task([legend])
        cells = task._settled_cells("normal")
        self.assertFalse(scene.only_kind(cells, "normal"))
        self.assertEqual([], task.slept)


class BaitShopWordsTest(unittest.TestCase):
    def test_bait_count_and_buy_line(self):
        self.assertEqual(109, scene.bait_count("匯109"))
        self.assertIsNone(scene.bait_count("● 2,701,657"))
        self.assertIsNone(scene.bait_count("3,062,189107"))  # glued to the coins
        self.assertEqual((10, 3000), scene.buy_line("10個 ◎ 3,000"))
        self.assertEqual((10, 3000), scene.buy_line("10个 3,000"))
        self.assertEqual((1, None), scene.buy_line("1个"))
        self.assertIsNone(scene.buy_line("可购买"))


class SleepUntilTest(unittest.TestCase):
    """Round 12: a timed wait wakes up to ~15 ms late; the last part of a
    press wait is spun on the clock."""

    def test_the_end_of_the_wait_is_not_slept(self):
        task = task_file.FishingTask.__new__(task_file.FishingTask)
        slept = []
        task.sleep = slept.append
        clock = [100.0]
        with mock.patch.object(task_file, "monotonic", lambda: clock[0]):
            task._sleep_until(100.1)
        # The timed sleep stops PRESS_SPIN short; the rest (the clock here
        # does not run on its own) is slept at the end.
        self.assertAlmostEqual(0.1 - task_file.PRESS_SPIN, slept[0], places=6)

    def test_a_real_clock_is_met_without_sleeping_past_it(self):
        import time

        task = task_file.FishingTask.__new__(task_file.FishingTask)
        task.sleep = time.sleep
        due = time.monotonic() + 0.03
        task._sleep_until(due)
        self.assertLess(time.monotonic() - due, 0.005)


class DockByCartridgeTest(unittest.TestCase):
    """2K 繁中 12-18 03:39: right after 一键日常 每日结算 had no 鱼笼 row and
    fishing stopped (「每日结算里没找到「鱼笼」那一行」).  Then the way is 主页 →
    卡带机 → 遊戲卡帶收藏集 → 生活遊戲卡帶's third card FISHING VOYAGE → 碼頭
    (diag fishing-1209/dock-route-1218: header left 152 / middle 736 after
    two scrolls of 3, card (830,860))."""

    def make(self, traditional=True, card_word="FISHING VOYAGE", swallow_card=0):
        from src.utils import cartridge_collection as collection
        clock = Clock()
        game = SimpleNamespace(state="home", scrolls=0, card_presses=0, at_dock_in=None, keys=[])
        task = object.__new__(task_file.FishingTask)
        task.info = {}
        task.info_set = lambda k, v: task.info.__setitem__(k, v)
        task.log_info = lambda *_a, **_k: None
        task.log_warning = lambda *_a, **_k: None

        def tick(seconds):
            clock.t += max(0.0, float(seconds))
            if game.at_dock_in is not None and clock.t >= game.at_dock_in:
                game.state, game.at_dock_in = "dock", None

        task.sleep = tick
        task.next_frame = task.capture_frame = lambda: (tick(0.05), None)[1]
        task._wait_for_home_confirmation = lambda *_a, **_k: game.state == "home"
        title = "遊戲卡帶收藏集？" if traditional else "游戏卡珍藏集"
        row = "生活遊戲卡帶4/4 可享受廣場、釣魚、領地等生活內容的遊戲卡帶" if traditional else "生活玩法游戏卡带4/4 可享受广场、钓鱼、领地等生活内容的游戏卡带"
        dock = "碼頭" if traditional else "码头"
        # What the tool's OCR hands on (as FakeGame: game_text.to_tool_text).
        title, row, dock = (game_text.to_tool_text(w, traditional) for w in (title, row, dock))

        def words(_frame, roi, _name):
            if game.state == "shelf" and roi == collection.COLLECTION_TITLE_ROI:
                return title
            if game.state == "dock" and roi == scene.TITLE_ROI:
                return dock
            return ""

        def boxes(_frame, roi, _name):
            if game.state != "shelf" or roi is not None:
                return []
            middle = {0: 1400, 1: 880, 2: 736}.get(game.scrolls, 736)  # off screen, cut off, cards up
            out = [SimpleNamespace(name=row, x=152.0, y=middle - 15.0, width=572.0, height=30.0)]
            if card_word and game.scrolls >= 2:
                out.append(SimpleNamespace(name=card_word, x=770.0, y=middle + 150.0, width=120.0, height=24.0))
            return out

        def click(x, y, after_sleep=0.0):
            if game.state == "home" and near((x, y), *collection.HOME_CARTRIDGE_MACHINE_POINT, slack=10):
                game.state = "shelf"
            elif game.state == "shelf" and game.scrolls >= 2 and near((x, y), 830, 856, slack=30):
                game.card_presses += 1
                if game.card_presses > swallow_card:
                    game.state, game.at_dock_in = "loading", clock.t + 8.7

        def scroll(_point, amount, after_sleep=0.0, **_k):
            if game.state == "shelf" and amount < 0:
                game.scrolls += 1
            tick(after_sleep)

        task._words = words
        task._boxes = boxes
        task._click_reference = click
        task.scroll_client = scroll
        task.tap_key = lambda key, after_sleep=0.0: (game.keys.append(key), True)[1]
        return task, game, clock

    def run_route(self, **kw):
        task, game, clock = self.make(**kw)
        with mock.patch.object(task_file, "monotonic", clock):
            ok = task.open_dock_by_cartridge()
        return ok, task, game

    def test_reaches_the_dock_on_both_clients(self):
        for traditional in (True, False):
            with self.subTest(traditional=traditional):
                ok, task, game = self.run_route(traditional=traditional)
                self.assertTrue(ok, task.info.get("状态"))
                self.assertEqual("dock", game.state)
                self.assertEqual(1, game.card_presses)
                self.assertEqual(2, game.scrolls)

    def test_by_place_when_the_card_word_is_not_read(self):
        ok, task, game = self.run_route(card_word="")
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual("dock", game.state)

    def test_a_swallowed_card_press_is_pressed_again(self):
        ok, task, game = self.run_route(swallow_card=1)
        self.assertTrue(ok, task.info.get("状态"))
        self.assertEqual(2, game.card_presses)

    def test_no_trap_row_goes_by_the_cartridge(self):
        task = object.__new__(task_file.FishingTask)
        task.info = {}
        task.info_set = lambda k, v: task.info.__setitem__(k, v)
        task.log_info = lambda *_a, **_k: None
        task.log_warning = lambda *_a, **_k: None
        calls = []
        task._open_daily_settle = lambda: True
        task._find_settle_row = lambda row: None
        task._leave_to_home = lambda *a: (calls.append("home"), True)[1]
        task.open_dock_by_cartridge = lambda: (calls.append("cartridge"), True)[1]
        self.assertTrue(task.open_dock_from_home())
        self.assertEqual(["home", "cartridge"], calls)

    def _settle_task(self, reads):
        """每日结算 shows the 鱼笼 row; its title box is read on the given
        looks (True) or missed (False), then never again."""
        clock = Clock()
        task = object.__new__(task_file.FishingTask)
        task.info = {}
        task.info_set = lambda k, v: task.info.__setitem__(k, v)
        task.log_info = lambda *_a, **_k: None
        task.log_warning = lambda *_a, **_k: None
        calls, looks = [], iter(reads)
        row = SimpleNamespace(name="鱼笼", x=200.0, y=500.0, width=60.0, height=30.0)
        task.sleep = lambda s: setattr(clock, "t", clock.t + s)
        task._open_daily_settle = lambda: True
        task._find_settle_row = lambda r: 515
        task._settle_list_boxes = lambda: [row] if next(looks, False) else []
        task._find = lambda boxes, titles: bool(boxes)
        task._leave_to_home = lambda *a: (calls.append("home"), True)[1]
        task.open_dock_by_cartridge = lambda: (calls.append("cartridge"), True)[1]
        task._press_until = lambda label, press, ok, **k: (press(), calls.append("trap"), True)[2]
        task._click_reference = lambda x, y: calls.append(("click", x, y))
        return task, calls, clock

    def test_a_missed_trap_title_is_read_again(self):
        """4K 繁中 12-19: the row was there, the next read missed its title
        2 times in 4 and fishing stopped."""
        task, calls, clock = self._settle_task([False, False, True])
        with mock.patch.object(task_file, "monotonic", clock):
            self.assertTrue(task.open_dock_from_home())
        self.assertIn("trap", calls)
        self.assertNotIn("cartridge", calls)

    def test_a_trap_title_never_read_goes_by_the_cartridge(self):
        task, calls, clock = self._settle_task([])
        with mock.patch.object(task_file, "monotonic", clock):
            self.assertTrue(task.open_dock_from_home())
        self.assertEqual(["home", "cartridge"], calls)
        self.assertLessEqual(clock.t - 100.0, task_file.SETTLE_ROW_SECONDS + 0.5)


class EnterRetryTest(unittest.TestCase):
    """4K 12-19: the map was closed during the spot pick → fishing stopped
    after 10 s with no second try."""

    def make(self, results, place=True):
        task = object.__new__(task_file.FishingTask)
        task.log_warning = lambda *_a, **_k: None
        tries = iter(results)
        task.calls = 0

        def enter():
            task.calls += 1
            return next(tries, False)

        task.enter_fishing = enter
        task._entry_place = lambda: place
        return task

    def test_tries_again_from_a_start_place(self):
        task = self.make([False, True])
        self.assertTrue(task._enter_with_retry())
        self.assertEqual(2, task.calls)

    def test_stops_after_the_last_try(self):
        task = self.make([False] * 9)
        self.assertFalse(task._enter_with_retry())
        self.assertEqual(task_file.ENTER_TRIES, task.calls)

    def test_no_second_try_from_an_unknown_place(self):
        task = self.make([False, True], place=False)
        self.assertFalse(task._enter_with_retry())
        self.assertEqual(1, task.calls)


class MouthPressLapClockTest(unittest.TestCase):
    """4K s58-s59 芙拉薇亞 (6 fights): a 大嘴 press does not start the
    game's 2 s no-press clock again; the lap clock is kept from the last
    zone press."""

    def test_the_lap_clock_counts_from_the_last_zone_press(self):
        from unittest import mock

        task = object.__new__(task_file.FishingTask)
        lap = planner.LapClock()
        task._last_zone_press_at = 10.0
        task._last_press_at = 11.2  # a 大嘴 press since
        with mock.patch.object(task_file, "monotonic", return_value=11.6):
            self.assertAlmostEqual(1.6, task._since_lap(lap))  # 1.75 - 1.6 = 0.15 s left
            self.assertAlmostEqual(0.15, planner.lap_deadline(task._since_lap(lap)))

    def test_only_mouth_presses_so_far_give_no_lap_deadline(self):
        from unittest import mock

        task = object.__new__(task_file.FishingTask)
        task._last_zone_press_at = None
        task._last_press_at = 3.0
        with mock.patch.object(task_file, "monotonic", return_value=3.5):
            since = task._since_lap(planner.LapClock())
        self.assertIsNone(planner.lap_deadline(since))
        task._last_press_at = None
        with mock.patch.object(task_file, "monotonic", return_value=3.5):
            self.assertIsNone(task._since_lap(planner.LapClock()))

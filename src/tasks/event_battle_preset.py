"""活动每日战斗: put the player's preset team in before the battles (Leo
2026-12-22 「活动每日战斗也可以加入 切预设队伍的功能」).

The same list and presses as 推剧情's (main_story/preset.py), with its own
setting.  The switch is made on the stage page, before anything is fought:
「角色」 (bottom left of the panel) → 「更換角色」, whose bottom right has the
same 「預設」 button → 「預設陣形」 → 使用 → 確認 → the back arrow (2K 桌面分身
繁中, 2026-12-23).  The game keeps the team, so once a run is enough for both
modes and every battle of the chain.

Not on a battle's TURN 1 as 推剧情 does it: an event battle starts with full
HP, but a preset put in on its board brought the HP left in the field (three
of five members at 1, 2K 2026-12-23).

Only a mode with stages left needs it: 快速战斗 is fought without a team.
Whatever does not work out never stops the event battles: the team stays as
it is and the battles go on.
"""

from __future__ import annotations

from src.tasks import run_report
from src.tasks.claim_page import BACK_BUTTON_POINT
from src.tasks.main_story import preset, preset_icons, screen
from src.utils.ocr_utils import normalize_ocr_text
from src.utils.press_confirm import wait_for

LABEL = "活动每日战斗"

# The task's settings (all in EventBattleTask.json; off = nothing changes).
PRESET_ON_KEY = "战斗前换回预设队伍"
PRESET_NAME_KEY = "预设队伍名字"
PRESET_ICON_KEY = "预设队伍图示"
PRESET_COLOR_KEY = "预设队伍图示颜色"
PRESET_KEYS = (PRESET_ON_KEY, PRESET_NAME_KEY, PRESET_ICON_KEY, PRESET_COLOR_KEY)
PRESET_DEFAULTS = {
    PRESET_ON_KEY: False,
    PRESET_NAME_KEY: "",
    PRESET_ICON_KEY: 0,
    PRESET_COLOR_KEY: "",
}
PRESET_NAME_MAX = 20

TEAM_TEXT = "角色"  # the stage page's button left of 快速战斗
TEAM_PRESSES = 2
TEAM_PAGE_SECONDS = 6.0
# 「更換角色」: 推荐配置 (1265,1019) · 预设 (1480,1019) · 更换 (1693,1019).
# Its 「预设」 is the page's cue as well: the stage page has none there.
PRESET_BUTTON_POINT = (1480, 1019)
PRESET_BUTTON_ROI = (1385, 995, 190, 50)
BACK_PRESSES = 3
BACK_SECONDS = 5.0


class _Port:
    """preset.Port on the running task."""

    def __init__(self, task):
        self.task = task

    def look(self, roi, name: str):
        frame = self.task.capture_frame()
        return screen.to_1080(frame), self.task._reference_boxes(frame, roi, name)

    def click(self, x: int, y: int) -> None:
        self.task._click_reference(x, y)  # 不用确认：preset.use_preset 每一下之后都读画面

    def scroll(self, notches: int) -> None:
        self.task.scroll_client(preset.LIST_SCROLL_POINT, notches)

    def sleep(self, seconds: float) -> None:
        self.task.sleep(seconds)

    def log(self, message: str) -> None:
        self.task.log_info(f"{LABEL}：{message}")


class EventPresetMixin:
    """The preset part of EventBattleTask."""

    def _reset_preset(self) -> None:
        self._preset_tried = False

    def _preset_choice(self) -> tuple[str, int, str]:
        name = str(self.config.get(PRESET_NAME_KEY, "") or "").strip()[:PRESET_NAME_MAX]
        icon = preset_icons.valid_icon(self.config.get(PRESET_ICON_KEY, 0))
        color = preset_icons.valid_color(self.config.get(PRESET_COLOR_KEY, "")) if icon else ""
        return name, icon, color

    def _preset_due(self, state: dict) -> bool:
        """Battles are about to be fought and the preset is not in yet."""
        return (
            bool(self.config.get(PRESET_ON_KEY, False))
            and not getattr(self, "_preset_tried", False)
            and bool(state["auto"])
            and not state.get("unread")
        )

    def _put_preset_in(self, mode: str) -> bool:
        """From ``mode``'s stage page and back to it; False only when the
        stage page did not come back."""
        self._preset_tried = True  # once a run, whatever comes of it
        self.info_set("当前阶段", "换预设队伍")
        self._pause_guard()  # these are not the event's own pages
        try:
            if not self._open_team_page(mode):
                self.log_info(f"{LABEL}：没打开「角色」页，这次不换预设队伍，用现在的队伍打。")
                run_report.add_skip_note("没换预设队伍：没打开「角色」页")
                return self._back_to_stage_page(mode)
            outcome = preset.use_preset(
                _Port(self),
                *self._preset_choice(),
                button_point=PRESET_BUTTON_POINT,
                button_roi=PRESET_BUTTON_ROI,
            )
            self._tell_preset(outcome)
            return self._back_to_stage_page(mode)
        finally:
            self._resume_guard()

    def _tell_preset(self, outcome) -> None:
        if outcome.done:
            self.log_info(f"{LABEL}：战斗开始前{outcome.why}。")
        elif "没找到" in outcome.why:
            # The one thing the player must fix: the name.
            self.log_warning(
                f"{LABEL}：战斗开始前换预设队伍：{outcome.why}，用现在的队伍打。"
                f"到活动每日战斗的设置「{PRESET_ON_KEY}」照游戏里的名字填（或填第几组的数字），"
                "选了图示的话也要和游戏里那组名字前面的图示一样。",
                notify=True,
            )
            run_report.add_skip_note(f"没换预设队伍：{outcome.why}")
        else:
            self.log_info(f"{LABEL}：战斗开始前没换预设队伍：{outcome.why}。")
            run_report.add_skip_note(f"没换预设队伍：{outcome.why}")

    # -- to 「更換角色」 and back ---------------------------------------------

    def _team_button(self):
        """The stage page's 「角色」 button."""
        from src.tasks.EventBattleTask import BOTTOM_BUTTONS_ROI

        boxes = self._roi_boxes(self.capture_frame(), BOTTOM_BUTTONS_ROI, "关卡按钮")
        return next(
            (box for box in boxes if TEAM_TEXT in normalize_ocr_text(getattr(box, "name", ""))),
            None,
        )

    def _on_team_page(self) -> bool:
        boxes = self._reference_boxes(self.capture_frame(), PRESET_BUTTON_ROI, "角色页预设按钮")
        return preset._has(boxes, preset.PRESET_WORDS)

    def _open_team_page(self, mode: str) -> bool:
        for attempt in range(1, TEAM_PRESSES + 1):
            button = self.look_again(self._team_button, f"{LABEL}：{mode}关卡页找「角色」")
            if button is None:
                return False
            self._sleep_after_recognition()
            self._click_box(button, after_sleep=1.0)  # 不用确认：下一行等角色页，没出来再按
            if wait_for(self._on_team_page, TEAM_PAGE_SECONDS, sleep=self.sleep, poll=0.5):
                return True
            self.log_info(f"{LABEL}：第{attempt}次点击「角色」后没看到角色页。")
        return False

    def _back_to_stage_page(self, mode: str) -> bool:
        """The back arrow until the stage page shows: looked for before every
        press, so it is never left as well."""
        for _attempt in range(BACK_PRESSES):
            if self._wait_for_stage_page(mode, timeout=0.0, quiet=True):
                return True
            self._click_reference(*BACK_BUTTON_POINT, after_sleep=1.0)  # 不用确认：下一行等关卡页，没回来再按
            if self._wait_for_stage_page(mode, timeout=BACK_SECONDS, quiet=True):
                return True
        self._failed(f"换预设队伍后没回到{mode}的关卡页")
        return False

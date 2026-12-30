"""Skipping a story that plays: the one way every task uses.

A story shows its F1/F2/F3 row top right; F2 (or the skip icon) opens the
「跳过对话」 box, Enter (or 确认) ends the story and Esc only cancels the box.
推剧情 reads both by picture (``main_story.screen.read_pictures``); 恢复主页
(Leo 2026-12-09) and the map tasks use the same two pictures through here.

YES-BD2 #177 (2026-12-23, 每周跑图): the first entry into 角色卡3 played its
opening story.  The map entry knew only one picture of the skip icon and
waited 45 s; its way home pressed F2, did not know the box F2 opens, and the
whole 每周跑图 failed on it.
"""

from __future__ import annotations

from ok.task.exceptions import FinishedException, TaskDisabledException

from src.tasks import story_answers
from src.tasks.BaseBD2Task import KEY_TAP_SECONDS
from src.tasks.main_story import screen as story_screen
from src.tasks.task_vision_mixin import REFERENCE_HEIGHT, REFERENCE_WIDTH
from src.utils.mouse_guard import clock as step_clock

DIALOG_WAIT_SECONDS = 3.0
END_WAIT_SECONDS = 8.0
POLL_SECONDS = 0.3
# A talk asks once; a story a few times.
QUESTIONS_MAX = 4
ENTER_KEY_CODE = 0x0D
SKIP = story_screen.Kind.SKIP
SKIP_DIALOG = story_screen.Kind.SKIP_DIALOG


def reading_of(frame):
    """The story on ``frame``: its F1/F2/F3 row (SKIP) or its 「跳过对话」 box
    (SKIP_DIALOG), else None."""
    if frame is None or getattr(frame, "size", 0) == 0:
        return None
    reading = story_screen.read_pictures(story_screen.to_1080(frame))
    if reading is not None and reading.kind in (SKIP, SKIP_DIALOG):
        return reading
    return None


def reading_now(vision):
    """``reading_of`` the screen now; None when it could not be read."""
    try:
        return reading_of(vision.capture())
    except (TaskDisabledException, FinishedException):
        raise
    except Exception:
        return None


def says_skip_box(text) -> bool:
    """The box's own words, for a box the tool did not open itself: its
    Esc / Enter keys alone could sit under another question."""
    flat = "".join(str(text or "").split())
    return any(word in flat for word in story_screen.SKIP_DIALOG_WORDS)


def wait_story(task, vision, done, seconds: float, clock=None):
    """Look until ``done(reading)``; (True, reading) or (False, last reading)."""
    clock = clock or step_clock
    end_at = clock() + seconds  # 自己等：故事的跳过框/故事结束只靠图片认，不是普通页面
    while True:
        reading = reading_now(vision)
        if done(reading):
            return True, reading
        if clock() >= end_at:
            return False, reading
        task.sleep(POLL_SECONDS)


def click_1080(task, point, name: str) -> None:
    task.operate_click(point[0] / REFERENCE_WIDTH, point[1] / REFERENCE_HEIGHT, name=name, after_sleep=0.5)  # 不用确认：调用处接着等跳过框/故事结束


def confirm_box(task, vision, reading, where: str, clock=None, then: str = "接着往下做") -> str:
    """The 「跳过对话」 box is open: Enter, or its 确认 when Enter did nothing.
    "left" once the story is gone, else "stuck"."""
    task.log_info(f"{where}：故事的「跳过对话」框，按 Enter 确认跳过（Esc 只会取消）。")
    send = getattr(task, "_send_game_key", None)
    if callable(send):
        send(ENTER_KEY_CODE, KEY_TAP_SECONDS)
    closed, _found = wait_story(
        task, vision, lambda r: r is None or r.kind != SKIP_DIALOG, DIALOG_WAIT_SECONDS, clock
    )
    if not closed and reading.point is not None:
        task.log_info(f"{where}：Enter 没关掉跳过框，点它的确认。")
        click_1080(task, reading.point, f"{where}：跳过对话确认")  # 不用确认：下一行等故事结束
    # About 1 s of black, then the page the story was opened from.
    ended, _found = wait_story(task, vision, lambda r: r is None, END_WAIT_SECONDS, clock)
    if ended:
        task.log_info(f"{where}：故事跳过了，{then}。")
        return "left"
    return "stuck"


def leave_story(task, vision, where: str, clock=None, then: str = "接着往下做") -> str:
    """Skip a story that is playing: "none" (no story), "left" or "stuck".
    Answer buttons are answered first (nothing else leaves them, YES-BD2
    #208); then F2 (or the skip button when F2 brings no box) and the box's
    确认 by Enter (or its button)."""
    reading = reading_now(vision)
    answering = story_answers.shown(vision)
    if reading is None and not answering:
        return "none"

    def look(done) -> bool:
        return wait_story(task, vision, lambda _reading: done(), story_answers.GONE_SECONDS, clock)[0]

    def box_shown(found) -> bool:
        return found is not None and found.kind == SKIP_DIALOG

    def box_or_answers(found) -> bool:
        return box_shown(found) or story_answers.shown(vision)

    for _question in range(QUESTIONS_MAX):
        if answering:
            if not story_answers.answer(task, vision, where, look):
                return "stuck"
            reading = reading_now(vision)
            if reading is None:
                # The talk goes on (its icons fade in again) or is over.
                _back, reading = wait_story(task, vision, lambda r: r is not None, DIALOG_WAIT_SECONDS, clock)
            if reading is None:
                task.log_info(f"{where}：答案选好了，{then}。")
                return "left"
        if reading.kind == SKIP_DIALOG:
            return confirm_box(task, vision, reading, where, clock, then)
        task.log_info(f"{where}：还在播放故事（右上角 F1/F2/F3），返回、H、Esc 在这里都没用，按 F2 跳过。")
        tap = getattr(task, "tap_key", None)
        if callable(tap):
            tap("F2", after_sleep=0.3)
        came, found = wait_story(task, vision, box_or_answers, DIALOG_WAIT_SECONDS, clock)
        if not came and found is None:
            return "left"
        if not came and reading.point is not None:
            task.log_info(f"{where}：F2 没叫出「跳过对话」框，点右上角的跳过按钮。")
            click_1080(task, reading.point, f"{where}：故事跳过按钮")  # 不用确认：下一行等跳过框
            came, found = wait_story(task, vision, box_or_answers, DIALOG_WAIT_SECONDS, clock)
        if not came:
            return "left" if found is None else "stuck"
        answering, reading = not box_shown(found), found
        if not answering:
            return confirm_box(task, vision, reading, where, clock, then)
    return "stuck"

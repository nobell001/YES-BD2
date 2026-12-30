"""The answer buttons of a talk or story, and picking one to get past them.

YES-BD2 #208 (12-29, 12-30): an 亲密度 talk stood at 「温情剧情片 / 恐怖惊悚片」
and the way home pressed F2, back, the house, H and Esc on it for a minute at
a time, twenty minutes in all, until 一键完成日常 gave up.  Nothing but an
answer leaves that screen: F2 is hidden there and the other keys do nothing.

The buttons are told by their frames, two thin light lines across the middle
70 px apart, so no language and no read is needed.  Share of the line that is
lighter than the rows beside it: 0.9 and more on all 341 real answer screens
(4K clone 2026-10-21, the player's 1080p of #208), never two buttons on 1484
other talk screens or on the 1072 pictures in tests/fixtures (2026-12-30).
"""

from __future__ import annotations

import cv2
import numpy as np
from ok.task.exceptions import FinishedException, TaskDisabledException

from src.tasks.affinity import answers
from src.tasks.BaseBD2Task import KEY_TAP_SECONDS
from src.tasks.main_story import screen as story_screen

# A button's frame at 1080p: 325-1595 wide, 70 high.  Looked at a little
# inside its ends, between the top row's icons and the talk's own line.
LINE_X = (345, 1575)
LINE_Y = (150, 900)
LINE_BESIDE = 3  # rows above and below that must be darker
LINE_LIGHTER = 5
LINE_SHARE_MIN = 0.7
BUTTON_HEIGHT = (60, 80)
KEY_CODES = (0x31, 0x32, 0x33)  # 1 / 2 / 3, the numbers on the buttons
GONE_SECONDS = 3.0


def buttons(frame) -> list[tuple[int, int]]:
    """(top, bottom) of each answer button at 1080p, top first; [] when the
    frame does not show two or more."""
    if frame is None or getattr(frame, "size", 0) == 0:
        return []
    part = story_screen.to_1080(frame)[LINE_Y[0] : LINE_Y[1], LINE_X[0] : LINE_X[1], :3]
    grey = cv2.cvtColor(part, cv2.COLOR_BGR2GRAY).astype(np.int16)
    middle = grey[LINE_BESIDE:-LINE_BESIDE]
    lighter = np.minimum(middle - grey[: -2 * LINE_BESIDE], middle - grey[2 * LINE_BESIDE :]) > LINE_LIGHTER
    # A line that falls between two rows (a scaled picture) is on either.
    share = (lighter[:-1] | lighter[1:]).mean(axis=1)
    lines: list[list[int]] = []
    for row in np.flatnonzero(share >= LINE_SHARE_MIN):
        if lines and row - lines[-1][-1] <= LINE_BESIDE:
            lines[-1].append(int(row))
        else:
            lines.append([int(row)])
    rows = [max(line, key=lambda y: share[y]) + LINE_Y[0] + LINE_BESIDE for line in lines]
    found, index = [], 0
    while index < len(rows) - 1:
        if BUTTON_HEIGHT[0] <= rows[index + 1] - rows[index] <= BUTTON_HEIGHT[1]:
            found.append((rows[index], rows[index + 1]))
            index += 2
        else:
            index += 1
    return found if len(found) >= 2 else []


def shown(vision) -> bool:
    return bool(buttons(_capture(vision)))


def _capture(vision):
    try:
        return vision.capture()
    except (TaskDisabledException, FinishedException):
        raise
    except Exception:
        return None


def _texts(vision, frame, found) -> list[str]:
    """What each button says, "" where nothing was read."""
    read = getattr(vision, "ocr_boxes", None)
    if not callable(read):
        return ["" for _ in found]
    # left, top, right, bottom as shares: Vision's ``roi`` counts in 1440p.
    area = (LINE_X[0] / 1920, found[0][0] / 1080, LINE_X[1] / 1920, found[-1][1] / 1080)
    try:
        boxes = read(frame, "故事选项", relative_roi=area) or []
    except (TaskDisabledException, FinishedException):
        raise
    except Exception:
        return ["" for _ in found]
    scale = 1080 / frame.shape[0]
    texts = []
    for upper, lower in found:
        inside = [
            b for b in boxes if upper <= (float(b.y) + float(b.height) / 2) * scale <= lower
        ]
        inside.sort(key=lambda b: float(b.x))
        texts.append("".join(str(getattr(b, "game_raw", "") or getattr(b, "name", "") or "") for b in inside))
    return texts


def answer(task, vision, where: str, wait) -> bool:
    """Press an answer when the buttons are up: True once they are gone.

    The bank's better answer when it has this very question, else the first.
    Its number key, then a click on the button.  ``wait(done)``: look until
    ``done()`` for a few seconds, True when it came."""
    frame = _capture(vision)
    found = buttons(frame)
    if not found:
        return False
    texts = _texts(vision, frame, found)
    pick = min(answers.pick_anywhere(texts), len(found) - 1)
    said = f"「{texts[pick]}」" if texts[pick] else f"第 {pick + 1} 个"
    task.log_info(f"{where}：画面停在选答案，不选就离不开，选{said}。")

    def gone() -> bool:
        return not shown(vision)

    send = getattr(task, "_send_game_key", None)
    if pick < len(KEY_CODES) and callable(send) and send(KEY_CODES[pick], KEY_TAP_SECONDS) and wait(gone):
        return True
    upper, lower = found[pick]
    task.log_info(f"{where}：按 {pick + 1} 没选到，改点这个答案。")
    task.operate_click(  # 不用确认：下一行看选项还在不在
        960 / 1920, (upper + lower) / 2 / 1080, name=f"{where}：选答案", after_sleep=0.5
    )
    return wait(gone)

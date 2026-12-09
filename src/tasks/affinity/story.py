"""The 故事 (剧情) of a costume, read when its panel shows a new one (Leo 2026-12-03).

「好感度右上角的筆記自動閱讀」, 「觸發時間只有打開該角色有剛好看到筆記處有紅色
驚嘆號 就把他解掉」: only on a panel the talk task opens anyway, and only when
the polaroid card top right (「故事 1/6」 繁中, 「剧情」 简中) carries the game's
red ◆「!」 badge.  The story count is no cue: 引退的传奇 奥利维尔 at 故事 1/6
has no badge, its next episode waits for LV.3 (4K clone 繁中 2026-12-03,
tests/fixtures/affinity/story_*).

Panel: the badge sits on the polaroid's top-right corner, (1812,187), 22 x 22
at 1080p; pressing the picture (1735,110) opens the 「故事」 popup.
Popup: one row per episode, y 342 / 434 / 526 / 618 / 710 / 802.  Watched:
reward ✓, 查看台词 and replay icons.  Ready and not watched: a white 「▶ 播放」
button with the same red badge on its top-right corner (1229,414), the
「播放」 word at (1185,433).  Locked: the row greyed with 「完成前一个故事后开启」
or 「达成亲密度等级7即开放。」, its grey 「播放」 still read by OCR, so the row to
play is found by the badge, never by the word.
Story (2K clone 繁中 2026-11-25): no confirm on 播放; Esc does nothing; F2
(or its button (1640,62)) asks 「跳过对话」 with 取消 (873,779) / 确认 (1044,779)
「ENTER OR SPACE」; Enter → about 1 s black → back on the popup.  Whether the
first watch shows a reward (钻石 80) is not seen yet: a reward overlay is
closed like the 15/15 one.
First watch (4K clone 繁中 2026-12-04, both costumes, Ep.02 and Ep.03): about
1 s after 确认 a blue 「REWARD / 获得1种」 banner with 钻石 80 covers the
popup, whose 「故事」 title still shows above it; 「点击画面将回到上一个画面。」
at the bottom.  Esc closed it.  Watching an episode can unlock the next one
(「完成前一个故事后开启」) with its own badge at once: it is watched too.
"""

from __future__ import annotations

from src.tasks.claim_page import find_red_badges

# -- panel --------------------------------------------------------------------
STORY_CARD_POINT = (1735, 110)  # the polaroid's picture
# Around the badge at (1812,187): the photo's own red (奇迹圣诞's red dress,
# the LV heart) never makes a ◆「!」 there (31 panels, 4K clone 2026-12-03).
STORY_BADGE_ROI = (1760, 140, 110, 100)
# Only the badge's own square, (1812,188) ± 13: when the photo's red runs
# into the badge (印鉴掠夺者's red coat, 2K clone 2026-12-09) the two make one
# red patch of 520, too big for a badge, and the wide look above drops it.
# Cut down to this square the badge stands alone again; the photo only
# reaches its top two rows (no frame of 75 here or in the fixtures lights).
STORY_BADGE_BOX = (1798, 177, 28, 26)
# -- popup --------------------------------------------------------------------
STORY_TITLE_ROI = (680, 220, 260, 60)
STORY_WORDS = ("故事", "剧情")
STORY_CLOSE_POINT = (1226, 248)  # the popup's ✕
# The 「▶ 播放」 buttons' column with their badges (x 1120-1250).
POPUP_BADGE_ROI = (1080, 300, 200, 560)
# The 「播放」 word on a badged button: x 1185, 19 px below the badge's centre.
PLAY_WORD_X = 1185
PLAY_BELOW_BADGE = 19
PLAY_WORD = ("播放",)
PLAY_WORD_SLACK = 40
# -- the story ----------------------------------------------------------------
SKIP_BUTTON_POINT = (1640, 62)
SKIP_DIALOG_ROI = (560, 300, 800, 540)
SKIP_WORDS = ("跳过",)
SKIP_CONFIRM_POINT = (1044, 779)
# The first-watch reward banner over the popup: its title, then the line
# under it all (「點擊畫面將回到上一個畫面。」, read in two pieces).
REWARD_ROI = (760, 300, 400, 110)
REWARD_WORDS = ("reward", "获得1种")
REWARD_LINE_ROI = (560, 960, 800, 60)
REWARD_LINE_WORDS = ("点击画面将回到", "回到上一个画面")
REWARD_LINE_POINT = (960, 988)
# Seconds: the story to start after 播放 / the skip box after F2 / back on the
# popup after 确认 (about 1 s live; slow PCs and a reward on top get more).
STORY_START_SECONDS = 8.0
SKIP_DIALOG_SECONDS = 3.0
STORY_END_SECONDS = 30.0
# Seconds for the badge after a talk's level up (the level-up reward is
# closed before the panel is read; the badge itself was not timed live).
AFTER_LEVEL_UP_SECONDS = 1.0
# At most the six episodes of one costume in one look.
MAX_EPISODES = 6


def card_badge(frame) -> bool:
    """The red ◆「!」 on the panel's 故事 polaroid: the wide look, or the
    badge's own square (red photo art touching the badge)."""
    if frame is None:
        return False
    return bool(find_red_badges(frame, STORY_BADGE_ROI) or find_red_badges(frame, STORY_BADGE_BOX))


def popup_badges(frame) -> list[int]:
    """Reference y of each badged 「▶ 播放」 in the popup, top first."""
    if frame is None:
        return []
    return find_red_badges(frame, POPUP_BADGE_ROI)


def play_point(badge_y: int, boxes: list) -> tuple[int, int]:
    """Where to press 播放 for the badge at ``badge_y``: the 「播放」 read on
    that row, else the button's usual place left-below the badge."""
    want_x, want_y = PLAY_WORD_X, badge_y + PLAY_BELOW_BADGE
    best = None
    for box in boxes or []:
        text = str(getattr(box, "name", "") or "")
        if not any(word in text for word in PLAY_WORD):
            continue
        cx = float(box.x) + float(box.width) / 2
        cy = float(box.y) + float(box.height) / 2
        if abs(cy - want_y) > PLAY_WORD_SLACK or abs(cx - want_x) > 2 * PLAY_WORD_SLACK:
            continue
        if best is None or abs(cy - want_y) < abs(best[1] - want_y):
            best = (round(cx), round(cy))
    return best or (want_x, want_y)


def is_story_title(text: str) -> bool:
    return any(word in text for word in STORY_WORDS)


def is_skip_dialog(text: str) -> bool:
    return any(word in text for word in SKIP_WORDS)


def is_reward(title_text: str, line_text: str) -> bool:
    """The first-watch reward banner: its 「REWARD」/「获得1种」 title, or the
    line telling to tap the screen to go back."""
    title = title_text.replace(" ", "").lower()
    line = line_text.replace(" ", "")
    return any(word in title for word in REWARD_WORDS) or any(word in line for word in REWARD_LINE_WORDS)

"""跑图的技能栏：探查、吸收、召集、压制四个放在右下角同一组，哪一格都可以。

Leo 2026-12-05 「只要技能欄這四個技能有在同一個tab裡面就好 不用照順序排」：
每个技能在第 1～5 格哪一格认出来就在那格按（placement），只有这一组里真的
没有某个技能才停下来，并说要把四个技能放在同一组。下面第 1→4 格的固定位置
只是「玩家照使用说明放」时的起点（先看那一格）。


玩家的问题摘要（v0.2.14，2026-10-26，1920×1080 视窗）：每张卡都「探查没有
开始（探查点击后未确认执行反馈：ratio=0.167, text=无可召集的战场怪物）」，一张
一张失败到最后，玩家看不出是技能放错了。画面上第 3 格是压制、第 4 格是探查，
第 1 格（被角色挡住）按下去是召集。跑图按固定栏位找技能，放错了每一格都按错。

这里在地图上看一次技能栏：四格各自认是哪一个采集技能。有一格清楚认出是
另一个采集技能，就停下来，一句话说哪一格放了什么、要怎么放。认不出的格子
（被角色、特效挡住）不算错，照常跑（「认不准就不按」只用在会按错的地方）。
"""

from __future__ import annotations

from dataclasses import replace

from src.tasks.map_trade import other_skills, skill_bar_empty
from src.utils import player_fix
from src.tasks.map_trade.action_icons import (
    ABSORB_ICON,
    ACTION_SLOT_CENTER_RELATIVE_ROIS,
    ACTION_SLOT_RELATIVE_ROIS,
    ACTION_SLOT_SEARCH_RADII_REFERENCE,
    SEARCH_ICON,
    SUBDUE_ICON,
    SUMMON_ICON,
    ActionIconSpec,
    ActionIconState,
)

# (slot number on the skill bar, slot name in action_icons, skill, its icon)
FIXED_SLOTS = (
    (1, "search", "探查", SEARCH_ICON),
    (2, "absorb", "吸收", ABSORB_ICON),
    (3, "summon", "召集", SUMMON_ICON),
    (4, "subdue", "压制", SUBDUE_ICON),
)
LAYOUT_TEXT = "探查、吸收、召集、压制"
# How the bar has to be set, in player words (Leo 2026-12-05: same group,
# any slot).
SETUP_TEXT = f"跑图要把{LAYOUT_TEXT}四个技能放在右下角同一组技能栏里（哪一格都可以）"
# Every slot a skill may sit in: the four above and the fifth (the player's
# own; Leo 2026-11-09 picked 「1～5 格都找，找到就在那格按」).
ALL_SLOTS = ((1, "search"), (2, "absorb"), (3, "summon"), (4, "subdue"), (5, "teleport"))
SLOT_NAMES = dict(ALL_SLOTS)
HOME_SLOT = {skill: slot for _number, slot, skill, _icon in FIXED_SLOTS}
# Two slots read: the collection group is on screen (else another group or
# no skill bar, and nothing can be said yet).
CONCLUSIVE_SLOTS = 2
SEEN = frozenset({ActionIconState.AVAILABLE, ActionIconState.USED})
# The icon itself passed, only lit or grey is not clear (UNKNOWN).  Enough to
# say which skill sits in a slot: #186 live test (第5章 bright sand, 2026-12-26)
# had a used 吸收 at brightness 0.80, between grey (0.78) and lit (0.85), and
# three groups were searched without it.  Whether to press is asked later.
IDENTIFIED = SEEN | {ActionIconState.UNKNOWN}


class SkillLayoutWrong(RuntimeError):
    """The skill bar holds the collection skills in other slots."""


class NoCollectionSkills(SkillLayoutWrong):
    """None of the three groups holds a collection skill, seen for sure."""


def icon_at_slot(icon: ActionIconSpec, slot: str) -> ActionIconSpec:
    """``icon`` looked for in another slot of the skill bar."""
    roi = ACTION_SLOT_RELATIVE_ROIS[slot]
    center = ACTION_SLOT_CENTER_RELATIVE_ROIS[slot]
    template = replace(icon.template, relative_roi=roi, candidate_center_roi=center)
    detection = icon.detection_template
    if detection is not None:
        detection = replace(detection, relative_roi=roi, candidate_center_roi=center)
    return replace(
        icon,
        template=template,
        detection_template=detection,
        slot_name=slot,
        search_radius_reference=ACTION_SLOT_SEARCH_RADII_REFERENCE[slot],
    )


_SPECS = {
    (number, skill): icon_at_slot(icon, slot)
    for number, slot in ALL_SLOTS
    for _n, _s, skill, icon in FIXED_SLOTS
}


def read_layout(detector, frame) -> dict[int, str | None]:
    """Slot number -> the one collection skill seen there (None: not clear)."""
    layout: dict[int, str | None] = {}
    for number, _slot in ALL_SLOTS:
        states = {
            skill: detector.detect(frame, _SPECS[(number, skill)]).state
            for _n, _s, skill, _i in FIXED_SLOTS
        }
        seen = [skill for skill, state in states.items() if state in SEEN] or [
            skill for skill, state in states.items() if state in IDENTIFIED
        ]
        layout[number] = seen[0] if len(seen) == 1 else None
    return layout


# A slot with a used/limit under it holds 吸收, 召集 or 压制.  Which one, when
# none of the three passes as an icon (grey is see-through: on snow and sand
# the picture under it is brighter than the icon), is the one it looks most
# like.  1169 real 16:9 pictures with the collection skills on the bar
# (2026-12-29): the icons alone gave all three on 954, with this rule on 1133.
# Right for every slot that also passed as an icon (0.10 ahead at least) and
# for every other one from 0.02 ahead on; the two wrong ones led by 0.007 at
# most.
CLOSEST_MIN_LEAD = 0.04


def closest(detector, frame, number: int, skills, lead=CLOSEST_MIN_LEAD) -> str | None:
    """The one of ``skills`` that slot ``number`` looks most like, more than
    ``lead`` ahead of the others."""
    scores = []
    for skill in skills:
        match = getattr(detector.detect(frame, _SPECS[(number, skill)]), "match", None)
        score = getattr(match, "composite_evidence_score", None)
        if not isinstance(score, (int, float)) or not score > 0:
            return None
        scores.append((float(score), skill))
    scores.sort(reverse=True)
    if len(scores) < 2 or scores[0][0] - scores[1][0] <= lead:
        return None
    return scores[0][1]


def group_holds(detector, frame) -> tuple[str, ...] | None:
    """The skills in slots 1-5 of the group on screen, in slot order (empty:
    ()).  None unless every slot is told for sure: a collection skill, another
    known skill or a bare 「+」, so a skill nobody made out never counts as
    missing (YES-BD2 #204)."""
    if skill_bar_empty.bar_empty(frame):
        return ()
    bare = skill_bar_empty.slot_scores(frame)
    names = []
    for index, (number, slot) in enumerate(ALL_SLOTS):
        name = other_skills.other_skill_at(frame, slot)
        if name is None:
            seen = [
                skill
                for _n, _s, skill, _i in FIXED_SLOTS
                if detector.detect(frame, _SPECS[(number, skill)]).state in SEEN
            ]
            name = seen[0] if len(seen) == 1 else None
        if name is not None:
            names.append(name)
        elif index >= len(bare) or bare[index] < skill_bar_empty.PLUS_SURE:
            return None
    return tuple(names)


def conclusive(layout: dict[int, str | None]) -> bool:
    return sum(skill is not None for skill in layout.values()) >= CONCLUSIVE_SLOTS


def wrong_slots(layout: dict[int, str | None]) -> list[tuple[int, str, str]]:
    """(slot, skill seen there, skill that belongs there) for each wrong slot."""
    expected = {number: skill for number, _slot, skill, _icon in FIXED_SLOTS}
    return [
        (number, seen, expected[number])
        for number, seen in sorted(layout.items())
        if number in expected and seen is not None and seen != expected[number]
    ]


def placement(reads) -> tuple[dict[str, str], list[tuple[int, str, str]]]:
    """(skill -> slot name for each skill seen away from its own slot in
    every read, wrong slots whose own skill is seen nowhere).

    Leo 2026-11-09: a skill found in any of slots 1-5 is pressed where it
    is; only one not found anywhere stops the run.  A skill also seen in its
    own slot stays there."""
    moved: dict[str, str] = {}
    for _n, home, skill, _icon in FIXED_SLOTS:
        places = [
            {number for number, seen in layout.items() if seen == skill} for layout in reads
        ]
        common = set.intersection(*places) if places else set()
        home_number = next(n for n, slot in ALL_SLOTS if slot == home)
        if home_number in common or len(common) != 1:
            continue
        moved[skill] = SLOT_NAMES[next(iter(common))]
    wrong = [
        (number, seen, should)
        for number, seen, should in wrong_slots(reads[0])
        if (number, seen, should) in wrong_slots(reads[-1]) and should not in moved
    ]
    return moved, wrong


def slot_number_of(slot_name: str) -> int:
    return next(n for n, slot in ALL_SLOTS if slot == slot_name)


def _box_at(home_box, home_slot: str, slot: str):
    """``home_box`` (relative, measured under ``home_slot``) moved by the
    distance from that slot's centre to ``slot``'s."""
    from src.tasks.map_trade.action_icons import (
        ACTION_SLOT_CENTERS_REFERENCE,
        SKILL_REFERENCE_HEIGHT,
        SKILL_REFERENCE_WIDTH,
    )

    hx, hy = ACTION_SLOT_CENTERS_REFERENCE[home_slot]
    tx, ty = ACTION_SLOT_CENTERS_REFERENCE[slot]
    dx, dy = (tx - hx) / SKILL_REFERENCE_WIDTH, (ty - hy) / SKILL_REFERENCE_HEIGHT
    left, top, right, bottom = home_box
    return (left + dx, top + dy, right + dx, bottom + dy)


def count_roi_at(home_box, skill: str, slot: str):
    """The skill's count box when it sits in ``slot``: where it sits under
    its own icon, moved with the icon."""
    return _box_at(home_box, HOME_SLOT[skill], slot)


def message(wrong: list[tuple[int, str, str]]) -> str:
    """「这组技能栏没找到压制（第4格是吸收）……」 in player words: a skill seen
    in no slot of the group on screen while its usual slot holds another
    collection skill (any order is fine, Leo 2026-12-05)."""
    missing = "、".join(dict.fromkeys(should for _number, _seen, should in wrong))
    slots = "、".join(f"第{number}格是{seen}" for number, seen, _should in wrong)
    return player_fix.mark(
        f"这组技能栏没找到{missing}（{slots}，其他格也没认出{missing}；"
        f"被角色或特效挡住也会认不出）。{SETUP_TEXT}。"
        "请在游戏里放好技能再开始，这次先不跑。"
    )


def slot_number(skill: str) -> int:
    return next(n for n, _slot, name, _icon in FIXED_SLOTS if name == skill)


# Said when the other skill groups were looked through too (a player
# 2026-12-04 kept the four skills in group 2 while group 1 was on screen).
GROUPS_SEARCHED_TEXT = "其他技能组（第1～3组）也找过了，都没有{skill}"


def _searched(skill: str, groups_searched: bool) -> str:
    return f"{GROUPS_SEARCHED_TEXT.format(skill=skill)}。" if groups_searched else ""


def missing_message(skill: str, *, groups_searched: bool = False) -> str:
    """The skill is not on the bar: its slot shows neither its icon nor a
    count (Leo 2026-11-09 「沒數字 代表根本不是 吸收召集壓制這三個」「玩家設定錯
    …停下來 然後說…應該設定成怎麼樣 然後重試」)."""
    number = slot_number(skill)
    return player_fix.mark(
        f"技能栏第{number}格不是{skill}（认不出图标，下面也没有次数），其他格也没找到{skill}。"
        f"{_searched(skill, groups_searched)}{SETUP_TEXT}。"
        "请在游戏里放好技能后重新开始跑图，这次先不跑。"
    )


def other_skill_message(
    skill: str, other: str, number: int | None = None, *, groups_searched: bool = False
) -> str:
    """A skill that is not a collection one sits where ``skill`` belongs and
    ``skill`` is found in no other slot."""
    number = number or slot_number(skill)
    return player_fix.mark(
        f"技能栏第{number}格是{other}，不是{skill}，其他格也没找到{skill}。"
        f"{_searched(skill, groups_searched)}{SETUP_TEXT}。"
        "请在游戏里放好技能后重新开始跑图，这次先不跑。"
    )


def groups_text(groups: dict[int, tuple[str, ...]]) -> str:
    """What each group holds instead of the collection skills, the empty
    groups last (YES-BD2 #200)."""
    filled = [f"第{group}组是{'、'.join(names)}" for group, names in sorted(groups.items()) if names]
    empty = "、".join(str(group) for group, names in sorted(groups.items()) if not names)
    return "，".join(filled + ([f"第{empty}组是空的"] if empty else []))


def no_skills_message(groups: dict[int, tuple[str, ...]]) -> str:
    """No collection skill in any of the three groups, seen for sure on two
    cards one after the other: every other card would end the same."""
    return player_fix.mark(
        f"技能栏三组里都没有采集技能（{groups_text(groups)}）。{SETUP_TEXT}。"
        "请在游戏里放好技能后重新开始跑图，这次先不跑。"
    )

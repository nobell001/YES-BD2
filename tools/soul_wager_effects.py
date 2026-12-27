"""Turn BD2DB's 简中 skill lines of 死魂之盘 into numbers the fight model runs.

Used by tools/fetch_souseha_soul_wager.py.  A line becomes a list of parts
``[trigger, conditions, actions]``; src/tasks/soul_wager/fight.py says what
each word does.  A clause it does not know is returned as unread, so a new
season's wording shows up when the data is refreshed.
"""

from __future__ import annotations

import re

N = r"(\d+(?:\.\d+)?)"
S = r"\{(\d+)\}"
MARKS = {"19": 1, "21": 2}
# {13}…{16}, {22}: which units count; the data lists those tags itself.
WHO = rf"位于{S}(?:且可(?:施加|获得){S})?(?:的|，)?(?:{S}|传说、神话等级|冷却中|治疗型|支援型)?型?"


def plain(text: str) -> str:
    text = re.sub(r"<sprite=(\d+)>", r"{\1}", text)
    text = re.sub(r"<[^>]*>", "", text)
    return re.sub(r"\s+", "", text.replace("\\n", ""))


def _number(text: str) -> float | int:
    value = float(text)
    return int(value) if value.is_integer() else value


TRIGGERS = (
    (r"战斗开始", lambda m: ["start"]),
    (rf"每{N}秒", lambda m: ["every", _number(m[1])]),
    (r"攻击命中", lambda m: ["hit", 1]),
    (rf"(?:攻击)?每命中{N}次时?", lambda m: ["hit", _number(m[1])]),
    (r"每次冷却时间", lambda m: ["act"]),
    (rf"{WHO}(攻击型)?角色攻击命中时?", lambda m: ["their_hit", MARKS[m[1]]]),
    (rf"{WHO}角色每{N}次技能冷却时间结束时", lambda m: ["their_act", MARKS[m[1]], _number(m[4])]),
    (rf"{WHO}角色行动时", lambda m: ["their_act", MARKS[m[1]], 1]),
    (r"受到近程攻击时", lambda m: ["struck", "near"]),
    (r"受到远程攻击时", lambda m: ["struck", "far"]),
    (r"受到近程／远程攻击时", lambda m: ["struck", "any"]),
    (r"对手昏厥时", lambda m: ["foe_stunned"]),
    (rf"当?自身生命力低于{N}%时", lambda m: ["low", _number(m[1])]),
    (rf"当?{S}达到{N}以上时", lambda m: ["have", int(m[1]), _number(m[2])]),
    (rf"当自身持有的减益总数达到{N}及以上时", lambda m: ["debuffed", _number(m[1])]),
    (
        rf"当对手(?:拥有|持有)的减益总数达到{N}(?:及)?以上时",
        lambda m: ["foe_debuffed", _number(m[1])],
    ),
    (rf"每次解除对手{N}个增益时", lambda m: ["removed", _number(m[1])]),
    (r"每次解除对手的增益时", lambda m: ["removed", 1]),
    (rf"每?获得{N}?{S}时?", lambda m: ["gained", int(m[2]), _number(m[1] or "1")]),
    (rf"每次向对手施加{N}个{S}时", lambda m: ["applied", int(m[2]), _number(m[1])]),
)

# A condition or a multiplier for the rest of its sentence.
CONDITIONS = (
    (rf"有{N}%的?概率", lambda m: ["chance", _number(m[1])]),
    (rf"每有1个空置的{S}格", lambda m: ["per_empty", 1]),
    (rf"每有1[名个]{WHO}(攻击型)?角色", lambda m: ["per_unit", MARKS[m[1]], int(bool(m[4]))]),
    (rf"(?:每持有[1一]个|每拥有1){S}", lambda m: ["per_mine", int(m[1])]),
    (r"每持有1个增益", lambda m: ["per_mine", "buff"]),
    (r"每持有1个减益", lambda m: ["per_mine", "debuff"]),
    (rf"对手(?:身上)?每(?:有|持有)1个?{S}", lambda m: ["per_foe", int(m[1])]),
    (r"对手每持有1个减益", lambda m: ["per_foe", "debuff"]),
    (rf"(?:使用|消耗){N}{S}", lambda m: ["pay", int(m[2]), _number(m[1])]),
    (
        rf"(?:若对手|当对手|对手)(?:拥有|持有)(?:的)?{N}(?:及)?以上的{S}时?",
        lambda m: ["if_foe", int(m[2]), _number(m[1])],
    ),
    (rf"当?对手持有的{S}达到{N}及以上时", lambda m: ["if_foe", int(m[1]), _number(m[2])]),
    (rf"拥有{N}以上的{S}时", lambda m: ["if_mine", int(m[2]), _number(m[1])]),
    (rf"当持有的{S}达到{N}及以上时", lambda m: ["if_mine", int(m[1]), _number(m[2])]),
    (rf"该角色及{WHO}(攻击型)?角色", lambda m: ["on", MARKS[m[1]], int(bool(m[4])), 1]),
    (rf"使?{WHO}(攻击型)?(?:角色|单位)", lambda m: ["on", MARKS[m[1]], int(bool(m[4])), 0]),
    (r"各阵营攻击型角色", lambda m: ["on", 0, 1, 0]),
    (r"该角色|自身", lambda m: ["on", -1, 0, 1]),
    (
        rf"(?:在{N}秒内|持续{N}秒的?|效果持续{N}秒)",
        lambda m: ["for", _number(m[1] or m[2] or m[3])],
    ),
    (r"(?:直到|在)?战斗结束(?:前)?(?:所)?|持续(?:至|到)战斗结束", lambda m: None),
    (r"每场战斗(?:最多|仅)触发1次", lambda m: ["times", 1]),
    (rf"每场战斗最多触发{N}次", lambda m: ["times", _number(m[1])]),
    (r"若未持有增益|若敌人没有任何减益效果|若对手未持有减益", lambda m: ["else"]),
    (r"期间不受任何伤害|额外|则|使|让|并", lambda m: None),
)

ACTIONS = (
    (rf"{S}获得{N}", lambda m: [["gain", int(m[1]), _number(m[2])]]),
    (
        rf"({S}(?:[、和]{S})+)各获得{N}",
        lambda m: [["gain", int(s), _number(m[4])] for s in re.findall(S, m[1])],
    ),
    (rf"(?:额外)?(?:获得|恢复){N}(?:的)?{S}", lambda m: [["gain", int(m[2]), _number(m[1])]]),
    (rf"获得{S}和{S}各{N}", lambda m: [["gain", int(m[i]), _number(m[3])] for i in (1, 2)]),
    (rf"获得各{N}的{S}和{S}", lambda m: [["gain", int(m[i]), _number(m[1])] for i in (2, 3)]),
    (rf"额外获得相同数量的{S}", lambda m: [["gain", int(m[1]), 1]]),
    (rf"获得所有增益{N}个", lambda m: [["gain", s, _number(m[1])] for s in range(7)]),
    (rf"随机获得1{S}、{S}或{S}", lambda m: [["gain_one_of", [int(m[1]), int(m[2]), int(m[3])], 1]]),
    (
        rf"(?:随机获得{N}个增益|获得(?:{N}个随机增益|随机增益{N}个))",
        lambda m: [["gain_random", 0, _number(m[1] or m[2] or m[3])]],
    ),
    (rf"获得持有数量最多的增益{N}个", lambda m: [["gain_most", 0, _number(m[1])]]),
    (rf"(?:向对手|向其|对其)施加{N}{S}", lambda m: [["foe", int(m[2]), _number(m[1])]]),
    (rf"向对手施加{N}的{S}和{S}", lambda m: [["foe", int(m[i]), _number(m[1])] for i in (2, 3)]),
    (rf"(?:向对手|随机)施加{N}个?(?:随机)?减益", lambda m: [["foe_random", 0, _number(m[1])]]),
    (rf"向对手施加{N}个(?:持有|拥有)数量最多的减益", lambda m: [["foe_most", 0, _number(m[1])]]),
    (rf"(?:恢复{N}生命力|生命力恢复{N})", lambda m: [["heal", 0, _number(m[1] or m[2])]]),
    (rf"(?:额外)?(?:恢复{N}耐力|耐力恢复{N})", lambda m: [["stamina", 0, _number(m[1] or m[2])]]),
    (
        rf"恢复{N}生命力和{N}耐力",
        lambda m: [["heal", 0, _number(m[1])], ["stamina", 0, _number(m[2])]],
    ),
    (rf"最大生命力增加{N}", lambda m: [["max_hp", 0, _number(m[1])]]),
    (rf"受到{N}的?固定伤害", lambda m: [["hurt_self", 0, _number(m[1])]]),
    (rf"(?:对其|对手)造成{N}固定伤害", lambda m: [["fixed", 0, _number(m[1])]]),
    (rf"(?:受到的伤害减少{N}|减少{N}伤害)", lambda m: [["soften", 0, _number(m[1] or m[2])]]),
    (
        rf"(?:减少(?:对手|目标){N}耐力|(?:使)?其耐力(?:减少|降低){N})",
        lambda m: [["tire", 0, _number(m[1] or m[2])]],
    ),
    (rf"净化{N}个?(?:随机)?减益", lambda m: [["cleanse", 0, _number(m[1])]]),
    (rf"净化{N}{S}", lambda m: [["cleanse_one", int(m[2]), _number(m[1])]]),
    (rf"净化当前持有数量最多的减益{N}个", lambda m: [["cleanse", 0, _number(m[1])]]),
    (rf"解除对手(?:拥有|持有)?(?:的)?{N}个(?:随机)?增益", lambda m: [["strip", 0, _number(m[1])]]),
    (r"获得该增益", lambda m: [["keep_stripped", 0, 1]]),
    (
        rf"解除对手(?:拥有|持有)?(?:的)?{N}个?{S}",
        lambda m: [["strip_one", int(m[2]), _number(m[1])]],
    ),
    (rf"解除对手的{N}个{S}", lambda m: [["strip_one", int(m[2]), _number(m[1])]]),
    (rf"解除对手{N}个所有增益", lambda m: [["strip_one", s, _number(m[1])] for s in range(7)]),
    (rf"解除对手(?:拥有|持有)?数量最多的增益{N}", lambda m: [["strip", 0, _number(m[1])]]),
    (rf"(?:额外)?破坏{N}(?:{S})?", lambda m: [["break", 0, _number(m[1])]]),
    (rf"造成的伤害增加{N}", lambda m: [["damage", 0, _number(m[1])]]),
    (rf"命中率(?:增加|提高){N}%", lambda m: [["aim", 0, _number(m[1])]]),
    (rf"暴击率(?:增加|提高){N}%", lambda m: [["crit", 0, _number(m[1])]]),
    (rf"行动速度(?:提高|增加){N}%", lambda m: [["speed", 0, _number(m[1])]]),
    (rf"行动速度降低{N}%", lambda m: [["speed", 0, -_number(m[1])]]),
    (rf"耐力消耗(?:量)?减少{N}", lambda m: [["cost", 0, -_number(m[1])]]),
    (rf"耐力消耗(?:量)?增加{N}", lambda m: [["cost", 0, _number(m[1])]]),
    (rf"(?:对手)?昏厥{N}秒", lambda m: [["stun", 0, _number(m[1])]]),
    (r"该?角色?发动攻击时不消耗耐力", lambda m: [["free", 0, 1]]),
    (rf"在{N}秒进入无敌状态", lambda m: [["shield_time", 0, _number(m[1])]]),
    (r"(?:且)?不消耗耐力", lambda m: []),
    (r"立即(?:发动)?攻击|再次攻击|额外发动1次攻击", lambda m: [["attack", 0, 1]]),
)


def _match(patterns, text):
    """The longest pattern that starts ``text``: (what it says, the rest)."""
    best = None
    for pattern, build in patterns:
        found = re.match(pattern, text)
        if found and found.end() and (best is None or found.end() > best[0].end()):
            best = (found, build)
    if best is None:
        return None
    return best[1](best[0]), text[best[0].end() :]


def _spell_out(sentence: str) -> str:
    """Short forms written in full: 「1{0}和15{12}」 → two gains."""
    lasting = re.match(rf"获得持续{N}秒的{N}{S}$", sentence)
    if lasting:
        return f"持续{lasting[1]}秒获得{lasting[2]}{{{lasting[3]}}}"
    sentence = re.sub(rf"(获得{N}{S})和{S}", r"\1，获得\2{\4}", sentence)
    sentence = re.sub(rf"(获得{N}{S})和{N}{S}", r"\1，获得\4{\5}", sentence)
    sentence = re.sub(rf"(恢复{N}生命力)和{N}耐力", r"\1，恢复\3耐力", sentence)
    sentence = re.sub(rf"(每持有1个{S}，)额外获得{N}$", r"\1额外获得\3{12}", sentence)
    sentence = re.sub(rf"(获得{N}{S})和{N}最大生命力", r"\1，最大生命力增加\4", sentence)
    return re.sub(rf"额外恢复{N}$", r"额外恢复\1生命力", sentence)


def parse(line: str) -> tuple[list, list[str]]:
    """(parts, what was not read) of one skill line."""
    text = plain(line)
    trigger = ["always"]
    found = next(
        (
            (build(match), match)
            for pattern, build in TRIGGERS
            if (match := re.match(rf"(?:{pattern})[：，]", text)) is not None
        ),
        None,
    )
    if found is not None:
        trigger, text = found[0], text[found[1].end() :]
    parts, unread = [], []
    for sentence in filter(None, text.split("。")):
        rest, conditions, actions = _spell_out(sentence), [], []
        while rest:
            rest = rest.lstrip("，、；：且")
            if not rest:
                break
            read = _match(ACTIONS, rest)
            if read is not None:
                actions += read[0]
                rest = read[1]
                continue
            read = _match(CONDITIONS, rest)
            if read is None:
                unread.append(rest)
                break
            if read[0] is not None:
                if actions and read[0][0] in ("on", "per_unit", "per_empty", "per_mine", "chance"):
                    parts.append([trigger, conditions, actions])
                    conditions = [
                        c for c in conditions if c[0] in ("chance", "pay", "for", "times")
                    ]
                    conditions = [c for c in conditions if c[0] != "pay"]
                    actions = []
                conditions = [*conditions, read[0]]
            rest = read[1]
        if actions:
            parts.append([trigger, conditions, actions])
        elif conditions and parts:
            # 「每场战斗最多触发1次。」 stands alone: it is about all before it.
            for part in parts:
                part[1] = [*part[1], *conditions]
    return parts, unread

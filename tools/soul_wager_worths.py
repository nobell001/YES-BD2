"""Learn what to buy on each 死魂之盘 board, in the battle model (no game needed).

    python tools/soul_wager_worths.py                    # every board of data/season.json
    python tools/soul_wager_worths.py --board 废弃据点2 --rounds 4
    python tools/soul_wager_worths.py --check 32         # only play whole runs, change nothing

Whole runs are played against a made-up shop with the present
data/worths.json.  Then every unit is put on boards of those runs, and what
it does for the fights still to come is its new worth.  The new numbers are
kept only when more runs are cleared with them.  Run it after season.json or
items.json changed; pypy3 does it in about a quarter of the time.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.tasks.soul_wager import builds, planner
from src.tasks.soul_wager.board import Board, Piece
from src.tasks.soul_wager.fight import fight
from src.tasks.soul_wager.items import GEAR, TILE, UNIT, all_items
from src.tasks.soul_wager.judge import Judge
from src.tasks.soul_wager.run_state import START, START_COINS
from src.tasks.soul_wager.teams import our_team, season, their_team

WON_COINS, LOST_COINS, TRIES = 16, 10, 5
# 794 shops of season 4 (4K clone 2026-12-25/26), 2300 units: what is offered
# goes by the number of the stage alone, on boards of 10 stages and of 15.
KINDS = {UNIT: 0.79, TILE: 0.155, GEAR: 0.055}
SALE = 0.09
GRADES = (  # of units and tiles, 0 普通 … 6, in stage 1, 2 …; the last row for all after it
    (0.63, 0.24, 0.13, 0.00, 0.00, 0.00, 0.00),
    (0.56, 0.22, 0.19, 0.03, 0.00, 0.00, 0.00),
    (0.52, 0.24, 0.21, 0.03, 0.00, 0.00, 0.00),
    (0.50, 0.28, 0.16, 0.04, 0.02, 0.00, 0.00),
    (0.36, 0.28, 0.30, 0.06, 0.00, 0.00, 0.00),
    (0.28, 0.27, 0.24, 0.15, 0.05, 0.01, 0.00),
    (0.25, 0.21, 0.24, 0.16, 0.11, 0.03, 0.00),
    (0.15, 0.14, 0.21, 0.25, 0.18, 0.07, 0.00),
    (0.16, 0.18, 0.17, 0.23, 0.14, 0.12, 0.00),
    (0.15, 0.16, 0.17, 0.15, 0.21, 0.15, 0.01),
    (0.09, 0.13, 0.18, 0.17, 0.15, 0.16, 0.12),
)
FLOOR = 20001  # 普通地块
JUDGED = 4  # fights of the planner's judge: fewer than live, it is for speed only
AHEAD = (0, 3, 6)
WALLS_COUNT = 3.0  # the stages where runs end, against 1 for each of AHEAD


def shop(rng: random.Random, stage: int) -> list[planner.Offer]:
    grades = GRADES[min(stage, len(GRADES)) - 1]
    offers = []
    while len(offers) < 4:
        kind = rng.choices(list(KINDS), list(KINDS.values()))[0]
        grade = rng.choices(range(len(grades)), grades)[0]
        fitting = [one for one in all_items().values() if (one.kind, one.grade) == (kind, grade)]
        if fitting:
            one = rng.choice(fitting)
            price = (one.price + 1) // 2 if rng.random() < SALE else one.price
            offers.append(planner.Offer(len(offers), one.id, max(1, price)))
    return offers


@dataclass
class Played:
    cleared: bool
    stage: int  # the last one fought
    boards: list[tuple[int, tuple[Piece, ...]]]  # what stood in each fight


def play(seed: int, board: str, fights: int) -> Played:
    """One whole run; with 0 ``fights`` the worths alone decide what is bought."""
    rng = random.Random(seed)
    stages = season()["boards"][board]["stages"]
    build = builds.build_for(board)
    pieces, coins, tries, stage, uid = list(START), START_COINS, TRIES, 1, 100
    boards = []
    while tries:
        offers, refreshes = shop(rng, stage), 0
        judge = Judge(board, stage, fights) if fights else None
        for _ in range(80):
            state = planner.State(
                coins, tuple(offers), tuple(pieces), refreshes, last=stage == stages, tries=tries
            )
            move = planner.next_move(state, build, judge)
            if move.kind == planner.BATTLE:
                break
            if move.kind == planner.REFRESH:
                coins -= state.refresh_price
                refreshes += 1
                offers = [
                    old if old.reserved and not old.sold else new
                    for old, new in zip(offers, shop(rng, stage))
                ]
            elif move.kind == planner.RESERVE:
                offers[move.slot] = replace(offers[move.slot], reserved=True)
            elif move.kind == planner.BUY:
                coins -= offers[move.slot].price
                offers[move.slot] = replace(offers[move.slot], sold=True)
                uid += 1
                pieces.append(replace(move.piece, uid=uid))
            else:
                at = next(i for i, one in enumerate(pieces) if one.uid == move.piece.uid)
                if move.kind == planner.SELL:
                    coins += (pieces.pop(at).item.price + 1) // 2
                else:
                    coins -= pieces[at].item.upgrades[pieces[at].level]
                    pieces[at] = replace(pieces[at], level=pieces[at].level + 1)
        boards.append((stage, tuple(pieces)))
        end = fight(our_team(Board(tuple(pieces)), stage), their_team(board, stage), rng.random())
        coins += WON_COINS if end.won else LOST_COINS
        if not end.won:
            tries -= 1
        elif stage == stages:
            return Played(True, stage, boards)
        else:
            stage += 1
    return Played(False, stage, boards)


def _score(board: str, stage: int, pieces, fights: int, walls: dict[int, float]) -> float:
    """How these pieces do in this stage and in the ones today's coins must last for."""
    stages = season()["boards"][board]["stages"]
    counts = {min(stages, stage + more): 1.0 for more in AHEAD}
    for at, share in walls.items():
        if at >= stage:
            counts[at] = counts.get(at, 0.0) + WALLS_COUNT * share
    total = sum(count * Judge(board, at, fights).score(pieces) for at, count in counts.items())
    return total / sum(counts.values())


def _with_room(board: str, stage: int, pieces, fights: int, walls):
    """That board with some floor left for one more unit, and how good it is."""
    build = builds.build_for(board)
    for uid in (-2, -3, -4):
        for _worth, tile in planner.best_places(pieces, Piece(uid, FLOOR), build):
            pieces = (*pieces, tile)
    return stage, pieces, _score(board, stage, pieces, fights, walls)


def _worth_of(board: str, unit: int, level: int, bases, fights: int, walls) -> float | None:
    build = builds.build_for(board)
    gains = [
        _score(board, stage, (*pieces, put), fights, walls) - score
        for stage, pieces, score in bases
        for _worth, put in planner.best_places(pieces, Piece(-1, unit, level=level), build)
    ]
    return sum(gains) / len(gains) if gains else None


def learn(pool, board: str, runs: int, bases: int, fights: int) -> dict[int, tuple[float, float]]:
    last = season()["boards"][board]["stages"]
    played = list(pool.map(play, range(1000, 1000 + runs), [board] * runs, [JUDGED] * runs))
    boards = [entry for one in played for entry in one.boards if entry[0] > 1]
    boards = random.Random(1).sample(boards, min(len(boards), 3 * bases))
    count = len(boards)
    stages, stood = zip(*boards)
    ends = Counter(one.stage for one in played if not one.cleared)
    walls = {stage: number / sum(ends.values()) for stage, number in ends.items()}
    roomy = pool.map(_with_room, [board] * count, stages, stood, [fights] * count, [walls] * count)
    # Where all is won or lost anyway one more unit shows nothing.
    telling = [one for one in roomy if -0.93 < one[2] < 0.7][:bases]
    jobs = [
        (one.id, level)
        for one in all_items().values()
        if one.is_unit and any(row[one.grade] for row in GRADES[:last])
        for level in (0, builds.LEARNED_LEVEL)
    ]
    size = len(jobs)
    units, levels = zip(*jobs)
    found = pool.map(
        _worth_of,
        [board] * size,
        units,
        levels,
        [telling] * size,
        [fights] * size,
        [walls] * size,
        chunksize=4,
    )
    worths = dict(zip(jobs, found))
    return {
        unit: (round(worths[unit, 0], 3), round(worths[unit, builds.LEARNED_LEVEL] or 0.0, 3))
        for unit in units
        if worths[unit, 0] is not None
    }


def _stored() -> dict:
    return json.loads(builds.WORTHS.read_text(encoding="utf-8")) if builds.WORTHS.exists() else {}


def _store(worths: dict) -> None:
    order = {name: worths[name] for name in season()["boards"] if name in worths}
    lines = [f" {json.dumps(k, ensure_ascii=False)}: {json.dumps(v)}" for k, v in order.items()]
    builds.WORTHS.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8", newline="\n")


def check(board: str, runs: int, fights: int) -> int:
    with ProcessPoolExecutor() as pool:  # new processes: the worths may just have changed
        played = list(pool.map(play, range(runs), [board] * runs, [fights] * runs))
    lost_at = sorted(one.stage for one in played if not one.cleared)
    cleared = sum(one.cleared for one in played)
    print(f"{board}：{runs} 局通关 {cleared} 局，没通关的停在第 {lost_at} 关", flush=True)
    return cleared


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--board", choices=list(season()["boards"]))
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--mix", type=float, default=0.6, help="part of the new numbers")
    parser.add_argument("--bases", type=int, default=40)
    parser.add_argument("--fights", type=int, default=6)
    parser.add_argument("--runs", type=int, default=64, help="whole runs that decide what is kept")
    parser.add_argument("--check", type=int, metavar="RUNS", help="play whole runs with the judge")
    args = parser.parse_args()
    for board in [args.board] if args.board else season()["boards"]:
        if args.check:
            check(board, args.check, args.fights)
            continue
        kept = _stored()
        best = check(board, args.runs, JUDGED)
        for _round in range(args.rounds):
            with ProcessPoolExecutor() as pool:
                new = learn(pool, board, 24, args.bases, args.fights)
            worths = _stored()
            old = worths.get(board, {})
            worths[board] = {
                str(unit): [
                    round((1 - args.mix) * a + args.mix * b, 3) if old else b
                    for a, b in zip(old.get(str(unit), (0.0, 0.0)), pair)
                ]
                for unit, pair in new.items()
            }
            _store(worths)
            cleared = check(board, args.runs, JUDGED)
            if cleared > best:
                best, kept = cleared, worths
        _store(kept)


if __name__ == "__main__":
    main()

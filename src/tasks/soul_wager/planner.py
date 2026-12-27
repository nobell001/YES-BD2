"""The next move in 死魂之盘, one at a time.

The task reads the screen, asks :func:`next_move`, makes that one move, and
reads again; nothing here assumes the last move worked.  Only the coins the
run hands out are ever spent.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace

from src.tasks.soul_wager.board import Board, Piece, cells_at
from src.tasks.soul_wager.builds import Build
from src.tasks.soul_wager.items import COOLDOWN, GEAR, MAX_LEVEL, Cell, Item, item
from src.tasks.soul_wager.judge import Judge

BUY, PLACE, SELL, UPGRADE, RESERVE = "买", "摆放", "卖", "升级", "预约"
REFRESH, BATTLE = "刷新", "开战"

REFRESHES = 5  # a stage; the same button costs one coin more after every sixth
LAST_REFRESHES = 20
COIN = 0.45  # what a coin is worth while the shop can still be refreshed
SPARE_COIN = 0.1  # and just before the fight: coins do nothing in it
PLENTY = 15  # coins; what is held beyond them waits for good offers that seldom come
SWAP_GAIN = 2.5  # a unit is sold only for a clearly better one
LINK_WORTH = 0.08  # one unit counted by a skill, likewise
MOST_LINKS = 6
ROOM = 1.5  # one free tile, for the units to come
MOST_ROOM = 8  # of them
FAST_TILE, LIVELY_TILE = 20007, 20008
# With a judge the board fights the enemies of the stage before anything is bought.
SCORE_WORTH = 60.0  # of one point: from an even fight to one won without a scratch
SAFE = 0.8  # chance of winning the stage; above it the coins go to the later ones
LOOKED_AT = 14  # options a move, the best looking ones
FOUGHT_OUT = 4  # of these, the best after a few quick fights
TRIED = 3  # spots, and pieces for one offer, that get to fight
LAST_WORTH = 60.0  # of one point against the last stage's enemies, on all stages before it
# On the last stage a lost try brings 10 coins and a new shop: they are kept for
# the units that win it, not spent on whatever makes a hopeless board look better.
WAITING_COIN = 0.8
WAITING_REFRESHES = 12
LEAST_COINS = 10  # what the next shop brings at the least
SHOP_UID = -1  # a piece not ours yet


@dataclass(frozen=True)
class Offer:
    slot: int
    item_id: int
    price: int
    sold: bool = False
    reserved: bool = False

    @property
    def item(self) -> Item:
        return item(self.item_id)


@dataclass(frozen=True)
class State:
    coins: int
    offers: tuple[Offer, ...]
    pieces: tuple[Piece, ...]
    refreshes: int = 0  # already made this stage
    last: bool = False  # no stage after this one: coins left over are lost
    tries: int = 1  # left, this one included
    capped: frozenset[int] = frozenset()  # item ids the game would not upgrade further
    stuck: frozenset[int] = frozenset()  # uids that did not answer to a press this stage

    @property
    def refresh_price(self) -> int:
        return self.refreshes // 6 + 1


@dataclass(frozen=True)
class Move:
    kind: str
    slot: int | None = None
    piece: Piece | None = None  # where it goes (买, 摆放) or which one (卖, 升级)
    why: str = ""


def _unit_worth(board: Board, piece: Piece, build: Build) -> float:
    worth = build.value(piece.item, piece.level)
    links = min(MOST_LINKS, board.links(piece)) if piece.item.range else 0
    return worth * (1 + LINK_WORTH * links)


def _room(board: Board) -> float:
    return ROOM * min(len(board.free), MOST_ROOM)


def board_worth(pieces: tuple[Piece, ...], build: Build) -> float:
    """How good the placed pieces look one by one (no fight is played)."""
    board = Board(pieces)
    total = 0.0
    copies: Counter[int] = Counter()
    units = [piece for piece in board.placed if piece.item.is_unit]
    for worth, item_id in sorted(
        ((_unit_worth(board, piece, build), piece.item_id) for piece in units), reverse=True
    ):
        total += worth * build.repeat ** copies[item_id]
        copies[item_id] += 1
    total += _room(board)
    for tile in board.placed:
        if not tile.item.is_tile:
            continue
        on_it = {unit.uid: unit for cell in _cells(tile) if (unit := board.units.get(cell))}
        if tile.item_id == FAST_TILE:
            total += 0.4 * sum(COOLDOWN in unit.item.tags for unit in on_it.values())
        elif tile.item_id == LIVELY_TILE:
            total += 0.3 * len(on_it)
    return total


def _cells(piece: Piece) -> frozenset[Cell]:
    return cells_at(piece.item_id, piece.at, piece.turns) or frozenset()


def _centre(piece: Piece) -> float:
    return sum(abs(x - 3) + abs(y - 3) for x, y in _cells(piece))


def best_places(
    pieces: tuple[Piece, ...], new: Piece, build: Build, most: int = 1
) -> list[tuple[float, Piece]]:
    """The best spots for ``new`` next to what is placed, and the worth then."""
    board = Board(pieces)
    found = []
    for put in board.places(new):
        # Tiles near the middle leave room on every side; units off the edge
        # of the floor keep the free tiles in one piece.
        centre = -_centre(put) if put.item.is_tile else 0.0
        found.append((board_worth((*pieces, put), build), centre, put))
    found.sort(key=lambda entry: entry[:2], reverse=True)
    return [(worth, put) for worth, _centre_, put in found[:most]]


@dataclass(frozen=True)
class _Option:
    gain: float  # in worth, before the price
    cost: int
    move: Move
    after: tuple[Piece, ...]  # the board once it is done
    fought: float = 0.0  # the gain once the judge had its say
    least: float = 0.0  # it must gain this much more than its price


def _swaps(
    placed: tuple[Piece, ...], offer: Offer, build: Build, now: float, stuck: frozenset[int]
) -> list[_Option]:
    """The units that could be sold to make room for this one."""
    found = []
    kept = _core_kept(placed, build)
    for old in placed:
        if not old.item.is_unit or old.uid in stuck or old.uid in kept:
            continue
        rest = tuple(piece for piece in placed if piece.uid != old.uid)
        for worth, put in best_places(rest, Piece(SHOP_UID, offer.item_id), build):
            move = Move(SELL, piece=old, why=f"换成 {offer.item.name}")
            found.append(_Option(worth - now, offer.price, move, (*rest, put), SWAP_GAIN))
    found.sort(key=lambda option: -option.gain)
    return found[:TRIED]


def _core_kept(placed: tuple[Piece, ...], build: Build) -> set[int]:
    """The uids of the core units, as many of each as the board is won with:
    these are not sold for something that only looks better alone."""
    kept: set[int] = set()
    copies: Counter[int] = Counter()
    for piece in sorted(placed, key=lambda piece: -piece.level):
        if copies[piece.item_id] < build.core.get(piece.item_id, 0):
            copies[piece.item_id] += 1
            kept.add(piece.uid)
    return kept


def _core_move(state: State, placed: tuple[Piece, ...], build: Build) -> Move | None:
    """A core unit in the shop that we still lack is taken before anything
    else: bought, held for the next shop when the coins are short, and given
    the place of the unit worth least when the board is full.  (Model, board 5,
    192 runs: 139 cleared with this, 107 without; the runs still lost had
    never been offered 帕莱特－惊悚之梦.)"""
    if not build.core:
        return None
    kept = _core_kept(placed, build)
    own = Counter(piece.item_id for piece in placed)
    lacking = [
        offer
        for offer in state.offers
        if not offer.sold and own[offer.item_id] < build.core.get(offer.item_id, 0)
    ]
    for offer in sorted(lacking, key=lambda offer: offer.price):
        name = offer.item.name
        if offer.price > state.coins:
            if not offer.reserved:
                return Move(RESERVE, slot=offer.slot, why=f"{name} 是这一盘的核心，下一关再买")
            continue
        new = Piece(SHOP_UID, offer.item_id)
        found = best_places(placed, new, build)
        if found:
            return Move(BUY, slot=offer.slot, piece=found[0][1], why=f"{name} 是这一盘的核心")
        olds = [
            piece
            for piece in placed
            if piece.item.is_unit and piece.uid not in kept and piece.uid not in state.stuck
        ]
        for old in sorted(olds, key=lambda piece: build.value(piece.item, piece.level)):
            rest = tuple(piece for piece in placed if piece.uid != old.uid)
            if best_places(rest, new, build):
                return Move(SELL, piece=old, why=f"换成这一盘的核心 {name}")
        for tile in state.offers:
            if tile.sold or not tile.item.is_tile or tile.price + offer.price > state.coins:
                continue
            floor = best_places(placed, Piece(SHOP_UID, tile.item_id), build)
            if floor:
                return Move(BUY, slot=tile.slot, piece=floor[0][1], why=f"给核心 {name} 铺地")
    return None


def _tile_for(
    placed: tuple[Piece, ...], tile: Offer, unit: Offer, build: Build, now: float
) -> _Option | None:
    """Buy the tile now, because the unit next to it in the shop needs the room."""
    best = None
    for _worth, floor in best_places(placed, Piece(SHOP_UID, tile.item_id), build, TRIED):
        for worth, put in best_places((*placed, floor), Piece(SHOP_UID - 1, unit.item_id), build):
            if best is None or worth - now > best.gain:
                why = f"{tile.item.name}，给 {unit.item.name} 站"
                move = Move(BUY, slot=tile.slot, piece=floor, why=why)
                after = (*placed, floor, put)
                best = _Option(worth - now, tile.price + unit.price, move, after)
    return best


def _options(
    state: State, placed: tuple[Piece, ...], build: Build, now: float, spots: int
) -> list[_Option]:
    options: list[_Option] = []
    offers = [offer for offer in state.offers if not offer.sold and offer.item.kind != GEAR]
    homeless = []
    for offer in offers:
        if offer.price > state.coins:
            continue
        found = best_places(placed, Piece(SHOP_UID, offer.item_id), build, spots)
        for worth, put in found:
            move = Move(BUY, slot=offer.slot, piece=put, why=f"{offer.item.name} {offer.price} 币")
            options.append(_Option(worth - now, offer.price, move, (*placed, put)))
        if offer.item.is_unit:
            swaps = _swaps(placed, offer, build, now, state.stuck)
            if found:
                swaps = [one for one in swaps if one.gain > found[0][0] - now]
            else:
                homeless.append(offer)
            options += swaps
    for unit in homeless:
        for tile in offers:
            if tile.item.is_tile and tile.price + unit.price <= state.coins:
                pair = _tile_for(placed, tile, unit, build, now)
                if pair is not None:
                    options.append(pair)
    for piece in placed:
        if not _can_upgrade(piece, state):
            continue
        better = tuple(
            replace(other, level=other.level + 1) if other.uid == piece.uid else other
            for other in placed
        )
        why = f"{piece.item.name} 升到 +{piece.level + 1}"
        gain = board_worth(better, build) - now
        price = piece.item.upgrades[piece.level]
        options.append(_Option(gain, price, Move(UPGRADE, piece=piece, why=why), better))
    return options


def _fought_out(
    options: list[_Option], placed: tuple[Piece, ...], judge: Judge, *, safe: bool, quick: bool
) -> list[_Option]:
    """What each does for this stage and for the last one.  Where this one is
    ``safe`` it only must not get worse."""
    last = judge.last
    now = judge.score(placed, quick=quick)
    then = last.promise(placed, quick=quick) if last else 0.0
    found = []
    for option in options:
        gain = judge.score(option.after, quick=quick) - now
        fought = option.gain + SCORE_WORTH * (min(0.0, gain) if safe else gain)
        if last:
            fought += LAST_WORTH * (last.promise(option.after, quick=quick) - then)
        found.append(replace(option, fought=fought))
    return found


def next_move(state: State, build: Build, judge: Judge | None = None) -> Move:
    placed = tuple(piece for piece in state.pieces if piece.at is not None)
    now = board_worth(placed, build)

    # What is ours but not on the board comes first: it costs nothing.
    stored = [piece for piece in state.pieces if piece.at is None and piece.item.kind != GEAR]
    stored.sort(key=lambda piece: (not piece.item.is_tile, -build.value(piece.item)))
    for piece in stored:
        for worth, put in best_places(placed, piece, build):
            if piece.item.is_tile or worth > now:
                return Move(PLACE, piece=put, why=f"{piece.item.name} 还在仓库")

    core = _core_move(state, placed, build)
    if core is not None:
        return core

    options = _options(state, placed, build, now, 1 if judge is None else TRIED)
    if judge is not None and options:
        safe = not state.last and judge.chance(placed) >= SAFE
        options.sort(key=lambda option: option.gain - COIN * option.cost, reverse=True)
        options = _fought_out(options[:LOOKED_AT], placed, judge, safe=safe, quick=True)
        options.sort(key=lambda option: option.fought - COIN * option.cost, reverse=True)
        options = _fought_out(options[:FOUGHT_OUT], placed, judge, safe=safe, quick=False)
        options = [replace(option, gain=option.fought) for option in options]

    def net(option: _Option, coin: float) -> float:
        return option.gain - option.least - coin * option.cost

    waiting = state.last and state.tries > 1
    if waiting:
        coin, most, spare = WAITING_COIN, WAITING_REFRESHES, WAITING_COIN
    elif state.last:
        coin, most, spare = SPARE_COIN, LAST_REFRESHES, SPARE_COIN
    else:
        coin = COIN * min(1.0, PLENTY / max(1, state.coins))
        most, spare = REFRESHES, SPARE_COIN
    if options:
        best = max(options, key=lambda option: net(option, coin))
        if net(best, coin) > 0:
            return best.move
    short = _reserve(state, build)
    if short is not None:
        return short
    if state.refreshes < most and state.refresh_price <= state.coins and not _saves(state):
        return Move(REFRESH, why=f"这一批没有值得买的（第 {state.refreshes + 1} 次）")
    if options:
        # No refresh left: a small gain beats idle coins, as long as it is one.
        best = max(options, key=lambda option: net(option, spare))
        if net(best, spare) > 0:
            return best.move
    return Move(BATTLE, why="该买的都买了")


def _can_upgrade(piece: Piece, state: State) -> bool:
    if not piece.item.is_unit or piece.item_id in state.capped or piece.uid in state.stuck:
        return False
    return (
        piece.level < min(MAX_LEVEL, len(piece.item.upgrades))
        and piece.item.upgrades[piece.level] <= state.coins
    )


def _reserve(state: State, build: Build) -> Move | None:
    """Hold on to a key unit that costs more than we have."""
    for offer in state.offers:
        if offer.sold or offer.reserved or offer.price <= state.coins:
            continue
        if build.keeps(offer.item):
            return Move(RESERVE, slot=offer.slot, why=f"{offer.item.name} 下一关再买")
    return None


def _saves(state: State) -> bool:
    """A refresh now would leave too little for the reserved unit in the next
    shop, which could be paid without it (live 2026-12-26: 12 coins short of
    2, after three refreshes; that run was lost)."""
    enough = state.coins + LEAST_COINS
    return any(
        offer.reserved and not offer.sold and enough - state.refresh_price < offer.price <= enough
        for offer in state.offers
    )

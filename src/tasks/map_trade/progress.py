from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from src.compat.safe_json import read_text_retrying, write_text_atomic
from src.tasks.map_trade.collector_constants import UNSUPPORTED_COLLECTION_CARD_NUMBERS
from src.tasks.map_trade.data import SHOP_PURCHASE_REFERENCES
from src.tasks.map_trade.models import (
    COLLECTABLE_CARDS,
    DAILY_ABSORB_LIMIT,
    DAILY_SUMMON_LIMIT,
    DAILY_SUPPRESS_LIMIT,
    DEFAULT_RECIPES,
    CollectionActionState,
    CollectionMapRole,
    plausible_limit,
)
from src.utils import accounts
from src.utils.game_day import DAILY_REFRESH_HOUR

DEFAULT_PROGRESS_PATH = Path("configs") / "map_trade_progress.json"
UTC_PLUS_8 = timezone(timedelta(hours=8), name="UTC+8")
# Version 3 introduced role-specific weekly cards.  Version 4 added the
# daily/card/role/action ledger.  Version 5 records cooking per recipe so a
# partial cooking run remains safely resumable.
STATE_SCHEMA_VERSION = 5
VALID_CARD_IDS = frozenset(card.card_id for card in COLLECTABLE_CARDS)
VALID_TARGET_KEYS = {
    card.card_id: frozenset(target.key for target in card.targets) for card in COLLECTABLE_CARDS
}
VALID_FAVORITE_SHOP_IDS = frozenset(SHOP_PURCHASE_REFERENCES)
VALID_ACTION_NAMES = frozenset({"吸收", "召集", "压制"})
VALID_MAP_ROLE_NAMES = frozenset(role.value for role in CollectionMapRole)
# Archived (unresolved) action records are kept only to look back at, never
# read to decide anything; without a limit they piled up week after week
# (Leo's own file 2026-12-16: 196 entries back to 10-23, keys growing a
# 「quarantine|」 on every load; Leo 「不要越存越多东西堆在用户的电脑上」).
ARCHIVE_KEEP_DAYS = 14
ARCHIVE_UNDATED_KEEP = 20
QUARANTINE_PREFIX = "quarantine|"
# The UI, the 桌面分身 tool, an antivirus or OneDrive can hold the file open
# for a moment (Windows then refuses to read or replace it).
READ_FAILED_MESSAGE = (
    "跑图进度文件暂时打不开（可能被防毒软件或 OneDrive 占用），进度没有动，请稍后再按开始。"
)
SAVE_FAILED_MESSAGE = (
    "跑图进度存不进去（文件可能被防毒软件或 OneDrive 占用），先停在这里，稍后再按开始会接着跑。"
)


class ProgressFileError(RuntimeError):
    """The progress file stayed held open elsewhere after a few tries."""


def _quarantine_key(key: str) -> str:
    """「quarantine|quarantine|2026-12-08|…」 → 「quarantine|2026-12-08|…」."""
    while key.startswith(QUARANTINE_PREFIX):
        key = key[len(QUARANTINE_PREFIX):]
    return QUARANTINE_PREFIX + key


def _effective_time(now: datetime) -> datetime:
    localized = now.astimezone(UTC_PLUS_8)
    return localized - timedelta(hours=DAILY_REFRESH_HOUR)


def daily_cycle_key(now: datetime) -> str:
    return _effective_time(now).date().isoformat()


def weekly_cycle_key(now: datetime) -> str:
    effective = _effective_time(now)
    monday = effective.date() - timedelta(days=effective.weekday())
    return monday.isoformat()


@dataclass
class ProgressState:
    weekly_key: str
    daily_key: str
    cards: dict[str, list[str]] = field(default_factory=dict)
    daily_submaps: int = 0
    daily_summons: int = 0
    daily_suppressions: int = 0
    depleted_today: bool = False
    verified_cards: list[str] = field(default_factory=list)
    # Cards written down as done only because their badges looked done
    # before entering, with the game day it was read (players 2026-11-16
    # and 11-23: on Monday morning the game still showed last week's done
    # badges, and one read kept every card skipped the whole week, even
    # after 「重新开始」).  Such a card's badges are read once more on a later
    # game day; still done then, it stays done for the week.
    badge_days: dict[str, str] = field(default_factory=dict)
    favorite_week: str = ""
    favorite_cards: list[str] = field(default_factory=list)
    cooking_week: str = ""
    cooking_recipes: list[str] = field(default_factory=list)
    # One record per ``daily_key/card/map_role/action``.  Values are kept as
    # JSON-compatible dictionaries deliberately; this lets a user inspect or
    # repair a stuck action without importing application classes.
    action_records: dict[str, dict[str, object]] = field(default_factory=dict)
    archived_action_records: dict[str, dict[str, object]] = field(default_factory=dict)
    # Last trusted absolute HUD snapshot per action name (used, limit).
    observed_counts: dict[str, tuple[int, int]] = field(default_factory=dict)
    # Today's daily limit per action as the HUD shows it ("3/19" -> 19).
    # It differs between players and grows with game updates (Leo
    # 2026-10-09: his 21/21/80, a player's 召集 19), so the HUD decides.
    observed_limits: dict[str, int] = field(default_factory=dict)
    # The game's latest stable count read per action today (used, limit),
    # kept as read: only it says the day is used up (Leo 2026-10-20
    # 「以遊戲為準」).  ``observed_counts`` above stays the settling origin.
    game_counts: dict[str, tuple[int, int]] = field(default_factory=dict)
    # Cards that played their opening story when 跑图 entered them (YES-BD2
    # #177): the player has not cleared them.  The story plays only once, so
    # it is remembered, over the weeks too, until a map of the card is done.
    story_unfinished: list[str] = field(default_factory=list)

    def completed_targets(self, card_id: str) -> set[str]:
        allowed = VALID_TARGET_KEYS.get(card_id, frozenset())
        return {str(value) for value in self.cards.get(card_id, []) if str(value) in allowed}

    @property
    def weekly_submap_count(self) -> int:
        return sum(len(self.completed_targets(card_id)) for card_id in self.cards)

    @property
    def daily_absorbs(self) -> int:
        return self.daily_submaps

    def card_complete(self, card_id: str) -> bool:
        return self.completed_targets(card_id) == VALID_TARGET_KEYS.get(
            card_id,
            frozenset(),
        )

    def card_verified(self, card_id: str) -> bool:
        return card_id in self.verified_cards and self.card_complete(card_id)

    @property
    def weekly_collection_complete(self) -> bool:
        """Whether every currently supported weekly card is complete and verified."""
        supported = (
            card
            for card in COLLECTABLE_CARDS
            if card.number not in UNSUPPORTED_COLLECTION_CARD_NUMBERS
        )
        if any(day != self.daily_key for day in self.badge_days.values()):
            return False  # a card read done on an earlier day is read again
        return all(self.card_verified(card.card_id) for card in supported)

    @property
    def completed_favorite_cards(self) -> set[str]:
        return {shop_id for shop_id in self.favorite_cards if shop_id in VALID_FAVORITE_SHOP_IDS}

    @property
    def completed_cooking_recipes(self) -> set[str]:
        return {recipe for recipe in self.cooking_recipes if recipe in DEFAULT_RECIPES}


class ProgressStore:
    def __init__(
        self,
        path: Path | str | None = None,
        now_provider: Callable[[], datetime] | None = None,
    ) -> None:
        # Each game account has its own week (GitHub issue #4).
        self.path = Path(path) if path is not None else Path(accounts.scoped(DEFAULT_PROGRESS_PATH))
        self.now_provider = now_provider or (lambda: datetime.now(UTC_PLUS_8))
        self.state: ProgressState | None = None
        # A limit read once that differs from today's: (limit, times read).
        self._limit_candidates: dict[str, tuple[int, int]] = {}

    def load(self) -> ProgressState:
        now = self.now_provider()
        week = weekly_cycle_key(now)
        day = daily_cycle_key(now)
        raw = self._read_json()

        if raw.get("weekly_key") != week:
            # Weekly rollover must retain unresolved action evidence for
            # auditability instead of discarding it with the old card state.
            archived = self._trim_archive(self._archive_payload_records(raw), day)
            self.state = ProgressState(
                weekly_key=week,
                daily_key=day,
                archived_action_records=archived,
                story_unfinished=self._sanitize_card_ids(raw.get("story_unfinished", [])),
            )
            self.save()
            return self.state

        schema_version = self._safe_nonnegative_int(raw.get("schema_version", 0))
        # Schema 1/2 stored collection progress in incompatible forms.  Keep
        # the historical safe reset for those files, but migrate schema 3
        # losslessly: cards, verified cards, daily counters, favorites and
        # cooking state all survive while the new ledger starts empty.
        if schema_version not in {3, 4, STATE_SCHEMA_VERSION}:
            cooking_week = str(raw.get("cooking_week", ""))
            self.state = ProgressState(
                weekly_key=week,
                daily_key=day,
                favorite_week=str(raw.get("favorite_week", "")),
                favorite_cards=self._sanitize_favorite_cards(raw.get("favorite_cards", [])),
                cooking_week=cooking_week,
                cooking_recipes=self._migrate_cooking_recipes(
                    raw,
                    cooking_week=cooking_week,
                    weekly_key=week,
                ),
            )
            self.save()
            return self.state

        quarantine: dict[str, dict[str, object]] = {}
        cards = self._sanitize_cards(raw.get("cards", {}))
        active_records = self._sanitize_action_records(
            raw.get("action_records", {}),
            day,
            quarantine,
        )
        archived_records = self._sanitize_action_records(
            raw.get("archived_action_records", {}),
            None,
            quarantine,
        )
        archived_records.update(quarantine)
        archived_records = self._trim_archive(archived_records, day)
        cooking_week = str(raw.get("cooking_week", ""))
        self.state = ProgressState(
            weekly_key=week,
            daily_key=str(raw.get("daily_key", day)),
            cards=cards,
            daily_submaps=self._safe_nonnegative_int(raw.get("daily_submaps", 0)),
            daily_summons=self._safe_nonnegative_int(raw.get("daily_summons", 0)),
            daily_suppressions=self._safe_nonnegative_int(raw.get("daily_suppressions", 0)),
            depleted_today=bool(raw.get("depleted_today", False)),
            verified_cards=self._sanitize_verified_cards(
                raw.get("verified_cards", []),
                cards,
            ),
            badge_days=self._sanitize_badge_days(raw.get("badge_days", {}), cards),
            favorite_week=str(raw.get("favorite_week", "")),
            favorite_cards=self._sanitize_favorite_cards(raw.get("favorite_cards", [])),
            cooking_week=cooking_week,
            cooking_recipes=self._migrate_cooking_recipes(
                raw,
                cooking_week=cooking_week,
                weekly_key=week,
            ),
            action_records=active_records,
            archived_action_records=archived_records,
            observed_counts=self._sanitize_observed_counts(raw.get("observed_counts", {})),
            observed_limits=self._sanitize_observed_limits(raw.get("observed_limits", {})),
            game_counts=self._sanitize_observed_counts(raw.get("game_counts", {})),
            story_unfinished=self._sanitize_card_ids(raw.get("story_unfinished", [])),
        )
        if self.state.daily_key != day:
            self._archive_daily_actions()
            self.state.daily_key = day
            self.state.daily_submaps = 0
            self.state.daily_summons = 0
            self.state.daily_suppressions = 0
            self.state.depleted_today = False
            self.state.observed_counts = {}
            self.state.observed_limits = {}
            self.state.game_counts = {}
            self.save()
        elif schema_version != STATE_SCHEMA_VERSION:
            # Persist the current shape immediately after an older compatible load.
            self.save()
        return self.state

    @staticmethod
    def _safe_nonnegative_int(value) -> int:
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return 0

    @classmethod
    def _sanitize_cards(cls, raw_cards) -> dict[str, list[str]]:
        if not isinstance(raw_cards, dict):
            return {}
        cards = {}
        for card, values in raw_cards.items():
            if str(card) not in VALID_CARD_IDS:
                continue
            if not isinstance(values, list):
                continue
            allowed = VALID_TARGET_KEYS[str(card)]
            completed = {str(value) for value in values if str(value) in allowed}
            cards[str(card)] = sorted(completed)
        return cards

    @staticmethod
    def _sanitize_card_ids(raw_cards) -> list[str]:
        if not isinstance(raw_cards, list):
            return []
        return sorted({str(value) for value in raw_cards} & VALID_CARD_IDS)

    @staticmethod
    def _sanitize_favorite_cards(raw_cards) -> list[str]:
        if not isinstance(raw_cards, list):
            return []
        return sorted({str(value) for value in raw_cards} & VALID_FAVORITE_SHOP_IDS)

    @staticmethod
    def _sanitize_cooking_recipes(raw_recipes) -> list[str]:
        if not isinstance(raw_recipes, list):
            return []
        completed = {str(value) for value in raw_recipes if str(value) in DEFAULT_RECIPES}
        return [recipe for recipe in DEFAULT_RECIPES if recipe in completed]

    @classmethod
    def _migrate_cooking_recipes(
        cls,
        raw: dict,
        *,
        cooking_week: str,
        weekly_key: str,
    ) -> list[str]:
        if "cooking_recipes" in raw:
            return cls._sanitize_cooking_recipes(raw.get("cooking_recipes"))
        # Before schema 5, cooking had only one whole-week marker.  Preserve
        # that meaning by treating all formerly supported recipes as complete.
        if cooking_week == weekly_key:
            return list(DEFAULT_RECIPES)
        return []

    @staticmethod
    def _sanitize_badge_days(raw_days, cards: dict[str, list[str]]) -> dict[str, str]:
        if not isinstance(raw_days, dict):
            return {}
        return {
            str(card): str(day)
            for card, day in raw_days.items()
            if str(card) in VALID_CARD_IDS and str(card) in cards and isinstance(day, str)
        }

    @staticmethod
    def _sanitize_verified_cards(raw_cards, cards: dict[str, list[str]]) -> list[str]:
        if not isinstance(raw_cards, list):
            return []
        # Preserve the user's explicit verification ledger across schema 3→4
        # migration.  ``card_verified`` still requires all role targets, so a
        # stale/incomplete entry cannot authorize a run; it is merely retained
        # instead of silently discarded during migration.
        return sorted({str(value) for value in raw_cards} & VALID_CARD_IDS)

    @classmethod
    def _sanitize_action_records(
        cls,
        raw_records,
        daily_key: str | None,
        quarantine: dict[str, dict[str, object]] | None = None,
    ) -> dict[str, dict[str, object]]:
        if not isinstance(raw_records, dict):
            return {}
        valid_states = {state.value for state in CollectionActionState}
        records: dict[str, dict[str, object]] = {}
        for raw_key, raw_value in raw_records.items():
            key = str(raw_key)
            if key.startswith(QUARANTINE_PREFIX) and isinstance(raw_value, dict):
                # Already set aside on an earlier load: kept as it is, not
                # wrapped in one more 「quarantine|」 each time.
                if quarantine is not None:
                    kept = dict(raw_value)
                    kept["state"] = CollectionActionState.ARCHIVED.value
                    kept["status"] = CollectionActionState.ARCHIVED.value
                    kept["reservation"] = False
                    quarantine[_quarantine_key(key)] = kept
                continue
            if not isinstance(raw_value, dict):
                if quarantine is not None:
                    quarantine[_quarantine_key(key)] = {
                        "raw": repr(raw_value)[:320],
                        "key": key,
                        "state": CollectionActionState.ARCHIVED.value,
                        "status": CollectionActionState.ARCHIVED.value,
                        "reservation": False,
                    }
                continue
            record = dict(raw_value)
            record_daily = str(record.get("daily_key", ""))
            card_id = str(record.get("card_id", ""))
            role = str(record.get("map_role", ""))
            action = str(record.get("action", ""))
            canonical = "|".join((record_daily, card_id, role, action))
            state = str(record.get("state", record.get("status", "")))
            valid = (
                bool(record_daily)
                and card_id in VALID_CARD_IDS
                and role in VALID_MAP_ROLE_NAMES
                and action in VALID_ACTION_NAMES
                and state in valid_states
                and key == canonical
                and (daily_key is None or record_daily == daily_key)
            )
            if not valid:
                if quarantine is not None:
                    quarantined = dict(record)
                    quarantined["state"] = CollectionActionState.ARCHIVED.value
                    quarantined["status"] = CollectionActionState.ARCHIVED.value
                    quarantined["reservation"] = False
                    quarantine[_quarantine_key(key)] = quarantined
                continue
            record["state"] = state
            record["status"] = state
            record["card_id"] = card_id
            record["map_role"] = role
            record["action"] = action
            record["daily_key"] = record_daily
            record["covered"] = bool(record.get("covered", False))
            record["local_done"] = bool(record.get("local_done", False))
            record["reservation"] = bool(
                record.get("reservation", state in {
                    CollectionActionState.ARMED.value,
                    CollectionActionState.CLICKED.value,
                    CollectionActionState.LOCAL_DONE.value,
                    CollectionActionState.PENDING.value,
                    CollectionActionState.BLOCKED.value,
                })
            )
            records[canonical] = record
        return records

    @classmethod
    def _archive_payload_records(cls, raw: dict) -> dict[str, dict[str, object]]:
        quarantine: dict[str, dict[str, object]] = {}
        archived = cls._sanitize_action_records(
            raw.get("action_records", {}),
            None,
            quarantine,
        )
        archived.update(
            cls._sanitize_action_records(
                raw.get("archived_action_records", {}),
                None,
                quarantine,
            )
        )
        for key, record in archived.items():
            record["state"] = CollectionActionState.ARCHIVED.value
            record["status"] = CollectionActionState.ARCHIVED.value
            record["reservation"] = False
            archived[key] = record
        return archived

    @staticmethod
    def _trim_archive(
        records: dict[str, dict[str, object]], day: str
    ) -> dict[str, dict[str, object]]:
        """Archived records of the last ARCHIVE_KEEP_DAYS game days only.

        A record with no readable day (a raw value set aside as broken) is
        kept among the last ARCHIVE_UNDATED_KEEP of them.
        """
        try:
            cutoff = (date.fromisoformat(day) - timedelta(days=ARCHIVE_KEEP_DAYS)).isoformat()
        except (TypeError, ValueError):
            return records
        kept: dict[str, dict[str, object]] = {}
        undated: list[str] = []
        for key, record in records.items():
            record_day = str(record.get("daily_key", "")) if isinstance(record, dict) else ""
            try:
                date.fromisoformat(record_day)
            except ValueError:
                undated.append(key)
                continue
            if record_day >= cutoff:
                kept[key] = record
        for key in undated[-ARCHIVE_UNDATED_KEEP:]:
            kept[key] = records[key]
        return kept

    @classmethod
    def _sanitize_observed_counts(cls, raw_counts) -> dict[str, tuple[int, int]]:
        if not isinstance(raw_counts, dict):
            return {}
        counts: dict[str, tuple[int, int]] = {}
        for action, raw_value in raw_counts.items():
            action_name = str(action)
            limit = cls._action_limit(action_name)
            if limit is None:
                continue
            if not isinstance(raw_value, (list, tuple)) or len(raw_value) != 2:
                continue
            try:
                used, observed_limit = int(raw_value[0]), int(raw_value[1])
            except (TypeError, ValueError):
                continue
            if used < 0 or not plausible_limit(observed_limit) or used > observed_limit:
                continue
            counts[action_name] = (used, observed_limit)
        return counts

    @classmethod
    def _sanitize_observed_limits(cls, raw_limits) -> dict[str, int]:
        if not isinstance(raw_limits, dict):
            return {}
        limits: dict[str, int] = {}
        for action, raw_value in raw_limits.items():
            if cls._action_limit(str(action)) is None:
                continue
            try:
                value = int(raw_value)
            except (TypeError, ValueError):
                continue
            if plausible_limit(value):
                limits[str(action)] = value
        return limits

    def _archive_daily_actions(self) -> None:
        """Move unresolved records out of the active day at the game-day edge."""

        state = self._require_state()
        for key, record in state.action_records.items():
            archived = dict(record)
            archived["state"] = CollectionActionState.ARCHIVED.value
            archived["status"] = CollectionActionState.ARCHIVED.value
            archived["reservation"] = False
            state.archived_action_records[str(key)] = archived
        state.action_records = {}

    def _read_json(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            value = json.loads(read_text_retrying(self.path))
            return value if isinstance(value, dict) else {}
        except FileNotFoundError:
            return {}
        except OSError as exc:
            # Held open elsewhere, not broken: a fresh week saved over it
            # would lose the week's cards and the 跑商 records.
            raise ProgressFileError(READ_FAILED_MESSAGE) from exc
        except (ValueError, TypeError):
            try:
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                backup = self.path.with_suffix(f".corrupt-{stamp}.json")
                shutil.copy2(self.path, backup)
            except OSError:
                pass
            return {}

    def save(self) -> None:
        if self.state is None:
            return
        payload = {
            "schema_version": STATE_SCHEMA_VERSION,
            "weekly_key": self.state.weekly_key,
            "daily_key": self.state.daily_key,
            "cards": self.state.cards,
            "daily_submaps": self.state.daily_submaps,
            "daily_summons": self.state.daily_summons,
            "daily_suppressions": self.state.daily_suppressions,
            "depleted_today": self.state.depleted_today,
            "verified_cards": sorted(
                set(self.state.verified_cards) & VALID_CARD_IDS
            ),
            "badge_days": {
                card: day
                for card, day in sorted(self.state.badge_days.items())
                if card in VALID_CARD_IDS
            },
            "favorite_week": self.state.favorite_week,
            "favorite_cards": sorted(self.state.completed_favorite_cards),
            "cooking_week": self.state.cooking_week,
            "cooking_recipes": [
                recipe
                for recipe in DEFAULT_RECIPES
                if recipe in self.state.completed_cooking_recipes
            ],
            "action_records": self.state.action_records,
            "archived_action_records": self.state.archived_action_records,
            "observed_counts": {
                action: list(value)
                for action, value in self.state.observed_counts.items()
            },
            "observed_limits": dict(self.state.observed_limits),
            "game_counts": {
                action: list(value) for action, value in self.state.game_counts.items()
            },
            "story_unfinished": sorted(set(self.state.story_unfinished) & VALID_CARD_IDS),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            write_text_atomic(
                self.path,
                json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
            )
        except OSError as exc:
            raise ProgressFileError(SAVE_FAILED_MESSAGE) from exc

    @staticmethod
    def _action_name(action: str) -> str:
        value = getattr(action, "value", action)
        return str(value)

    @staticmethod
    def _role_name(map_role: CollectionMapRole | str) -> str:
        value = getattr(map_role, "value", map_role)
        return str(value)

    @staticmethod
    def _action_limit(action: str) -> int | None:
        """The usual daily limit, used until the HUD shows today's."""
        return {
            "吸收": DAILY_ABSORB_LIMIT,
            "召集": DAILY_SUMMON_LIMIT,
            "压制": DAILY_SUPPRESS_LIMIT,
        }.get(str(action))

    def limit_of(self, action: str) -> int | None:
        """Today's daily limit: what the HUD showed, else the usual one."""
        action_name = self._action_name(action)
        default = self._action_limit(action_name)
        if default is None:
            return None
        state = self.state
        seen = state.observed_limits.get(action_name) if state is not None else None
        return seen if seen else default

    def note_limit(self, action: str, observed: tuple[int, int] | None) -> None:
        """Keep the limit of a trusted HUD read ("3/19") as today's."""
        action_name = self._action_name(action)
        if self._action_limit(action_name) is None or observed is None:
            return
        try:
            used, limit = int(observed[0]), int(observed[1])
        except (TypeError, ValueError, IndexError):
            return
        if not plausible_limit(limit) or not 0 <= used <= limit:
            return
        state = self._require_state()
        if limit == self.limit_of(action_name):
            self._limit_candidates.pop(action_name, None)
            if action_name not in state.observed_limits:
                state.observed_limits[action_name] = limit
            return
        # A new limit is believed on its second steady read in a row, so
        # one misread ("1/20" for "1/21") cannot change it.
        candidate, seen = self._limit_candidates.get(action_name, (None, 0))
        seen = seen + 1 if candidate == limit else 1
        self._limit_candidates[action_name] = (limit, seen)
        if seen >= 2:
            self._limit_candidates.pop(action_name, None)
            state.observed_limits[action_name] = limit
            previous = state.observed_counts.get(action_name)
            if previous is not None and previous[1] != limit:
                # The game changed the limit (an update): older snapshots
                # were taken against the old one.
                del state.observed_counts[action_name]

    def _daily_lower_bound(self, action: str) -> int:
        state = self._require_state()
        return {
            "吸收": state.daily_absorbs,
            "召集": state.daily_summons,
            "压制": state.daily_suppressions,
        }.get(self._action_name(action), 0)

    def trusted_action_baseline(self, action: str) -> tuple[int, int] | None:
        """Return the trusted count immediately before a local action."""

        action_name = self._action_name(action)
        limit = self.limit_of(action_name)
        if limit is None:
            return None
        state = self._require_state()
        observed = state.observed_counts.get(action_name)
        try:
            if (
                observed is not None
                and len(observed) == 2
                and int(observed[1]) == limit
                and 0 <= int(observed[0]) <= limit
            ):
                return (int(observed[0]), limit)
        except (TypeError, ValueError):
            pass
        return (self._daily_lower_bound(action_name), limit)

    def action_key(
        self,
        card_id: str,
        map_role: CollectionMapRole | str,
        action: str,
    ) -> str:
        state = self._require_state()
        return "|".join(
            (
                state.daily_key,
                str(card_id),
                self._role_name(map_role),
                self._action_name(action),
            )
        )

    def get_action_record(
        self,
        card_id: str,
        map_role: CollectionMapRole | str,
        action: str,
    ) -> dict[str, object] | None:
        return self._require_state().action_records.get(
            self.action_key(card_id, map_role, action)
        )

    def _effective_used(self, action: str) -> int:
        state = self._require_state()
        action_name = self._action_name(action)
        lower_bound = {
            "吸收": state.daily_absorbs,
            "召集": state.daily_summons,
            "压制": state.daily_suppressions,
        }.get(action_name, 0)
        observed = state.observed_counts.get(action_name, (0, 0))[0]
        reservations = sum(
            1
            for record in state.action_records.values()
            if str(record.get("action", "")) == action_name
            and bool(record.get("reservation", False))
            and not bool(record.get("covered", False))
            and str(record.get("state", ""))
            not in {
                CollectionActionState.SETTLED.value,
                CollectionActionState.VOID.value,
                CollectionActionState.ARCHIVED.value,
            }
        )
        used = max(lower_bound, observed) + reservations
        # Shown on 首页 and in the log: the game never counts past its limit,
        # so presses still unsettled on top of a full count did not use one
        # (player 2026-12-15: 「吸收 24/20」「召集 15/14」).
        limit = self.limit_of(action_name)
        return min(used, limit) if limit else used

    def effective_daily_counts(self) -> dict[str, int]:
        return {
            "吸收": self._effective_used("吸收"),
            "召集": self._effective_used("召集"),
            "压制": self._effective_used("压制"),
        }

    def effective_used(self, action: str) -> int:
        """Public read-only view of the safe effective daily count."""

        return self._effective_used(action)

    def pending_action_records(self) -> tuple[dict[str, object], ...]:
        state = self._require_state()
        return tuple(
            dict(record)
            for record in state.action_records.values()
            if str(record.get("state", ""))
            in {
                CollectionActionState.PREEXISTING_USED.value,
                CollectionActionState.PENDING.value,
                CollectionActionState.LOCAL_DONE.value,
            }
            and bool(record.get("local_done", False))
        )

    def can_reserve_action(self, action: str, amount: int = 1) -> bool:
        action_name = self._action_name(action)
        limit = self.limit_of(action_name)
        if limit is None:
            return False
        # Leo 2026-10-07: a press is never charged twice (each map's skill
        # works once a week and greys out), and the HUD's own 21/21 stops a
        # press before the click, so no local reservation holds one back.
        return True

    def can_plan_collection(self, remaining_targets: list[object] | tuple[object, ...]) -> bool:
        """Check a complete card against lower bounds and uncovered reserves."""

        # Every map takes one 吸收, and 吸收 runs out first (Leo 2026-10-06),
        # so only it decides.
        # Counted from the HUD and the presses proven here, not from unsettled
        # reservations (Leo 2026-10-07: judge by the game's result).
        # Only the game's own count read today: while it shows an 吸收 left,
        # the card is started and its maps run until the game's count is
        # used up; the rest waits for the next day (Leo 2026-10-20 「以遊戲
        # 為準」: this PC's tally counted grey maps passed through and old
        # presses, and a player at 18/21 was told the day was used up).
        # Maps another PC already did read grey and cost nothing.
        return not self.game_used_up("吸收")

    def game_used_up(self, action: str = "吸收") -> bool:
        """The game showed the action used up today: its count read full and
        the game agreed (a press it refused, its icon grey, or the press that
        took the last use), which alone sets ``depleted_today``.  A full read
        by itself never ends the day (Leo 2026-10-28 「除非你確定跑圖次數已經確
        實滿了」: players with uses left were kept from 跑图 by misreads)."""
        state = self._require_state()
        seen = state.game_counts.get(self._action_name(action))
        return bool(state.depleted_today) and seen is not None and seen[0] >= seen[1]

    def forget_unproven_depletion(self) -> None:
        """A 'used up for today' the game's count does not show is let go:
        the run goes in and reads the game (older versions set it from this
        PC's own tally)."""
        state = self._require_state()
        if state.depleted_today and not any(
            self.game_used_up(action) for action in ("吸收", "召集", "压制")
        ):
            state.depleted_today = False
            self.save()

    def arm_action(
        self,
        card_id: str,
        map_role: CollectionMapRole | str,
        action: str,
        *,
        baseline: tuple[int, int] | None = None,
    ) -> bool:
        """Persist ARMED before a recognized-center click.

        Existing terminal or unresolved records are never re-armed.  A
        caller must reconcile an unresolved record from a later bright frame;
        this is the crash/restart no-repeat-click guard.
        """

        state = self._require_state()
        if card_id not in VALID_CARD_IDS:
            raise ValueError(f"invalid collection card: {card_id}")
        role = self._role_name(map_role)
        action_name = self._action_name(action)
        key = self.action_key(card_id, role, action_name)
        existing = state.action_records.get(key)
        if existing is not None:
            if str(existing.get("state", "")) == CollectionActionState.VOID.value:
                if not self.can_reserve_action(action_name):
                    state.depleted_today = True
                    self.save()
                    return False
                existing["state"] = CollectionActionState.ARMED.value
                existing["status"] = CollectionActionState.ARMED.value
                existing["local_done"] = False
                existing["pending"] = False
                existing["covered"] = False
                existing["reservation"] = True
                if baseline is not None:
                    existing["baseline"] = list(baseline)
                existing["attempts"] = self._safe_nonnegative_int(
                    existing.get("attempts", 0)
                ) + 1
                self.save()
                return True
            return False
        if not self.can_reserve_action(action_name):
            state.depleted_today = True
            self.save()
            return False
        record = {
            "daily_key": state.daily_key,
            "card_id": str(card_id),
            "map_role": role,
            "action": action_name,
            "state": CollectionActionState.ARMED.value,
            "status": CollectionActionState.ARMED.value,
            "local_done": False,
            "pending": False,
            "covered": False,
            "reservation": True,
            "attempts": 1,
        }
        if baseline is not None:
            record["baseline"] = list(baseline)
        state.action_records[key] = record
        self.save()
        return True

    def mark_action_clicked(
        self,
        card_id: str,
        map_role: CollectionMapRole | str,
        action: str,
    ) -> bool:
        record = self.get_action_record(card_id, map_role, action)
        if record is None:
            return False
        state = str(record.get("state", ""))
        if state in {
            CollectionActionState.ARMED.value,
            CollectionActionState.CLICKED.value,
        }:
            record["state"] = CollectionActionState.CLICKED.value
            record["status"] = CollectionActionState.CLICKED.value
            record["reservation"] = True
            self.save()
            return True
        return False

    def mark_action_preexisting_used(
        self,
        card_id: str,
        map_role: CollectionMapRole | str,
        action: str,
        *,
        baseline: tuple[int, int] | None = None,
        covered_observed: tuple[int, int] | None = None,
    ) -> bool:
        trusted_baseline = None
        limit = self.limit_of(action)
        if baseline is not None and limit is not None:
            try:
                candidate = (int(baseline[0]), int(baseline[1]))
                if candidate[1] == limit and 0 <= candidate[0] <= limit:
                    trusted_baseline = candidate
            except (TypeError, ValueError, IndexError):
                pass
        if trusted_baseline is None:
            trusted_baseline = self.trusted_action_baseline(action)
        if trusted_baseline is None:
            return False
        if not self.arm_action(
            card_id,
            map_role,
            action,
            baseline=trusted_baseline,
        ):
            return False
        record = self.get_action_record(card_id, map_role, action)
        if record is None:
            return False
        if covered_observed is not None:
            limit = self.limit_of(action)
            try:
                covered_valid = (
                    limit is not None
                    and len(covered_observed) == 2
                    and int(covered_observed[1]) == limit
                    and 0 <= int(covered_observed[0]) <= limit
                )
            except (TypeError, ValueError, IndexError):
                covered_valid = False
            if covered_valid:
                record["state"] = CollectionActionState.SETTLED.value
                record["status"] = CollectionActionState.SETTLED.value
                record["local_done"] = True
                record["pending"] = False
                record["covered"] = True
                record["reservation"] = False
                record["observed"] = list(covered_observed)
                self.save()
                return True
        record["state"] = CollectionActionState.PREEXISTING_USED.value
        record["status"] = CollectionActionState.PREEXISTING_USED.value
        record["local_done"] = True
        record["pending"] = True
        record["reservation"] = True
        self.save()
        return True

    def mark_action_local_done(
        self,
        card_id: str,
        map_role: CollectionMapRole | str,
        action: str,
        *,
        pending: bool = True,
        observed: tuple[int, int] | None = None,
    ) -> bool:
        record = self.get_action_record(card_id, map_role, action)
        if record is None:
            return False
        state = str(record.get("state", ""))
        if state in {
            CollectionActionState.SETTLED.value,
            CollectionActionState.VOID.value,
            CollectionActionState.ARCHIVED.value,
        }:
            return False
        next_state = (
            CollectionActionState.PENDING.value
            if pending
            else (
                CollectionActionState.SETTLED.value
                if observed is not None
                else CollectionActionState.LOCAL_DONE.value
            )
        )
        record["state"] = next_state
        record["status"] = next_state
        record["local_done"] = True
        record["pending"] = bool(pending)
        record["reservation"] = bool(pending) and not bool(record.get("covered", False))
        if observed is not None:
            record["observed"] = list(observed)
        self.save()
        return True

    def mark_action_seen_done(
        self,
        card_id: str,
        map_role: CollectionMapRole | str,
        action: str,
    ) -> None:
        """The map's icon is grey: this action is done here this week
        (Leo 2026-10-07), whoever pressed it.  Nothing is counted for today."""
        if card_id not in VALID_CARD_IDS:
            raise ValueError(f"invalid collection card: {card_id}")
        state = self._require_state()
        key = self.action_key(card_id, map_role, action)
        record = state.action_records.get(key) or {
            "daily_key": state.daily_key,
            "card_id": str(card_id),
            "map_role": self._role_name(map_role),
            "action": self._action_name(action),
            "attempts": 0,
        }
        record["state"] = CollectionActionState.SETTLED.value
        record["status"] = CollectionActionState.SETTLED.value
        record["local_done"] = True
        record["pending"] = False
        record["reservation"] = False
        record["covered"] = True
        record["seen_used"] = True
        state.action_records[key] = record
        self.save()

    def mark_action_blocked(
        self,
        card_id: str,
        map_role: CollectionMapRole | str,
        action: str,
        message: str = "",
    ) -> bool:
        record = self.get_action_record(card_id, map_role, action)
        if record is None:
            return False
        record["state"] = CollectionActionState.BLOCKED.value
        record["status"] = CollectionActionState.BLOCKED.value
        record["local_done"] = False
        record["pending"] = False
        record["reservation"] = True
        if message:
            record["message"] = str(message)[:320]
        self.save()
        return True

    def mark_action_void(
        self,
        card_id: str,
        map_role: CollectionMapRole | str,
        action: str,
        message: str = "",
    ) -> bool:
        record = self.get_action_record(card_id, map_role, action)
        if record is None:
            return False
        record["state"] = CollectionActionState.VOID.value
        record["status"] = CollectionActionState.VOID.value
        record["local_done"] = False
        record["pending"] = False
        record["reservation"] = False
        if message:
            record["message"] = str(message)[:320]
        self.save()
        return True

    def reconcile_pending(self, action: str, observed: tuple[int, int] | None) -> int:
        """Settle pending records from a trusted later absolute snapshot.

        Invalid, bare, wrong-denominator, stale/lower snapshots are ignored.
        Equal snapshots are accepted only when they are at least the local
        lower bound, making repeated reconciliation idempotent.

        A pending record whose baseline sits below the previously trusted
        snapshot is settled from coverage when that snapshot never saw the
        record eligible: the snapshot may have been persisted from a stable
        read taken right after the click while the record was still
        ARMED/CLICKED (verdict failure, user stop or crash), and from then
        on no snapshot can ever produce a fresh positive delta for it.
        Records the snapshot already offered a delta chance stay on the
        delta path, keeping one consumed unit per settlement.
        """

        state = self._require_state()
        action_name = self._action_name(action)
        if observed is None or self._action_limit(action_name) is None or len(observed) != 2:
            return 0
        try:
            used, observed_limit = int(observed[0]), int(observed[1])
        except (TypeError, ValueError):
            return 0
        self.note_limit(action_name, (used, observed_limit))
        limit = self.limit_of(action_name)
        if (
            observed_limit != limit
            or used < 0
            or used > observed_limit
        ):
            return 0
        # Kept as the game shows it, before any of the settling rules below
        # (they refuse reads under this PC's tally or an older read).  A full
        # read is not the day used up by itself (``game_used_up``).
        state.game_counts[action_name] = (used, observed_limit)
        previous = state.observed_counts.get(action_name)
        if previous is not None and (
            previous[1] != observed_limit or used < previous[0]
        ):
            return 0
        lower_bound = self._daily_lower_bound(action_name)
        if used < lower_bound:
            return 0
        pending_records = sorted(
            (
                (key, record)
                for key, record in state.action_records.items()
                if str(record.get("action", "")) == action_name
                and str(record.get("state", ""))
                in {
                    CollectionActionState.PENDING.value,
                    CollectionActionState.LOCAL_DONE.value,
                    CollectionActionState.PREEXISTING_USED.value,
                }
                and bool(record.get("local_done", False))
            ),
            key=lambda item: item[0],
        )
        baselines = []
        for _key, record in pending_records:
            baseline = record.get("baseline")
            if isinstance(baseline, (list, tuple)) and baseline:
                try:
                    baselines.append(max(0, int(baseline[0])))
                except (TypeError, ValueError):
                    continue
            else:
                baselines.append(lower_bound)
        if previous is None:
            # Before any trusted absolute snapshot, the oldest eligible
            # pending baseline is the conservative origin for a positive
            # delta.  The persisted local lower bound remains a validity
            # floor above, but must not inflate this origin.
            trusted_base = min(baselines, default=lower_bound)
        else:
            # Once an absolute snapshot is trusted, every later delta is
            # measured from that snapshot.  Local target commits may raise
            # the lower bound in between maps; using it as a delta base would
            # hide the +1 needed to settle the previous map's pending action.
            trusted_base = previous[0]
        positive_delta = max(0, used - trusted_base)
        # Equal-to-baseline evidence is not a new trusted snapshot.  In
        # particular, a first preexisting USED frame at 0/21 must not create
        # a zero observation that later masks its one-unit consumption.
        update_observed = (
            previous is not None
            or positive_delta > 0
            or used >= observed_limit
        )
        if update_observed:
            state.observed_counts[action_name] = (used, observed_limit)
        settled = 0
        if previous is not None:
            for _key, record in pending_records:
                if str(record.get("state", "")) not in {
                    CollectionActionState.PENDING.value,
                    CollectionActionState.LOCAL_DONE.value,
                    CollectionActionState.PREEXISTING_USED.value,
                } or not bool(record.get("local_done", False)):
                    continue
                seen = record.get("snapshot_seen")
                try:
                    if seen is not None and int(seen) >= previous[0]:
                        continue
                except (TypeError, ValueError):
                    continue
                baseline = record.get("baseline")
                if not (isinstance(baseline, (list, tuple)) and baseline):
                    continue
                try:
                    baseline_used = int(baseline[0])
                    if baseline_used >= previous[0]:
                        continue
                except (TypeError, ValueError):
                    continue
                # Fit each settlement to a distinct consumed unit between its
                # baseline and observation. Earliest deadlines first preserve
                # capacity for records with later baselines.
                claims = [(previous[0], baseline_used)]
                for other in state.action_records.values():
                    if (
                        other.get("action") != action_name
                        or other.get("state") != CollectionActionState.SETTLED.value
                    ):
                        continue
                    evidence = other.get("observed")
                    origin = other.get("baseline")
                    if isinstance(evidence, (list, tuple)) and len(evidence) == 2:
                        try:
                            start = (
                                int(origin[0])
                                if isinstance(origin, (list, tuple)) and origin else 0
                            )
                            claims.append((int(evidence[0]), start))
                        except (TypeError, ValueError, IndexError):
                            continue
                occupied = set()
                for end, start in sorted(claims):
                    unit = next(
                        (value for value in range(max(0, start) + 1, end + 1)
                         if value not in occupied),
                        None,
                    )
                    if unit is None:
                        break
                    occupied.add(unit)
                if len(occupied) != len(claims):
                    continue
                record["state"] = CollectionActionState.SETTLED.value
                record["status"] = CollectionActionState.SETTLED.value
                record["pending"] = False
                record["reservation"] = False
                record["observed"] = list(previous)
                settled += 1
        for _key, record in pending_records:
            if positive_delta <= 0:
                break
            if record.get("state") == CollectionActionState.SETTLED.value:
                continue
            baseline = record.get("baseline")
            if isinstance(baseline, (list, tuple)) and baseline:
                try:
                    if used <= int(baseline[0]):
                        continue
                except (TypeError, ValueError):
                    continue
            elif used <= lower_bound:
                continue
            record["state"] = CollectionActionState.SETTLED.value
            record["status"] = CollectionActionState.SETTLED.value
            record["pending"] = False
            record["reservation"] = False
            record["observed"] = [used, observed_limit]
            settled += 1
            positive_delta -= 1
        if update_observed and (previous is None or used > previous[0]):
            # Records eligible here faced their delta chance against this
            # snapshot base; remember the base so the coverage pass below
            # never double-credits one consumed unit across two records.
            for _key, record in pending_records:
                if str(record.get("state", "")) in {
                    CollectionActionState.PENDING.value,
                    CollectionActionState.LOCAL_DONE.value,
                    CollectionActionState.PREEXISTING_USED.value,
                } and bool(record.get("local_done", False)):
                    record["snapshot_seen"] = int(used)
        self.save()
        return settled

    def settle_unconsumed_preexisting(
        self,
        action: str,
        observed: tuple[int, int],
        *,
        card_id: str,
        map_role: CollectionMapRole | str,
    ) -> int:
        """Settle icons that were grey on arrival but cost nothing today.

        Live 2K 2026-10-06 第8章: 盗贼据点's 召集 icon was still grey after
        the dark-icon re-looks (bright 0.59), and on the next map a stable
        count read 0/21, its baseline.  Such a record waits for a +1 that
        never comes and blocked every later 召集 of the day.  Only records
        of another map (the count was read after leaving it) whose baseline
        equals the stable count are settled, as consuming nothing.
        """

        state = self._require_state()
        action_name = self._action_name(action)
        role = self._role_name(map_role)
        try:
            used = int(observed[0])
        except (TypeError, ValueError, IndexError):
            return 0
        settled = 0
        for record in state.action_records.values():
            if (
                record.get("action") != action_name
                or not record.get("pending")
                or record.get("state") != CollectionActionState.PREEXISTING_USED.value
                or (record.get("card_id") == card_id and record.get("map_role") == role)
            ):
                continue
            baseline = record.get("baseline")
            try:
                baseline_used = int(baseline[0])
            except (TypeError, ValueError, IndexError):
                continue
            if baseline_used != used:
                continue
            record["state"] = CollectionActionState.SETTLED.value
            record["status"] = CollectionActionState.SETTLED.value
            record["pending"] = False
            record["reservation"] = False
            record["covered"] = True
            record["observed"] = [used, int(observed[1])]
            record["unconsumed"] = True
            settled += 1
        if settled:
            self.save()
        return settled

    def pending_count(self, action: str | None = None) -> int:
        records = self.pending_action_records()
        if action is None:
            return len(records)
        action_name = self._action_name(action)
        return sum(str(record.get("action", "")) == action_name for record in records)

    def mark_target(
        self,
        card_id: str,
        target_key: str,
    ) -> bool:
        """Commit one collection target for a card.

        Returns True when the target was newly committed.  A duplicate target
        or a daily quota that is already exhausted returns False; quota
        failure also persists ``depleted_today`` instead of raising, so the
        task scheduler can turn it into a clean depleted result.
        """

        state = self._require_state()
        if card_id not in VALID_CARD_IDS:
            raise ValueError(f"invalid collection card: {card_id}")
        target_key = str(target_key)
        if target_key not in VALID_TARGET_KEYS[card_id]:
            raise ValueError(f"invalid collection target: {card_id}/{target_key}")
        completed = state.completed_targets(card_id)
        if target_key in completed:
            self._cover_action_records(card_id, target_key)
            return False
        if not self._target_actions_ready(card_id, target_key):
            raise RuntimeError(
                f"{card_id}/{target_key} requires durable local action records"
            )
        is_battle = target_key in {
            CollectionMapRole.BATTLE_AREA_1.value,
            CollectionMapRole.BATTLE_AREA_2.value,
        }
        # The map is done in the game; recording it is never refused by this
        # PC's own tally (a 2560x1440 player 2026-10-20: 「提交失败：今日技能
        # 额度已用尽」 at 18/21 absorbs, the tally plus old reservations over
        # 21).  Only the game's count ends the day (``reconcile_pending``).
        completed.add(target_key)
        state.cards[card_id] = sorted(completed)
        if card_id in state.story_unfinished:
            state.story_unfinished.remove(card_id)  # it has its skills now
        state.daily_submaps += 1
        if is_battle:
            state.daily_summons += 1
            state.daily_suppressions += 1
        self._cover_action_records(card_id, target_key)
        self.save()
        return True

    def _target_actions_ready(self, card_id: str, target_key: str) -> bool:
        required = {"吸收"}
        if target_key in {
            CollectionMapRole.BATTLE_AREA_1.value,
            CollectionMapRole.BATTLE_AREA_2.value,
        }:
            required = {"吸收", "召集", "压制"}
        state = self._require_state()
        accepted_states = {
            CollectionActionState.PREEXISTING_USED.value,
            CollectionActionState.LOCAL_DONE.value,
            CollectionActionState.PENDING.value,
            CollectionActionState.SETTLED.value,
        }
        for action in required:
            record = state.action_records.get(
                self.action_key(card_id, target_key, action)
            )
            if record is None:
                return False
            # BLOCKED/VOID 不在 accepted_states 中，已由状态检查排除，无需重复黑名单。
            if (
                str(record.get("state", "")) not in accepted_states
                or not bool(record.get("local_done", False))
            ):
                return False
        return True

    def _cover_action_records(self, card_id: str, target_key: str) -> None:
        state = self._require_state()
        for record in state.action_records.values():
            if (
                str(record.get("card_id", "")) == str(card_id)
                and str(record.get("map_role", "")) == str(target_key)
                and bool(record.get("local_done", False))
            ):
                record["covered"] = True
                record["reservation"] = False

    def mark_card_complete_from_badge(self, card_id: str, look_again: bool = False) -> bool:
        """Record a card the game's own 吸取/压制 badges show finished.

        It may have been finished by hand or by an interrupted run (live
        2026-09-28: chapter 2 finished while the tool was restarted), so it
        is written down for the week instead of being re-inspected daily.
        """
        if card_id not in VALID_CARD_IDS:
            raise ValueError(f"invalid collection card: {card_id}")
        state = self._require_state()
        state.cards[card_id] = sorted(VALID_TARGET_KEYS[card_id])
        if look_again:
            # Read before entering, the tool walked none of it: one read
            # must not decide the whole week (see ``badge_days``).
            state.badge_days[card_id] = state.daily_key
        else:
            state.badge_days.pop(card_id, None)
        for record in state.action_records.values():
            if record.get("card_id") == card_id and record.get("pending"):
                record["state"] = CollectionActionState.SETTLED.value
                record["status"] = CollectionActionState.SETTLED.value
                record["pending"] = False
                record["reservation"] = False
                record["covered"] = True
        newly = card_id not in state.verified_cards
        if newly:
            state.verified_cards.append(card_id)
            state.verified_cards.sort()
        self.save()
        return newly

    def badge_read_to_redo(self, card_id: str) -> bool:
        """The card is done only by a badge read on an earlier game day: read
        its badges once more today before believing it for the week."""
        state = self._require_state()
        day = state.badge_days.get(card_id)
        return day is not None and day != state.daily_key and state.card_complete(card_id)

    def badge_read_after_first_day(self, card_id: str) -> bool:
        """The card's done badges were read after the week's first game day.
        Only Monday morning can still show last week's badges; in one
        account a card read done later in the week never opens again."""
        state = self._require_state()
        day = state.badge_days.get(card_id)
        return day is not None and day != state.weekly_key

    def keep_badge_card(self, card_id: str) -> None:
        """Read again on a later day and still done: done for the week."""
        state = self._require_state()
        if state.badge_days.pop(card_id, None) is not None:
            self.save()

    def mark_card_verified(self, card_id: str) -> bool:
        if card_id not in VALID_CARD_IDS:
            raise ValueError(f"invalid collection card: {card_id}")
        state = self._require_state()
        if not state.card_complete(card_id):
            raise RuntimeError("collection card targets are incomplete")
        state.badge_days.pop(card_id, None)
        # The game's own completion badge settles this card's actions that
        # could not be reconciled by count (e.g. a 压制 icon already grey on
        # arrival, live 2026-09-28): left pending they blocked every later
        # 压制 on other cards.
        for record in state.action_records.values():
            if record.get("card_id") == card_id and record.get("pending"):
                record["state"] = CollectionActionState.SETTLED.value
                record["status"] = CollectionActionState.SETTLED.value
                record["pending"] = False
                record["reservation"] = False
                record["covered"] = True
        if card_id in state.verified_cards:
            self.save()
            return False
        state.verified_cards.append(card_id)
        state.verified_cards.sort()
        self.save()
        return True

    def _settle_card_actions(self, card_id: str) -> None:
        """The card's clicks happened (each was proven): settle them like a
        verified card would, so they cannot block later cards' actions."""
        for record in self._require_state().action_records.values():
            if record.get("card_id") == card_id and record.get("pending"):
                record["state"] = CollectionActionState.SETTLED.value
                record["status"] = CollectionActionState.SETTLED.value
                record["pending"] = False
                record["reservation"] = False
                record["covered"] = True

    def keep_unverified_card(self, card_id: str) -> None:
        """All maps done but the badge says something is left: keep the maps
        (Leo 2026-10-06) and settle their actions."""
        if card_id not in VALID_CARD_IDS:
            raise ValueError(f"invalid collection card: {card_id}")
        self._settle_card_actions(card_id)
        self.save()

    def reset_card(self, card_id: str, target_keys=None) -> None:
        """Forget a card's maps so the card is collected again.

        For a card whose own completion badge still shows something left
        after all its maps were done (Leo 2026-10-05: 第6章 kept 2 pickups and
        every later run stopped there).  The day's action records stay: they
        are what the daily skill counts were spent on.
        """
        if card_id not in VALID_CARD_IDS:
            raise ValueError(f"invalid collection card: {card_id}")
        state = self._require_state()
        # Today's records also keep the same map from being clicked twice
        # today, so a forgotten map is collected again on a later day.
        self._settle_card_actions(card_id)
        if target_keys is None:
            state.cards.pop(card_id, None)
        else:
            drop = {str(key) for key in target_keys}
            state.cards[card_id] = [
                key for key in state.cards.get(card_id, []) if str(key) not in drop
            ]
        if card_id in state.verified_cards:
            state.verified_cards.remove(card_id)
        state.badge_days.pop(card_id, None)
        self.save()

    def restart_collection_week(self) -> Path | None:
        """The player's 「重新开始本周」 on the 跑图 page (player 2026-11-16:
        every card still showed last week's done): forget which cards and
        maps this week are done, so the next run looks at each card again.

        Today's skill counts and action records stay (they are what the
        game's daily counts were spent on), and so do 跑商's records.  A copy
        of the file is kept first.  Returns the copy's path."""
        backup = None
        if self.path.exists():
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = self.path.with_suffix(f".before-week-restart-{stamp}.json")
            shutil.copy2(self.path, backup)
        state = self.load()
        for card_id in list(state.cards):
            if card_id in VALID_CARD_IDS:
                self._settle_card_actions(card_id)
        state.cards = {}
        state.verified_cards = []
        state.badge_days = {}
        self.save()
        return backup

    def forget_collection_week(self) -> Path | None:
        """Drop this week's 跑图 records after the player said they belong to
        another game account (GitHub issue #4): the cards, the day's counts and
        action records.  A copy of the file is kept first; 跑商 stays.
        Returns the copy's path."""
        backup = None
        if self.path.exists():
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = self.path.with_suffix(f".before-account-reset-{stamp}.json")
            shutil.copy2(self.path, backup)
        state = self.load()
        self._archive_daily_actions()
        state.cards = {}
        state.verified_cards = []
        state.badge_days = {}
        state.daily_submaps = 0
        state.daily_summons = 0
        state.daily_suppressions = 0
        state.depleted_today = False
        state.observed_counts = {}
        state.game_counts = {}
        state.observed_limits = {}
        state.story_unfinished = []
        self.save()
        return backup

    def note_story_unfinished(self, card_id: str) -> None:
        """This card played its opening story on the way in."""
        state = self._require_state()
        if card_id in VALID_CARD_IDS and card_id not in state.story_unfinished:
            state.story_unfinished = sorted([*state.story_unfinished, card_id])
            self.save()

    def mark_depleted_today(self) -> None:
        self._require_state().depleted_today = True
        self.save()

    def mark_favorites_built(self) -> None:
        state = self._require_state()
        if state.completed_favorite_cards != VALID_FAVORITE_SHOP_IDS:
            raise RuntimeError("favorite cartridge rebuild is incomplete")
        state.favorite_week = state.weekly_key
        self.save()

    def mark_favorite_card(self, shop_id: str) -> bool:
        if shop_id not in VALID_FAVORITE_SHOP_IDS:
            raise ValueError(f"invalid favorite shop: {shop_id}")
        state = self._require_state()
        completed = state.completed_favorite_cards
        if shop_id in completed:
            return False
        completed.add(shop_id)
        state.favorite_cards = sorted(completed)
        self.save()
        return True

    def clear_favorite_cards(self) -> None:
        state = self._require_state()
        state.favorite_cards = []
        state.favorite_week = ""
        self.save()

    def favorite_card_complete(self, shop_id: str) -> bool:
        return shop_id in self._require_state().completed_favorite_cards

    def mark_cooking_recipe_complete(self, recipe: str) -> bool:
        recipe = str(recipe)
        if recipe not in DEFAULT_RECIPES:
            raise ValueError(f"invalid cooking recipe: {recipe}")
        state = self._require_state()
        completed = state.completed_cooking_recipes
        if recipe in completed:
            return False
        completed.add(recipe)
        state.cooking_recipes = [value for value in DEFAULT_RECIPES if value in completed]
        state.cooking_week = (
            state.weekly_key if completed == set(DEFAULT_RECIPES) else ""
        )
        self.save()
        return True

    def cooking_recipe_complete(self, recipe: str) -> bool:
        return str(recipe) in self._require_state().completed_cooking_recipes

    def should_rebuild_favorites(self, every_run: bool = False) -> bool:
        state = self._require_state()
        return (
            every_run
            or state.favorite_week != state.weekly_key
            or state.completed_favorite_cards != VALID_FAVORITE_SHOP_IDS
        )

    def should_cook(
        self,
        every_run: bool = False,
        recipes: list[str] | tuple[str, ...] | None = None,
    ) -> bool:
        state = self._require_state()
        selected = tuple(DEFAULT_RECIPES if recipes is None else recipes)
        if not selected:
            return False
        return every_run or any(
            str(recipe) not in state.completed_cooking_recipes
            for recipe in selected
        )

    def _require_state(self) -> ProgressState:
        if self.state is None:
            return self.load()
        return self.state

"""点击随机偏移和延迟：玩家在「设置」里自己选，默认关闭（Leo 2026-12-11）。

开启后每次点击：
- 位置：离原本要点的点 3~5 像素（游戏画面像素），方向随机；
  知道按钮范围（读到的字框、图示框）时只在范围里面偏，范围太小偏不进去
  就点原本的位置；不知道范围时只要求偏完还在游戏画面里。
- 点不到就点原位：同一个点刚偏移点过（``REPEAT_EXACT_SECONDS`` 内），
  这次就是补按，改点原本的位置；再下一次才又偏移。所以每个会补按的地方
  至少每两次有一次点在原位。
- 时间：按下前多等 10~30 毫秒；点完后的等待（0.1 秒以上的）随机加减
  10~30 毫秒。按住多久、按完停多久这些点击本身的时间一律不缩短。

数值、方向会影响结果的点（出售数量滑条）由调用处标 ``exact=True``，永远
点原位、不加延迟。设定存在 configs/click_jitter.json，桌面分身里的工具共用。
"""

from __future__ import annotations

import json
import math
import random
import time
from pathlib import Path

from src.compat.safe_json import write_text_atomic

ROOT = Path(__file__).resolve().parents[2]
SETTINGS_FILE = ROOT / "configs" / "click_jitter.json"
ENABLED_KEY = "enabled"

OFFSET_MIN_PIXELS = 3.0
OFFSET_MAX_PIXELS = 5.0
# Inside a known button area the offset point keeps this far from its edge.
AREA_MARGIN_PIXELS = 1.0
# Random directions tried before a small area falls back to the original point.
DIRECTION_TRIES = 24
DELAY_MIN_SECONDS = 0.010
DELAY_MAX_SECONDS = 0.030
# Only waits at least this long after a press are varied (never below zero,
# never a 0-second "press next at once").
VARY_AFTER_MIN_SECONDS = 0.1
# A press on the same point within this long after an offset press is its
# 补按: it goes to the original point (「點不到就原本位置點擊」).
REPEAT_EXACT_SECONDS = 10.0
# Points this close (pixels) count as the same point.
SAME_POINT_PIXELS = 2.0
# The setting file is read at most this often (clicks are frequent).
READ_EVERY_SECONDS = 1.0

_cache: dict = {"at": -1e9, "on": False}


def _read() -> dict:
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def enabled() -> bool:
    now = time.monotonic()
    if now - _cache["at"] >= READ_EVERY_SECONDS:
        _cache["on"] = bool(_read().get(ENABLED_KEY, False))
        _cache["at"] = now
    return _cache["on"]


def set_enabled(on: bool) -> None:
    saved = _read()
    saved[ENABLED_KEY] = bool(on)
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(SETTINGS_FILE, json.dumps(saved))
    except OSError:
        pass
    _cache["on"] = bool(on)
    _cache["at"] = time.monotonic()


def _inside(x: float, y: float, area, margin: float) -> bool:
    left, top, width, height = area
    return (
        left + margin <= x <= left + width - margin
        and top + margin <= y <= top + height - margin
    )


def offset_point(
    x: float,
    y: float,
    screen_width: float,
    screen_height: float,
    area=None,
    rng: random.Random | None = None,
) -> tuple[float, float] | None:
    """A point 3~5 pixels from (x, y), all in pixels, inside ``area``
    (left, top, width, height) when given and inside the screen.  None when
    no such point is found (the caller presses the original point).

    The move is whole pixels (a press lands on a pixel): 4K live test
    2026-12-12 saw 2.8~5.4 px when a fractional move was rounded later."""
    rng = rng or random
    if screen_width <= 0 or screen_height <= 0:
        return None
    # One pixel in from every side: a relative point never lands on 0 (ok
    # would take it for a pixel point) and never leaves the picture.
    screen = (1.0, 1.0, float(screen_width - 3), float(screen_height - 3))
    for _ in range(DIRECTION_TRIES):
        radius = rng.uniform(OFFSET_MIN_PIXELS, OFFSET_MAX_PIXELS)
        angle = rng.uniform(0.0, 2.0 * math.pi)
        dx = round(radius * math.cos(angle))
        dy = round(radius * math.sin(angle))
        if not OFFSET_MIN_PIXELS <= math.hypot(dx, dy) <= OFFSET_MAX_PIXELS:
            continue
        nx, ny = x + dx, y + dy
        if not _inside(nx, ny, screen, 0.0):
            continue
        if area is not None and not _inside(nx, ny, area, AREA_MARGIN_PIXELS):
            continue
        return nx, ny
    return None


class PressMemory:
    """The last press, to send its 补按 to the original point."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._last: tuple[float, float, bool, float] | None = None

    def offset_allowed(self, x: float, y: float) -> bool:
        """False when the last press was an offset press on this same point
        moments ago: this one is its repeat and goes to the original point."""
        last = self._last
        if last is None:
            return True
        lx, ly, was_offset, at = last
        same = math.hypot(x - lx, y - ly) <= SAME_POINT_PIXELS
        recent = self._clock() - at <= REPEAT_EXACT_SECONDS
        return not (same and recent and was_offset)

    def remember(self, x: float, y: float, offset: bool) -> None:
        self._last = (x, y, offset, self._clock())


def delay_before(rng: random.Random | None = None) -> float:
    rng = rng or random
    return rng.uniform(DELAY_MIN_SECONDS, DELAY_MAX_SECONDS)


def vary_after(seconds: float, rng: random.Random | None = None) -> float:
    """``seconds`` ± 10~30 ms, only for waits of 0.1 s and more."""
    try:
        seconds = float(seconds)
    except (TypeError, ValueError):
        return seconds
    if seconds < VARY_AFTER_MIN_SECONDS:
        return seconds
    rng = rng or random
    change = rng.uniform(DELAY_MIN_SECONDS, DELAY_MAX_SECONDS)
    return seconds + change if rng.random() < 0.5 else seconds - change


class _Mark:
    """Context manager that sets one attribute on the task (works on any
    object, test fakes included) and puts the old value back."""

    def __init__(self, task, name: str, value):
        self._task, self._name, self._value = task, name, value
        self._old = None

    def __enter__(self):
        self._old = getattr(self._task, self._name, None)
        try:
            setattr(self._task, self._name, self._value)
        except Exception:
            pass
        return self._task

    def __exit__(self, *_exc):
        try:
            setattr(self._task, self._name, self._old)
        except Exception:
            pass
        return False


EXACT_ATTR = "_click_jitter_exact"
AREA_ATTR = "_click_jitter_area"


def exact(task):
    """``with click_jitter.exact(task):`` presses inside go to the exact
    point with no added delay (a slider whose position is the value)."""
    return _Mark(task, EXACT_ATTR, True)


def area(task, relative_area):
    """``with click_jitter.area(task, (x, y, w, h)):`` the next presses'
    button area, relative to the game picture (0~1), so the offset stays on
    the button.  None: area not known."""
    return _Mark(task, AREA_ATTR, relative_area)


def relative_box(box, width: float, height: float):
    """A read box (x, y, width, height in frame pixels) as a relative area;
    None when it has no size."""
    values = tuple(getattr(box, key, None) for key in ("x", "y", "width", "height"))
    if any(value is None for value in values):
        return None
    try:
        x, y, w, h = (float(value) for value in values)
    except (TypeError, ValueError):
        return None
    if w <= 0 or h <= 0 or width <= 0 or height <= 0:
        return None
    return x / width, y / height, w / width, h / height

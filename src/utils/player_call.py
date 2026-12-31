"""「需要你」: a run that waits for the player calls them (player 2026-12-03).

「在桌面分身或原桌面需求玩家介入时加入提示音，并且通过Windows或其他方式弹窗提醒」

A call is an ordinary notification (the Windows toast, the note in the tool,
the clone's relay) whose title is ``CALL_TITLE``: the tool that shows it to
the player (the one outside when the run is in the 桌面分身) also plays a
short sound and keeps a small card on screen (src/ui/shell/player_call_card.py)
until the player says 知道了 or the run goes on by itself.  A Windows toast
alone is easy to miss: Windows holds toasts back while a game fills the
screen (勿扰 / 专注助手), and a clone's toast showed on a desktop nobody sees.

Only a wait for the player is a call; a run that ended or failed keeps its
plain toast.

Leo 2026-12-03 「提示音要在推劇情設定頁讓用戶試聽 調音量」「卡片一樣要可以隱藏
然後設定裡可以開回來」: the volume (0 = no sound) and whether the card shows
are kept in configs/player_call.json, set on the 推剧情 page; the card's own
「不再跳出」 turns it off.
"""

from __future__ import annotations

import json
import sys
import tempfile
import wave
from pathlib import Path

from ok.util.logger import Logger

from src.utils import unattended

logger = Logger.get_logger(__name__)

CALL_TITLE = "需要你操作"
ROOT = Path(__file__).resolve().parents[2]
SOUND = ROOT / "assets" / "sounds" / "player_call.wav"
SETTINGS_FILE = ROOT / "configs" / "player_call.json"
VOLUME_KEY = "volume"
CARD_KEY = "card"
SOUND_KEY = "sound"
STALL_KEY = "stall_seconds"
# Leo 2026-12-03 「1分鐘開放讓用戶設定30秒到2分鐘」: 推剧情 calls after this long
# without progress (a battle stays at 3 minutes).
STALL_DEFAULT, STALL_MIN, STALL_MAX = 60, 30, 120
DEFAULT_VOLUME = 80


def _read() -> dict:
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _save(**values) -> None:
    from src.compat.safe_json import write_text_atomic

    saved = _read()
    saved.update(values)
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(SETTINGS_FILE, json.dumps(saved))
    except OSError as exc:
        logger.warning(f"player call: setting not saved ({exc})")


def volume() -> int:
    """0..100; 0 is no sound."""
    try:
        return max(0, min(100, int(_read().get(VOLUME_KEY, DEFAULT_VOLUME))))
    except (TypeError, ValueError):
        return DEFAULT_VOLUME


def set_volume(value: int) -> None:
    _save(**{VOLUME_KEY: max(0, min(100, int(value)))})


def stall_seconds() -> int:
    try:
        value = int(_read().get(STALL_KEY, STALL_DEFAULT))
    except (TypeError, ValueError):
        return STALL_DEFAULT
    return max(STALL_MIN, min(STALL_MAX, value))


def set_stall_seconds(value: int) -> None:
    _save(**{STALL_KEY: max(STALL_MIN, min(STALL_MAX, int(value)))})


def sound_on() -> bool:
    """Leo 2026-12-03 「設定頁可以選擇要不要跳出 要不要聲音」."""
    return bool(_read().get(SOUND_KEY, True))


def set_sound_on(on: bool) -> None:
    _save(**{SOUND_KEY: bool(on)})


def card_on() -> bool:
    return bool(_read().get(CARD_KEY, True))


def set_card_on(on: bool) -> None:
    _save(**{CARD_KEY: bool(on)})


def sound_at(level: int, folder: Path | None = None) -> Path | None:
    """The sound at ``level`` (0..100) as its own file: Windows plays a file
    without waiting only from disk, and has no volume of its own for it."""
    if level >= 100:
        return SOUND
    folder = Path(tempfile.gettempdir()) if folder is None else folder
    target = folder / f"yes-bd2-player-call-{level}.wav"
    try:
        if target.is_file() and target.stat().st_mtime >= SOUND.stat().st_mtime:
            return target
        import numpy as np

        with wave.open(str(SOUND)) as source:
            params = source.getparams()
            frames = source.readframes(source.getnframes())
        if params.sampwidth != 2:
            return SOUND
        # Loudness by ear: the square keeps the low half of the slider usable.
        gain = (level / 100.0) ** 2
        samples = (np.frombuffer(frames, "<i2").astype(np.float32) * gain).astype("<i2")
        with wave.open(str(target), "wb") as out:
            out.setparams(params)
            out.writeframes(samples.tobytes())
        return target
    except Exception as exc:
        logger.info(f"player call: sound at {level} not made ({exc}), full volume")
        return SOUND


def is_call(title) -> bool:
    return str(title or "") == CALL_TITLE


def call(task, message: str) -> None:
    """The run waits for the player: log it and call them."""
    task.log_warning(message)
    task.notification(message, title=CALL_TITLE, tray=True)
    unattended.need_person(message)


def play_sound(level: int | None = None) -> bool:
    """The call's sound at the set volume, without waiting for it; the Windows
    beep when the file cannot be played.  False when neither went (or the
    volume is 0, or the sound is off).  ``level`` given = 试听 at that volume."""
    if level is None and not sound_on():
        return False
    level = volume() if level is None else max(0, min(100, int(level)))
    if level <= 0 or sys.platform != "win32":
        return False
    try:
        import winsound
    except ImportError:
        return False
    try:
        sound = sound_at(level)
        if sound is not None and sound.is_file():
            winsound.PlaySound(str(sound), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return True
    except RuntimeError as exc:  # no sound device, a broken file
        logger.info(f"player call: sound file not played ({exc}), Windows beep instead")
    try:
        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        return True
    except RuntimeError as exc:
        logger.info(f"player call: no sound ({exc})")
        return False

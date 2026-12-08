"""Stand in for a person using another window while a run goes on (live test).

Leo 2026-12-04 「你要不要模擬一下假設有別的視窗一直點滑鼠 點鍵盤 任務能不能正常執行」.

Opens its own small text window (not Notepad: Windows 11 Notepad reopens the
player's last tabs, and the typing went into one, 4K 2026-12-04) and, in
bursts like a person browsing, moves the mouse, clicks and types in it, with
pauses between bursts.  Every event is
sent with SendInput and marked with takeover.SIMULATED_PLAYER, so the tool
counts it as the player's own (real) input.

It never aims at the game on purpose: a click is made only when the test window is
the window under the cursor, a key only when it has the front.  How
often the game was in the way at that moment is what the test is about
(before the 12-04 change the game stayed in front after each key).

    python tools/sim_player.py --minutes 20 --out .local-dev/sim_player.json

Stops after --minutes, when the test window is closed, or when the file given by
--stop-file appears.  Windows only.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import random
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

SIMULATED_PLAYER = 0x42443250  # src/tasks/takeover.py

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0001, 0x0002, 0x0004
MOUSEEVENTF_ABSOLUTE, MOUSEEVENTF_VIRTUALDESK = 0x8000, 0x4000
KEYEVENTF_KEYUP = 0x0002
# Letters a person types; the game's own shortcuts (H P F I C M
# E Q W A S D, F-keys, Esc, Enter) are left out so a stray one cannot move
# the game if the tool ever left it in front.
SAFE_KEYS = [ord(c) for c in "BGJKLNORTUVXYZ"] + [0x20]  # letters, space


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _UNION)]


def _send(inp: INPUT) -> None:
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def _mouse(flags: int, x: int = 0, y: int = 0) -> None:
    inp = INPUT(type=INPUT_MOUSE)
    inp.u.mi = MOUSEINPUT(x, y, 0, flags, 0, SIMULATED_PLAYER)
    _send(inp)


def _key(vk: int, up: bool) -> None:
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP if up else 0, 0, SIMULATED_PLAYER)
    _send(inp)


def _move_to(x: int, y: int) -> None:
    user32 = ctypes.windll.user32
    left, top = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    width, height = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
    ax = round((x - left) * 65535 / max(1, width - 1))
    ay = round((y - top) * 65535 / max(1, height - 1))
    _mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, ax, ay)


def _cursor() -> tuple[int, int]:
    point = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def _root(hwnd: int) -> int:
    return ctypes.windll.user32.GetAncestor(hwnd, 2) or hwnd


def _window_of_pid(pid: int, timeout: float = 10.0) -> int:
    import win32gui
    import win32process

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        found = []

        def each(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] == pid:
                found.append(hwnd)

        win32gui.EnumWindows(each, None)
        if found:
            return found[0]
        time.sleep(0.2)
    return 0


TEXT_TITLE = "sim_player test window (not saved)"
TEXT_WINDOW = (
    "import tkinter as tk\n"
    f"root = tk.Tk(); root.title({TEXT_TITLE!r})\n"
    "root.geometry('900x600+80+80')\n"
    "box = tk.Text(root); box.pack(fill='both', expand=True)\n"
    "root.mainloop()\n"
)


def _window_titled(title: str, timeout: float = 5.0) -> int:
    import win32gui

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        hwnd = win32gui.FindWindow(None, title)
        if hwnd:
            return hwnd
        time.sleep(0.2)
    return 0


def _text_window():
    """A throwaway text window of our own: nothing typed into it is saved.
    Found by its pid, else by its title: a venv's python.exe is a launcher
    whose child owns the window (2K 2026-12-08: 「test window not found」)."""
    proc = subprocess.Popen([sys.executable, "-c", TEXT_WINDOW])
    return proc, _window_of_pid(proc.pid) or _window_titled(TEXT_TITLE)


def run(minutes: float, out: Path, stop_file: Path | None, seed: int) -> dict:
    import win32gui

    rng = random.Random(seed)
    proc, pad = _text_window()
    if not pad:
        proc.kill()
        raise SystemExit("test window not found")
    try:
        win32gui.SetForegroundWindow(pad)
    except Exception:
        pass
    stats = {
        "bursts": 0, "moves": 0, "clicks": 0, "keys": 0,
        "click_skipped_not_notepad": 0, "key_skipped_not_front": 0,
        "front_samples": 0, "front_not_notepad": 0, "front_windows": {},
        # A move whose cursor did not get there: the tool held the mouse
        # (player 2026-12-08 「人物在移动的时候 我的鼠标会卡住」).
        "moves_held": 0, "move_steps": 0, "move_steps_held": 0,
        # The cursor found away from where this stand-in left it.
        "cursor_moved_by_other": 0,
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    end = time.monotonic() + minutes * 60
    last_put = None
    try:
        while time.monotonic() < end:
            if stop_file is not None and stop_file.exists():
                break
            if not win32gui.IsWindow(pad):
                stats["window_closed"] = True
                break
            stats["bursts"] += 1
            burst_end = time.monotonic() + rng.uniform(2.0, 5.0)
            while time.monotonic() < burst_end:
                left, top, right, bottom = win32gui.GetWindowRect(pad)
                front = win32gui.GetForegroundWindow()
                stats["front_samples"] += 1
                if _root(front) != pad:
                    stats["front_not_notepad"] += 1
                    title = win32gui.GetWindowText(front)[:40]
                    stats["front_windows"][title] = stats["front_windows"].get(title, 0) + 1
                action = rng.random()
                if action < 0.5:
                    # A smooth move inside the test window, like a hand.
                    x0, y0 = _cursor()
                    if last_put is not None and max(abs(x0 - last_put[0]), abs(y0 - last_put[1])) > 3:
                        stats["cursor_moved_by_other"] += 1
                    x1 = rng.randint(left + 30, right - 30)
                    y1 = rng.randint(top + 60, bottom - 30)
                    held = False
                    for step in range(1, 11):
                        x, y = round(x0 + (x1 - x0) * step / 10), round(y0 + (y1 - y0) * step / 10)
                        _move_to(x, y)
                        time.sleep(0.015)
                        stats["move_steps"] += 1
                        now = _cursor()
                        if max(abs(now[0] - x), abs(now[1] - y)) > 3:
                            stats["move_steps_held"] += 1
                            held = True
                    stats["moves"] += 1
                    stats["moves_held"] += int(held)
                    last_put = _cursor()
                elif action < 0.75:
                    under = _root(win32gui.WindowFromPoint(_cursor()))
                    if under == pad:
                        _mouse(MOUSEEVENTF_LEFTDOWN)
                        time.sleep(0.06)
                        _mouse(MOUSEEVENTF_LEFTUP)
                        stats["clicks"] += 1
                    else:
                        stats["click_skipped_not_notepad"] += 1
                else:
                    for _ in range(rng.randint(3, 10)):
                        if _root(win32gui.GetForegroundWindow()) != pad:
                            stats["key_skipped_not_front"] += 1
                            break
                        vk = rng.choice(SAFE_KEYS)
                        _key(vk, False)
                        time.sleep(0.03)
                        _key(vk, True)
                        stats["keys"] += 1
                        time.sleep(rng.uniform(0.05, 0.15))
                time.sleep(rng.uniform(0.05, 0.3))
            time.sleep(rng.uniform(1.0, 3.0))  # the person reads for a moment
    finally:
        stats["ended"] = time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            proc.kill()  # the test window goes with its process, nothing saved
        except Exception:
            pass
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def main(argv=None) -> int:
    if sys.platform != "win32":
        print("Windows only")
        return 2
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--minutes", type=float, default=20.0)
    parser.add_argument("--out", type=Path, default=Path(".local-dev/sim_player.json"))
    parser.add_argument("--stop-file", type=Path, default=Path(".local-dev/sim_player.stop"))
    parser.add_argument("--seed", type=int, default=1204)
    args = parser.parse_args(argv)
    stats = run(args.minutes, args.out, args.stop_file, args.seed)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

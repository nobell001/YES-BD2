"""Qt's own messages go to the crash log and the tool's log, not to nowhere.

YES-BD2 #128 (player 12-15, v0.5.47, 每周跑图): the tool closed with
「Fatal Python error: Aborted」 then an access violation, the main thread
「Garbage-collecting」 inside a button's paintEvent.  Nothing said what
aborted: Qt writes the reason of a fatal stop (qFatal, e.g. 「QThread:
Destroyed while thread is still running」) to stderr, and pythonw has none.
With this handler that line lands in logs/crash-*.log right before the
stacks faulthandler writes, and Qt's warnings in ok-script.log, so the next
such stop names its cause.
"""

from __future__ import annotations

import logging

MAX_WARNINGS = 200  # distinct warning texts kept per run; Qt can repeat one forever

_state = {"installed": False, "seen": set(), "crash_file": None}


def _logger():
    try:
        from ok.util.logger import Logger

        return Logger.get_logger("qt")
    except Exception:  # before ok loads, or without it
        return logging.getLogger("qt")


def _where(context) -> str:
    try:
        file, line = getattr(context, "file", None), getattr(context, "line", 0)
        return f" ({file}:{line})" if file else ""
    except Exception:
        return ""


def handle(kind_name: str, text: str, where: str = "") -> None:
    """One Qt message; ``kind_name`` is "fatal", "critical", "warning", …"""
    line = f"Qt {kind_name}: {text}{where}"
    if kind_name == "fatal":
        crash_file = _state["crash_file"]
        if crash_file is not None:
            try:
                crash_file.write(line + "\n")
                crash_file.flush()
            except Exception:
                pass
        _logger().error(line)
        return
    if kind_name == "critical":
        _logger().error(line)
        return
    if kind_name != "warning":
        return  # debug / info: never needed after the fact
    seen = _state["seen"]
    if text in seen or len(seen) >= MAX_WARNINGS:
        return
    seen.add(text)
    _logger().warning(line)


def install(crash_file=None) -> bool:
    """Route Qt's messages; ``crash_file`` is the open faulthandler file."""
    _state["crash_file"] = crash_file
    if _state["installed"]:
        return True
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    except Exception:
        return False
    names = {
        QtMsgType.QtFatalMsg: "fatal",
        QtMsgType.QtCriticalMsg: "critical",
        QtMsgType.QtWarningMsg: "warning",
    }

    def handler(kind, context, message):
        try:
            handle(names.get(kind, "info"), str(message), _where(context))
        except Exception:
            pass  # a message handler must never raise into Qt

    qInstallMessageHandler(handler)
    _state["installed"] = True
    _state["handler"] = handler  # kept alive for the app's lifetime
    return True

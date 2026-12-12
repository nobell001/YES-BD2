"""Every failure says why (Leo 2026-10-10).

Leo 05:52Z: 「以後有失敗 盡量原因要寫」.  At 08:39Z he added 「你應該確保你的log是有用的了吧
很多次用戶傳過來都沒有用」, after a player's 问题摘要 said only 「普通战斗失败」.

Many tasks end a failed step with 「<task>：<step>失败。」.  That names the step
but not what went wrong.  When such a run returns False, ``ensure`` adds the
reason before the 问题摘要 keeps the moment.  The reason is the one the task
noted (``task._why``), else its last log line of this run, which says what it
waited for or read.  The 状态 line, the 当前阶段 the summary shows as 「停在」
and the 结算 page's note then all carry it.
"""

from __future__ import annotations

import logging
import re
import threading

from src.tasks import problem_report

# Nothing written at all: the frame in the summary is all there is.
NO_REASON = "原因没有记录到，请看摘要里的游戏画面"
REASON_LIMIT = 60
# Going home after the failure is not why it failed.
_AFTER_FAILURE = ("恢复主页", "失败后")
# The OCR's own note that a second look read the text says nothing about the
# failure (player 2026-10-24: 「失败：OCR 快速狩猎主页抽抽乐 x1：第一次没读到，
# 加边放大 1 倍后读到」 stood where 「未找到…选择金币航线」 belonged).
# Lines that never explain a failure: an OCR re-read, the fixed-wait tally
# every daily task logs when it ends (wait_tally).
_HOUSEKEEPING = re.compile(r"^(OCR .*第一次没读到|固定等待共)")
_EMPTY_STATUS = {"", "-", "启动", "开始", "运行中"}
_PUNCTUATION = "：:。.，, "


def _strip_name(text: str, name: str) -> str:
    text = str(text or "").strip()
    if name and text.startswith(name):
        text = text[len(name):].lstrip(_PUNCTUATION)
    return text


def started_only(text: str, name: str = "") -> bool:
    """「启动活动每日战斗」 (the task's own start line, 状态 at the start of
    run()) or 「启动」/「-」: no step and no reason in it.

    The name sits at the end there, so stripping it as a prefix missed it: a
    player's v0.3.23 summary (2026-11-17) said 「启动活动每日战斗，已回主页」
    where the real reason (「10 秒没走到下一步」) belonged."""
    text = str(text or "").strip().rstrip(_PUNCTUATION)
    text = _strip_name(text, name)
    if name and text.endswith(name):
        text = text[: -len(name)]
    return text.strip(_PUNCTUATION) in _EMPTY_STATUS


def has_reason(status: str, name: str = "") -> bool:
    """「打开邮箱失败：等了15秒…」 has one; 「打开邮箱失败。」 does not.
    「跑图部分流程未完成：疑似未开齐地图传送阵…」 has one too (the map tasks'
    failed line, which carries its reason since 2026-11-20)."""
    text = _strip_name(status, name).rstrip(_PUNCTUATION)
    for word in ("失败", "部分流程未完成"):
        if word not in text:
            continue
        after = text.rsplit(word, 1)[1].strip(_PUNCTUATION)
        if re.search(r"[一-鿿A-Za-z0-9]", after):
            return True
    return False


def _cause_line(task, since: float, status: str) -> str:
    """The task's last log line of this run that is not the failure line itself."""
    name = str(getattr(task, "name", "") or "")
    plain = _strip_name(status, name).rstrip(_PUNCTUATION)
    for _at, _level, text in reversed(
        problem_report.recent_lines(since, threading.get_ident())
    ):
        line = _strip_name(text, name).rstrip(_PUNCTUATION)
        if not line or line.startswith(_AFTER_FAILURE) or _HOUSEKEEPING.match(line):
            continue
        if plain and (line == plain or line.startswith(plain)):
            continue
        return line
    return ""


def reason_for(task, since: float, status: str) -> str:
    why = str(getattr(task, "_why", "") or "").strip().rstrip(_PUNCTUATION)
    if why:
        return why[:REASON_LIMIT]
    line = _cause_line(task, since, status)
    return line[:REASON_LIMIT] if line else NO_REASON


def ensure(task, since: float, status_before: str | None = None) -> str:
    """Give a failed run's 状态 a reason; return the failure text, without the name.

    ``since`` is the run's start (time.time()); ``status_before`` its 状态
    before the run, so an old line is not taken for this run's failure.
    Only a 状态 that already says 失败 is rewritten: run_history reads that
    word, and a run it counts as done must stay so.  Otherwise the reason
    goes to 当前阶段 alone, which the summary shows as 「停在」.  Never raises:
    the reason must not break the run it explains.
    """
    try:
        return _ensure(task, since, status_before)
    except Exception:
        logging.getLogger("ok").exception("失败原因整理出错")
        return ""


def _ensure(task, since: float, status_before: str | None) -> str:
    from src.tasks.BaseBD2Task import task_info_snapshot

    name = str(getattr(task, "name", "") or "")
    status = str(task_info_snapshot(task).get("状态") or "").strip()
    if status_before is not None and status == str(status_before or "").strip():
        status = ""
    plain = _strip_name(status, name).rstrip(_PUNCTUATION)
    if has_reason(status, name):
        text = plain
    elif "失败" in plain:
        text = f"{plain}：{reason_for(task, since, status)}"
        task.info_set("状态", f"{name}：{text}。" if name else f"{text}。")
        warn = getattr(task, "log_warning", None)
        if callable(warn):
            warn(f"{name}：{text}。" if name else f"{text}。")
    elif plain in _EMPTY_STATUS or started_only(plain, name):
        text = f"失败：{reason_for(task, since, status)}"
    else:
        text = f"{plain}，失败：{reason_for(task, since, status)}"
    task.info_set("当前阶段", text)
    return text

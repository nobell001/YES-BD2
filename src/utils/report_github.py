"""回报到 GitHub（Leo 2026-12-15「你覺得最好最方便的 反饋ISSUE的方法」）。

玩家在问题摘要按「回报到 GitHub」：

1. 弹出存档窗口，玩家自己选存到哪（默认桌面；Leo「要讓用戶選地方，不然
   反而會不知道下載在哪」），存一个 zip：这次的问题摘要资料、完整记录、
   当掉记录（crash log）、停下时的游戏画面和问题摘要图片；
2. 打开文件夹并选中这个 zip；
3. 浏览器打开 YES-BD2 的新问题页，标题和内容已经填好（版本、画面、停在哪）；
4. 玩家把 zip 拖进页面再按提交。没有 GitHub 账号就把 zip 发给作者。

工具自己不连网、不上传：只存文件，打开文件夹和浏览器。
zip 会公开在 GitHub 上，所以和匿名上传一样，不含账号名称、电脑用户名、
文件夹路径（report_upload.anonymize）。
"""

from __future__ import annotations

import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from src.utils import clone_log, gpu_facts

ISSUE_URL = "https://github.com/nobell001/YES-BD2/issues/new"
# GitHub takes attachments up to 25 MB; the summary picture, then the small
# frames, are left out when a zip would be bigger.
MAX_BYTES = 24 * 1024 * 1024
# A longer address is refused by GitHub (414) or cut by some browsers: the
# summary lines are cut from the end until it fits.
MAX_URL = 6000
TITLE_CHARS = 80
# The crash log in the zip (the 完整记录 already starts with its end).
CRASH_CHARS = 512 * 1024


def _local(ts: float) -> datetime:
    return datetime.fromtimestamp(ts).astimezone()


def zip_name(record: dict | None) -> str:
    """「YES-BD2-回报-1215-1530.zip」 in the player's script."""
    from src.ui.shell import problem_image

    record = record or {}
    moment = _local(float(record.get("finished") or time.time()))
    return problem_image.in_language(record, f"YES-BD2-回报-{moment:%m%d-%H%M}.zip")


# ------------------------------------------------------------------ zip


# The tool's own log files that go in (player YES-BD2 #128 attached
# crash-*.log and ok-script.log by hand): ok-script writes logs/ok-script.log
# and at midnight renames it ok-script.YYYY-MM-DD.log; the end of each is
# enough.  ok-bd2*.log is taken too, should it ever be written.
LOG_PATTERNS = ("ok-script*.log", "ok-bd2*.log")
# Why a start failed, and which blank files were put back (YES-BD2 #210).
START_LOGS = ("startup-error.log", "file-repair.log")
LOG_FILES_KEPT = 3
LOG_TAIL_BYTES = 4 * 1024 * 1024
# Crash logs of the last days, newest first (a crash in a run the 问题摘要
# never saw, #128, still goes in whichever run is picked).
CRASH_DAYS = 3
CRASH_FILES = 5


def crash_file(record: dict, logs: Path) -> tuple[str, str]:
    """(file name, text) of the crash log this run left, or ("", "").

    A run the tool did not live to finish names its crash log; any other run
    takes a non-empty crash-*.log written while it ran.
    """
    from src.tasks import run_alive

    name = str((record.get("problem") or {}).get("crash_log") or "")
    if name:
        path = logs / Path(name).name
        try:
            return path.name, path.read_text(encoding="utf-8", errors="replace")[-CRASH_CHARS:]
        except OSError:
            pass
    try:
        since = float(record.get("started") or record.get("finished") or 0)
        until = float(record.get("finished") or time.time())
    except (TypeError, ValueError):
        return "", ""
    found, text = run_alive.crash_log(logs, since, until + 5)
    return found, text[-CRASH_CHARS:]


def _tail(path: Path, size: int) -> str:
    try:
        total = path.stat().st_size
        with open(path, "rb") as file:
            if total > size:
                file.seek(total - size)
            return file.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def recent_logs(logs: Path, now: float | None = None) -> list[tuple[str, str]]:
    """(name in the zip, text): the tool's logs and the last days' crash logs."""
    from src.tasks import problem_report

    now = time.time() if now is None else float(now)
    found = []
    tool_logs = []
    for pattern in LOG_PATTERNS:
        for path in logs.glob(pattern):
            try:
                stat = path.stat()
            except OSError:
                continue
            if stat.st_size > 0 and now - stat.st_mtime <= CRASH_DAYS * 86400:
                tool_logs.append((stat.st_mtime, path))
    tool_logs.sort(reverse=True)
    for _, path in tool_logs[:LOG_FILES_KEPT]:
        text = _tail(path, LOG_TAIL_BYTES)
        if text.strip():
            found.append((f"logs/{path.name}", problem_report.scrub(text)))
    for name in START_LOGS:
        path = logs / name
        try:
            recent = now - path.stat().st_mtime <= CRASH_DAYS * 86400
        except OSError:
            continue
        text = _tail(path, CRASH_CHARS) if recent else ""
        if text.strip():
            found.append((f"logs/{name}", problem_report.scrub(text)))
    crashes = []
    for path in logs.glob("crash-*.log"):
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_size > 0 and now - stat.st_mtime <= CRASH_DAYS * 86400:
            crashes.append((stat.st_mtime, path))
    crashes.sort(reverse=True)
    for _, path in crashes[:CRASH_FILES]:
        text = _tail(path, CRASH_CHARS)
        if text.strip():
            found.append((f"logs/{path.name}", problem_report.scrub(text)))
    return found


def _facts_text(facts) -> str:
    """Graphics card and driver resets, and when the 桌面分身 opened and
    closed (#210); never a reason for a report not to go out."""
    try:
        return facts.text()
    except Exception:
        return ""


def _logs_folder() -> Path:
    from src.tasks import run_alive

    return Path(run_alive.LOGS)


def pack(record: dict | None, picture=None, logs: Path | None = None, now: float | None = None) -> bytes | None:
    """The zip's bytes; None when even the bare record is too big.

    ``picture(record) -> bytes`` gives the problem summary picture (PNG).
    Without a record (none saved, YES-BD2 #128) the zip has the logs only.
    """
    from src.tasks import problem_report
    from src.utils import report_upload

    logs = _logs_folder() if logs is None else Path(logs)
    extra = []
    if record:
        name, text = crash_file(record, logs)
        if name and text:
            extra.append((f"logs/{name}", problem_report.scrub(text)))
    taken = {Path(name).name for name, _ in extra}
    extra += [(name, text) for name, text in recent_logs(logs, now) if Path(name).name not in taken]
    for facts in (gpu_facts, clone_log):
        text = _facts_text(facts)
        if text:
            extra.append((facts.FILE_NAME, problem_report.scrub(text)))
    if not record:
        names = report_upload._account_names()
        info = f"YES-BD2 {_version_text()}\n没有选运行记录，只附了日志。\n"
        parts = [("说明.txt", info.encode("utf-8"))] + [
            (name, report_upload.anonymize(text, names).encode("utf-8")) for name, text in extra
        ]
        packed = report_upload._zip(parts)
        return packed if len(packed) <= MAX_BYTES else None
    return report_upload.bundle(
        record,
        picture=png if picture is None else picture,
        max_bytes=MAX_BYTES,
        extra=extra,
        picture_name="问题摘要.png",
    )


def _version_text() -> str:
    from src.utils import report_upload

    version = str(report_upload._version() or "").strip().lstrip("vV")
    return f"v{version}" if version else ""


def png_of(image) -> bytes | None:
    """A QImage as PNG bytes."""
    try:
        from PySide6.QtCore import QBuffer, QIODevice

        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        if image.isNull() or not image.save(buffer, "PNG"):
            return None
        return bytes(buffer.data())
    except Exception:
        return None


def png(record: dict) -> bytes | None:
    """The problem summary picture as PNG bytes (drawn on the window's thread)."""
    try:
        from src.ui.shell import problem_image

        return png_of(problem_image.render(record))
    except Exception:
        return None


def save(record: dict | None, path: Path, picture=None, logs: Path | None = None) -> bool:
    """Write the zip to ``path`` (the place the player picked)."""
    try:
        packed = pack(record, picture, logs)
    except Exception:
        return False
    if packed is None:
        return False
    try:
        Path(path).write_bytes(packed)
    except OSError:
        return False
    return True


# ------------------------------------------------------------------ issue page


def title(record: dict | None) -> str:
    """「停在：每周跑图 · 切换卡带找第 12 章」, short."""
    from src.ui.shell import problem_image

    if not record:
        return problem_image.in_language({}, "问题回报（只附日志）")
    if record.get("problem"):
        text = f"停在：{problem_image.where_text(record)}"
    else:
        text = f"{record.get('label') or ''} · {problem_image.ended_text(record)}"
    text = problem_image.in_language(record, text)
    return text if len(text) <= TITLE_CHARS else text[: TITLE_CHARS - 1] + "…"


def _body(record: dict, summary_lines: list[str], name: str) -> str:
    from src.ui.shell import problem_image

    # What to do comes first: it is what the player reads on the page
    # (Leo 2026-12-15 「按下後 要有指引」).
    parts = [
        f"> 请把刚保存的 **{name}** 拖到这个框里（它在刚才打开的文件夹里），等它上传完，再按 Create。",
        "\n".join(summary_lines),
        "补充说明（可不填）：",
    ]
    return problem_image.in_language(record, "\n\n".join(parts) + "\n")


def _url(title_text: str, body: str) -> str:
    return f"{ISSUE_URL}?title={quote(title_text, safe='')}&body={quote(body, safe='')}"


def issue_url(record: dict | None, name: str) -> str:
    """The new-issue page with title and body filled in, never longer than MAX_URL."""
    from src.ui.shell import problem_image

    title_text = title(record)
    if record:
        lines = problem_image.summary_text(record).splitlines()
    else:
        record = {}
        lines = [f"【YES-BD2 {_version_text()}】没有选运行记录，只附了日志".replace(" 】", "】"),
                 "遇到什么问题、在哪一步："]
    url = _url(title_text, _body(record, lines, name))
    # The first lines say the version and where it stopped: cut from the end.
    while len(url) > MAX_URL and len(lines) > 1:
        lines = lines[:-1]
        url = _url(title_text, _body(record, lines, name))
    while len(url) > MAX_URL and lines and len(lines[0]) > 20:
        lines = [lines[0][: len(lines[0]) - 20] + "…"]
        url = _url(title_text, _body(record, lines, name))
    return url


# ------------------------------------------------------------------ open


def show_in_folder(path: Path, popen=subprocess.Popen, open_url=None) -> bool:
    """Open the folder with the zip selected (Windows Explorer), else the folder."""
    path = Path(path)
    if sys.platform == "win32":
        try:
            # One string: Explorer wants /select,"C:\a b\x.zip" as written.
            popen(f'explorer /select,"{path}"')
            return True
        except Exception:
            pass
    return _open(path.parent.as_uri(), open_url)


def open_issue_page(url: str, open_url=None) -> bool:
    return _open(url, open_url)


def _open(url: str, open_url=None) -> bool:
    if open_url is not None:
        return bool(open_url(url))
    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        return bool(QDesktopServices.openUrl(QUrl.fromEncoded(url.encode("ascii"))))
    except Exception:
        return False

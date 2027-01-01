"""电脑突然重开后，工具的程序文件变成空白：自己补好（YES-BD2 #210, 2027-01-01）。

玩家打开桌面分身时电脑黑屏重开，之后工具怎么都打不开：startup-error.log 写着
「source code string cannot contain null bytes」。启动器刚更新完的文件还在
Windows 的缓存里，没真正写进硬盘，电脑就断了：文件名和大小都在，内容全是 0。

两件事：
- 更新后第一次打开：在背景请 Windows 把程序文件真正写进硬盘（fsync），写完
  才记下「这一版已经写好」。之后突然断电，程序文件不会再变空白。
- 写完之前电脑就重开了：下次打开时，导入任何东西之前先检查一遍，坏的从启动器
  那份 repo 补回；repo 里的也坏了就从 GitHub 下载同一版的那个文件。打开到
  一半出错时也会检查，不看记号。

平常更新后第一次打开不等检查，放在背景做：Windows 第一次读刚写好的 1,668 个
文件要 8–15 秒（2K 实测 2027-01-01），那时还没有任何画面，玩家会以为没反应。

只认得出「变成 0」「变成空文件」「不见了」，不管玩家的设置（configs 由
safe_json 处理）。也不管 python 文件夹里的套件（dependency_guard 管）。

只用标准库，也不 import src：main.py 在导入任何东西之前直接跑这个文件。
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

LOG_NAME = "file-repair.log"
# Beside working/ and repo/: an update swaps those two, not this folder.
MARK_NAME = "files-on-disk.json"
RAW_URL = "https://raw.githubusercontent.com/nobell001/YES-BD2-update/{version}/{path}"
DOWNLOAD_TIMEOUT = 20
# More bad files than this are not worth one download each: a reinstall is.
DOWNLOADS_MOST = 60
# A zero byte never belongs in these; a picture or model has some, but is never
# all zeros at its start (every shipped file is checked in the tests).
TEXT_ENDINGS = frozenset(
    ".py .json .po .txt .md .yml .toml .svg .csv .js .cs .ps1 .bat .qss .html".split()
)
HEAD_BYTES = 4096
# Kinds that Windows or a library may open so that nobody else may hold the
# file for writing (2K: refused with error 32 while we hold it; OpenVINO itself
# still read its model).  Written before the tool goes on, 0.2 s in all.
NATIVE_ENDINGS = frozenset(
    ".onnx .xml .bin .dll .pyd .exe .ttf .otf .ttc .ico .wav .cs .ps1 .bat".split()
)
# The PC's clock may be set a little between two starts of the tool.
SAME_START_SECONDS = 60

REPAIRED_TEXT = (
    "上次电脑突然关机或重开，工具有 {count} 个文件变成空白，已经自动补好。\n"
    "请再打开一次 YES-BD2。"
)
NOT_REPAIRED_TEXT = (
    "上次电脑突然关机或重开，工具有 {count} 个文件变成空白，没能自动补好。\n"
    "请打开 YES-BD2 启动器，在「更改版本...」选前一个版本，装好后再选回最新版本。"
    "你的设置不会不见。"
)


def _layout(script_dir) -> tuple[Path, Path] | None:
    """(working, repo) of an install by the launcher; None for a source checkout."""
    working = Path(script_dir)
    repo = working.parent / "repo"
    if working.name.casefold() != "working" or not (repo / ".git").is_dir():
        return None
    return working, repo


def is_blank(data: bytes, name: str) -> bool:
    """Zeros where the content was.  ``data``: a text file whole, of any other
    file at least its first part."""
    if os.path.splitext(name)[1].lower() in TEXT_ENDINGS:
        return b"\0" in data
    return bool(data) and not any(data[:HEAD_BYTES])


def _bad(path: Path) -> bool:
    try:
        with open(path, "rb") as file:
            text = path.suffix.lower() in TEXT_ENDINGS
            return is_blank(file.read() if text else file.read(HEAD_BYTES), path.name)
    except FileNotFoundError:
        return True
    except OSError:
        return False  # held by another program: not known, so not touched


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return -1


def shipped_files(repo: Path) -> list[str]:
    """Every file the launcher copies into working/, with / between the parts."""
    found = []
    for folder, folders, names in os.walk(repo):
        folders[:] = [name for name in folders if name not in (".git", "__pycache__")]
        base = Path(folder).relative_to(repo)
        found += [(base / name).as_posix() for name in names if not name.endswith(".repair")]
    return found


def damaged(working: Path, repo: Path) -> list[str]:
    """Blank, missing, or empty while the launcher's copy is not."""
    return [
        name for name in shipped_files(repo)
        if _bad(working / name) or (_size(working / name) == 0 and _size(repo / name) > 0)
    ]


def _mend_repo(working: Path, repo: Path) -> None:
    """A blank file in the launcher's copy, good in working/: the next update
    would copy the blank one over the good one."""
    for name in shipped_files(repo):
        if _bad(repo / name) and not _bad(working / name) and _size(working / name) > 0:
            try:
                _write(repo / name, (working / name).read_bytes())
            except OSError:
                pass


def _version(app_dir: Path, environ) -> str:
    try:
        text = json.loads((app_dir / "app.json").read_text(encoding="utf-8-sig"))
        found = str(text.get("current_version") or "")
    except (OSError, ValueError, AttributeError):
        found = ""
    return found or str(environ.get("PYAPPIFY_APP_VERSION") or "")


def _download(version: str, name: str, opener) -> bytes | None:
    if not version:
        return None
    url = RAW_URL.format(version=urllib.parse.quote(version), path=urllib.parse.quote(name))
    try:
        with opener(url, timeout=DOWNLOAD_TIMEOUT) as response:
            return response.read()
    except (OSError, ValueError):
        return None


def _write(path: Path, data: bytes) -> bool:
    """Swapped in at once, and on the disk before the old one goes."""
    # A failed start looks while the background look may still be at work.
    new = path.with_name(f"{path.name}.{threading.get_ident()}.repair")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(new, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(new, path)
        return True
    except OSError:
        try:
            new.unlink()
        except OSError:
            pass
        return False


def repair(working: Path, repo: Path, names, environ=None, opener=None) -> list[str]:
    """Put the files back; the names that stay broken."""
    environ = os.environ if environ is None else environ
    opener = urllib.request.urlopen if opener is None else opener
    version = _version(working.parent, environ)
    left, downloads, offline = [], 0, False
    for name in names:
        copy = repo / name
        if not _bad(copy):
            try:
                data = copy.read_bytes()
            except OSError:
                data = None
        else:
            data = None
            if not offline and downloads < DOWNLOADS_MOST:
                downloads += 1
                data = _download(version, name, opener)
                offline = data is None
            if data is not None:
                _write(copy, data)  # the next update copies from here
            else:
                # Gone, so that 「更改版本」 in the launcher writes it again: git
                # takes a file with the old size and time for unchanged.
                try:
                    copy.unlink()
                except OSError:
                    pass
        if data is None or not _write(working / name, data):
            left.append(name)
    return [name for name in left if _bad(working / name)]


def _mark_of(working: Path) -> dict:
    """What tells this install from the one before the last update."""
    facts = {}
    for name in ("main.py", "src/config.py"):
        try:
            stat = (working / name).stat()
            facts[name] = [stat.st_size, stat.st_mtime_ns]
        except OSError:
            facts[name] = None
    return facts


def _saved(working: Path) -> dict:
    try:
        saved = json.loads((working.parent / MARK_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _save(working: Path, mark: dict, done: bool) -> None:
    facts = {"files": mark, "done": done, "pc_started": _pc_started()}
    _write(working.parent / MARK_NAME, json.dumps(facts).encode("utf-8"))


def _pc_started() -> float:
    """When Windows started (``time.monotonic`` counts from there)."""
    return time.time() - time.monotonic()


def _cut_off(saved: dict) -> bool:
    """The PC started again after a start of the tool that had not finished
    writing (closing the tool early is not that)."""
    try:
        return abs(_pc_started() - float(saved["pc_started"])) > SAME_START_SECONDS
    except (KeyError, TypeError, ValueError):
        return True


def _flush_file(path: Path) -> None:
    try:
        handle = os.open(path, os.O_RDWR | getattr(os, "O_BINARY", 0))
    except OSError:
        return  # in use or read-only
    try:
        os.fsync(handle)
    except OSError:
        pass
    finally:
        os.close(handle)


def _native(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in NATIVE_ENDINGS


def write_native(working: Path, names: list[str]) -> None:
    for name in names:
        if _native(name):
            _flush_file(working / name)


def write_out(working: Path, repo: Path, names: list[str]) -> None:
    """Ask Windows to put every program file on the disk now, then say so."""
    mark = _mark_of(working)
    for name in names:
        if not _native(name):
            _flush_file(working / name)
        _flush_file(repo / name)
    _save(working, mark, True)


def _log(working: Path, line: str) -> None:
    """One short file, written over each time: nothing piles up."""
    try:
        (working / "logs").mkdir(exist_ok=True)
        with open(working / "logs" / LOG_NAME, "w", encoding="utf-8") as file:
            file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")
    except OSError:
        pass


def _look(working: Path, repo: Path, environ, opener) -> tuple[list[str], list[str]]:
    names = damaged(working, repo)
    _mend_repo(working, repo)
    if not names:
        return [], []
    left = repair(working, repo, names, environ, opener)
    _log(working, f"blank files: {names}\nnot repaired: {left}")
    return names, left


def before_start(script_dir, environ=None, opener=None) -> threading.Thread | None:
    """After an update: everything to the disk and a look for blank files, in
    the background; first, when the PC went down before that was done."""
    found = _layout(script_dir)
    if found is None:
        return None
    working, repo = found
    saved, mark = _saved(working), _mark_of(working)
    if saved.get("files") == mark:
        if saved.get("done"):
            return None
        if _cut_off(saved):
            _look(working, repo, environ, opener)
            mark = _mark_of(working)
    _save(working, mark, False)
    names = shipped_files(repo)
    write_native(working, names)

    def work() -> None:
        # Writing first: the look reads every file, which takes longer.
        write_out(working, repo, names)
        _look(working, repo, environ, opener)

    # Python does not wait for it: closing the tool early leaves it undone,
    # and the next start does it again.
    thread = threading.Thread(target=work, name="files-on-disk", daemon=True)
    thread.start()
    return thread


def after_failure(script_dir, environ=None, opener=None) -> str | None:
    """The start failed: what to tell the player when blank files were why."""
    found = _layout(script_dir)
    if found is None:
        return None
    working, repo = found
    names, left = _look(working, repo, environ, opener)
    if not names:
        return None
    return (NOT_REPAIRED_TEXT if left else REPAIRED_TEXT).format(count=len(left or names))


if __name__ == "__main__":  # a hand check: python file_repair.py <working>
    print(after_failure(sys.argv[1]) or "ok")

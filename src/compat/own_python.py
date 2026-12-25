"""只用工具自己那份 Python 和套件，不被玩家电脑上另外装的 Python 影响。

启动器装了自己的 Python，从启动器打开时也会清掉 PYTHONHOME／PYTHONPATH、
不看玩家自己的套件文件夹（pyappify 的 clear_python_envs）。但定时启动和桌面
分身是由 Windows 工作排程器直接开 pythonw，那些设定全都还在；工具自己补装
套件时，pip 也会读玩家的 pip.ini（玩家回报 2026-12-24「安装的时候遇到冲突」
时查到；玩家当时的实际原因没有画面，未证实）。

Linux 上用同版本（Python 3.12.10、pip 25.0.1）试过：
- PYTHONHOME 指到别处：Python 根本打不开；
- PYTHONPATH 或玩家自己的套件文件夹里有同名套件：先用到玩家的那份；
- pip.ini 写了 target／prefix／user：pip 说装好了，工具却找不到；
  写了 require-virtualenv、no-index、失效的 proxy：直接装不了。

只用标准库，也不 import src：main.py 在导入任何东西之前直接跑这个文件。
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping, MutableMapping

# -E：不看 PYTHONHOME、PYTHONPATH 等环境变数；-s：不看玩家自己的套件文件夹。
# 不用 -I：它也不把 main.py 的文件夹放进 sys.path，工具会找不到 src。
PYTHON_FLAGS = ("-E", "-s")

# 跟启动器 utils/process.rs 的 PYTHON_ENVS_TO_REMOVE 一样，除了
# PYTHONIOENCODING：启动器自己会再设成 utf-8。
PYTHON_VARIABLES = frozenset(
    {
        "PYTHONHOME",
        "PYTHONSTARTUP",
        "VIRTUAL_ENV",
        "PYTHONPATH",
        "PYTHONUSERBASE",
        "PYTHONCASEOK",
        "PYTHONHASHSEED",
        "PYTHONOPTIMIZE",
        "PYTHONVERBOSE",
        "PYTHONDEBUG",
        "PYTHONWARNINGS",
        "PYTHONINSPECT",
    }
)


def pip_environ(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """工具自己跑 pip 用的环境：没有玩家的 PIP_* 变数，也不读任何 pip.ini。

    PIP_CONFIG_FILE 指到 os.devnull 时，pip 所有设定档都不读（pip 比对的就是
    os.devnull 这个字，Windows 上是小写的 nul）。
    """
    environ = os.environ if environ is None else environ
    cleaned = {
        key: value
        for key, value in environ.items()
        if key.upper() == "PIP_CACHE_DIR"  # the launcher's own download folder; harmless
        or (key.upper() not in PYTHON_VARIABLES and not key.upper().startswith("PIP_"))
    }
    cleaned["PYTHONNOUSERSITE"] = "1"
    cleaned["PIP_CONFIG_FILE"] = os.devnull
    return cleaned


def _same_or_under(path: str, folder: str) -> bool:
    path, folder = (os.path.normcase(os.path.abspath(part)) for part in (path, folder))
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _user_folders() -> list[str]:
    try:
        import site

        return [site.getusersitepackages()] if site.ENABLE_USER_SITE else []
    except Exception:
        return []


def use_own_packages(
    script_dir: str,
    environ: MutableMapping[str, str] | None = None,
    path: list[str] | None = None,
    user_folders: list[str] | None = None,
    prefix: str | None = None,
) -> list[str]:
    """拿掉玩家自己的套件位置，回传拿掉的 sys.path 项目。

    旧版建的定时启动没有带 PYTHON_FLAGS，靠这里补；工具再开的小程序也继承
    清过的环境。工具自己的文件夹、自己的 Python 里面的位置永远留着。
    """
    environ = os.environ if environ is None else environ
    path = sys.path if path is None else path
    user_folders = _user_folders() if user_folders is None else user_folders
    prefix = sys.prefix if prefix is None else prefix
    foreign = [entry for entry in environ.get("PYTHONPATH", "").split(os.pathsep) if entry]
    foreign += user_folders
    removed = []
    for entry in list(path):
        if not entry or _same_or_under(entry, script_dir) or _same_or_under(entry, prefix):
            continue
        if any(_same_or_under(entry, folder) for folder in foreign):
            path.remove(entry)
            removed.append(entry)
    for key in list(environ):
        if key.upper() in PYTHON_VARIABLES:
            del environ[key]
    environ["PYTHONNOUSERSITE"] = "1"
    return removed


__all__ = ["PYTHON_FLAGS", "pip_environ", "use_own_packages"]

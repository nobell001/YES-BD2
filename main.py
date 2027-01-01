def _ascii_root(script_dir: str, prefix: str) -> str:
    """The folder to reach through an English-only link: the whole install
    (pyappify's <root>\\data\\apps\\<name>\\working, so Python and its packages
    too), else what the tool and its Python share, else the tool's folder."""
    import os

    parts = script_dir.split(os.sep)
    lowered = [part.lower() for part in parts]
    if len(parts) >= 4 and lowered[-1] == "working" and lowered[-3] == "apps" and lowered[-4] == "data":
        return os.sep.join(parts[:-4])
    try:
        common = os.path.commonpath([script_dir, prefix])
    except ValueError:
        common = ""
    if common and not common.isascii() and os.path.dirname(common) != common:
        return common
    return script_dir


def _link_for(target: str) -> str | None:
    """An English-only folder that leads to ``target`` (a junction; no Administrator needed)."""
    import _winapi
    import hashlib
    import os

    base = os.path.join(os.environ.get("ProgramData") or r"C:\ProgramData", "YES-BD2", "links")
    if not base.isascii():
        return None
    link = os.path.join(base, hashlib.sha1(target.lower().encode("utf-8")).hexdigest()[:10])
    try:
        if os.path.isdir(link) and os.path.samefile(link, target):
            return link
        if os.path.lexists(link):
            os.rmdir(link)  # an old link to somewhere else; removes only the link
        os.makedirs(base, exist_ok=True)
        _winapi.CreateJunction(target, link)
    except OSError:
        return None
    return link if os.path.samefile(link, target) else None


def use_ascii_paths() -> None:
    """安装文件夹有中文（例如 C:\\Users\\<中文用户名>\\AppData\\Local\\yes-bd2）时，经由英文路径的连结打开。

    ok-script 遇到非英文路径就不启动，OpenCV 也读不了这种路径的图片。中文
    Windows 给中文文件夹的短名仍是中文（4K 实测 10-09：中文路~1），所以在
    C:\\ProgramData\\YES-BD2\\links 建一个指向安装文件夹的连结，在导入任何
    src 模块之前把路径都换成经由它的路径（2026-10-09 检查）。路径本来就是
    英文时什么都不做。
    """
    import os
    import sys

    if sys.platform != "win32":
        return
    script = os.path.abspath(sys.argv[0])
    if script.isascii():
        return
    target = _ascii_root(os.path.dirname(script), os.path.abspath(sys.prefix))
    link = _link_for(target)
    if link is None:
        return  # ok-script then shows its own 「必须是英文路径」 message

    def mapped(path: str) -> str:
        if not path:
            return path
        full = os.path.abspath(path)
        if full.lower() == target.lower():
            return link
        if full.lower().startswith(target.lower() + os.sep):
            return link + full[len(target):]
        return path

    sys.argv[0] = mapped(script)
    # The Administrator copy and the tool in the 桌面分身 start from these.
    sys.executable = mapped(sys.executable)
    sys.path[:] = [mapped(entry) for entry in sys.path]
    try:
        os.chdir(mapped(os.getcwd()))
    except OSError:
        pass


def use_own_packages() -> None:
    """玩家自己装的 Python 套件不混进来：定时启动、桌面分身不经过启动器，
    PYTHONPATH 和玩家的套件文件夹都还在（2026-12-24 检查）。

    直接跑那个文件而不是 import：import src 就会先载入别的模块，那时第三方
    套件已经挑好了。
    """
    import os
    import runpy

    here = os.path.dirname(os.path.abspath(__file__))
    module = runpy.run_path(os.path.join(here, "src", "compat", "own_python.py"))
    module["use_own_packages"](here)


def _file_repair() -> dict:
    """src/compat/file_repair.py, run as a file: ``import src`` would load
    other modules first, and those may be the blank ones (YES-BD2 #210)."""
    import os
    import runpy

    here = os.path.dirname(os.path.abspath(__file__))
    return runpy.run_path(os.path.join(here, "src", "compat", "file_repair.py"))


def repair_blank_files() -> None:
    """更新后第一次打开：程序文件确实写进硬盘；上次没写完电脑就重开的先补好。"""
    import os

    try:
        _file_repair()["before_start"](os.path.dirname(os.path.abspath(__file__)))
    except Exception:
        pass


def _blank_files_words() -> str | None:
    """打开失败是因为文件变成空白：补好，回给玩家看的话。"""
    import os

    try:
        return _file_repair()["after_failure"](os.path.dirname(os.path.abspath(__file__)))
    except Exception:
        return None


def _uses_pyside(module) -> bool:
    """PySide6's question "does this module use PySide6?", answered from what
    the module already holds instead of reading its .py file."""
    import types

    try:
        values = list(vars(module).values())
    except TypeError:
        return False
    for value in values:
        if isinstance(value, types.ModuleType):
            name = value.__name__
        elif isinstance(value, type):
            name = value.__dict__.get("__module__", "")
        else:
            name = type(value).__module__
        if isinstance(name, str) and name.startswith(("PySide6", "shiboken6")):
            return True
    return False


def quiet_pyside_source_scan() -> bool:
    """打开工具时不让 PySide6 把每个模块的 .py 原始码整份读一遍（Leo 2026-12-04
    「腳本啟動速度可以再優化嗎」）。

    PySide6 6.9 装了一个 import 钩子：每 import 一个模块，就用
    inspect.getsource() 把那个模块的 .py 整份读出来，只为了找有没有 "PySide6"
    这个字（shibokensupport/feature.py 的 _mod_uses_pyside）。明明有 .pyc，打开
    工具还是多读约 190 个 .py；2K 实测这一步平常 0.2–0.75 秒，更新后第一次开
    每个 .py 还要被 Windows Defender 扫一次（约 1–1.5 秒）。

    答案只用在 ``from __feature__ import snake_case`` 这类写法，工具和 ok、
    qfluentwidgets 都没用，所以改成看模块里已经有的东西判断，不再读文件。
    失败就什么都不改。
    """
    try:
        import PySide6  # noqa: F401  (sets up shibokensupport)
        import shibokensupport.feature as feature
    except Exception:
        return False
    if getattr(feature._mod_uses_pyside, "_ok_bd2_quiet", False):
        return True
    _uses_pyside._ok_bd2_quiet = True
    feature._mod_uses_pyside = _uses_pyside
    return True


STARTUP_ERROR_LOG = "startup-error.log"


def _nobody_there() -> bool:
    """别的程序无人值守地开工具（-t N -e）：没有人会按掉提示。"""
    import sys

    unattended = sys.modules.get("src.utils.unattended")
    return bool(unattended is not None and unattended.active())


def _show_startup_error(path: str | None, words: str | None = None) -> None:
    """One Windows message box; nothing on other systems or on the 桌面分身."""
    import sys

    if sys.platform != "win32" or _nobody_there():
        return
    try:
        from src.utils.clone_desktop import in_clone

        if in_clone():
            return  # nobody would answer it there
    except Exception:
        pass
    if words:
        text = words
    elif path:
        text = f"YES-BD2 没能打开。原因记在这个文件里，回报问题时请附上：\n{path}"
    else:
        text = "YES-BD2 没能打开，原因也没能写进记录（硬盘满了或文件夹被锁住？）。"
    try:
        import ctypes

        # MB_ICONERROR | MB_SETFOREGROUND
        ctypes.windll.user32.MessageBoxW(None, text, "YES-BD2", 0x10 | 0x10000)
    except Exception:
        pass


def report_startup_error() -> str | None:
    """打开到一半出错：把错误写进 logs/startup-error.log 再跳提示；返回文件路径。

    pythonw 没有控制台，ok-script 要到 ok.OK() 里才开始写日志文件，在那之前的
    错误哪里都看不到，玩家只看到工具没出来（2026-10-09 检查）。
    """
    import datetime
    import os
    import sys
    import tempfile
    import traceback

    try:
        where = f"{sys.executable} {sys.argv} cwd={os.getcwd()}"
    except OSError:
        where = f"{sys.executable} {sys.argv}"
    text = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n{where}\n\n{traceback.format_exc()}"
    path = None
    for candidate in (
        os.path.join("logs", STARTUP_ERROR_LOG),
        os.path.join(tempfile.gettempdir(), f"YES-BD2-{STARTUP_ERROR_LOG}"),
    ):
        try:
            candidate = os.path.abspath(candidate)
            os.makedirs(os.path.dirname(candidate), exist_ok=True)
            with open(candidate, "w", encoding="utf-8") as file:
                file.write(text)
        except OSError:
            continue
        path = candidate
        break
    _show_startup_error(path, _blank_files_words())
    return path


if __name__ == "__main__":
    # 打开失败（更新只装了一半、文件被锁住……）时留下记录和提示，不再什么都
    # 没出现（2026-10-09 检查）。窗口出来以后的错误由 ok-script 自己记。
    _opening = True
    _unattended = None
    try:
        use_ascii_paths()

        use_own_packages()
        repair_blank_files()
        quiet_pyside_source_scan()

        # 以管理员身份启动：Windows 确认一次，取代 ok-script 的「需要管理员权限」
        # 对话框（Leo, 2026-10-03）。桌面分身里不问。
        from src.compat.elevate import needs_admin, relaunch_as_admin, take_clone_flag
        from src.utils import unattended as _unattended

        # 桌面分身的视窗打开工具时带着「在分身里」的标记（YES-BD2 #110），先拿掉。
        take_clone_flag()

        import sys

        # 别的程序无人值守地开工具（ok-manager、AUTO-MAS 的 -t N -e）：先拿掉，
        # 由工具自己跑到真正结束，再用退出码说结果（ok-manager issue #162）。
        # 没有人会按 Windows 的管理员确认，所以那时不问，直接说原因。
        if _unattended.take_flags(sys.argv) and needs_admin():
            raise SystemExit(_unattended.report(_unattended.NEEDS_PERSON, _unattended.NOT_ADMIN))
        if relaunch_as_admin():
            raise SystemExit(0)

        # 已经开着时把开着的那个叫到前面，自己退出。ok-script 自己的检查等 5 秒
        # 就强制关掉开着的那个，跑到一半的日常也一样（2026-10-09 检查）。
        # 工作列按钮用 YES-BD2 自己的身分和图示，不是 pythonw 的白纸（Leo 4K
        # 2026-10-14）。必须在任何视窗出来之前。
        from src.compat.taskbar_icon import set_process_app_id

        set_process_app_id()

        from src.compat import single_instance
        from src.utils import scheduled_start

        # 定时启动 opens the tool with this flag (Leo 2026-10-22).  Taken off
        # here, after the Administrator copy got it, so a language change or
        # the 桌面分身 does not start a run again.
        scheduled_start.launched_by_schedule = scheduled_start.take_flag(sys.argv)
        if scheduled_start.launched_by_schedule:
            scheduled_start.opened_at = scheduled_start.local_now()
        from src.utils import scheduled_update

        # 定时启动's one-time look after handing the update to the launcher.
        scheduled_retry = scheduled_update.take_retry_flag(sys.argv)

        if not single_instance.acquire():
            if _unattended.active():
                raise SystemExit(
                    _unattended.report(_unattended.ALREADY_OPEN, _unattended.OPEN_ALREADY)
                )
            # From 定时启动: the open tool starts the run itself, no message.
            if not (scheduled_start.launched_by_schedule or scheduled_retry):
                single_instance.show_existing()
            raise SystemExit(0)

        # 不是从启动器打开时（桌面分身等）补上启动器的版本资讯，「检查更新」
        # 才问得到新版（YES-BD2 issue #2）。必须在任何 import pyappify 之前。
        import os
        import sys

        from src.compat.launcher_env import drop_stale_launcher_pid, restore_launcher_env

        # Read before the line below fills in the launcher's variables.
        _by_launcher = scheduled_update.opened_by_launcher()
        restore_launcher_env(os.path.dirname(os.path.abspath(sys.argv[0])))
        # 主视窗出来时 ok-script 会关掉 PYAPPIFY_PID 那个程序：不是启动器就不留
        # （换语言重开时那个编号可能已经是游戏或别的程序，2026-10-09 检查）。
        drop_stale_launcher_pid(os.path.dirname(os.path.abspath(sys.argv[0])))

        # 定时启动 updates first (Leo 2026-10-22 「排程也先更新」): with a newer
        # release the launcher updates and opens the tool again, and this copy
        # exits.  The copy the launcher opens finds the pending mark.
        _script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        if scheduled_retry:
            if not scheduled_update.on_retry(_script_dir):
                raise SystemExit(0)
            scheduled_start.launched_by_schedule = True
        elif scheduled_start.launched_by_schedule:
            if scheduled_update.hand_to_launcher(_script_dir):
                raise SystemExit(0)
        elif scheduled_update.take_pending():
            scheduled_start.launched_by_schedule = True
        elif not _unattended.active() and scheduled_update.update_on_open(
            _script_dir, _by_launcher
        ):
            # 首页「打开工具时自动开始」 also updates first (player report
            # 2026-10-25); the launcher opens the new version, which runs.
            raise SystemExit(0)

        # 更新内容每个版本只跳一次，不是每次打开都跳到「关于」（Leo, 2026-10-09）。
        from src.compat.launcher_env import show_update_notice_once

        # Nobody there (定时启动, 无人值守): the next open shows them.
        if not (scheduled_start.launched_by_schedule or _unattended.active()):
            show_update_notice_once(os.path.dirname(os.path.abspath(sys.argv[0])))

        # 旧启动器一打开工具就在背景换成新版，关掉工具也会换完，玩家不用重装
        # （Leo, 2026-10-09）。
        from src.compat.launcher_self_update import start_launcher_swap

        start_launcher_swap(os.path.dirname(os.path.abspath(sys.argv[0])))

        # 原生崩溃（如 0xc0000005）不经过 Python 异常，必须在导入 ok 之前
        # 启用 faulthandler，把出错那条线程的栈写入 logs/crash-*.log 供事后定位。
        # 只写出错的线程：Windows 上，被系统接住、本来没事的异常也会触发它；
        # 那时别的线程还在跑，去读它们的栈会读到不能用的内存，工具就这样被
        # 自己的崩溃记录弄关了（YES-BD2 #183，2026-12-25，当在 python312.dll
        # 的 _Py_DumpTracebackThreads 里）。
        import datetime
        import faulthandler
        from pathlib import Path

        Path("logs").mkdir(exist_ok=True)
        _crash_path = Path("logs") / f"crash-{datetime.datetime.now():%Y%m%d-%H%M%S}.log"
        with open(_crash_path, "a", encoding="utf-8") as _crash_log:
            faulthandler.enable(file=_crash_log, all_threads=False)

            # Qt 自己说的致命原因（qFatal）也写进这个 crash log，不再只看到
            # 「Aborted」（YES-BD2 #128, 2026-12-15）。
            from src.compat.qt_messages import install as install_qt_messages

            install_qt_messages(_crash_log)

            # 旧的空崩溃日志、过长的依赖日志、一周前的失败截图（Leo, 2026-10-05：
            # 别在玩家电脑里留太多文件）。
            from src.utils.disk_cleanup import clean_up

            clean_up(current_crash_log=_crash_path)

            # 角色名单：GitHub 上每天自动补的新角色、新服装，开工具时带过来，
            # 不动程序本身（Leo, 2026-10-07）。没网、没 git 就照旧。
            from src.tasks.fiend_hunt.character_files import refresh_in_background

            refresh_in_background()

            # 「登记在文件缺」的损坏安装 pip 永远按 already satisfied 跳过
            # （BUG-20260905-07），进框架 import 前先校验核心依赖，缺失时强制重装。
            from src.compat.dependency_guard import ensure_core_dependencies

            ensure_core_dependencies()

            import ok

            # 设置文件写到一半断电也不会让工具从此打不开（2026-10-09 检查）。
            from src.compat.safe_json import install_safe_json

            install_safe_json()

            from src.config import config

            ok_instance = ok.OK(config)

            # 启动器写的「yes-bd2」捷径直接开工具、跳过更新：改成开启动器
            # （YES-BD2 issue #2，Leo 2026-10-09）。
            from src.compat.launcher_shortcut import install_launcher_shortcut_fix

            install_launcher_shortcut_fix(os.path.dirname(os.path.abspath(sys.argv[0])))

            # 关启动器前先拿掉它右下角的图示：强制结束会留下「殘影」，开几次
            # 就一排 YES-BD2（Leo 2026-12-07）。
            from src.compat.launcher_tray import install as install_launcher_tray_fix

            install_launcher_tray_fix(script_dir=os.path.dirname(os.path.abspath(sys.argv[0])))
            _opening = False
            ok_instance.start()
    except SystemExit as _exit:
        if _unattended is not None and _unattended.active():
            raise SystemExit(_unattended.exit_code(_exit.code)) from None
        raise
    except Exception:
        if _opening:
            report_startup_error()
        if _unattended is not None and _unattended.active():
            _unattended.report(_unattended.FAILED, _unattended.START_FAILED)
        raise

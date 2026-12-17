from __future__ import annotations

import importlib
import ntpath
from functools import wraps

from src.game_path import get_launch_game_id, get_launcher_exe_names

_PATCH_MARKER = "_ok_bd2_starter_uri_enabled"


def starter_launch_uri() -> str:
    """The URI used by the official Brown Dust 2 desktop shortcut for the installed build."""
    return f"browndust2:games/{get_launch_game_id()}?usn=0"


def _is_starter(game_cmd: object) -> bool:
    command_path = str(game_cmd or "").strip().strip('"')
    launcher_names = {name.casefold() for name in get_launcher_exe_names()}
    return ntpath.basename(command_path).casefold() in launcher_names


def starter_launch_arguments(game_cmd: object, arguments: str | None = None) -> str | None:
    """Add the URI used by the official Brown Dust 2 desktop shortcut."""
    if not _is_starter(game_cmd):
        return arguments

    launch_uri = f'"{starter_launch_uri()}"'
    return f"{launch_uri} {arguments}" if arguments else launch_uri


def enable_starter_launch_uri() -> None:
    """Teach ok-script to pass the required URI to the Neowiz Starter."""
    start_controller = importlib.import_module("ok.core.start_controller")
    current_execute = start_controller.execute
    if getattr(current_execute, _PATCH_MARKER, False):
        return

    start_controller.execute = wrap_starter_execute(current_execute)


def wrap_starter_execute(current_execute, as_user=None):
    """Wrap ok-script's execute function without changing non-Starter launches.

    On the player's own desktop the Starter is opened as the signed-in user,
    the way the desktop icon does (src/compat/starter_as_user.py); the old
    start at the tool's level is the fallback.
    """

    @wraps(current_execute)
    def execute_with_starter_uri(game_cmd, arguments=None, start_method="start"):
        starter_arguments = starter_launch_arguments(game_cmd, arguments)
        if _is_starter(game_cmd):
            from src.compat import starter_as_user

            opener = as_user or starter_as_user
            if opener.wanted():
                path = str(game_cmd).strip().strip('"')
                if opener.open_as_desktop_user(path, starter_arguments, ntpath.dirname(path)):
                    return True
        return current_execute(
            game_cmd,
            arguments=starter_arguments,
            start_method=start_method,
        )

    setattr(execute_with_starter_uri, _PATCH_MARKER, True)
    return execute_with_starter_uri

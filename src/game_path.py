from __future__ import annotations

import json
import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from src.compat.safe_json import write_text_atomic

DEFAULT_GAME_EXE = "BrownDust II.exe"
DEFAULT_INSTALL_DIR = Path(r"D:\Neowiz\Browndust2\Browndust2_10000001")
DEFAULT_LAUNCHER_EXE = "Browndust2Starter.exe"
DEFAULT_LAUNCH_GAME_ID = "10000001"
# The Starter's install folders: 原版 and 独立客户端 (the Starter spells the second
# one BrownDust2_10000002; Windows paths ignore the case).
DEFAULT_INSTALL_FOLDERS = ("Browndust2_10000001", "BrownDust2_10000002")
ENV_GAME_EXE = "OK_BD2_GAME_EXE"
ENV_GAME_PATH = "OK_BD2_GAME_PATH"
ENV_INSTALL_DIR = "OK_BD2_INSTALL_DIR"
ENV_LAUNCHER_EXE = "OK_BD2_LAUNCHER_EXE"
ENV_LAUNCHER_PATH = "OK_BD2_LAUNCHER_PATH"
ENV_LAUNCHER_INSTALL_DIR = "OK_BD2_LAUNCHER_INSTALL_DIR"
ENV_LAUNCH_GAME_ID = "OK_BD2_LAUNCH_GAME_ID"

NEOWIZ_STARTER_KEY = r"Software\Neowiz\Browndust2Starter"

# Two clients under one Starter (2026-12-03, live on Leo's 4K PC): 10000001
# 「棕色塵埃2 (GPG)」 is the original build, 10000002 「棕色塵埃2」 the
# standalone PC client with the uncensored art (独立客户端).  Same exe name, same
# window title and class; only the install folder and the Starter id differ.
# A 国服 build installed alone was registered as 10000002 too (2026-08-29).
GAME_VERSION_LABELS = {"10000001": "原版", "10000002": "独立客户端"}
# The player's choice of which one to open, shared with the tool in 桌面分身.
GAME_VERSION_FILE = Path(__file__).resolve().parents[1] / "configs" / "game_version.json"
GAME_VERSION_KEY = "game_id"
# Folders the player picked on the 选版本 card, by Starter id (Leo 2026-12-03
# 「也要讓用戶可以選擇遊戲位置」).
GAME_VERSION_PATHS_KEY = "paths"
GAME_VERSION_IDS = ("10000001", "10000002")
# 「點我下載安裝檔」 on the 独立客户端 card opens the Starter installer bundled with
# the tool (Leo 2026-12-03 「先把那個4mb安裝檔內置進去 而不是跳到官網」:
# BD2StarterSetup.exe, 4,195,880 bytes, signed by NeoWiz Corporation, sha256
# 8a0ac9af…1ddb); the official site only when that file is missing or will
# not open.
LIBERATED_INSTALLER = Path(__file__).resolve().parents[1] / "assets" / "installers" / "BD2StarterSetup.exe"
LIBERATED_DOWNLOAD_URL = "https://www.browndust2.com/"

REGISTRY_MATCH_TOKENS = ("browndust", "brown dust", "neowiz")
REGISTRY_VALUE_NAMES = (
    "DisplayIcon",
    "InstallLocation",
    "InstallSource",
    "UninstallString",
    "QuietUninstallString",
)


def get_game_exe_names(env: dict[str, str] | None = None) -> list[str]:
    value = _env(env, ENV_GAME_EXE, DEFAULT_GAME_EXE)
    names = [_clean_path_part(part) for part in value.split(",")]
    names = [name for name in names if name]
    return names or [DEFAULT_GAME_EXE]


def get_game_exe_config_value(env: dict[str, str] | None = None) -> str | list[str]:
    names = get_game_exe_names(env)
    return names[0] if len(names) == 1 else names


def get_launcher_exe_names(env: dict[str, str] | None = None) -> list[str]:
    value = _env(env, ENV_LAUNCHER_EXE, DEFAULT_LAUNCHER_EXE)
    names = [_clean_path_part(part) for part in value.split(",")]
    names = [name for name in names if name]
    return names or [DEFAULT_LAUNCHER_EXE]


def get_launcher_exe_config_value(env: dict[str, str] | None = None) -> str | list[str]:
    names = get_launcher_exe_names(env)
    return names[0] if len(names) == 1 else names


def get_configured_install_dir(env: dict[str, str] | None = None) -> str:
    return _env(env, ENV_INSTALL_DIR, str(DEFAULT_INSTALL_DIR))


def get_configured_game_path(env: dict[str, str] | None = None) -> str:
    configured = _env(env, ENV_GAME_PATH, "")
    if configured:
        return configured
    return str(Path(get_configured_install_dir(env)) / get_game_exe_names(env)[0])


def get_configured_launcher_install_dir(env: dict[str, str] | None = None) -> str:
    program_data = _env(env, "PROGRAMDATA", r"C:\ProgramData")
    default_dir = Path(program_data) / "Neowiz" / "Browndust2Starter"
    return _env(env, ENV_LAUNCHER_INSTALL_DIR, str(default_dir))


def get_configured_launcher_path(env: dict[str, str] | None = None) -> str:
    configured = _env(env, ENV_LAUNCHER_PATH, "")
    if configured:
        return configured
    return str(
        Path(get_configured_launcher_install_dir(env)) / get_launcher_exe_names(env)[0]
    )


@dataclass(frozen=True)
class GameInstall:
    """One copy of the game the Starter knows about."""

    game_id: str
    path: str
    title: str = ""

    @property
    def label(self) -> str:
        return GAME_VERSION_LABELS.get(self.game_id) or self.title or self.game_id


def installed_games() -> list[GameInstall]:
    """The copies registered with the Starter whose folder is still there,
    then the folders the player picked for copies the Starter does not list."""
    titles = _neowiz_registered_titles()
    installs = []
    for game_id, install_path, _execute in _neowiz_registered_games():
        try:
            present = Path(install_path).is_dir()
        except OSError:
            present = False
        if present:
            installs.append(GameInstall(game_id, install_path, titles.get(game_id, "")))
    listed = {install.game_id for install in installs}
    for game_id, folder in saved_game_paths().items():
        folder = game_folder(folder)
        if folder and game_id not in listed:
            installs.append(GameInstall(game_id, folder))
    return sorted(installs, key=lambda install: install.game_id)


@dataclass(frozen=True)
class VersionChoice:
    """One side of the 选版本 card: where that copy is, and how it was found."""

    game_id: str
    path: str  # the game folder, "" when not found
    source: str = ""  # "picked" (the player chose it), "found", or ""

    @property
    def label(self) -> str:
        return GAME_VERSION_LABELS.get(self.game_id, self.game_id)


def game_folder(path: str | os.PathLike[str] | None) -> str:
    """The game folder for a picked folder or exe ("" when no game is there)."""
    text = _clean_path_part(path)
    if not text:
        return ""
    candidate = Path(text)
    try:
        if candidate.is_file() and candidate.name.lower().endswith(".exe"):
            candidate = candidate.parent
        if (candidate / DEFAULT_GAME_EXE).is_file():
            return str(candidate)
    except OSError:
        return ""
    return ""


def version_choices(settings_file: Path | None = None) -> list[VersionChoice]:
    """原版 then 独立客户端: the picked folder, else the Starter's, else a usual place."""
    picked = saved_game_paths(settings_file)
    registered = {game_id: path for game_id, path, _execute in _neowiz_registered_games()}
    choices = []
    for index, game_id in enumerate(GAME_VERSION_IDS):
        folder = game_folder(picked.get(game_id, ""))
        if folder:
            choices.append(VersionChoice(game_id, folder, "picked"))
            continue
        folder = game_folder(registered.get(game_id, ""))
        if not folder:
            usual = [drive / "Neowiz" / "Browndust2" / DEFAULT_INSTALL_FOLDERS[index] for drive in _windows_drive_roots()]
            folder = next((found for found in map(game_folder, usual) if found), "")
        choices.append(VersionChoice(game_id, folder, "found" if folder else ""))
    return choices


def running_game_label() -> str:
    """原版 / 独立客户端 for the game open now, from its folder ("" if unknown).

    Both copies run as BrownDust II.exe with the window 「BrownDust II」, so
    only the process path tells them apart (Leo's 4K PC, 2026-12-03).
    """
    running = find_running_game_path()
    if not running:
        return ""
    folder = str(Path(running).parent).casefold()
    for install in installed_games():
        if str(Path(install.path)).casefold() == folder:
            return install.label
    return ""


def _saved_versions(settings_file: Path | None = None) -> dict:
    try:
        saved = json.loads((settings_file or GAME_VERSION_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _save_versions(saved: dict, settings_file: Path | None = None) -> None:
    target = settings_file or GAME_VERSION_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(target, json.dumps(saved, ensure_ascii=False))


def chosen_game_id(settings_file: Path | None = None) -> str:
    """The version the player picked (empty: never picked)."""
    return str(_saved_versions(settings_file).get(GAME_VERSION_KEY, "") or "").strip()


def set_chosen_game_id(game_id: str, settings_file: Path | None = None) -> None:
    saved = _saved_versions(settings_file)
    saved[GAME_VERSION_KEY] = str(game_id)
    _save_versions(saved, settings_file)


def saved_game_paths(settings_file: Path | None = None) -> dict[str, str]:
    paths = _saved_versions(settings_file).get(GAME_VERSION_PATHS_KEY, {})
    if not isinstance(paths, dict):
        return {}
    return {str(key): str(value) for key, value in paths.items() if value}


def set_game_path(game_id: str, folder: str, settings_file: Path | None = None) -> None:
    saved = _saved_versions(settings_file)
    paths = saved.get(GAME_VERSION_PATHS_KEY)
    paths = dict(paths) if isinstance(paths, dict) else {}
    paths[str(game_id)] = str(folder)
    saved[GAME_VERSION_PATHS_KEY] = paths
    _save_versions(saved, settings_file)


def get_launch_game_id(env: dict[str, str] | None = None) -> str:
    """Return the game id the Starter has registered for this user.

    The Starter keys each install under HKCU by a numeric service id. The id is
    opaque to ok-bd2; launching an unregistered game id makes the Starter show
    its install wizard.  With two copies installed (原版 and 独立客户端, 2026-12-03)
    the one the player picked in 设置 is opened.
    """
    override = _env(env, ENV_LAUNCH_GAME_ID, "")
    if override:
        return override

    games = _neowiz_registered_games()
    chosen = chosen_game_id()
    if chosen:
        for game_id, install_path, _execute in games:
            if game_id == chosen and _is_dir(install_path):
                return game_id
        if game_folder(saved_game_paths().get(chosen, "")):
            # Picked on the card in a folder the Starter does not list.
            return chosen
    if not games:
        return DEFAULT_LAUNCH_GAME_ID
    for game_id, install_path, _execute in games:
        if _is_dir(install_path):
            return game_id
    return games[0][0]


def _is_dir(path: str) -> bool:
    try:
        return Path(path).is_dir()
    except OSError:
        return False


def _neowiz_registered_titles() -> dict[str, str]:
    """Starter id -> the name the Starter shows (「棕色塵埃2 (GPG)」)."""
    if os.name != "nt":
        return {}
    try:
        import winreg
    except Exception:
        return {}
    titles: dict[str, str] = {}
    for game_id, _path, _execute in _neowiz_registered_games():
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, NEOWIZ_STARTER_KEY + "\\" + game_id
            ) as game_key:
                titles[game_id] = str(winreg.QueryValueEx(game_key, "title")[0] or "").strip()
        except OSError:
            continue
    return titles


def _neowiz_registered_games() -> list[tuple[str, str, str]]:
    """Return (game_id, install_path, exe_name) sorted by id from HKCU registration."""
    if os.name != "nt":
        return []

    try:
        import winreg
    except Exception:
        return []

    try:
        root_key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, NEOWIZ_STARTER_KEY)
    except OSError:
        return []

    games: list[tuple[str, str, str]] = []
    with root_key:
        index = 0
        while True:
            try:
                subkey_name = winreg.EnumKey(root_key, index)
            except OSError:
                break
            index += 1
            if not subkey_name.isdigit():
                continue
            try:
                with winreg.OpenKey(root_key, subkey_name) as game_key:
                    install_path = str(winreg.QueryValueEx(game_key, "path")[0]).strip()
                    execute = str(winreg.QueryValueEx(game_key, "execute")[0] or "").strip()
            except OSError:
                continue
            if install_path:
                games.append((subkey_name, install_path, execute or DEFAULT_GAME_EXE))
    return sorted(games)


def find_running_game_path(env: dict[str, str] | None = None) -> str:
    return _find_running_executable_path(get_game_exe_names(env))


def find_running_launcher_path(env: dict[str, str] | None = None) -> str:
    return _find_running_executable_path(get_launcher_exe_names(env))


def _find_running_executable_path(exe_names: Iterable[str]) -> str:
    allowed_names = {name.lower() for name in exe_names}
    try:
        import psutil
    except Exception:
        return ""

    for proc in psutil.process_iter(["name", "exe"]):
        try:
            name = (proc.info.get("name") or "").lower()
            exe_path = proc.info.get("exe") or ""
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            continue

        if name not in allowed_names and Path(exe_path).name.lower() not in allowed_names:
            continue
        path = Path(exe_path)
        if path.is_file():
            return str(path)
    return ""


def resolve_game_exe_path(
    running_path: str | os.PathLike[str] | None = None,
    env: dict[str, str] | None = None,
) -> str:
    """Resolve the game executable for diagnostics and optional direct-launch use."""
    exe_names = get_game_exe_names(env)
    explicit_game_path = _env(env, ENV_GAME_PATH, "")
    if explicit_game_path:
        env_game_path = _existing_game_path([explicit_game_path], exe_names)
        if env_game_path:
            return env_game_path

    running_game_path = find_running_game_path(env)
    if running_game_path:
        return running_game_path

    candidates: list[Path] = []
    if running_path:
        candidates.extend(_candidate_paths_from_source(running_path, exe_names))

    candidates.extend(_registered_game_candidates(exe_names))
    candidates.append(Path(get_configured_game_path(env)))
    candidates.extend(_common_install_candidates(env, exe_names))
    candidates.extend(_registry_candidate_paths(exe_names))

    return _existing_game_path(candidates, exe_names)


def resolve_launcher_exe_path(
    running_path: str | os.PathLike[str] | None = None,
    env: dict[str, str] | None = None,
) -> str:
    launcher_names = get_launcher_exe_names(env)
    explicit_launcher_path = _env(env, ENV_LAUNCHER_PATH, "")
    if explicit_launcher_path:
        launcher_path = _existing_game_path([explicit_launcher_path], launcher_names)
        if launcher_path:
            return launcher_path

    running_launcher_path = find_running_launcher_path(env)
    if running_launcher_path:
        return running_launcher_path

    candidates: list[Path] = []
    if running_path:
        candidates.extend(_candidate_paths_from_source(running_path, launcher_names))

    candidates.append(Path(get_configured_launcher_path(env)))
    candidates.extend(_registry_candidate_paths(launcher_names))
    return _existing_game_path(candidates, launcher_names)


def calculate_pc_exe_path(running_path: str | os.PathLike[str] | None) -> str:
    """Return the Starter executable that ok-script should launch."""
    return resolve_launcher_exe_path(running_path)


def seed_device_manager_game_path(device_manager, env: dict[str, str] | None = None) -> str:
    """Seed a direct game path for diagnostics; normal startup seeds the Starter."""
    path = resolve_game_exe_path(env=env)
    if path and getattr(device_manager, "config", None) is not None:
        if device_manager.config.get("pc_full_path") != path:
            device_manager.config["pc_full_path"] = path
    return path


def seed_device_manager_launch_path(device_manager, env: dict[str, str] | None = None) -> str:
    path = resolve_launcher_exe_path(env=env)
    if path and getattr(device_manager, "config", None) is not None:
        if device_manager.config.get("pc_full_path") != path:
            device_manager.config["pc_full_path"] = path
    return path


def _env(env: dict[str, str] | None, key: str, default: str) -> str:
    return (env if env is not None else os.environ).get(key, default).strip()


def _clean_path_part(value: object) -> str:
    text = str(value or "").strip().strip("\"'")
    if text.lower().endswith(".exe,0"):
        text = text[:-2]
    return text.strip()


def _existing_game_path(candidates: Iterable[Path | str], exe_names: Iterable[str]) -> str:
    allowed_names = {name.lower() for name in exe_names}
    seen: set[str] = set()
    for candidate in candidates:
        path = Path(candidate).expanduser()
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        if path.name.lower() not in allowed_names:
            continue
        try:
            if path.is_file():
                return str(path)
        except OSError:
            # Same drive trouble as _windows_drive_roots (WinError 87).
            continue
    return ""


def _candidate_paths_from_source(
    source: str | os.PathLike[str],
    exe_names: Iterable[str],
) -> list[Path]:
    path = Path(_clean_path_part(source)).expanduser()
    candidates: list[Path] = []
    if path.suffix.lower() == ".exe":
        candidates.append(path)
        roots = [path.parent, *list(path.parents)[:5]]
    else:
        roots = [path, *list(path.parents)[:5]]

    for root in roots:
        candidates.extend(_candidate_paths_from_root(root, exe_names))
    return candidates


def _candidate_paths_from_root(root: Path, exe_names: Iterable[str]) -> list[Path]:
    candidates: list[Path] = []
    for name in exe_names:
        candidates.append(root / name)
        for folder in DEFAULT_INSTALL_FOLDERS:
            candidates.append(root / folder / name)
    return candidates


def _registered_game_candidates(exe_names: Iterable[str]) -> list[Path]:
    candidates: list[Path] = []
    for _game_id, install_path, execute in _neowiz_registered_games():
        root = Path(install_path)
        candidates.append(root / execute)
        candidates.extend(_candidate_paths_from_root(root, exe_names))
    return candidates


def _common_install_candidates(
    env: dict[str, str] | None,
    exe_names: Iterable[str],
) -> list[Path]:
    roots = [
        Path(get_configured_install_dir(env)),
        DEFAULT_INSTALL_DIR,
    ]

    for drive in _windows_drive_roots():
        for folder in DEFAULT_INSTALL_FOLDERS:
            roots.append(drive / "Neowiz" / "Browndust2" / folder)

    candidates: list[Path] = []
    for root in roots:
        candidates.extend(_candidate_paths_from_root(root, exe_names))
    return candidates


def _windows_drive_roots() -> list[Path]:
    roots: list[Path] = []
    if os.name != "nt":
        return roots

    for letter in "CDEFG":
        drive = Path(f"{letter}:\\")
        # A locked, unformatted or virtual drive can answer a plain look
        # with WinError 87 (参数错误), which Path.exists() does not swallow:
        # a player's start failed on 'F:\\' (2026-10-17).  Skip that drive.
        try:
            if drive.exists():
                roots.append(drive)
        except OSError:
            continue
    return roots


def _registry_candidate_paths(exe_names: Iterable[str]) -> list[Path]:
    candidates: list[Path] = []
    for raw_value in _registry_install_values():
        extracted = _extract_registry_path(raw_value)
        if extracted:
            candidates.extend(_candidate_paths_from_source(extracted, exe_names))
    return candidates


def _registry_install_values() -> Iterable[str]:
    if os.name != "nt":
        return []

    try:
        import winreg
    except Exception:
        return []

    hives = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
    subkeys = (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",)
    views = (0, winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY)

    values: list[str] = []
    for hive in hives:
        for subkey in subkeys:
            for view in views:
                try:
                    with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | view) as root_key:
                        count = winreg.QueryInfoKey(root_key)[0]
                        for index in range(count):
                            try:
                                app_key_name = winreg.EnumKey(root_key, index)
                                app_values = _read_registry_app_values(
                                    winreg,
                                    root_key,
                                    app_key_name,
                                )
                            except (OSError, ValueError):
                                # 注册表键名是计长字符串，可能内嵌 \x00，
                                # OpenKey 对此类名称抛 ValueError。
                                continue

                            searchable = " ".join(app_values.values()).lower()
                            if not any(token in searchable for token in REGISTRY_MATCH_TOKENS):
                                continue
                            values.extend(app_values.get(name, "") for name in REGISTRY_VALUE_NAMES)
                except OSError:
                    continue
    return [value for value in values if value]


def _read_registry_app_values(winreg, root_key, app_key_name: str) -> dict[str, str]:
    with winreg.OpenKey(root_key, app_key_name) as app_key:
        values: dict[str, str] = {}
        for value_name in ("DisplayName", *REGISTRY_VALUE_NAMES):
            try:
                value, _ = winreg.QueryValueEx(app_key, value_name)
            except OSError:
                continue
            values[value_name] = str(value)
        return values


def _extract_registry_path(value: str) -> str:
    text = _clean_path_part(value)
    if not text:
        return ""

    if text.startswith('"'):
        end = text.find('"', 1)
        if end > 1:
            return text[1:end]

    lower_text = text.lower()
    exe_index = lower_text.find(".exe")
    if exe_index >= 0:
        return text[: exe_index + 4].strip()
    return text

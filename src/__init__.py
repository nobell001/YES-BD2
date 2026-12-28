import os

# Unit tests never touch the real PC (keys, game window, registry, shutdown …);
# does nothing in the tool players run.  See src/compat/real_pc_guard.py.
from src.compat import real_pc_guard as _real_pc_guard

_real_pc_guard.install()

from src.game_path import (  # noqa: E402
    get_game_exe_config_value,
    get_launcher_exe_config_value,
)


def _ensure_system32_in_path() -> None:
    system32 = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "System32")
    path_value = os.environ.get("PATH", "")
    entries = [entry for entry in path_value.split(os.pathsep) if entry]
    norm_system32 = os.path.normcase(os.path.normpath(system32))
    has_system32 = any(
        os.path.normcase(os.path.normpath(entry)) == norm_system32 for entry in entries
    )
    if os.path.isdir(system32) and not has_system32:
        os.environ["PATH"] = path_value + (os.pathsep if path_value else "") + system32


_ensure_system32_in_path()

# Before any OCR model is built: OpenVINO's AMX kernels crash some Xeon PCs.
from src.compat.ocr_cpu_isa import install_no_amx_cap  # noqa: E402

install_no_amx_cap()

# Also before any model is built: one OpenVINO file crashes Windows for ARM.
from src.compat.ocr_arm_pc import install_arm_pc  # noqa: E402

install_arm_pc()

from src.compat.ocr_models import install_v6_recognizer  # noqa: E402

install_v6_recognizer()

# Before the first ``import openvino``: it reports every import to Google.
from src.compat.ocr_telemetry import install_no_telemetry  # noqa: E402

install_no_telemetry()

from src.compat import ocr_speed as _ocr_speed  # noqa: E402

_ocr_speed.install()

from src.compat import ocr_close as _ocr_close  # noqa: E402

_ocr_close.install()

GAME_NAME = "BD2"
GAME_EXE = get_game_exe_config_value()
LAUNCHER_EXE = get_launcher_exe_config_value()
HWND_CLASS = os.environ.get("OK_BD2_HWND_CLASS", "UnityWndClass")

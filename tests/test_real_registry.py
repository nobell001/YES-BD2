"""桌面分身 startup pause from inside a packaged app (Leo 4K 2026-12-18).

The Claude desktop app is an MSIX package: a program it starts writes
HKEY_CURRENT_USER into a private copy that Windows never reads, and reads
that copy back.  The pause of Steam's autostart opened from there never
reached Windows, so Steam started in the clone and Leo's Steam logged off.
Inside a package the pause now goes through WMI (StdRegProv), which works
on the real registry.
"""

import sys
import types
import unittest
from unittest import mock

from src.utils import clone_desktop, real_registry


class _Prop:
    def __init__(self, value=None):
        self.Value = value


class _Props:
    def __init__(self, values):
        self.values = values

    def Item(self, name):  # noqa: N802
        return self.values.setdefault(name, _Prop())


class _Obj:
    def __init__(self, values=None):
        self.Properties_ = _Props({k: _Prop(v) for k, v in (values or {}).items()})


class _FakeStdRegProv:
    """StdRegProv over an in-memory registry {(root, path): {name: (type, value)}}."""

    def __init__(self, store):
        self.store = store
        self.calls = []

    def Methods_(self, name):  # noqa: N802
        params = _Obj()
        return types.SimpleNamespace(
            InParameters=types.SimpleNamespace(SpawnInstance_=lambda: params)
        )

    def ExecMethod_(self, method, params):  # noqa: N802
        args = {k: v.Value for k, v in params.Properties_.values.items()}
        self.calls.append((method, args))
        where = (args.get("hDefKey"), args.get("sSubKeyName"))
        values = self.store.get(where)
        if method == "CreateKey":
            self.store.setdefault(where, {})
            return _Obj({"ReturnValue": 0})
        if values is None:
            return _Obj({"ReturnValue": 2})
        if method == "EnumValues":
            names = list(values) or None
            kinds = [values[n][0] for n in values] or None
            return _Obj({"ReturnValue": 0, "sNames": names, "Types": kinds})
        name = args.get("sValueName")
        if method.startswith("Get"):
            if name not in values:
                return _Obj({"ReturnValue": 2})
            kind, value = values[name]
            key = "uValue" if kind in (3, 4) else "sValue"
            return _Obj({"ReturnValue": 0, key: value})
        if method == "SetBinaryValue":
            values[name] = (3, list(args["uValue"]))
            return _Obj({"ReturnValue": 0})
        if method == "SetStringValue":
            values[name] = (1, args["sValue"])
            return _Obj({"ReturnValue": 0})
        if method == "DeleteValue":
            if name not in values:
                return _Obj({"ReturnValue": 2})
            del values[name]
            return _Obj({"ReturnValue": 0})
        raise AssertionError(method)


HKCU = real_registry.WmiRegistry.HKEY_CURRENT_USER
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED = clone_desktop._APPROVED + r"\Run"


def _wmi(store):
    reg = real_registry.WmiRegistry.__new__(real_registry.WmiRegistry)
    reg._provider = _FakeStdRegProv(store)
    return reg


class WmiRegistryTest(unittest.TestCase):
    def test_reads_run_values_like_winreg(self):
        reg = _wmi({(HKCU, RUN): {"Steam": (1, r'"E:\steam\steam.exe" -silent')}})
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN) as key:
            self.assertEqual(("Steam", r'"E:\steam\steam.exe" -silent', 1), reg.EnumValue(key, 0))
            with self.assertRaises(OSError):
                reg.EnumValue(key, 1)

    def test_missing_key_and_value_are_file_not_found(self):
        reg = _wmi({(HKCU, APPROVED): {}})
        with self.assertRaises(FileNotFoundError):
            reg.OpenKey(reg.HKEY_CURRENT_USER, RUN)
        with reg.OpenKey(reg.HKEY_CURRENT_USER, APPROVED) as key:
            with self.assertRaises(FileNotFoundError):
                reg.QueryValueEx(key, "Steam")

    def test_binary_round_trip(self):
        store = {}
        reg = _wmi(store)
        off = bytes([3, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 200])
        with mock.patch("src.compat.real_pc_guard.refuse", return_value=False):
            with reg.CreateKeyEx(reg.HKEY_CURRENT_USER, APPROVED, 0, reg.KEY_SET_VALUE) as key:
                reg.SetValueEx(key, "Steam", 0, reg.REG_BINARY, off)
                self.assertEqual((off, 3), reg.QueryValueEx(key, "Steam"))
                reg.DeleteValue(key, "Steam")
                with self.assertRaises(FileNotFoundError):
                    reg.DeleteValue(key, "Steam")
        self.assertEqual({}, store[(HKCU, APPROVED)])

    def test_a_unit_test_never_writes_through_wmi(self):
        reg = _wmi({})
        with mock.patch("src.compat.real_pc_guard.refuse", return_value=True) as refuse:
            with self.assertRaises(PermissionError):
                reg.CreateKeyEx(reg.HKEY_CURRENT_USER, APPROVED, 0, reg.KEY_SET_VALUE)
        self.assertIn("WMI", refuse.call_args[0][0])
        self.assertEqual([], reg._provider.calls)

    def test_startup_pause_goes_through_it_inside_a_package(self):
        store = {(HKCU, RUN): {"Steam": (1, r'"E:\steam\steam.exe" -silent')}}
        reg = _wmi(store)
        with mock.patch.object(real_registry, "registry", return_value=reg), mock.patch(
            "src.compat.real_pc_guard.refuse", return_value=False
        ), mock.patch.dict("os.environ", {"SystemRoot": r"C:\Windows", "APPDATA": "", "PROGRAMDATA": ""}):
            import tempfile
            from pathlib import Path

            with tempfile.TemporaryDirectory() as folder, mock.patch.object(
                clone_desktop, "DATA_DIR", Path(folder)
            ), mock.patch.object(
                clone_desktop, "STARTUP_PAUSE_FILE", Path(folder) / "startup-paused.json"
            ):
                paused = clone_desktop.pause_startup_programs()
                self.assertEqual(["Steam"], paused)
                kind, value = store[(HKCU, APPROVED)]["Steam"]
                self.assertFalse(clone_desktop.startup_on(bytes(value)))
                self.assertEqual(["Steam"], clone_desktop.restore_paused_startup())
        self.assertNotIn("Steam", store[(HKCU, APPROVED)])


class _WinregCopy:
    """winreg whose HKEY_CURRENT_USER is a private copy (or the real one)."""

    HKEY_CURRENT_USER = HKCU
    HKEY_LOCAL_MACHINE = real_registry.WmiRegistry.HKEY_LOCAL_MACHINE
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self, store):
        self.store = store

    def CreateKeyEx(self, root, path, *_a):  # noqa: N802
        self.store.setdefault((root, path), {})
        return _KeyCtx((root, path))

    def SetValueEx(self, key, name, _r, kind, value):  # noqa: N802
        self.store[key.where][name] = (kind, value)

    def DeleteValue(self, key, name):  # noqa: N802
        del self.store[key.where][name]


class _KeyCtx:
    def __init__(self, where):
        self.where = where

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class VirtualizedTest(unittest.TestCase):
    """Programs Claude starts have no package identity (only claude.exe
    has), yet their HKEY_CURRENT_USER is a copy (Leo 4K 2026-12-18): found by
    writing a test value and looking for it through WMI."""

    def setUp(self):
        for name, value in (("_virtualized", None), ("_checked", False)):
            patcher = mock.patch.object(real_registry, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _check(self, same_store: bool):
        real = {}
        copy = real if same_store else {}
        view = _wmi(real)
        with mock.patch.object(real_registry, "_in_unit_test", return_value=False), mock.patch.object(
            real_registry, "real_view", return_value=view
        ), mock.patch.dict(sys.modules, {"winreg": _WinregCopy(copy)}):
            state = real_registry.virtualized()
            chosen = real_registry.registry()
        return state, chosen, view, copy

    def test_private_copy_goes_through_wmi(self):
        state, chosen, view, copy = self._check(same_store=False)
        self.assertTrue(state)
        self.assertIs(view, chosen)
        # The test value is gone again.
        self.assertEqual({}, copy[(HKCU, real_registry.CHECK_KEY)])

    def test_real_registry_keeps_winreg(self):
        state, chosen, _view, _copy = self._check(same_store=True)
        self.assertFalse(state)
        self.assertIsInstance(chosen, _WinregCopy)

    def test_no_wmi_cannot_tell_and_keeps_winreg(self):
        fake = _WinregCopy({})
        with mock.patch.object(real_registry, "_in_unit_test", return_value=False), mock.patch.object(
            real_registry, "real_view", return_value=None
        ), mock.patch.dict(sys.modules, {"winreg": fake}):
            self.assertIsNone(real_registry.virtualized())
            self.assertIs(fake, real_registry.registry())

    def test_unit_tests_always_get_winreg_and_no_wmi(self):
        fake = types.SimpleNamespace()
        with mock.patch.dict(sys.modules, {"winreg": fake}):
            self.assertIs(fake, real_registry.registry())
            self.assertIsNone(real_registry.real_view())


class OpenRefusedTest(unittest.TestCase):
    """open_viewer never opens the clone when the pause is not in the real
    registry: Steam would start there and log off Leo's (「你要開 但不能讓steam斷阿」)."""

    def setUp(self):
        import tempfile
        from pathlib import Path

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.pause = Path(folder.name) / "startup-paused.json"
        patcher = mock.patch.object(clone_desktop, "STARTUP_PAUSE_FILE", self.pause)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name, value in (
            ("DATA_DIR", Path(folder.name)),
            ("LAUNCH_RESULT", Path(folder.name) / "launch-result.txt"),
            ("END_REQUEST", Path(folder.name) / "end-request.txt"),
            ("CONTROL_FILE", Path(folder.name) / "clone-control.txt"),
        ):
            patcher = mock.patch.object(clone_desktop, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.off = bytes([3, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8])
        clone_desktop._save_pause(
            {"at": 1.0, "entries": [{"hive": "HKCU", "key": "Run", "name": "Steam", "old": None, "new": self.off.hex()}]}
        )

    def _unpaused(self, real_values, virtualized=True):
        view = _wmi({(HKCU, APPROVED): real_values})
        with mock.patch.object(real_registry, "virtualized", return_value=virtualized), mock.patch.object(
            real_registry, "real_view", return_value=view
        ):
            return clone_desktop.unpaused_in_real_registry()

    def test_pause_only_in_the_copy_is_caught(self):
        self.assertEqual(["Steam"], self._unpaused({}))

    def test_pause_in_the_real_registry_is_fine(self):
        self.assertEqual([], self._unpaused({"Steam": (3, list(self.off))}))

    def test_private_copy_without_wmi_is_not_trusted(self):
        with mock.patch.object(real_registry, "virtualized", return_value=True), mock.patch.object(
            real_registry, "real_view", return_value=None
        ):
            self.assertEqual(["Steam"], clone_desktop.unpaused_in_real_registry())

    def test_private_copy_with_a_wmi_read_error_is_not_trusted(self):
        view = _wmi({})
        view.OpenKey = mock.Mock(side_effect=RuntimeError("WMI"))
        with mock.patch.object(real_registry, "virtualized", return_value=True), mock.patch.object(
            real_registry, "real_view", return_value=view
        ):
            self.assertEqual(["Steam"], clone_desktop.unpaused_in_real_registry())

    def test_unknown_without_wmi_goes_on_as_before(self):
        with mock.patch.object(real_registry, "virtualized", return_value=None), mock.patch.object(
            real_registry, "real_view", return_value=None
        ):
            self.assertEqual([], clone_desktop.unpaused_in_real_registry())

    def test_players_real_registry_is_not_rechecked(self):
        self.assertEqual([], self._unpaused({}, virtualized=False))

    def test_open_viewer_refuses_and_puts_back(self):
        with mock.patch.object(clone_desktop, "viewer_running", return_value=False), mock.patch.object(
            clone_desktop, "update_viewer"
        ), mock.patch.object(clone_desktop, "write_viewer_language"), mock.patch.object(
            clone_desktop, "write_startup_list"
        ), mock.patch.object(
            clone_desktop, "pause_startup_programs", return_value=["Steam"]
        ), mock.patch.object(
            clone_desktop, "unpaused_in_real_registry", return_value=["Steam"]
        ), mock.patch.object(
            clone_desktop, "restore_paused_startup"
        ) as restore, mock.patch.object(
            clone_desktop.subprocess, "Popen"
        ) as popen, mock.patch(
            "src.utils.tray_mode.sync_viewer", create=True
        ), mock.patch(
            "src.utils.clone_smooth.sync_viewer"
        ):
            self.assertFalse(clone_desktop.open_viewer())
        popen.assert_not_called()
        restore.assert_called_once_with()
        self.assertEqual("startup-pause", clone_desktop.open_failure["why"])


if __name__ == "__main__":
    unittest.main()

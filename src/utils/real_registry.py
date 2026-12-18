"""The registry Windows itself uses, also from a program whose registry is a copy.

Leo 4K 2026-12-18: the Claude desktop app is an MSIX package, and every
program it starts (the Remote Control helpers that open 桌面分身 for live
tests) gets a private copy of HKEY_CURRENT_USER: a write lands only in that
copy, and reading it back shows the copy, so it looks done.  Windows never
sees it.  Those programs have no package identity of their own (only
claude.exe has), so asking Windows "am I packaged" says no: the copy is
found by writing a test value and looking for it through WMI.

The startup-program pause of 桌面分身 (Steam must not start in the clone,
Leo 2026-11-25) wrote only into that copy, so from 12-03 on every clone
opened from there started Steam in the clone and Leo's Steam on the desktop
logged off.

``registry()`` hands back ``winreg`` as usual.  Only when this program's
HKEY_CURRENT_USER is a copy it hands back WMI's StdRegProv behind the same
few calls: WMI runs as a Windows service, outside the copy, so it reads and
writes the real registry.  ``real_view()`` is that WMI view, to check that
a write really landed.  The tool players run sees the real registry, and
keeps plain ``winreg``.
"""

from __future__ import annotations

import os
import threading
import time

# Where the test value goes (written, looked for, deleted at once).
CHECK_KEY = r"Software\bd2-auto"
CHECK_VALUE = "registry-check"

_local = threading.local()
_virtualized: bool | None = None
_checked = False


def _in_unit_test() -> bool:
    from src.compat import real_pc_guard

    return real_pc_guard.installed()


def real_view():
    """WMI's view of the registry (the real one), or None: no WMI, not
    Windows, or a unit test (which never touches the real PC)."""
    if _in_unit_test():
        return None
    view = getattr(_local, "wmi", None)
    if view is None and not getattr(_local, "wmi_failed", False):
        try:
            view = WmiRegistry()
        except Exception:
            _local.wmi_failed = True
            return None
        _local.wmi = view
    return view


def virtualized() -> bool | None:
    """True: this program's HKEY_CURRENT_USER is a private copy (a write
    through winreg does not reach the real registry).  False: it is the real
    one.  None: cannot tell (no WMI).  Found once per program."""
    global _virtualized, _checked
    if _checked:
        return _virtualized
    view = real_view()
    if view is None:
        return None
    try:
        import winreg

        token = f"{os.getpid()}-{time.time_ns()}"
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, CHECK_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, CHECK_VALUE, 0, winreg.REG_SZ, token)
        try:
            with view.OpenKey(view.HKEY_CURRENT_USER, CHECK_KEY) as key:
                seen = view.QueryValueEx(key, CHECK_VALUE)[0]
        except OSError:
            seen = None
        finally:
            try:
                with winreg.CreateKeyEx(
                    winreg.HKEY_CURRENT_USER, CHECK_KEY, 0, winreg.KEY_SET_VALUE
                ) as key:
                    winreg.DeleteValue(key, CHECK_VALUE)
            except OSError:
                pass
    except Exception:
        return None
    _virtualized = seen != token
    _checked = True
    return _virtualized


def registry():
    """``winreg``, or the real registry through WMI when this program's
    HKEY_CURRENT_USER is a private copy.  Raises ImportError where there is
    no registry (not Windows)."""
    import winreg

    if _in_unit_test() or not virtualized():
        return winreg
    return real_view() or winreg


def route() -> str:
    """For logs: "winreg", "wmi" (this program's registry is a copy), or
    "unchecked" (no WMI to tell)."""
    state = virtualized()
    return "unchecked" if state is None else ("wmi" if state else "winreg")


# StdRegProv return values.
_OK = 0
_NOT_FOUND = 2
_DENIED = 5
_TYPES = {1: "String", 2: "ExpandedString", 3: "Binary", 4: "DWORD", 7: "MultiString", 11: "QWORD"}


def _error(code: int, what: str) -> OSError:
    if code == _NOT_FOUND:
        return FileNotFoundError(2, "not found", what)
    if code == _DENIED:
        return PermissionError(5, "access denied", what)
    return OSError(code, "registry error", what)


class _Key:
    def __init__(self, root: int, path: str):
        self.root = root
        self.path = path
        self.values: list[tuple[str, int]] | None = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class WmiRegistry:
    """The calls of ``winreg`` that the startup pause uses, through WMI."""

    HKEY_CURRENT_USER = 0x80000001
    HKEY_LOCAL_MACHINE = 0x80000002
    KEY_QUERY_VALUE = 0x0001
    KEY_SET_VALUE = 0x0002
    REG_SZ = 1
    REG_EXPAND_SZ = 2
    REG_BINARY = 3
    REG_DWORD = 4
    REG_MULTI_SZ = 7

    def __init__(self):
        import pythoncom
        import win32com.client

        try:
            pythoncom.CoInitialize()  # a thread other than the main one
        except Exception:
            pass

        locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
        self._provider = locator.ConnectServer(".", r"root\default").Get("StdRegProv")

    def _call(self, method: str, **arguments):
        params = self._provider.Methods_(method).InParameters.SpawnInstance_()
        for name, value in arguments.items():
            params.Properties_.Item(name).Value = value
        out = self._provider.ExecMethod_(method, params)
        return out, int(out.Properties_.Item("ReturnValue").Value or 0)

    @staticmethod
    def _out(out, name: str):
        return out.Properties_.Item(name).Value

    def _list(self, key: _Key) -> list[tuple[str, int]]:
        if key.values is None:
            out, code = self._call("EnumValues", hDefKey=key.root, sSubKeyName=key.path)
            if code != _OK:
                raise _error(code, key.path)
            names = self._out(out, "sNames") or ()
            types = self._out(out, "Types") or ()
            key.values = [(str(n), int(t)) for n, t in zip(names, types)]
        return key.values

    def _get(self, key: _Key, name: str, kind: int):
        suffix = _TYPES.get(kind)
        if suffix is None:
            return None  # a type the pause never reads (winreg would give bytes)
        out, code = self._call(
            f"Get{suffix}Value", hDefKey=key.root, sSubKeyName=key.path, sValueName=name
        )
        if code != _OK:
            raise _error(code, name)
        if kind == self.REG_BINARY:
            return bytes(int(b) & 0xFF for b in (self._out(out, "uValue") or ()))
        if kind in (self.REG_DWORD, 11):
            return int(self._out(out, "uValue") or 0)
        if kind == self.REG_MULTI_SZ:
            return [str(s) for s in (self._out(out, "sValue") or ())]
        return str(self._out(out, "sValue") or "")

    def OpenKey(self, root, path, *_args):  # noqa: N802 (winreg's names)
        key = _Key(root, path)
        self._list(key)  # FileNotFoundError like winreg when it is not there
        return key

    def EnumValue(self, key: _Key, index: int):  # noqa: N802
        values = self._list(key)
        if index >= len(values):
            raise OSError(259, "no more data")
        name, kind = values[index]
        return name, self._get(key, name, kind), kind

    def QueryValueEx(self, key: _Key, name: str):  # noqa: N802
        for value_name, kind in self._list(key):
            if value_name.lower() == name.lower():
                return self._get(key, value_name, kind), kind
        raise FileNotFoundError(2, "not found", name)

    def _refused(self, what: str) -> bool:
        from src.compat import real_pc_guard

        return real_pc_guard.refuse(what)

    def CreateKeyEx(self, root, path, *_args):  # noqa: N802
        if self._refused(f"WMI create key {path}"):
            raise PermissionError(5, "unit test", path)
        _out, code = self._call("CreateKey", hDefKey=root, sSubKeyName=path)
        if code != _OK:
            raise _error(code, path)
        return _Key(root, path)

    def SetValueEx(self, key: _Key, name, _reserved, kind, value):  # noqa: N802
        if self._refused(f"WMI write {key.path}\\{name}"):
            raise PermissionError(5, "unit test", name)
        if kind == self.REG_BINARY:
            method, extra = "SetBinaryValue", {"uValue": [int(b) for b in bytes(value)]}
        elif kind == self.REG_SZ:
            method, extra = "SetStringValue", {"sValue": str(value)}
        elif kind == self.REG_EXPAND_SZ:
            method, extra = "SetExpandedStringValue", {"sValue": str(value)}
        elif kind == self.REG_DWORD:
            method, extra = "SetDWORDValue", {"uValue": int(value)}
        else:
            raise OSError(0, f"value type {kind} not written", name)
        _out, code = self._call(
            method, hDefKey=key.root, sSubKeyName=key.path, sValueName=name, **extra
        )
        key.values = None
        if code != _OK:
            raise _error(code, name)

    def DeleteValue(self, key: _Key, name):  # noqa: N802
        if self._refused(f"WMI delete {key.path}\\{name}"):
            raise PermissionError(5, "unit test", name)
        _out, code = self._call(
            "DeleteValue", hDefKey=key.root, sSubKeyName=key.path, sValueName=name
        )
        key.values = None
        if code != _OK:
            raise _error(code, name)

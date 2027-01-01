"""显示卡资料：给「一键回报」的 zip 用（YES-BD2 #210「一直在掉驱动」）。

#210 只写了一句话，没有显示卡型号、驱动版本，也没有掉驱动的时间，查不出是谁
造成的。Windows 自己都有记录，不用管理员就能读：

- 显示卡名称、驱动版本和日期：登录表的显示卡类别；
- 驱动重置：系统日志的 Display 4101（驱动停止响应并已恢复）和各家驱动自己的
  记录（nvlddmkm、amdkmdag、amdwddmg、igfx…）；
- 卡住的工作是哪个程序送出的：应用程序日志的 LiveKernelEvent（141 = 显示卡的
  一个引擎没回应，117 = 整张卡没回应），第 4 个参数是程序编号。
  同一次当机 Windows 会记好几次（马上、补上传时），只留第一次。
- 整台电脑蓝屏或直接断掉：系统日志的 Kernel-Power 41，带蓝屏代码（玩家
  2027-01-01：一开桌面分身就黑屏重开）。

有了时间，就能和 ok-script.log 里「开工具、开分身、退分身」的时间对起来。
只读、不改任何东西；读不到就少写一段。
"""

from __future__ import annotations

import re
import sys
from datetime import datetime

DISPLAY_CLASS = (
    r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
)
FILE_NAME = "logs/显示卡.txt"
# Events kept in the file, newest first.
EVENTS_KEPT = 40
# LiveKernelEvent codes of the graphics card; others are USB (144) and so on.
GPU_CODES = {"117", "119", "141", "142", "193", "1b8"}
DRIVER_SOURCES = (
    "Display", "nvlddmkm", "amdkmdag", "amdkmdap", "amdwddmg", "atikmdag",
    "igfx", "igfxn", "igfxnd", "igdkmd64", "igdkmdn64", "igdkmdnd64",
)
# Error and warning only: these sources write harmless information too.
DRIVER_QUERY = (
    "*[System[Provider["
    + " or ".join(f"@Name='{name}'" for name in DRIVER_SOURCES)
    + "] and (Level=1 or Level=2 or Level=3 or EventID=4101)]]"
)
# The 桌面分身's screen is Microsoft's own virtual display driver (RdpIdd.dll);
# it went down in the same second on the 2K PC (2026-12-31).  Only 10111 names
# the device (in UserData, not EventData); 10110 is the same moment.
VIRTUAL_SCREEN_QUERY = (
    "*[System[Provider[@Name='Microsoft-Windows-DriverFrameworks-UserMode']"
    " and (EventID=10111)]]"
)
HANG_QUERY = (
    "*[System[Provider[@Name='Windows Error Reporting'] and (EventID=1001)]"
    " and EventData[Data='LiveKernelEvent']]"
)


def adapters(registry=None) -> list[dict]:
    """[{name, driver, date}] of every display adapter Windows has a driver for."""
    if registry is None:
        if sys.platform != "win32":
            return []
        import winreg as registry
    found: list[dict] = []
    try:
        root = registry.OpenKey(registry.HKEY_LOCAL_MACHINE, DISPLAY_CLASS)
    except OSError:
        return []
    with root:
        for index in range(64):
            try:
                name = registry.EnumKey(root, index)
            except OSError:
                break
            if not name.isdigit():
                continue
            facts = {}
            try:
                with registry.OpenKey(root, name) as key:
                    for field, value in (
                        ("name", "DriverDesc"), ("driver", "DriverVersion"), ("date", "DriverDate"),
                    ):
                        try:
                            facts[field] = str(registry.QueryValueEx(key, value)[0])
                        except OSError:
                            facts[field] = ""
            except OSError:
                continue
            if facts.get("name") and facts not in found:
                found.append(facts)
    return found


def _setting(registry, root: str, path: str, name: str):
    try:
        with registry.OpenKey(getattr(registry, root), path) as key:
            return registry.QueryValueEx(key, name)[0]
    except (AttributeError, OSError):
        return None


def settings(registry=None) -> list[str]:
    """Windows and tool settings that change how the card is used."""
    if registry is None:
        if sys.platform != "win32":
            return []
        import winreg as registry
    drivers = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers"
    known = (
        ("硬件加速 GPU 计划", "HKEY_LOCAL_MACHINE", drivers, "HwSchMode", {1: "关", 2: "开"}),
        ("多层画面叠加（MPO）", "HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\Windows\Dwm", "OverlayTestMode", {5: "关"}),
        ("游戏模式", "HKEY_CURRENT_USER", r"Software\Microsoft\GameBar", "AutoGameModeEnabled", {0: "关", 1: "开"}),
    )
    lines = []
    for label, root, path, name, words in known:
        value = _setting(registry, root, path, name)
        lines.append(f"{label}：{'Windows 默认' if value is None else words.get(value, value)}")
    try:
        from src.utils import clone_smooth

        lines.append(f"桌面分身画面更顺：{'开' if clone_smooth.enabled() else '关'}")
    except Exception:
        pass
    return lines


def _tag(name: str) -> str:
    return name.rsplit("}", 1)[-1]


def _events(xml_text: str) -> list[dict]:
    """[{at, source, id, data}] of wevtutil's XML (no root element)."""
    from xml.etree import ElementTree

    from src.tasks.run_alive import _event_time

    events = []
    for chunk in re.findall(r"<Event[ >].*?</Event>", xml_text or "", re.DOTALL):
        try:
            root = ElementTree.fromstring(chunk)
        except ElementTree.ParseError:
            continue
        event = {"at": None, "source": "", "id": "", "data": []}
        for item in root.iter():
            tag = _tag(item.tag)
            if tag == "Provider":
                event["source"] = item.get("Name") or ""
            elif tag == "EventID":
                event["id"] = (item.text or "").strip()
            elif tag == "TimeCreated":
                event["at"] = _event_time(item.get("SystemTime") or "")
            elif tag in ("Data", "FriendlyName", "InstanceId"):
                event["data"].append((item.text or "").strip())
        if event["at"] is not None:
            events.append(event)
    return events


def _params(event: dict) -> list[str]:
    data = event["data"]
    return data[data.index("LiveKernelEvent") + 3:]


def _hang(event: dict) -> str:
    """「LiveKernelEvent 141，程序编号 15772」 of a WER 1001 event.

    Its Data list: bucket, type, 「LiveKernelEvent」, response, cab, P1…P10;
    P1 is the code, P5 the process id (hex) of the work that hung.
    """
    data = event["data"]
    if "LiveKernelEvent" not in data:
        return ""
    params = _params(event)
    if params and params[0].lower() not in GPU_CODES:
        return ""
    text = f"LiveKernelEvent {params[0] if params else '?'}"
    try:
        pid = int(params[4], 16)
    except (IndexError, ValueError):
        pid = 0
    return f"{text}，程序编号 {pid}" if pid else text


def resets(driver_xml: str, hang_xml: str, screen_xml: str = "") -> list[tuple[float, str]]:
    """(time, words) of every driver error or hang, newest first, each once."""
    found = []
    for event in _events(driver_xml):
        data = " ".join(part for part in event["data"] if part)[:160]
        found.append((event["at"], f"{event['source']} {event['id']} {data}".strip()))
    for event in _events(screen_xml):
        words = " ".join(event["data"])
        if "Remote Display" in words or "RdpIdd" in words:
            found.append((event["at"], f"桌面分身的虚拟屏幕停了（{event['id']}）"))
    first: dict = {}
    for event in _events(hang_xml):
        words = _hang(event)
        if words:
            # The same five numbers = the same hang, reported again.
            key = (words, *_params(event)[:5])
            first[key] = min(event["at"], first.get(key, event["at"]))
    found += [(at, key[0]) for key, at in first.items()]
    return sorted(set(found), reverse=True)[:EVENTS_KEPT]


def bad_shutdowns(xml_text: str) -> list[tuple[float, str]]:
    """(time, words) of every time the PC went down without shutting down.
    The time is that of its next start."""
    from src.tasks.run_alive import _shutdown_words, windows_crashes

    return [
        (event["at"], _shutdown_words(event))
        for event in windows_crashes(xml_text) if event.get("at") is not None
    ]


def text(registry=None, read=None) -> str:
    """The file's text, "" when Windows gave nothing at all."""
    from src.tasks.run_alive import (
        SHUTDOWN_EVENT_COUNT, SHUTDOWN_EVENT_QUERY, _read_windows_events,
    )

    if read is None:
        read = _read_windows_events
    lines = []
    for item in adapters(registry):
        lines.append(f"显示卡：{item['name']}，驱动 {item['driver']}（{item['date']}）")
    found = resets(
        read("System", DRIVER_QUERY, EVENTS_KEPT),
        read("Application", HANG_QUERY, EVENTS_KEPT),
        read("System", VIRTUAL_SCREEN_QUERY, EVENTS_KEPT),
    )
    found = sorted(
        found + bad_shutdowns(read("System", SHUTDOWN_EVENT_QUERY, SHUTDOWN_EVENT_COUNT)),
        reverse=True,
    )
    if not lines and not found:
        return ""
    lines += settings(registry)
    import os

    lines.append(f"这次开着的工具程序编号：{os.getpid()}")
    lines.append("")
    lines.append("Windows 记录的显示卡错误和电脑突然断掉（新的在前）：" if found else "Windows 没有显示卡错误的记录。")
    for at, words in found:
        lines.append(f"{datetime.fromtimestamp(at).astimezone():%Y-%m-%d %H:%M:%S}  {words}")
    return "\n".join(lines) + "\n"

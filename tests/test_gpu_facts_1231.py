"""YES-BD2 #210「一直在掉驱动」: the 一键回报 zip must say which card, which
driver and when Windows reset it."""

import unittest
from unittest import mock

from src.utils import gpu_facts, report_github
from tests import test_report_github as github

setUpModule = github.setUpModule
NS = "xmlns='http://schemas.microsoft.com/win/2004/08/events/event'"


def event(source, number, at, *data):
    cells = "".join(f"<Data>{item}</Data>" for item in data)
    return (
        f"<Event {NS}><System><Provider Name='{source}'/><EventID Qualifiers='0'>{number}</EventID>"
        f"<TimeCreated SystemTime='{at}'/></System><EventData>{cells}</EventData></Event>"
    )


# Leo's 2K, 2026-12-31 00:38 Taipei.
DRIVER = event("Display", 4101, "2026-12-30T16:38:04.151Z", "nvlddmkm") + event(
    "nvlddmkm", 153, "2026-12-30T16:38:03.116Z", r"\Device\Video3", "Resetting TDR occurred on GPUID:100"
)
HANG = event(
    "Windows Error Reporting", 1001, "2026-12-30T16:38:09.5Z",
    "", "0", "LiveKernelEvent", "Not available", "0", "141", "ffff8001", "fffff801", "0", "3d9c",
)
OTHER = event(
    "Windows Error Reporting", 1001, "2026-12-30T16:00:00Z",
    "", "0", "APPCRASH", "Not available", "0", "game.exe",
)


class Registry:
    """The display class key: two cards and the 「Configuration」 subkey."""

    HKEY_LOCAL_MACHINE = 1
    HKEY_CURRENT_USER = 2
    CARDS = {
        "0000": {"DriverDesc": "NVIDIA GeForce GTX 1060 6GB", "DriverVersion": "32.0.15.8278",
                 "DriverDate": "6-25-2026"},
        "0001": {"DriverDesc": "AMD Radeon(TM) Graphics", "DriverVersion": "31.0.1"},
        "Configuration": {"DriverDesc": "x"},
    }

    class Key:
        def __init__(self, values):
            self.values = values

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    def OpenKey(self, root, name):
        if name.endswith("GraphicsDrivers"):
            return self.Key({"HwSchMode": 2})
        if name.endswith(("Dwm", "GameBar")):
            raise OSError
        return self.Key(self.CARDS[name] if name in self.CARDS else self.CARDS)

    def EnumKey(self, root, index):
        names = [*root.values]
        if index >= len(names):
            raise OSError
        return names[index]

    def QueryValueEx(self, key, value):
        if value not in key.values:
            raise OSError
        return key.values[value], 1


# The same hang written again at its upload, and a USB one (144).
AGAIN = HANG.replace("16:38:09.5Z", "20:23:47Z")
USB = HANG.replace("<Data>141<", "<Data>144<")


def device_offline(at, name):
    """As Windows writes it: UserData, no Data at all (read on the 2K PC)."""
    return event("Microsoft-Windows-DriverFrameworks-UserMode", 10111, at).replace(
        "<EventData></EventData>",
        "<UserData><UmdfDeviceOffline xmlns='http://www.microsoft.com/DriverFrameworks/UserMode/Event'>"
        f"<LifetimeId>{{1}}</LifetimeId><FriendlyName>{name}</FriendlyName><Location>(unknown)</Location>"
        "</UmdfDeviceOffline></UserData>",
    )


SCREEN = device_offline("2026-12-30T16:38:06.271Z", "Microsoft Remote Display Adapter") + device_offline(
    "2026-12-29T16:38:06Z", "USB Reader"
)


def read(log, query, count):
    if "UserMode" in query:
        return SCREEN
    return DRIVER if log == "System" else AGAIN + HANG + USB + OTHER


class FactsTest(unittest.TestCase):
    def test_card_driver_and_each_reset_with_the_program_that_hung(self):
        text = gpu_facts.text(Registry(), read)
        self.assertIn("NVIDIA GeForce GTX 1060 6GB，驱动 32.0.15.8278（6-25-2026）", text)
        self.assertIn("AMD Radeon(TM) Graphics，驱动 31.0.1", text)
        self.assertNotIn("显示卡：x", text)
        self.assertIn("Display 4101 nvlddmkm", text)
        self.assertIn("nvlddmkm 153", text)
        self.assertIn(f"LiveKernelEvent 141，程序编号 {0x3D9C}", text)
        self.assertNotIn("APPCRASH", text)
        self.assertNotIn("144", text)
        self.assertEqual(1, text.count("LiveKernelEvent"), "one hang, one line")
        self.assertEqual(1, text.count("桌面分身的虚拟屏幕停了（10111）"))
        self.assertIn("硬件加速 GPU 计划：开", text)
        self.assertIn("多层画面叠加（MPO）：Windows 默认", text)
        self.assertIn("桌面分身画面更顺：关", text)
        hang, driver, first = [text.index(w) for w in ("LiveKernelEvent", "Display 4101", "nvlddmkm 153")]
        self.assertTrue(hang < driver < first, "newest first")

    def test_no_reset_says_so(self):
        text = gpu_facts.text(Registry(), lambda *_a: "")
        self.assertIn("Windows 没有显示卡错误的记录", text)

    def test_nothing_readable_writes_nothing(self):
        broken = mock.Mock(HKEY_LOCAL_MACHINE=1)
        broken.OpenKey.side_effect = OSError
        self.assertEqual("", gpu_facts.text(broken, lambda *_a: "<Event broken"))

    def test_a_short_record_is_still_told(self):
        short = event("Windows Error Reporting", 1001, "2026-12-30T16:38:09Z", "", "0", "LiveKernelEvent")
        self.assertEqual("LiveKernelEvent ?", gpu_facts.resets("", short)[0][1])


class ZipTest(github.Saved):
    def test_goes_into_both_zips_without_user_name(self):
        with mock.patch.object(gpu_facts, "text", return_value="显示卡：X " + "C:" + r"\Users\小明\a"):
            for record in (self.record, None):
                path = self.out / f"{bool(record)}.zip"
                self.assertTrue(report_github.save(record, path, logs=self.logs))
                text = self.unpack(path)[gpu_facts.FILE_NAME].decode("utf-8")
                self.assertIn("显示卡：X", text)
                self.assertNotIn("小明", text)

    def test_a_failing_look_does_not_stop_the_report(self):
        with mock.patch.object(gpu_facts, "text", side_effect=RuntimeError):
            path = self.out / "a.zip"
            self.assertTrue(report_github.save(self.record, path, logs=self.logs))
            self.assertNotIn(gpu_facts.FILE_NAME, self.unpack(path))


if __name__ == "__main__":
    unittest.main()

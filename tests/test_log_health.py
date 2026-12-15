"""tools/dev/log_health.py finds a task that keeps logging only what it
logged before (the shape of the 36- and 16-minute login waits in Leo's own
4K logs, 2026-12-10/14, and the 20-minute 人气投票 loop, 2026-12-14)."""

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("log_health", ROOT / "tools" / "dev" / "log_health.py")
log_health = importlib.util.module_from_spec(spec)
sys.modules["log_health"] = log_health
spec.loader.exec_module(log_health)


def _line(clock, message, logger="AutoLoginTask", level="INFO", thread="TaskExecutor"):
    return f"2026-12-10 {clock},123 {level} {thread} {logger}:{message}"


def _minutes(start_minute, count, message, step_seconds=60, **kwargs):
    lines = []
    for index in range(count):
        seconds = start_minute * 60 + index * step_seconds
        clock = f"18:{seconds // 60:02d}:{seconds % 60:02d}"
        lines.append(_line(clock, message, **kwargs))
    return lines


class LogHealthTest(unittest.TestCase):
    def _stalls(self, raw):
        return log_health.analyse(log_health.parse(raw), stall_minutes=4).stalls

    def test_the_same_lines_for_minutes_are_a_stall(self):
        raw = [_line("18:00:00", "自动登录：检测到 TOUCH TO START，score=0.959")]
        raw += _minutes(0, 10, "自动登录：登录后等待小屋按钮出现，home=-1.000", step_seconds=30)
        stalls = self._stalls(raw)
        self.assertEqual(1, len(stalls))
        self.assertEqual("AutoLoginTask", stalls[0].logger)
        self.assertGreaterEqual(stalls[0].minutes, 4)

    def test_numbers_do_not_make_a_line_new(self):
        raw = [_line(f"18:{m:02d}:00", f"第{m}次返回主页未完成，再试。", logger="VoteRewardTask") for m in range(8)]
        self.assertEqual(1, len(self._stalls(raw)))

    def test_new_steps_are_progress(self):
        raw = [_line(f"18:{m:02d}:00", f"步骤{'abcdefghij'[m]}", logger="MapTradeTask") for m in range(10)]
        self.assertEqual([], self._stalls(raw))

    def test_readings_helpers_and_short_repeats_are_not_stalls(self):
        raw = _minutes(0, 10, "info_set 小屋按钮 -1.000")
        raw += _minutes(0, 10, "OCR 主页左列：第一次没读到", logger="BaseBD2Task")
        raw += _minutes(0, 10, "hwnd changed,connected:1", logger="hwnd_window")
        raw += _minutes(20, 3, "自动登录：登录前等待中", step_seconds=60)
        self.assertEqual([], self._stalls(raw))

    def test_a_tool_restart_ends_the_stretch(self):
        raw = _minutes(0, 3, "自动登录：登录前等待中")
        raw.append(_line("18:03:00", "ok-script init v0.5.46", logger="ok", thread="MainThread"))
        raw += _minutes(3, 3, "自动登录：登录前等待中")
        self.assertEqual([], self._stalls(raw))

    def test_warnings_are_grouped_and_days_counted(self):
        raw = [
            _line("18:00:00", "快速狩猎：失败：一键进行后没看到奖励画面。", logger="QuickHuntTask", level="WARNING"),
            _line("18:05:00", "快速狩猎：失败：一键进行后没看到奖励画面。", logger="QuickHuntTask", level="WARNING"),
        ]
        report = log_health.analyse(log_health.parse(raw))
        self.assertEqual([2], list(report.warnings.values()))
        runs = log_health.daily_runs(
            {
                "days": {
                    "2026-12-10": [{"name": "快速狩猎", "state": "fail", "note": "x"}],
                    "2026-12-12": [{"name": "领取活动奖励", "state": "skip", "note": "手动停止"}],
                }
            }
        )
        text = log_health.render(report, runs)
        self.assertIn("1/2 天沒有失敗項", text)
        self.assertNotIn("领取活动奖励", text)


if __name__ == "__main__":
    unittest.main()

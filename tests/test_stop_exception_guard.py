"""Broad ``except Exception`` around a screen / wait call must re-raise Stop.

DailyBatchTask (review 2026-09-26) already documents the shape: a child that
catches ``TaskDisabledException`` with bare ``except Exception`` leaves later
sleeps unaware of Stop.  The shared helpers live in ``src.utils.stop_exc``.

A try that calls capture / OCR / sleep / press / scroll and then has
``except Exception`` must either:

- keep ``except (TaskDisabledException, FinishedException): raise`` above it, or
- call ``reraise_if_stopping()`` / ``stopping()`` inside the broad handler.

Older sites still missing that are listed in
``tests/fixtures/stop_exception_baseline.json``; a file may only go down.
"""

from __future__ import annotations

import ast
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "tests" / "fixtures" / "stop_exception_baseline.json"
SCANNED = (ROOT / "src" / "tasks",)
SCREEN_OPS = frozenset(
    {
        "capture_frame",
        "capture",
        "next_frame",
        "ocr",
        "ocr_boxes",
        "ocr_text",
        "_ocr_text",
        "_ocr_boxes",
        "_roi_boxes",
        "sleep",
        "scroll_client",
        "press_and_confirm",
        "press_next",
        "wait_for",
        "load_wait",
        "operate_click",
        "click",
        "start",
    }
)
STOP_NAMES = frozenset({"TaskDisabledException", "FinishedException"})
RERAISE_HELPERS = frozenset({"reraise_if_stopping", "stopping", "_stopping", "_raise_if_stopped"})


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _handler_type_names(handler: ast.ExceptHandler) -> set[str]:
    if handler.type is None:
        return {"Exception"}
    text = ast.unparse(handler.type)
    return {part.strip() for part in text.replace("(", " ").replace(")", " ").replace(",", " ").split()}


def _calls_in(body) -> set[str]:
    names = set()
    for statement in body:
        for node in ast.walk(statement):
            if isinstance(node, ast.Call):
                names.add(_call_name(node))
    return names


def _handler_uses_stop_helper(handler: ast.ExceptHandler) -> bool:
    return bool(_calls_in(handler.body) & RERAISE_HELPERS)


def _handler_reraises_only(handler: ast.ExceptHandler) -> bool:
    return any(isinstance(statement, ast.Raise) and statement.exc is None for statement in handler.body)


def unprotected_stops(path: Path) -> list[int]:
    """Lines of ``except Exception`` that can swallow Stop around a screen op."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        if not (_calls_in(node.body) & SCREEN_OPS):
            continue
        has_stop_handler = False
        broad: list[ast.ExceptHandler] = []
        for handler in node.handlers:
            names = _handler_type_names(handler)
            if names & STOP_NAMES and _handler_reraises_only(handler):
                has_stop_handler = True
            if names == {"Exception"} or handler.type is None:
                broad.append(handler)
        if has_stop_handler or not broad:
            continue
        for handler in broad:
            if _handler_uses_stop_helper(handler) or _handler_reraises_only(handler):
                continue
            found.append(handler.lineno)
    return sorted(found)


def current_counts() -> dict[str, list[int]]:
    found = {}
    for folder in SCANNED:
        for path in sorted(folder.rglob("*.py")):
            lines = unprotected_stops(path)
            if lines:
                found[path.relative_to(ROOT).as_posix()] = lines
    return found


class StopExceptionGuardTest(unittest.TestCase):
    def setUp(self):
        self.allowed = json.loads(BASELINE.read_text(encoding="utf-8"))["stops"]
        self.found = current_counts()

    def test_no_file_swallows_stop_more_than_before(self):
        over = {
            name: f"{len(lines)} > {self.allowed.get(name, 0)} (lines {lines})"
            for name, lines in self.found.items()
            if len(lines) > self.allowed.get(name, 0)
        }
        self.assertEqual(
            {},
            over,
            "Broad except Exception around capture/OCR/sleep/press can swallow Stop. "
            "Re-raise TaskDisabledException/FinishedException first, or call "
            "src.utils.stop_exc.reraise_if_stopping() in the handler.",
        )

    def test_the_allowance_goes_down_with_each_fix(self):
        left = {
            name: f"{count} allowed, {len(self.found.get(name, []))} left"
            for name, count in self.allowed.items()
            if len(self.found.get(name, [])) < count
        }
        self.assertEqual(
            {},
            left,
            "Lower tests/fixtures/stop_exception_baseline.json to what is left.",
        )

    def test_the_scan_sees_a_swallowed_stop(self):
        with tempfile.TemporaryDirectory() as folder:
            sample = Path(folder) / "sample.py"
            sample.write_text(
                "def a(self):\n"
                "    try:\n"
                "        self.capture_frame()\n"
                "    except Exception:\n"
                "        return None\n"
                "def b(self):\n"
                "    try:\n"
                "        self.ocr()\n"
                "    except (TaskDisabledException, FinishedException):\n"
                "        raise\n"
                "    except Exception:\n"
                "        return []\n"
                "def c(self):\n"
                "    try:\n"
                "        self.sleep(1)\n"
                "    except Exception as exc:\n"
                "        reraise_if_stopping()\n"
                "        return False\n",
                encoding="utf-8",
            )
            self.assertEqual([4], unprotected_stops(sample))


if __name__ == "__main__":
    unittest.main()

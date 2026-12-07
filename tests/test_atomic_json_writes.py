"""Durable JSON under configs/ must be written through write_text_atomic.

Review 2026-10-09 / commit 4ed588a: ok-script wrote settings in place, so a
power cut or forced shutdown left half a Chinese character; the next start
died with UnicodeDecodeError and no window.  ``src.compat.safe_json`` writes
next to the file and swaps it in.  New durable JSON must use that (or the
clone's ``write_atomic`` for bytes); a hand-rolled ``path.write_text(json.dumps
(...))`` fails this test.

A write that is not durable (a temp path that ``os.replace`` then swaps in,
a one-shot diagnostic under problem_report) carries ``# 非持久：<reason>`` on
its line or the line above.
"""

from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
NOT_DURABLE = "# 非持久"
ATOMIC_CALLS = frozenset({"write_text_atomic", "write_json_file", "write_atomic"})


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _dumps_arg(node: ast.AST) -> bool:
    text = ast.unparse(node)
    return "json.dumps" in text


def direct_json_writes(path: Path) -> list[int]:
    """Lines of ``*.write_text(json.dumps(...))`` that are not marked non-durable."""
    if path.name == "safe_json.py":
        return []
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    tree = ast.parse(source)
    # Names assigned from json.dumps(...) then written: also count the write.
    dumped_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and _dumps_arg(node.value):
                dumped_names.add(target.id)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _call_name(node) != "write_text" or not node.args:
            continue
        arg = node.args[0]
        is_dumps = _dumps_arg(arg) or (
            isinstance(arg, ast.Name) and arg.id in dumped_names
        )
        if not is_dumps:
            continue
        around = range(max(1, node.lineno - 1), (node.end_lineno or node.lineno) + 1)
        if any(NOT_DURABLE in lines[number - 1] for number in around):
            continue
        found.append(node.lineno)
    return sorted(found)


def current_writes() -> dict[str, list[int]]:
    found = {}
    for path in sorted(SRC.rglob("*.py")):
        lines = direct_json_writes(path)
        if lines:
            found[path.relative_to(ROOT).as_posix()] = lines
    return found


class AtomicJsonWritesTest(unittest.TestCase):
    def test_no_direct_json_write_text_in_src(self):
        over = current_writes()
        self.assertEqual(
            {},
            over,
            "Durable JSON must use src.compat.safe_json.write_text_atomic "
            "(or write_json_file / clone write_atomic). A non-durable write "
            "(temp then os.replace, a one-shot diagnostic) marks the line "
            "「# 非持久：<reason>」.",
        )

    def test_the_scan_sees_a_hand_written_json_file(self):
        with tempfile.TemporaryDirectory() as folder:
            sample = Path(folder) / "sample.py"
            sample.write_text(
                "import json\n"
                "from pathlib import Path\n"
                "path = Path('x.json')\n"
                "path.write_text(json.dumps({'a': 1}), encoding='utf-8')\n"
                "path.write_text(json.dumps({'b': 2}), encoding='utf-8')  # 非持久：sample\n"
                "text = json.dumps({'c': 3})\n"
                "path.write_text(text, encoding='utf-8')\n",
                encoding="utf-8",
            )
            self.assertEqual([4, 7], direct_json_writes(sample))

    def test_atomic_helper_round_trip_still_works(self):
        from src.compat.safe_json import read_text_retrying, write_text_atomic

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "configs" / "x.json"
            path.parent.mkdir()
            write_text_atomic(path, '{"舞台": "键盘"}')
            self.assertEqual('{"舞台": "键盘"}', read_text_retrying(path))
            self.assertFalse(path.with_suffix(path.suffix + ".tmp").exists())


if __name__ == "__main__":
    unittest.main()

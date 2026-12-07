"""Real OCR tests construct ONNXPaddleOcr with OpenVINO first.

YES-BD2 Build failed when ``test_redemption_tower.BadgeReadTest`` used
``use_gpu=False`` (onnxruntime) only (#711 / d7e55596); the Windows Build
ships OpenVINO, not onnxruntime.  The same miss hit doom-book real OCR
(#68 / 6306d4dd).  A call without ``use_openvino=True`` is allowed only as
the ``ImportError`` fallback after an OpenVINO attempt.
"""

from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCANNED = (ROOT / "tests", ROOT / "tools")


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _uses_openvino(call: ast.Call) -> bool:
    for keyword in call.keywords:
        if keyword.arg == "use_openvino" and isinstance(keyword.value, ast.Constant):
            return keyword.value.value is True
    return False


def _import_error_handler(node: ast.AST) -> bool:
    if not isinstance(node, ast.ExceptHandler) or node.type is None:
        return False
    text = ast.unparse(node.type)
    return "ImportError" in text


def openvino_misses(path: Path) -> list[int]:
    """Lines of ``ONNXPaddleOcr(...)`` that are not OpenVINO-first."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _call_name(node) != "ONNXPaddleOcr":
            continue
        if _uses_openvino(node):
            continue
        parent = parents.get(node)
        while parent is not None and not isinstance(parent, ast.ExceptHandler):
            parent = parents.get(parent)
        if parent is not None and _import_error_handler(parent):
            continue
        found.append(node.lineno)
    return sorted(found)


def current_misses() -> dict[str, list[int]]:
    misses = {}
    for folder in SCANNED:
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob("*.py")):
            if path.name == Path(__file__).name:
                continue
            lines = openvino_misses(path)
            if lines:
                misses[path.relative_to(ROOT).as_posix()] = lines
    return misses


class OcrOpenvinoFirstTest(unittest.TestCase):
    def test_every_primary_onnx_ocr_uses_openvino(self):
        self.assertEqual(
            {},
            current_misses(),
            "Construct ONNXPaddleOcr with use_openvino=True first (src/config.py). "
            "The Windows Build has no onnxruntime (#711). Fall back without "
            "OpenVINO only inside `except ImportError:`.",
        )

    def test_the_guard_catches_the_pre_711_shape(self):
        """d7e55596 parent: BadgeReadTest built onnxruntime-only OCR."""
        sample = (
            "from onnxocr.onnx_paddleocr import ONNXPaddleOcr\n"
            "class BadgeReadTest:\n"
            "    engine = None\n"
            "    def read(self):\n"
            "        if BadgeReadTest.engine is None:\n"
            "            BadgeReadTest.engine = ONNXPaddleOcr(\n"
            "                use_angle_cls=False, use_gpu=False\n"
            "            )\n"
            "        return BadgeReadTest.engine\n"
            "def fallback():\n"
            "    try:\n"
            "        return ONNXPaddleOcr(use_angle_cls=False, use_openvino=True)\n"
            "    except ImportError:\n"
            "        return ONNXPaddleOcr(use_angle_cls=False)\n"
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(sample, encoding="utf-8")
            self.assertEqual([6], openvino_misses(path))


if __name__ == "__main__":
    unittest.main()

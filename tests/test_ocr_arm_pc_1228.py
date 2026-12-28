"""YES-BD2 #196: on Windows for ARM (Parallels) OpenVINO's tbbbind_2_5.dll
took the tool down as the OCR loaded; on such a PC it is set aside first."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.compat import ocr_arm_pc, ocr_memory

ROOT = Path(__file__).resolve().parents[1]
X64_MACHINE = 0x8664


class ArmPcTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.libs = Path(folder.name)
        for name in ("tbb12.dll", "tbbbind_2_5.dll", "tbbbind_2_5.lib", "openvino.dll"):
            (self.libs / name).write_bytes(name.encode())
        patch = mock.patch.object(ocr_arm_pc, "_note", "")
        patch.start()
        self.addCleanup(patch.stop)

    def names(self):
        return sorted(path.name for path in self.libs.iterdir())

    def start(self, machine, platform="win32"):
        with (
            mock.patch.object(ocr_arm_pc.sys, "platform", platform),
            mock.patch.object(ocr_arm_pc, "_native_machine", return_value=machine),
            mock.patch.object(ocr_arm_pc, "_openvino_libs", return_value=self.libs),
        ):
            return ocr_arm_pc.install_arm_pc()

    def test_only_the_layout_file_is_set_aside(self):
        self.assertEqual(["tbbbind_2_5.dll"], self.start(ocr_arm_pc.ARM64_MACHINE))
        self.assertEqual(
            ["openvino.dll", "tbb12.dll", "tbbbind_2_5.dll.off", "tbbbind_2_5.lib"], self.names()
        )
        self.assertIn("tbbbind_2_5.dll set aside", ocr_arm_pc.note())

    def test_the_next_start_and_a_repaired_openvino(self):
        self.start(ocr_arm_pc.ARM64_MACHINE)
        self.assertEqual([], self.start(ocr_arm_pc.ARM64_MACHINE))
        (self.libs / "tbbbind_2_5.dll").write_bytes(b"put back by an update")
        self.assertEqual(["tbbbind_2_5.dll"], self.start(ocr_arm_pc.ARM64_MACHINE))
        self.assertNotIn("tbbbind_2_5.dll", self.names())

    def test_any_other_pc_keeps_it(self):
        before = self.names()
        self.assertEqual([], self.start(X64_MACHINE))
        self.assertEqual([], self.start(ocr_arm_pc.ARM64_MACHINE, platform="linux"))
        self.assertEqual(before, self.names())
        self.assertEqual("", ocr_arm_pc.note())

    def test_a_file_that_cannot_be_renamed_does_not_stop_the_start(self):
        with mock.patch.object(ocr_arm_pc.os, "replace", side_effect=PermissionError("in use")):
            self.assertEqual([], self.start(ocr_arm_pc.ARM64_MACHINE))
        self.assertIn("could not be set aside", ocr_arm_pc.note())

    def test_without_openvino_nothing_happens(self):
        with mock.patch.object(ocr_arm_pc.importlib.util, "find_spec", return_value=None):
            self.assertIsNone(ocr_arm_pc._openvino_libs())

    def test_the_cpu_name_decides_when_windows_will_not_say(self):
        arm = {"PROCESSOR_IDENTIFIER": "ARMv8 (64-bit) Family 8 Model D49 Revision   0"}
        intel = {"PROCESSOR_IDENTIFIER": "Intel64 Family 6 Model 183 Stepping 1, GenuineIntel"}
        with mock.patch.object(ocr_arm_pc, "_native_machine", return_value=None):
            self.assertTrue(ocr_arm_pc.is_arm_pc(environ=arm))
            self.assertFalse(ocr_arm_pc.is_arm_pc(environ=intel))
            self.assertFalse(ocr_arm_pc.is_arm_pc(environ={}))

    def test_the_log_says_so(self):
        self.start(ocr_arm_pc.ARM64_MACHINE)
        with mock.patch.object(ocr_memory, "logger") as logger:
            ocr_memory.install_ocr_memory_cap()
        self.assertIn("tbbbind_2_5.dll set aside", logger.info.call_args_list[0].args[0])

    def test_it_comes_before_the_ocr_models(self):
        init = (ROOT / "src" / "__init__.py").read_text(encoding="utf-8")
        self.assertLess(init.index("install_arm_pc()"), init.index("install_v6_recognizer()"))


if __name__ == "__main__":
    unittest.main()

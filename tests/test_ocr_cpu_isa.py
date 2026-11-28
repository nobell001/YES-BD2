"""OCR stays off Intel AMX (YES-BD2 Build 0xC000001D, 2026-11-28).

The Build test step died with 0xC000001D (illegal instruction) at the first
OCR call on Xeon Platinum 8573C runners that expose AMX: OpenVINO's bfloat16
kernels used AMX there.  src/__init__.py now caps oneDNN at AVX512_CORE_FP16
(bfloat16 through AVX-512, no AMX) before any OCR model is built.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

from src.compat.ocr_cpu_isa import ISA_ENV, NO_AMX_ISA, install_no_amx_cap

ROOT = Path(__file__).resolve().parents[1]


class NoAmxCapTest(unittest.TestCase):
    def test_cap_is_set_when_missing(self):
        environ = {}
        self.assertTrue(install_no_amx_cap(environ))
        self.assertEqual(environ, {ISA_ENV: NO_AMX_ISA})

    def test_a_blank_value_counts_as_missing(self):
        environ = {ISA_ENV: "  "}
        self.assertTrue(install_no_amx_cap(environ))
        self.assertEqual(environ[ISA_ENV], NO_AMX_ISA)

    def test_users_own_cap_is_kept(self):
        environ = {ISA_ENV: "AVX2"}
        self.assertFalse(install_no_amx_cap(environ))
        self.assertEqual(environ[ISA_ENV], "AVX2")

    def test_the_cap_is_below_amx(self):
        self.assertNotIn("AMX", NO_AMX_ISA)

    def test_importing_src_sets_the_cap(self):
        import src  # noqa: F401

        self.assertTrue(os.environ.get(ISA_ENV, "").strip())

    def test_cap_comes_before_the_ocr_models(self):
        init = (ROOT / "src" / "__init__.py").read_text(encoding="utf-8")
        self.assertLess(init.index("install_no_amx_cap()"), init.index("install_v6_recognizer()"))


class RealOpenVinoTest(unittest.TestCase):
    """A fresh process that imports src runs OpenVINO's convolution without AMX.

    On a PC without AMX this always holds; on an AMX Xeon (cloud test
    machines, the 8573C runners) it fails without the cap: oneDNN then
    reports "Intel AMX" and runs ``..._amx`` kernels.
    """

    def test_ocr_kernels_do_not_use_amx(self):
        try:
            import openvino  # noqa: F401
        except ImportError as exc:  # pragma: no cover - CI without OCR
            raise unittest.SkipTest(f"openvino missing: {exc}")
        code = textwrap.dedent(
            """
            import src  # noqa: F401
            import numpy as np
            import openvino as ov
            import openvino.opset13 as ops

            x = ops.parameter([1, 3, 32, 32], np.float32)
            w = ops.constant(np.ones((8, 3, 3, 3), np.float32))
            model = ov.Model([ops.convolution(x, w, [1, 1], [1, 1], [1, 1], [1, 1])], [x])
            ov.Core().compile_model(model, "CPU")(np.ones((1, 3, 32, 32), np.float32))
            """
        )
        env = dict(os.environ)
        env.pop(ISA_ENV, None)  # this test process set it when it imported src
        env["ONEDNN_VERBOSE"] = "1"
        env["PYTHONPATH"] = os.pathsep.join(
            [str(ROOT)] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output[-2000:])
        verbose = [line for line in output.splitlines() if line.startswith("onednn_verbose")]
        self.assertTrue(any(",isa:" in line for line in verbose), output[-2000:])
        for line in verbose:
            if ",isa:" in line or ",exec," in line:
                self.assertNotIn("amx", line.lower(), line)


if __name__ == "__main__":
    unittest.main()

"""OpenVINO sends nothing to Google.

``import openvino`` pulls in its model converter, which reports an "import"
event to Google Analytics every time (openvino/tools/ovc/__init__.py,
openvino_telemetry; seen 2026-12-22 as a connection to www.google-analytics.com
from every script that only read text).  A player's tool must not do that, and
where Google can't be reached the sender keeps trying in the background.
Without the package OpenVINO uses its own empty stand-in; reading text does
not touch it.  Must run before the first ``import openvino``: src/__init__.py.
"""

from __future__ import annotations

import sys

PACKAGE = "openvino_telemetry"


def install_no_telemetry(modules: dict | None = None) -> bool:
    """Make ``import openvino_telemetry`` fail, as if not installed.  False
    when something already loaded it."""
    modules = sys.modules if modules is None else modules
    if modules.get(PACKAGE) is not None:
        return False
    modules[PACKAGE] = None
    return True

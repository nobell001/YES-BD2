"""Stop / player-takeover exceptions must not be swallowed by ``except Exception``.

ok-script raises ``TaskDisabledException`` (and ``FinishedException``) when the
player presses Stop or takes over.  A broad ``except Exception`` around
``capture_frame`` / OCR / ``sleep`` that does not re-raise them leaves the run
thinking the look failed, while later sleeps no longer see the Stop
(``DailyBatchTask._raise_if_stopped``, review 2026-09-26).

Use :func:`reraise_if_stopping` at the top of such a handler, or keep the
usual::

    except (TaskDisabledException, FinishedException):
        raise
    except Exception as exc:
        ...
"""

from __future__ import annotations

import sys


def stopping() -> bool:
    """True when a Stop (or player takeover) is unwinding the current run."""
    from ok.task.exceptions import FinishedException, TaskDisabledException

    error = sys.exc_info()[1]
    return isinstance(error, (TaskDisabledException, FinishedException))


def reraise_if_stopping() -> None:
    """Re-raise the current exception when it is a Stop / takeover."""
    if stopping():
        raise


__all__ = ["reraise_if_stopping", "stopping"]

"""An OCR engine that goes away waits for its last read to finish.

A read is done for Python as soon as its answer is there, while OpenVINO's own
thread still has to hand things back, and needs Python's lock (GIL) for that.
Dropping the engine in that moment holds the lock and waits for the same
thread: both wait forever (2026-12-22, native stacks of three hung test files:
~InferRequest -> stop_and_wait against PyEval_RestoreThread).  Built, read and
dropped again and again it hung within 3 rounds; with this wait, not in 57.
Waiting through ``wait_all`` lets go of the lock.
"""

from __future__ import annotations

_PATCH_MARKER = "_ok_bd2_finishes_reads"


def patch_engine(engine_class: type) -> None:
    if getattr(engine_class, _PATCH_MARKER, False):
        return

    def finish_reads(self) -> None:
        wait_all = getattr(getattr(self, "_async_queue", None), "wait_all", None)
        if wait_all is None:
            return
        try:
            wait_all()
        except Exception:  # a read that failed has already told its caller
            pass

    engine_class.__del__ = finish_reads
    setattr(engine_class, _PATCH_MARKER, True)


def install() -> bool:
    try:
        from onnxocr.predict_base import PredictBase
    except Exception:  # no OCR here (a helper process): nothing to close
        return False
    patch_engine(PredictBase)
    return True

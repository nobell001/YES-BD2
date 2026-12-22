"""The same picture is read once; the recognizer hands back only its answer.

Three quarters of a page read is the recognizer (2560x1440 frame, 68 texts:
0.83 s of 0.98 s, cloud CPU 2026-12-22).  Nothing here changes how a text is
read: the crops, their size, the padding and the batches stay onnxocr's own
(tighter padding was tried: 1.6-2x faster, but 5-7 % of the sure texts came
out different, 「120%」 → 「+120%」).

1. The same image again: one screen check reads some boxes twice on one frame
   (主页左列 in classify_trade and again in classify), and a wait reads a page
   that has not moved.  Keyed on every pixel, so one changed pixel reads anew.
2. The same text crop again: on a page where one thing moves, the detector
   still runs and the texts that did not change keep their answer.
3. The model gave a score for each of its 18,710 characters at every column
   (18 MB a batch) and Python then looked for the highest; the model now does
   that itself and returns two numbers a column.  1,508 crops: no difference.

Only finished reads are kept, as text, score and box corners, never pictures.
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict

import numpy as np

from src.compat.ocr_models import RECOGNIZER_MODEL

IMAGES_KEPT = 256
CROPS_KEPT = 4096
_PATCH_MARKER = "_ok_bd2_reads_once"
# Recognizers with their own input layout; none is in use, left as they are.
_OTHER_LAYOUTS = ("NRTR", "ViTSTR", "RFL", "RARE")


_known_reads = 0


def known_reads() -> int:
    """Images whose answer was already there, so far (per item in the log)."""
    return _known_reads


class Kept:
    """The last ``size`` answers, oldest used dropped first."""

    def __init__(self, size: int) -> None:
        self._size = size
        self._lock = threading.Lock()
        self._answers: OrderedDict = OrderedDict()

    def get(self, key):
        with self._lock:
            answer = self._answers.get(key)
            if answer is not None:
                self._answers.move_to_end(key)
            return answer

    def put(self, key, answer) -> None:
        with self._lock:
            self._answers[key] = answer
            self._answers.move_to_end(key)
            while len(self._answers) > self._size:
                self._answers.popitem(last=False)


def picture_key(image: np.ndarray, *extra) -> tuple:
    pixels = np.ascontiguousarray(image)
    digest = hashlib.blake2b(pixels, digest_size=16).digest()
    return (digest, pixels.shape, pixels.dtype.str, *extra)


def best_character_only(model):
    """``model`` with its per-character scores folded into the best one: two
    outputs (score, index) of one value a column.  None when its output is not
    the usual (batch, columns, characters)."""
    from openvino import Model, opset13

    if len(model.outputs) != 1 or model.outputs[0].get_partial_shape().rank.get_length() != 3:
        return None
    scores = model.outputs[0].get_node().input_value(0)
    best = opset13.topk(
        scores, opset13.constant(1, dtype=np.int32), axis=2, mode="max", sort="none"
    )
    best.output(0).set_names({"best_score"})
    best.output(1).set_names({"best_index"})
    return Model([best.output(0), best.output(1)], model.get_parameters(), "rec_best_character")


def patch_read_model(core_class: type, recognizer_model: str) -> None:
    """Fold the recognizer's output as OpenVINO reads its file."""
    if getattr(core_class, _PATCH_MARKER, False):
        return
    original = core_class.read_model

    def read_model(self, model, *args, **kwargs):
        loaded = original(self, model, *args, **kwargs)
        if str(model) != recognizer_model:
            return loaded
        try:
            return best_character_only(loaded) or loaded
        except Exception as exc:
            # Slower, reads the same.  ok only here: importing it at the top
            # would load it with ``import src``.
            from ok.util.logger import Logger

            Logger.get_logger(__name__).warning(f"recognizer output kept whole: {exc}")
            return loaded

    core_class.read_model = read_model
    setattr(core_class, _PATCH_MARKER, True)


def _decode(recognizer, outputs) -> list:
    if len(outputs) == 2:
        score, index = (value[:, :, 0] for value in outputs)
        return recognizer.postprocess_op.decode(index, score, is_remove_duplicate=True)
    return recognizer.postprocess_op(outputs[0])


def patch_recognizer(recognizer_class: type) -> None:
    if getattr(recognizer_class, _PATCH_MARKER, False):
        return
    original = recognizer_class.__call__

    def read(self, crops):
        if self.rec_algorithm in _OTHER_LAYOUTS:
            return original(self, crops)
        kept = self.__dict__.setdefault("_kept_crops", Kept(CROPS_KEPT))
        # onnxocr's own batches: narrow to wide, each padded to its widest.
        order = np.argsort(np.array([crop.shape[1] / float(crop.shape[0]) for crop in crops]))
        _channels, height, width = self.rec_image_shape[:3]
        answers = [("", 0.0)] * len(crops)
        for start in range(0, len(crops), self.rec_batch_num):
            batch = order[start : start + self.rec_batch_num]
            widest = max([width / height] + [crops[i].shape[1] / crops[i].shape[0] for i in batch])
            unread = []
            for i in batch:
                key = picture_key(crops[i], int(height * widest))
                answer = kept.get(key)
                if answer is None:
                    unread.append((i, key))
                else:
                    answers[i] = answer
            if not unread:
                continue
            pictures = np.stack([self.resize_norm_img(crops[i], widest) for i, _key in unread])
            outputs = self.run(
                self.rec_output_name, input_feed=self.get_input_feed(self.rec_input_name, pictures)
            )
            for (i, key), answer in zip(unread, _decode(self, outputs)):
                answers[i] = answer
                kept.put(key, answer)
        return answers

    original_init = recognizer_class.__init__

    def init(self, args):
        _patch_openvino()
        original_init(self, args)

    recognizer_class.__init__ = init
    recognizer_class.__call__ = read
    setattr(recognizer_class, _PATCH_MARKER, True)


def patch_system(system_class: type) -> None:
    if getattr(system_class, _PATCH_MARKER, False):
        return
    original = system_class.__call__

    def read(self, image, cls=True):
        global _known_reads
        kept = self.__dict__.setdefault("_kept_images", Kept(IMAGES_KEPT))
        key = picture_key(image, bool(cls))
        answer = kept.get(key)
        if answer is None:
            boxes, texts = original(self, image, cls)
            if boxes is None:
                return boxes, texts
            answer = (tuple(boxes), tuple(texts))
            kept.put(key, answer)
        else:
            _known_reads += 1
        return [box.copy() for box in answer[0]], list(answer[1])

    system_class.__call__ = read
    setattr(system_class, _PATCH_MARKER, True)


def _patch_openvino() -> None:
    """As the first model is built: importing OpenVINO is slow, and a tool
    that only shows its window needs none of it yet."""
    try:
        import openvino
    except Exception:  # onnxruntime then runs the whole model, as before
        return
    patch_read_model(openvino.Core, str(RECOGNIZER_MODEL))


def install() -> None:
    try:
        from onnxocr.predict_rec import TextRecognizer
        from onnxocr.predict_system import TextSystem
    except Exception:  # dependency_guard reports a missing onnxocr; never block import
        return
    patch_recognizer(TextRecognizer)
    patch_system(TextSystem)

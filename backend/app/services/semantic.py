"""Local multilingual MiniLM. Only hashes and vectors enter the bounded passage cache."""
import logging
import os
from collections import OrderedDict
from hashlib import sha256
from pathlib import Path
from threading import Lock

import numpy as np

logger = logging.getLogger(__name__)
_lock = Lock()
_encoder = None
_cache: OrderedDict[bytes, np.ndarray] = OrderedDict()


class Encoder:
    def __init__(self, directory: Path):
        from onnxruntime import InferenceSession, SessionOptions
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=128, stride=24)
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("<pad>") or 0, pad_token="<pad>")
        options = SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.model = InferenceSession(str(directory / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"])
        self.inputs = {item.name for item in self.model.get_inputs()}

    def embed(self, texts: list[str]) -> list[np.ndarray]:
        encoded = self.tokenizer.encode_batch(texts)
        windows = [(i, part) for i, item in enumerate(encoded) for part in [item, *item.overflowing]]
        vectors: list[list[np.ndarray]] = [[] for _ in texts]
        for start in range(0, len(windows), 12):
            batch = windows[start:start + 12]
            width = max(len(item.ids) for _, item in batch)
            for _, item in batch:
                item.pad(width, pad_id=self.tokenizer.token_to_id("<pad>") or 0)
            data = {name: np.asarray([getattr(item, attr) for _, item in batch], dtype=np.int64)
                    for name, attr in (("input_ids", "ids"), ("attention_mask", "attention_mask"),
                                       ("token_type_ids", "type_ids")) if name in self.inputs}
            hidden = self.model.run(None, data)[0]
            mask = data["attention_mask"][:, :, None].astype(np.float32)
            mean = (hidden * mask).sum(1) / mask.sum(1).clip(min=1)
            normalized = mean / np.linalg.norm(mean, axis=1, keepdims=True).clip(min=1e-9)
            for (index, _), row in zip(batch, normalized, strict=True):
                vectors[index].append(row)
        return [np.stack(rows) for rows in vectors]


def similarities(query: str, texts: list[str]) -> list[float]:
    global _encoder
    directory = os.getenv("MD_ENCODER_DIR")
    if not directory or not texts:
        return [0.0] * len(texts)
    with _lock:
        if _encoder is None:
            _encoder = Encoder(Path(directory))
        question = _encoder.embed([query[:1000]])[0]
    result = []
    for start in range(0, len(texts), 12):
        # Yield the encoder between batches so large files do not monopolize it.
        with _lock:
            batch = texts[start:start + 12]
            keys = [sha256(text.encode()).digest() for text in batch]
            missing = {k: t for k, t in zip(keys, batch, strict=True) if k not in _cache}
            if missing:
                _cache.update(zip(missing, _encoder.embed(list(missing.values())), strict=True))
            for key in keys:
                result.append(float((_cache[key] @ question.T).max()))
                _cache.move_to_end(key)
            while len(_cache) > 4096:
                _cache.popitem(last=False)
    return result

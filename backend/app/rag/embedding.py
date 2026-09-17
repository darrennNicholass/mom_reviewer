"""MiniLM sentence embeddings without PyTorch or runtime model downloads."""
import hashlib
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from .model_spec import DIMENSION, MAX_TOKENS, MODEL_SHA256, TOKENIZER_SHA256


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class MiniLMEncoder:
    def __init__(self, model_dir: Path):
        model = model_dir / "model.onnx"
        if file_sha256(model) != MODEL_SHA256:
            raise ValueError("Embedding model integrity check failed")
        if file_sha256(model_dir / "tokenizer.json") != TOKENIZER_SHA256:
            raise ValueError("Embedding tokenizer integrity check failed")
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=MAX_TOKENS)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        self.session = ort.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"]
        )

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, DIMENSION), dtype=np.float32)
        # Small batches bound preparation memory; serving embeds one query.
        output = []
        for start in range(0, len(texts), 8):
            tokens = self.tokenizer.encode_batch(texts[start:start + 8])
            feeds = {
                "input_ids": np.asarray([t.ids for t in tokens], dtype=np.int64),
                "attention_mask": np.asarray([t.attention_mask for t in tokens], dtype=np.int64),
                "token_type_ids": np.asarray([t.type_ids for t in tokens], dtype=np.int64),
            }
            feeds = {i.name: feeds[i.name] for i in self.session.get_inputs()}
            hidden = self.session.run(None, feeds)[0]
            mask = feeds["attention_mask"][:, :, None].astype(np.float32)
            pooled = (hidden * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1e-9)
            pooled /= np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)
            output.append(pooled.astype(np.float32))
        return np.concatenate(output)

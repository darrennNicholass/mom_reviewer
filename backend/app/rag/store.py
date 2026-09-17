"""Private, versioned reference bundle. Never extract archives or load pickle."""
import hashlib
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

import numpy as np

from .model_spec import DIMENSION, MAX_TOKENS, MODEL_ID, MODEL_REVISION, MAX_BUNDLE_BYTES

MAX_CHUNKS = 10000
FILES = {"manifest.json", "chunks.json", "vectors.npy"}
SECTIONS = {"header_abstract", "attendance_list", "location_countdown", "meeting_process", "meeting_result"}


class ReferenceUnavailable(RuntimeError):
    """Safe to report without disclosing private paths or reference contents."""


def _manifest() -> dict:
    return {"version": 1, "model": MODEL_ID, "revision": MODEL_REVISION,
            "dimension": DIMENSION, "max_tokens": MAX_TOKENS, "distance": "squared_l2"}


class ReferenceStore:
    def __init__(self, chunks: list[dict], vectors: np.ndarray):
        if not 0 < len(chunks) <= MAX_CHUNKS:
            raise ReferenceUnavailable("Reference bundle is empty or too large")
        if vectors.shape != (len(chunks), DIMENSION) or vectors.dtype != np.float32:
            raise ReferenceUnavailable("Reference embeddings have an invalid shape or type")
        if not np.isfinite(vectors).all():
            raise ReferenceUnavailable("Reference embeddings are invalid")
        for chunk in chunks:
            # Only content and section type are needed at runtime. No filenames,
            # document IDs, local paths, or arbitrary metadata in this format.
            if (not isinstance(chunk, dict) or set(chunk) != {"text", "section_type"}
                    or not isinstance(chunk["text"], str) or not chunk["text"].strip()
                    or len(chunk["text"]) > 100000 or chunk["section_type"] not in SECTIONS):
                raise ReferenceUnavailable("Reference chunk schema is invalid")
        self.chunks = chunks
        self.vectors = vectors

    @classmethod
    def load(cls, path: Path) -> "ReferenceStore":
        try:
            if path.stat().st_size > MAX_BUNDLE_BYTES:
                raise ValueError()
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
                if (len(entries) != 3 or {e.filename for e in entries} != FILES
                        or sum(e.file_size for e in entries) > MAX_BUNDLE_BYTES):
                    raise ValueError()
                manifest = json.loads(archive.read("manifest.json"))
                chunks_blob = archive.read("chunks.json")
                vectors_blob = archive.read("vectors.npy")
            if any(manifest.get(k) != v for k, v in _manifest().items()):
                raise ValueError()
            if manifest.get("chunks_sha256") != hashlib.sha256(chunks_blob).hexdigest():
                raise ValueError()
            if manifest.get("vectors_sha256") != hashlib.sha256(vectors_blob).hexdigest():
                raise ValueError()
            chunks = json.loads(chunks_blob)
            vectors = np.load(io.BytesIO(vectors_blob), allow_pickle=False)
            if manifest.get("count") != len(chunks):
                raise ValueError()
            return cls(chunks, vectors)
        except Exception:
            raise ReferenceUnavailable("Reference bundle is unavailable or invalid") from None

    def search(self, vector: np.ndarray, top_k: int = 5, section_type: str | None = None) -> list[dict]:
        if vector.shape != (DIMENSION,) or not np.isfinite(vector).all() or top_k < 1:
            raise ValueError("Invalid reference query")
        indices = np.asarray([i for i, c in enumerate(self.chunks)
                              if section_type is None or c["section_type"] == section_type], dtype=int)
        if not len(indices):
            return []
        # Chroma's existing collection uses squared L2 distance. Exact search
        # over this small corpus avoids a persistent HNSW index entirely.
        distances = np.square(self.vectors[indices] - vector).sum(axis=1)
        best = np.argsort(distances, kind="stable")[:top_k]
        return [{"text": self.chunks[indices[i]]["text"],
                 "metadata": {"section_type": self.chunks[indices[i]]["section_type"]},
                 "similarity_distance": float(distances[i])} for i in best]


def write_bundle(path: Path, chunks: list[dict], vectors: np.ndarray) -> str:
    """Atomically replace only a valid bundle; return its deployment checksum."""
    ReferenceStore(chunks, vectors)
    chunks_blob = json.dumps(chunks, ensure_ascii=False).encode("utf-8")
    buffer = io.BytesIO()
    np.save(buffer, vectors, allow_pickle=False)
    vectors_blob = buffer.getvalue()
    manifest = {**_manifest(), "count": len(chunks),
                "chunks_sha256": hashlib.sha256(chunks_blob).hexdigest(),
                "vectors_sha256": hashlib.sha256(vectors_blob).hexdigest()}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("chunks.json", chunks_blob)
            archive.writestr("vectors.npy", vectors_blob)
        ReferenceStore.load(temporary)
        digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
        os.replace(temporary, path)
        return digest
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

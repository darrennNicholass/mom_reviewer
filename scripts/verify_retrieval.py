"""Private local migration check. Prints aggregate results, never document data.

Requires requirements-ingest.txt and a cached original SentenceTransformer.
The old database is opened only through a temporary copy. No external LLM calls.
"""
import argparse
from collections import Counter
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["ANONYMIZED_TELEMETRY"] = "False"


def verify(pdf_dir: Path, chroma_dir: Path) -> dict:
    import numpy as np
    import chromadb
    from chromadb.config import Settings
    from sentence_transformers import SentenceTransformer
    from app.config import get_settings
    from app.parsers.pdf_parser import parse_mom_pdf
    from app.validators.rule_based import validate_mom
    from app.rag.embedding import MiniLMEncoder
    from app.rag.model_spec import MODEL_ID, MODEL_REVISION
    from app.rag.store import ReferenceStore

    settings = get_settings()
    queries = []
    issues = Counter()
    files = sorted(pdf_dir.glob("*.pdf"))
    if not files:
        raise ValueError("No local PDFs available")
    originals = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in chroma_dir.rglob("*") if p.is_file()}
    started = time.perf_counter()
    for pdf in files:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            parsed = parse_mom_pdf(str(pdf))
            issues.update((i.section, i.severity) for i in validate_mom(parsed))
        query = " ".join(parsed.meeting_result.points) if parsed.meeting_result and parsed.meeting_result.points else parsed.header.meeting_title
        if query:
            queries.append(query)
    old_encoder = SentenceTransformer(MODEL_ID, revision=MODEL_REVISION, local_files_only=True, device="cpu")
    old_vectors = old_encoder.encode(queries, show_progress_bar=False)
    new_vectors = MiniLMEncoder(settings.model_dir).encode(queries)
    delta = float(np.max(np.abs(old_vectors - new_vectors)))
    if not np.allclose(old_vectors, new_vectors, atol=2e-5, rtol=1e-4):
        raise ValueError("Embedding parity check failed")
    store = ReferenceStore.load(settings.reference_bundle)
    matches = 0
    ties = 0
    with tempfile.TemporaryDirectory(prefix="mom-parity-") as temporary:
        copy = Path(temporary) / "chroma"
        shutil.copytree(chroma_dir, copy)
        client = chromadb.PersistentClient(str(copy), settings=Settings(anonymized_telemetry=False))
        try:
            collection = client.get_collection("mom_knowledge_base")
            for old, new in zip(old_vectors, new_vectors):
                previous = collection.query(query_embeddings=[old.tolist()], n_results=5,
                                            include=["documents", "metadatas", "distances"])
                result = store.search(new)
                old_keys = Counter((text, meta["section_type"]) for text, meta in
                                   zip(previous["documents"][0], previous["metadatas"][0]))
                new_keys = Counter((r["text"], r["metadata"]["section_type"]) for r in result)
                if old_keys == new_keys:
                    matches += 1
                elif np.allclose(previous["distances"][0], [r["similarity_distance"] for r in result], atol=2e-5):
                    ties += 1
                else:
                    raise ValueError("Top-k retrieval parity check failed")
        finally:
            client._system.stop()
    if any(hashlib.sha256(p.read_bytes()).hexdigest() != digest for p, digest in originals.items()):
        raise ValueError("Original Chroma files changed")
    return {"documents_parsed_and_validated": len(files), "queries": len(queries),
            "top5_identity_matches": matches, "equivalent_distance_ties": ties,
            "maximum_embedding_difference": delta,
            "validator_counts": {f"{section}/{severity}": count for (section, severity), count in issues.items()},
            "original_database_unchanged": True, "seconds": round(time.perf_counter() - started, 2)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, default=ROOT / "data/knowledge_base/raw_pdf")
    parser.add_argument("--chroma-dir", type=Path, default=ROOT / "data/chroma_db")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.pdf_dir, args.chroma_dir), indent=2))
    except Exception as error:
        # Do not print exception text: lower-level libraries may include paths.
        raise SystemExit(f"Private migration verification failed ({type(error).__name__}).") from None

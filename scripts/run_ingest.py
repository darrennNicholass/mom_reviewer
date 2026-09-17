"""Prepare a PRIVATE reference bundle locally; never run during server startup."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings
from app.rag.ingest import ingest_all_documents
from app.rag.store import write_bundle


def export_chroma(source: Path, destination: Path) -> dict:
    # Chroma can migrate/write on open. Work on a disposable private COPY so
    # the user's existing database is never changed by the migration.
    import numpy as np
    import chromadb
    from chromadb.config import Settings
    if not (source / "chroma.sqlite3").is_file():
        raise ValueError("Existing Chroma database not found")
    with tempfile.TemporaryDirectory(prefix="mom-migration-") as temporary:
        copy = Path(temporary) / "chroma"
        shutil.copytree(source, copy)
        client = chromadb.PersistentClient(str(copy), settings=Settings(anonymized_telemetry=False))
        try:
            collection = client.get_collection("mom_knowledge_base")
            config = collection.configuration
            if config.get("hnsw", {}).get("space", "l2") != "l2":
                raise ValueError("Migration requires the original squared-L2 collection")
            data = collection.get(include=["documents", "metadatas", "embeddings"])
            chunks = [{"text": text, "section_type": metadata["section_type"]}
                      for text, metadata in zip(data["documents"], data["metadatas"])]
            digest = write_bundle(destination, chunks, np.asarray(data["embeddings"], dtype=np.float32))
        finally:
            # Close native handles on BOTH success and failure, before Windows
            # removes the private copy.
            client._system.stop()
    return {"total_chunks": len(chunks), "sha256": digest}


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, default=ROOT / "data/knowledge_base/raw_pdf")
    parser.add_argument("--output", type=Path, default=settings.reference_bundle)
    parser.add_argument("--from-chroma", type=Path, help="Export existing vectors without re-embedding")
    args = parser.parse_args()
    try:
        if args.from_chroma:
            summary = export_chroma(args.from_chroma, args.output)
        else:
            summary = ingest_all_documents(args.pdf_dir, args.output, settings.model_dir)
    except Exception:
        raise SystemExit("Reference preparation failed; check local input and dependencies. No document details logged.") from None
    print(json.dumps(summary))
    print("Private bundle prepared. Keep it out of public Git and container images.")


if __name__ == "__main__":
    main()

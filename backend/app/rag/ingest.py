"""Offline-only PDF preparation. No reference PDFs are needed on the server."""
from pathlib import Path

from ..parsers.pdf_parser import parse_mom_pdf
from .chunking import build_chunks
from .embedding import MiniLMEncoder
from .store import write_bundle


def ingest_all_documents(raw_pdf_dir: Path, bundle_path: Path, model_dir: Path) -> dict:
    pdfs = sorted(raw_pdf_dir.glob("*.pdf"))
    if not pdfs:
        raise ValueError("No reference PDFs found; existing bundle was not replaced")
    chunks = []
    for pdf in pdfs:
        try:
            parsed = parse_mom_pdf(str(pdf))
            document_chunks = build_chunks(parsed, source_file="reference")
        except Exception:
            raise ValueError("A reference PDF could not be parsed; bundle was not replaced") from None
        if not document_chunks:
            raise ValueError("A reference PDF produced no chunks; bundle was not replaced")
        chunks.extend({"text": c["text"], "section_type": c["metadata"]["section_type"]}
                      for c in document_chunks)
    vectors = MiniLMEncoder(model_dir).encode([c["text"] for c in chunks])
    digest = write_bundle(bundle_path, chunks, vectors)
    return {"total_documents": len(pdfs), "total_chunks": len(chunks), "sha256": digest}

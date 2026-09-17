"""Review a local PDF. The file does not need to be placed in the reference set."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings
from app.rag.bootstrap import ensure_reference_bundle
from app.llm_review.pipeline import review_document


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args()
    settings = get_settings()
    pdf = args.pdf
    if not pdf.is_file():
        # Preserve the previous filename-only CLI convention for existing users.
        pdf = ROOT / "data/knowledge_base/raw_pdf" / args.pdf
    if not pdf.is_file():
        raise SystemExit("PDF not found.")
    if not settings.api_key:
        raise SystemExit("Configure OPENAI_API_KEY for an approved LLM provider.")
    try:
        if not ensure_reference_bundle(settings):
            raise RuntimeError()
        report = review_document(str(pdf), str(settings.reference_bundle), settings.api_key,
                                 llm_base_url=settings.llm_base_url)
    except Exception:
        raise SystemExit("Review failed. Check reference configuration and LLM availability.") from None
    # This explicit local command prints the user's review, never raw RAG data.
    data = asdict(report)
    data["source_file"] = pdf.name
    print(json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

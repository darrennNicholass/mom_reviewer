"""Check local PDFs without printing names, source text, or exception details."""
import argparse
from collections import Counter
import contextlib
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, default=ROOT / "data/knowledge_base/raw_pdf")
    args = parser.parse_args()
    from app.parsers.pdf_parser import parse_mom_pdf
    from app.validators.rule_based import validate_mom
    import fitz
    fitz.TOOLS.mupdf_display_errors(False)
    fitz.TOOLS.mupdf_display_warnings(False)
    counts = Counter()
    failures = 0
    documents = list(args.pdf_dir.glob("*.pdf"))
    for pdf in documents:
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                issues = validate_mom(parse_mom_pdf(str(pdf)))
            counts.update((issue.section, issue.severity) for issue in issues)
        except Exception:
            failures += 1
    print(json.dumps({"documents": len(documents), "parse_failures": failures,
                      "findings": {f"{section}/{severity}": count for (section, severity), count in counts.items()}}, indent=2))
    if failures or not documents:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

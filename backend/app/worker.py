"""One worker owns PDF parsing, embeddings, and LLM review.

Local containers use a process; Vercel uses a single thread per warm instance.
"""
from pathlib import Path
import gc
from .errors import ReviewError


def initialize_worker() -> None:
    from .rag.query import initialize_retrieval
    initialize_retrieval()


def review_temporary_pdf(path: str):
    from .config import get_settings
    from .llm_review.pipeline import review_document
    failure = None
    report = None
    try:
        settings = get_settings()
        import fitz
        fitz.TOOLS.mupdf_display_errors(False)
        fitz.TOOLS.mupdf_display_warnings(False)
        try:
            with fitz.open(path) as pdf:
                if not pdf.is_pdf or pdf.needs_pass or pdf.page_count == 0:
                    raise ReviewError("invalid_pdf")
                if pdf.page_count > 50:
                    raise ReviewError("pdf_limit")
        except ReviewError:
            raise
        except Exception:
            raise ReviewError("invalid_pdf") from None
        report = review_document(path, str(settings.reference_bundle), settings.api_key,
                                 llm_base_url=settings.llm_base_url)
    except ReviewError as error:
        failure = str(error) if str(error) in {"invalid_pdf", "pdf_limit", "llm_unavailable"} else "review_failed"
    except Exception:
        # Leave the except block BEFORE cleanup/raising. Native parser
        # tracebacks can retain open PDF handles, including failed opens.
        failure = "review_failed"
    finally:
        gc.collect()
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            failure = "review_failed"
    if failure:
        # Only a plain, pickleable exception crosses the process boundary.
        raise ReviewError(failure)
    return report

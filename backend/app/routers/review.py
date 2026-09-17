"""Member-only PDF processing; the middleware gates requests before body parsing."""
import asyncio
from concurrent.futures.process import BrokenProcessPool
from dataclasses import asdict
from pathlib import Path
import tempfile

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from ..worker import review_temporary_pdf
from ..errors import ReviewError

router = APIRouter()


@router.post("/review")
async def review_mom_document(request: Request, file: UploadFile = File(...)):
    if not (file.filename or "").lower().endswith(".pdf"):
        await file.close()
        raise HTTPException(400, "Choose a PDF file.")
    if file.content_type not in ("application/pdf", "application/octet-stream"):
        await file.close()
        raise HTTPException(400, "Choose a PDF file.")
    if not getattr(request.app.state, "review_ready", False):
        await file.close()
        raise HTTPException(503, "The review service is unavailable. Please try again later.")
    slot = request.app.state.review_slot
    if slot.locked():
        await file.close()
        raise HTTPException(503, "Another review is in progress. Please try again shortly.", headers={"Retry-After": "15"})
    await slot.acquire()
    temporary = None
    submitted = False
    filename = file.filename.replace("\\", "/").rsplit("/", 1)[-1][:200]
    try:
        limit = request.app.state.settings.max_upload_bytes
        size = 0
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as stream:
            temporary = Path(stream.name)
            while block := await file.read(64 * 1024):
                size += len(block)
                if size > limit:
                    raise HTTPException(413, "The PDF exceeds the allowed upload size.")
                stream.write(block)
        if size == 0:
            raise HTTPException(400, "The PDF is empty.")
        with temporary.open("rb") as stream:
            if not stream.read(1024).lstrip().startswith(b"%PDF-"):
                raise HTTPException(400, "This file is not a readable PDF.")
        future = asyncio.get_running_loop().run_in_executor(
            request.app.state.executor, review_temporary_pdf, str(temporary))
        submitted = True

        def finished(task):
            # Also covers a crashed process, which cannot execute its finally.
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                request.app.state.review_ready = False
            finally:
                slot.release()
                if not task.cancelled() and isinstance(task.exception(), BrokenProcessPool):
                    request.app.state.review_ready = False

        future.add_done_callback(finished)
        report = await asyncio.shield(future)
    except HTTPException:
        raise
    except asyncio.CancelledError:
        raise
    except ReviewError as error:
        messages = {
            "invalid_pdf": (400, "The PDF cannot be parsed. Use an unlocked, text-based MoM PDF."),
            "pdf_limit": (413, "This PDF is too large to process. Use a document of at most 50 pages."),
            "llm_unavailable": (503, "The AI review service is unavailable. Please try again later."),
        }
        status, message = messages.get(str(error), (500, "Review failed. Please try again."))
        raise HTTPException(status, message) from None
    except Exception:
        raise HTTPException(503, "The review service is unavailable. Please try again later.") from None
    finally:
        await file.close()
        if not submitted:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            slot.release()
    return {
        "source_file": filename,
        "rule_based_issues": [asdict(issue) for issue in report.rule_based_issues],
        "llm_findings": [asdict(finding) for finding in report.llm_findings],
        "llm_overall_verdict": report.llm_overall_verdict,
        "llm_ready_for_legal": report.llm_ready_for_legal,
    }

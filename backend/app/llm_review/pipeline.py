from ..parsers.pdf_parser import parse_mom_pdf
from ..validators.rule_based import validate_mom
from ..rag.query import search_similar_chunks
from .prompt_builder import build_review_prompt
from .reviewer import call_llm_review
from .schema import ReviewReport
from ..errors import ReviewError


def review_document(
    pdf_path: str,
    reference_bundle_path: str,
    openai_api_key: str,
    rag_top_k: int = 5,
    llm_base_url: str = None,
) -> ReviewReport:
    try:
        parsed = parse_mom_pdf(pdf_path)
    except Exception:
        raise ReviewError("invalid_pdf") from None
    validator_issues = validate_mom(parsed)

    query_text = ""
    if parsed.meeting_result and parsed.meeting_result.points:
        query_text = " ".join(parsed.meeting_result.points)
    elif parsed.header:
        query_text = parsed.header.meeting_title

    rag_examples = []
    if query_text:
        rag_examples = search_similar_chunks(
            query_text, reference_bundle_path, top_k=rag_top_k,
        )

    prompt = build_review_prompt(parsed, validator_issues, rag_examples)
    if sum(len(message["content"]) for message in prompt) > 120000:
        raise ReviewError("pdf_limit")
    overall_verdict, ready_for_legal, llm_findings = call_llm_review(
        prompt, openai_api_key, base_url=llm_base_url,
    )

    return ReviewReport(
        source_file=pdf_path,
        rule_based_issues=validator_issues,
        llm_findings=llm_findings,
        llm_overall_verdict=overall_verdict,
        llm_ready_for_legal=ready_for_legal,
    )

"""Check the configured AI provider with synthetic text only.

Run this yourself after filling in .env. It sends the same request shape the
application uses, so it reveals whether your provider and model accept
response_format, max_completion_tokens, and return the required JSON schema.

It never prints your API key and never reads a real document. Do not point this
at a confidential MoM: use the application itself for that.

    python scripts/check_provider.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from openai import OpenAI

from app.config import get_settings
from app.llm_review.reviewer import ReviewOutput, extract_json_payload

SYNTHETIC_PROMPT = [
    {"role": "system", "content":
        "You review meeting minutes before legal submission. Reply with ONLY valid "
        "JSON, no markdown and no other text, matching exactly: "
        '{"overall_verdict": string, "ready_for_legal": boolean, "findings": '
        '[{"category": string, "severity": "error" or "warning" or "suggestion", '
        '"message": string}]}. Use an empty findings list if nothing is wrong.'},
    {"role": "user", "content":
        '{"uploaded_document": "Meeting: Synthetic Compatibility Check\\n'
        'Agenda 1: Confirm the venue\\n  - The venue was confirmed\\n'
        'Meeting Result\\n  1. Venue confirmed\\n  2. Budget approved\\n'
        '  3. Timeline agreed", "deterministic_findings": "(none)", '
        '"structural_guidance": "(none)"}'},
]


def main() -> int:
    settings = get_settings()
    if not settings.api_key:
        print("OPENAI_API_KEY is not set. Fill in .env first.")
        return 1

    print(f"endpoint: {settings.llm_base_url or 'OpenAI SDK default'}")
    print(f"model:    {settings.llm_model}")
    print(f"timeout:  {settings.llm_timeout_seconds:.0f}s")
    print("sending one synthetic request...\n")

    client_kwargs = {"api_key": settings.api_key, "timeout": settings.llm_timeout_seconds, "max_retries": 0}
    if settings.llm_base_url:
        client_kwargs["base_url"] = settings.llm_base_url
    try:
        with OpenAI(**client_kwargs) as client:
            response = client.chat.completions.create(
                model=settings.llm_model, messages=SYNTHETIC_PROMPT,
                response_format={"type": "json_object"},
                temperature=0.2, max_completion_tokens=4096,
            )
    except Exception as error:
        print(f"FAIL  the provider rejected the request: {type(error).__name__}")
        print("      Check the model id, endpoint, and key. Some OpenAI-compatible")
        print("      layers reject response_format or max_completion_tokens.")
        return 1

    raw = response.choices[0].message.content
    if not isinstance(raw, str) or not raw.strip():
        print("FAIL  the provider returned no text content.")
        return 1
    print(f"PASS  request accepted, {len(raw)} characters returned")
    print(f"      returned bare JSON without a markdown fence: {raw.strip().startswith('{')}")

    try:
        ReviewOutput.model_validate_json(extract_json_payload(raw))
    except Exception:
        print("FAIL  the reply does not match the required review schema.")
        print("      The application would show a safe 'AI review unavailable'")
        print("      error rather than a wrong result.")
        return 1
    print("PASS  reply matches the required review schema")
    print("\nThis provider and model work with the application's call shape.")
    print("Checked with synthetic text only; this proves compatibility, not review quality.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

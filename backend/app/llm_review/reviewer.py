"""
reviewer.py

Panggil OpenAI API dengan prompt dari prompt_builder.py, parse response
JSON-nya jadi objek Python (LLMFinding, dst).
"""

from typing import Tuple, List
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from openai import OpenAI

from .schema import LLMFinding
from ..config import get_settings
from ..errors import ReviewError


class FindingOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    category: str = Field(min_length=1, max_length=100)
    severity: Literal["error", "warning", "suggestion"]
    message: str = Field(min_length=1, max_length=3000)


class ReviewOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    overall_verdict: str = Field(min_length=1, max_length=2000)
    ready_for_legal: bool
    findings: list[FindingOutput] = Field(max_length=50)

def extract_json_payload(raw: str) -> str:
    """Isolate the JSON object from a provider reply.

    The prompt asks for bare JSON, but OpenAI-compatible layers differ in how
    strictly they honor response_format, and some wrap the object in a markdown
    fence or surrounding prose. Unwrapping here keeps a cosmetic difference from
    failing the whole review. Schema validation stays strict: a wrong shape or a
    wrongly typed field is still rejected.
    """
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
        text = text.strip()
    if not text.startswith("{"):
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            text = text[start:end + 1]
    return text


def call_llm_review(
    prompt: list[dict[str, str]],
    api_key: str,
    model: str = None,
    base_url: str = None,
) -> Tuple[str, bool, List[LLMFinding]]:
    """
    Kirim prompt ke LLM (OpenAI ATAU provider lain yang OpenAI-compatible,
    yang disetujui untuk data privat), parse response JSON-nya.

    base_url: optional OpenAI-compatible endpoint approved for private data.

    Return: (overall_verdict, ready_for_legal, list_of_findings)
    """
    settings = get_settings()
    model = model or settings.llm_model

    client_kwargs = {"api_key": api_key, "timeout": settings.llm_timeout_seconds, "max_retries": 0}
    if base_url:
        client_kwargs["base_url"] = base_url
    try:
        with OpenAI(**client_kwargs) as client:
            response = client.chat.completions.create(
                model=model, messages=prompt, response_format={"type": "json_object"},
                temperature=0.2, max_completion_tokens=4096,
            )
        raw = response.choices[0].message.content
        if not isinstance(raw, str) or len(raw) > 20000:
            raise ValueError()
        data = ReviewOutput.model_validate_json(extract_json_payload(raw))
    except Exception:
        raise ReviewError("llm_unavailable") from None
    return data.overall_verdict, data.ready_for_legal, [LLMFinding(**f.model_dump()) for f in data.findings]

from dataclasses import dataclass, field
from typing import List, Literal

from ..validators.schema import ValidationIssue

LLMSeverity = Literal["error", "warning", "suggestion"]


@dataclass
class LLMFinding:
    category: str
    severity: LLMSeverity
    message: str


@dataclass
class ReviewReport:
    source_file: str
    rule_based_issues: List[ValidationIssue] = field(default_factory=list)
    llm_findings: List[LLMFinding] = field(default_factory=list)
    llm_overall_verdict: str = ""
    llm_ready_for_legal: bool = False

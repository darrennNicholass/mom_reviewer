"""
schema.py (llm_review)

Struktur data untuk hasil LLM Review dan laporan gabungan akhir.
"""

from dataclasses import dataclass, field
from typing import List, Literal

from ..validators.schema import ValidationIssue

LLMSeverity = Literal["error", "warning", "suggestion"]


@dataclass
class LLMFinding:
    category: str        # misal "Kejelasan Narasi", "Kesesuaian dengan Contoh Lama"
    severity: LLMSeverity
    message: str


@dataclass
class ReviewReport:
    """Laporan akhir gabungan: hasil Rule-Based Validator + LLM Review."""
    source_file: str
    rule_based_issues: List[ValidationIssue] = field(default_factory=list)
    llm_findings: List[LLMFinding] = field(default_factory=list)
    llm_overall_verdict: str = ""       # ringkasan 1-2 kalimat dari LLM
    llm_ready_for_legal: bool = False   # kesimpulan LLM: siap dikirim ke Legal atau belum

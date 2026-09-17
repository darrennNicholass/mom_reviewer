"""
schema.py (validators)

Struktur data untuk hasil Rule-Based Validator.
"""

from dataclasses import dataclass
from typing import Literal

Severity = Literal["error", "warning"]


@dataclass
class ValidationIssue:
    section: str        # nama section yang bermasalah, misal "Meeting Countdown"
    severity: Severity  # "error" (pasti salah) atau "warning" (perlu dicek manual)
    message: str         # penjelasan manusiawi, siap ditampilkan ke user

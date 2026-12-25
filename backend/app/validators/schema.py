from dataclasses import dataclass
from typing import Literal

Severity = Literal["error", "warning"]


@dataclass
class ValidationIssue:
    section: str
    severity: Severity
    message: str

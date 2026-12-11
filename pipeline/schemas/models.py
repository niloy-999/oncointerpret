"""Shared enums and record types. Stage boundaries exchange plain dicts (see runner)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class SampleType(StrEnum):
    TUMOR = "TUMOR"
    NORMAL = "NORMAL"
    GERMLINE = "GERMLINE"
    OTHER = "OTHER"


class StageName(StrEnum):
    INGESTED = "INGESTED"
    VALIDATING = "VALIDATING"
    NORMALIZING = "NORMALIZING"
    ANNOTATING = "ANNOTATING"
    EVIDENCE_AGGREGATION = "EVIDENCE_AGGREGATION"
    BIOMARKER_ANALYSIS = "BIOMARKER_ANALYSIS"
    PRIORITIZATION = "PRIORITIZATION"
    REPORTING = "REPORTING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


# Ordered executable stages (COMPLETED/FAILED are terminal run states, not work).
EXECUTABLE_STAGES: tuple[StageName, ...] = (
    StageName.INGESTED,
    StageName.VALIDATING,
    StageName.NORMALIZING,
    StageName.ANNOTATING,
    StageName.EVIDENCE_AGGREGATION,
    StageName.BIOMARKER_ANALYSIS,
    StageName.PRIORITIZATION,
    StageName.REPORTING,
)


class StageStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class BiomarkerStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    NOT_COMPUTED = "NOT_COMPUTED"
    NOT_COMPUTABLE = "NOT_COMPUTABLE"
    NOT_AVAILABLE = "NOT_AVAILABLE"
    FAILED = "FAILED"


class SourceStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    STALE = "STALE"
    UNAVAILABLE = "UNAVAILABLE"
    LICENSE_REQUIRED = "LICENSE_REQUIRED"
    ASSEMBLY_MISMATCH = "ASSEMBLY_MISMATCH"
    ERROR = "ERROR"


class Severity(StrEnum):
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"


class FilterStatus(StrEnum):
    PASS = "PASS"
    FILTERED = "FILTERED"


class CandidateLevel(StrEnum):
    CANDIDATE_HIGH = "CANDIDATE_HIGH"
    CANDIDATE = "CANDIDATE"
    LOW_PRIORITY = "LOW_PRIORITY"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    NOT_ASSESSED = "NOT_ASSESSED"
    FILTERED_TECHNICAL = "FILTERED_TECHNICAL"


class ReviewStatus(StrEnum):
    PENDING_REVIEW = "PENDING_REVIEW"
    REVIEWED = "REVIEWED"
    NEEDS_MORE_EVIDENCE = "NEEDS_MORE_EVIDENCE"
    NOT_ASSESSED = "NOT_ASSESSED"


@dataclass
class Issue:
    """A validation finding. Codes are stable identifiers (documented in docs/pipeline-methods.md)."""

    code: str
    severity: str
    message: str
    line: int | None = None
    context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PipelineError(Exception):
    """Base error. `code` is stable and safe to show to users (never contains genomic content)."""

    code = "PIPELINE_ERROR"

    def __init__(self, message: str, *, code: str | None = None, details: dict[str, Any] | None = None):
        super().__init__(message)
        if code:
            self.code = code
        self.details = details or {}


class ValidationFailed(PipelineError):
    code = "VALIDATION_FAILED"


class ReferenceError_(PipelineError):
    code = "REFERENCE_ERROR"


class SourceFormatError(PipelineError):
    code = "UNSUPPORTED_SOURCE_FORMAT"

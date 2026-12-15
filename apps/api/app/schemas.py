from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
CODE = r"^[A-Za-z0-9._\-]{2,64}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginIn(Strict):
    email: str = Field(pattern=EMAIL, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class SignupIn(Strict):
    email: str = Field(pattern=EMAIL, max_length=320)
    password: str = Field(min_length=1, max_length=256)
    full_name: str = Field(min_length=2, max_length=200)
    organization: str | None = Field(default=None, max_length=200)
    reason: str | None = Field(default=None, max_length=1000)


class DecisionIn(Strict):
    role: Literal["admin", "analyst", "reviewer", "viewer"] | None = None


class ProjectIn(Strict):
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class CaseIn(Strict):
    project_id: uuid.UUID
    case_code: str = Field(pattern=CODE)
    tumor_type: str | None = Field(default=None, max_length=200)
    disease_ontology_id: str | None = Field(default=None, max_length=64)


class SampleIn(Strict):
    sample_code: str = Field(pattern=CODE)
    sample_type: Literal["TUMOR", "NORMAL", "GERMLINE", "OTHER"]
    assay_type: str | None = Field(default=None, max_length=64)
    panel_name: str | None = Field(default=None, max_length=128)
    callable_bases: int | None = Field(default=None, ge=1, le=3_200_000_000)
    reference_build: str = Field(min_length=2, max_length=64)
    vcf_sample_name: str | None = Field(default=None, max_length=128)
    normal_sample: str | None = Field(default=None, max_length=128)


class ValidateIn(Strict):
    reference_dataset_id: uuid.UUID | None = None


class RunIn(Strict):
    file_id: uuid.UUID
    profile_id: uuid.UUID | None = None
    reference_dataset_id: uuid.UUID | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)


class ReportsIn(Strict):
    formats: list[Literal["json", "csv", "tsv", "html", "pdf"]] = Field(default=["json", "csv", "tsv", "html", "pdf"], min_length=1)


class ReviewIn(Strict):
    review_status: Literal["PENDING_REVIEW", "REVIEWED", "NEEDS_MORE_EVIDENCE"]
    classification: str | None = Field(default=None, max_length=80)
    tier: str | None = Field(default=None, max_length=16)
    rationale: str = Field(min_length=10, max_length=5000)


class MsiImportIn(Strict):
    tool_name: str = Field(min_length=1, max_length=80)
    tool_version: str = Field(min_length=1, max_length=40)
    input_type: str = Field(min_length=1, max_length=40)
    score: float
    threshold: float
    category: Literal["MSI-H", "MSS", "MSI-L", "INDETERMINATE"]
    qc_pass: bool
    unit: str | None = Field(default=None, max_length=40)


class UserCreateIn(Strict):
    email: str = Field(pattern=EMAIL, max_length=320)
    full_name: str = Field(min_length=2, max_length=200)
    role: Literal["admin", "analyst", "reviewer", "viewer"]
    password: str = Field(min_length=12, max_length=256)


class UserPatchIn(Strict):
    is_active: bool | None = None
    role: Literal["admin", "analyst", "reviewer", "viewer"] | None = None


class NoteIn(Strict):
    note: str = Field(min_length=3, max_length=5000)


class ProjectPatchIn(Strict):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class CasePatchIn(Strict):
    tumor_type: str | None = Field(default=None, max_length=200)
    disease_ontology_id: str | None = Field(default=None, max_length=64)


class SamplePatchIn(Strict):
    assay_type: str | None = Field(default=None, max_length=64)
    panel_name: str | None = Field(default=None, max_length=128)
    callable_bases: int | None = Field(default=None, ge=1, le=3_200_000_000)
    reference_build: str | None = Field(default=None, min_length=2, max_length=64)
    vcf_sample_name: str | None = Field(default=None, max_length=128)
    normal_sample: str | None = Field(default=None, max_length=128)

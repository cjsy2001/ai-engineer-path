"""The shapes that cross the API: the request, the extraction result and the error body.

`AdvisoryExtraction` is the published schema. tests/test_schema_contract.py keeps it equal to
specs/001-ai-engineer-path/contracts/advisory-extraction.schema.json; when they differ, this
model is what gets fixed, never the contract.
"""

import re
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_DOCUMENT_CHARS = 60_000

Severity = Literal["low", "medium", "high", "critical", "unknown"]

ErrorCode = Literal[
    "payload_too_large",
    "invalid_request",
    "model_refused",
    "not_configured",
    "schema_validation_failed",
    "upstream_error",
    "upstream_rejected",
    "upstream_timeout",
    "internal_error",
]
ERROR_CODES: tuple[str, ...] = get_args(ErrorCode)

# Upper case only: a lower-case id is rejected, not normalised.
_CVE_ID = re.compile(r"CVE-\d{4}-\d{4,}")


class ExtractRequest(BaseModel):
    """Body of POST /v1/extract. The document is untrusted input."""

    model_config = ConfigDict(extra="forbid")

    document: str = Field(min_length=1, max_length=MAX_DOCUMENT_CHARS)


class AdvisoryExtraction(BaseModel):
    """Fields extracted from one security advisory.

    Every field is required. A value the advisory does not state is the empty value of its
    field: `unknown`, an empty list or `null`.
    """

    model_config = ConfigDict(extra="forbid")

    product: str = Field(description="Name of the affected product or package.")
    affected_versions: list[str] = Field(
        description=(
            "Version ranges such as '<2.4.1' or '>=1.0.0, <1.2.3'. "
            "Empty when the advisory states none."
        )
    )
    severity: Severity = Field(
        description="Severity stated by the advisory. 'Moderate' maps to 'medium'."
    )
    cve_ids: list[str] = Field(
        description=(
            "CVE identifiers in upper case, for example CVE-2024-12345. "
            "Empty when the advisory names none."
        )
    )
    fix_version: str | None = Field(
        description="First fixed version, or null when the advisory names none."
    )

    # The API accepts but does not enforce string lengths and supports only simple patterns,
    # so these two rules are checked here.
    @field_validator("product")
    @classmethod
    def _product_is_not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("product must not be empty")
        return value

    @field_validator("cve_ids")
    @classmethod
    def _cve_ids_are_well_formed(cls, value: list[str]) -> list[str]:
        for cve in value:
            if not _CVE_ID.fullmatch(cve):
                raise ValueError("cve id must look like CVE-2024-12345, in upper case")
        return value


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: ErrorCode
    # Fixed text per code. Never an SDK message, a stack trace or any part of the request.
    message: str
    request_id: str


class ErrorBody(BaseModel):
    """Returned for every error response the service creates."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail

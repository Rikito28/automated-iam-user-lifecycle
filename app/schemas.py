"""Pydantic request and response schemas for the IAM Lifecycle Portal API."""

from typing import Literal
from pydantic import BaseModel, Field, field_validator

from app.services.os_executor import ExecutionResult


class EmployeeOnboardRequest(BaseModel):
    """Payload for onboarding a new employee."""

    full_name: str = Field(..., min_length=2, max_length=120, examples=["Budi Santoso"])
    department_id: int = Field(..., ge=1, examples=[1])
    role_id: int = Field(..., ge=1, examples=[2])
    email: str | None = Field(default=None, max_length=160, examples=["budi.santoso@corp.local"])
    actor: str = Field(default="HR_PORTAL", min_length=1, max_length=80)

    @field_validator("full_name", "actor")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Invalid email address format.")
        return cleaned


class EmployeeTransferRequest(BaseModel):
    """Payload for transferring an employee to a new department and/or role."""

    department_id: int = Field(..., ge=1, examples=[2])
    role_id: int = Field(..., ge=1, examples=[5])
    reason: str | None = Field(default=None, max_length=300, examples=["Rotasi internal tim"])
    actor: str = Field(default="HR_PORTAL", min_length=1, max_length=80)

    @field_validator("actor")
    @classmethod
    def strip_actor(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Actor must not be blank.")
        return cleaned


class EmployeeOffboardRequest(BaseModel):
    """Optional payload for offboarding an active employee."""

    reason: str | None = Field(default=None, max_length=300, examples=["Resign"])
    actor: str = Field(default="IT_ADMIN", min_length=1, max_length=80)

    @field_validator("actor")
    @classmethod
    def strip_actor(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Actor must not be blank.")
        return cleaned


class EmployeeResponse(BaseModel):
    """Detailed employee record joined with department and role information."""

    id: int
    employee_code: str
    full_name: str
    username: str
    email: str
    department_id: int
    department_name: str
    department_code: str
    role_id: int
    role_name: str
    os_group: str
    default_apps: list[str]
    risk_level: str
    status: Literal["ACTIVE", "INACTIVE"]
    onboarding_guide: str | None
    hired_at: str
    offboarded_at: str | None
    created_at: str
    updated_at: str


class EmployeeLifecycleActionResponse(BaseModel):
    """Response returned after onboard, transfer, or offboard operations."""

    message: str
    employee: EmployeeResponse
    os_execution: list[ExecutionResult]


class AuditLogResponse(BaseModel):
    """Audit log entry returned by GET /api/audit-logs."""

    id: int
    employee_id: int | None
    action: str
    actor: str
    target_username: str | None
    details: str
    status: Literal["SUCCESS", "FAILED", "SIMULATED"]
    created_at: str


class AccessRequestCreate(BaseModel):
    """Payload for submitting an additional or cross-department access request."""

    employee_id: int = Field(..., ge=1, examples=[1])
    requested_role_id: int = Field(..., ge=1, examples=[4])
    business_justification: str = Field(
        ...,
        min_length=5,
        max_length=500,
        examples=["Dibutuhkan akses sementara untuk audit laporan keuangan proyek Q4."],
    )
    actor: str = Field(default="EMPLOYEE_PORTAL", min_length=1, max_length=80)

    @field_validator("business_justification", "actor")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class AccessRequestReview(BaseModel):
    """Payload for approving or rejecting a pending access request."""

    decision: Literal["APPROVED", "REJECTED"] = Field(..., examples=["APPROVED"])
    reviewed_by: str = Field(default="IT_ADMIN", min_length=1, max_length=80)
    review_notes: str | None = Field(
        default=None,
        max_length=400,
        examples=["Disetujui sementara dengan pengawasan manajer keuangan."],
    )

    @field_validator("decision", mode="before")
    @classmethod
    def normalize_decision(cls, value: object) -> object:
        if isinstance(value, str):
            upper = value.strip().upper()
            if upper in ("APPROVE", "APPROVED"):
                return "APPROVED"
            if upper in ("REJECT", "REJECTED"):
                return "REJECTED"
            return upper
        return value

    @field_validator("reviewed_by")
    @classmethod
    def strip_reviewer(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Reviewer must not be blank.")
        return cleaned


class AccessRequestResponse(BaseModel):
    """Access request details including AI least-privilege risk evaluation."""

    id: int
    employee_id: int
    employee_code: str
    employee_name: str
    employee_username: str
    current_department_id: int
    current_department_name: str
    current_role_id: int
    current_role_name: str
    requested_role_id: int
    requested_role_name: str
    requested_department_id: int
    requested_department_name: str
    requested_os_group: str
    requested_default_apps: list[str]
    requested_role_risk_level: str
    is_cross_department: bool
    business_justification: str
    status: Literal["PENDING", "APPROVED", "REJECTED"]
    risk_score: int | None
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None
    ai_recommendation: Literal["APPROVE", "REVIEW_CAREFULLY", "REJECT"] | None
    ai_analysis: str | None
    least_privilege_notes: list[str]
    risk_warning: str | None
    reviewed_by: str | None
    review_notes: str | None
    requested_at: str
    reviewed_at: str | None


class AccessRequestReviewResponse(BaseModel):
    """Response returned after reviewing an access request."""

    message: str
    access_request: AccessRequestResponse
    os_execution: list[ExecutionResult]

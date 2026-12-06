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

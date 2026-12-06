from contextlib import asynccontextmanager
import csv
from datetime import datetime, timezone
import io
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
from typing import Literal
import unicodedata

from dotenv import load_dotenv
from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.database import get_db, initialize_database
from app.schemas import (
    AccessRequestCreate,
    AccessRequestResponse,
    AccessRequestReview,
    AccessRequestReviewResponse,
    AuditLogResponse,
    EmployeeLifecycleActionResponse,
    EmployeeOffboardRequest,
    EmployeeOnboardRequest,
    EmployeeResponse,
    EmployeeTransferRequest,
)
from app.services.ai_advisor import evaluate_access_risk, generate_onboarding_guide
from app.services.os_executor import ExecutionResult, deprovision_user, provision_user

load_dotenv()

logger = logging.getLogger(__name__)

DRY_RUN = os.getenv("DRY_RUN", "True").strip().lower() in ("true", "1", "yes")
DEFAULT_EMAIL_DOMAIN = os.getenv("COMPANY_EMAIL_DOMAIN", "corp.local").strip() or "corp.local"
INDEX_HTML_PATH = Path(__file__).resolve().parent.parent / "templates" / "index.html"

EMPLOYEE_SELECT_SQL = """
    SELECT
        e.id,
        e.employee_code,
        e.full_name,
        e.username,
        e.email,
        e.department_id,
        d.name AS department_name,
        d.code AS department_code,
        e.role_id,
        r.name AS role_name,
        r.os_group,
        r.default_apps,
        r.risk_level,
        e.status,
        e.onboarding_guide,
        e.hired_at,
        e.offboarded_at,
        e.created_at,
        e.updated_at
    FROM employees e
    JOIN departments d ON d.id = e.department_id
    JOIN roles r ON r.id = e.role_id
"""


def _row_to_employee(row: sqlite3.Row) -> EmployeeResponse:
    """Convert a joined employee SQLite row into an EmployeeResponse model."""
    data = dict(row)
    data["default_apps"] = json.loads(data["default_apps"])
    return EmployeeResponse(**data)


def _fetch_employee_or_404(db: sqlite3.Connection, employee_id: int) -> EmployeeResponse:
    """Fetch a single employee record or raise HTTP 404."""
    row = db.execute(f"{EMPLOYEE_SELECT_SQL} WHERE e.id = ?", (employee_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Employee with id={employee_id} not found.",
        )
    return _row_to_employee(row)


ACCESS_REQUEST_SELECT_SQL = """
    SELECT
        ar.id,
        ar.employee_id,
        e.employee_code,
        e.full_name AS employee_name,
        e.username AS employee_username,
        e.department_id AS current_department_id,
        cd.name AS current_department_name,
        e.role_id AS current_role_id,
        cr.name AS current_role_name,
        ar.requested_role_id,
        rr.name AS requested_role_name,
        rr.department_id AS requested_department_id,
        rd.name AS requested_department_name,
        rr.os_group AS requested_os_group,
        rr.default_apps AS requested_default_apps,
        rr.risk_level AS requested_role_risk_level,
        CASE WHEN e.department_id != rr.department_id THEN 1 ELSE 0 END AS is_cross_department,
        ar.business_justification,
        ar.status,
        ar.risk_score,
        ar.risk_level,
        ar.ai_recommendation,
        ar.ai_analysis,
        ar.least_privilege_notes,
        ar.reviewed_by,
        ar.review_notes,
        ar.requested_at,
        ar.reviewed_at
    FROM access_requests ar
    JOIN employees e ON e.id = ar.employee_id
    JOIN departments cd ON cd.id = e.department_id
    JOIN roles cr ON cr.id = e.role_id
    JOIN roles rr ON rr.id = ar.requested_role_id
    JOIN departments rd ON rd.id = rr.department_id
"""


def _build_risk_warning(
    *,
    is_cross_department: bool,
    risk_level: str | None,
    risk_score: int | None,
) -> str | None:
    """Build a concise risk warning string when elevated or cross-department risk is detected."""
    if risk_level in ("HIGH", "CRITICAL"):
        scope = "lintas divisi " if is_cross_department else ""
        return (
            f"Peringatan Risiko {risk_level} ({risk_score}/100): "
            f"Akses {scope}berisiko tinggi terhadap prinsip least privilege."
        )
    if risk_level == "MEDIUM" or is_cross_department:
        scope = "lintas divisi, " if is_cross_department else ""
        return (
            f"Perlu Peninjauan ({risk_level}, {risk_score}/100): "
            f"Permintaan {scope}memerlukan verifikasi manajer."
        )
    return None


def _row_to_access_request(row: sqlite3.Row) -> AccessRequestResponse:
    """Convert a joined access_requests row into an AccessRequestResponse model."""
    data = dict(row)
    data["requested_default_apps"] = json.loads(data["requested_default_apps"])
    data["is_cross_department"] = bool(data["is_cross_department"])
    notes_raw = data.get("least_privilege_notes")
    data["least_privilege_notes"] = json.loads(notes_raw) if notes_raw else []
    data["risk_warning"] = _build_risk_warning(
        is_cross_department=data["is_cross_department"],
        risk_level=data.get("risk_level"),
        risk_score=data.get("risk_score"),
    )
    return AccessRequestResponse(**data)


def _fetch_access_request_or_404(db: sqlite3.Connection, request_id: int) -> AccessRequestResponse:
    """Fetch a single access request record or raise HTTP 404."""
    row = db.execute(f"{ACCESS_REQUEST_SELECT_SQL} WHERE ar.id = ?", (request_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Access request with id={request_id} not found.",
        )
    return _row_to_access_request(row)


def _validate_department_and_role(
    db: sqlite3.Connection,
    department_id: int,
    role_id: int,
) -> tuple[sqlite3.Row, sqlite3.Row]:
    """Ensure the department and role exist and the role belongs to the department."""
    dept = db.execute(
        "SELECT id, name, code FROM departments WHERE id = ?",
        (department_id,),
    ).fetchone()
    if dept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Department with id={department_id} not found.",
        )

    role = db.execute(
        "SELECT id, department_id, name, os_group, default_apps, risk_level FROM roles WHERE id = ?",
        (role_id,),
    ).fetchone()
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Role with id={role_id} not found.",
        )

    if role["department_id"] != department_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Role '{role['name']}' (id={role_id}) does not belong to "
                f"department '{dept['name']}' (id={department_id})."
            ),
        )

    return dept, role


def _generate_username(db: sqlite3.Connection, full_name: str) -> str:
    """Generate a unique lowercase dot-separated standard username."""
    normalized = unicodedata.normalize("NFKD", full_name).encode("ascii", "ignore").decode("ascii")
    tokens = re.findall(r"[a-z0-9]+", normalized.lower())
    base = ".".join(tokens)[:28].strip(".") or "user"

    candidate = base
    suffix = 2
    while db.execute("SELECT 1 FROM employees WHERE username = ?", (candidate,)).fetchone():
        candidate = f"{base[:24]}{suffix}"
        suffix += 1
    return candidate


def _generate_employee_code(db: sqlite3.Connection) -> str:
    """Generate a unique sequential employee code (e.g., EMP-0001)."""
    next_seq = db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM employees").fetchone()[0]
    while True:
        candidate = f"EMP-{next_seq:04d}"
        if not db.execute("SELECT 1 FROM employees WHERE employee_code = ?", (candidate,)).fetchone():
            return candidate
        next_seq += 1


def _record_audit_log(
    db: sqlite3.Connection,
    *,
    employee_id: int | None,
    action: str,
    actor: str,
    target_username: str | None,
    details: dict[str, object],
    log_status: Literal["SUCCESS", "FAILED", "SIMULATED"],
) -> None:
    """Insert an audit log record using the active database connection."""
    db.execute(
        """
        INSERT INTO audit_logs (employee_id, action, actor, target_username, details, status)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            employee_id,
            action,
            actor,
            target_username,
            json.dumps(details, ensure_ascii=False),
            log_status,
        ),
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and seed master data on application startup."""
    initialize_database()
    yield


app = FastAPI(
    title="Automated IAM & Zero-Touch User Lifecycle Portal",
    description="Zero-touch employee onboarding, cross-department access governance, and offboarding portal.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    _request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Return user-friendly validation errors without raw internal tracebacks."""
    fields = []
    messages = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", []) if part != "body")
        msg = err.get("msg", "Invalid input")
        fields.append({"field": loc or "request", "message": msg})
        messages.append(f"{loc}: {msg}" if loc else msg)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": "VALIDATION_ERROR",
            "detail": "; ".join(messages) if messages else "Data permintaan tidak valid.",
            "fields": fields,
        },
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(
    _request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    """Return consistent JSON structure for HTTP errors."""
    detail = exc.detail if isinstance(exc.detail, str) else "Permintaan tidak dapat diproses."
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": "HTTP_ERROR",
            "status_code": exc.status_code,
            "detail": detail,
        },
    )


@app.exception_handler(sqlite3.IntegrityError)
async def sqlite_integrity_handler(
    _request: Request,
    exc: sqlite3.IntegrityError,
) -> JSONResponse:
    """Hide raw SQL constraint messages behind a clean conflict response."""
    logger.warning("Database integrity error: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={
            "error": "DATA_CONFLICT",
            "detail": "Data bertentangan dengan batasan integritas atau sudah terdaftar.",
        },
    )


@app.exception_handler(sqlite3.Error)
async def sqlite_error_handler(
    _request: Request,
    exc: sqlite3.Error,
) -> JSONResponse:
    """Log database errors internally and return a safe message to clients."""
    logger.exception("Database error occurred: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "DATABASE_ERROR",
            "detail": "Terjadi gangguan pada layanan basis data. Silakan coba kembali.",
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(
    _request: Request,
    exc: Exception,
) -> JSONResponse:
    """Catch unexpected server exceptions so raw tracebacks are never exposed."""
    logger.exception("Unhandled application error: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "INTERNAL_SERVER_ERROR",
            "detail": "Terjadi kesalahan internal pada sistem. Silakan hubungi administrator.",
        },
    )


@app.get("/", response_class=HTMLResponse, tags=["Web Portal"])
def serve_portal() -> HTMLResponse:
    """Serve the HR & IT Collaboration Web Portal."""
    if not INDEX_HTML_PATH.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Portal template not found.",
        )
    return HTMLResponse(content=INDEX_HTML_PATH.read_text(encoding="utf-8"))


@app.get("/api/health", tags=["Health"])
def health_check(db: sqlite3.Connection = Depends(get_db)) -> dict[str, object]:
    """Return service health status, database connectivity, and dry-run mode."""
    db.execute("SELECT 1").fetchone()
    return {
        "status": "ok",
        "service": "Automated IAM & Zero-Touch User Lifecycle Portal",
        "dry_run": DRY_RUN,
        "database": "connected",
    }


@app.get("/api/departments", tags=["Master Data"])
def list_departments(db: sqlite3.Connection = Depends(get_db)) -> list[dict[str, object]]:
    """Return all departments ordered by ID."""
    rows = db.execute(
        """
        SELECT id, name, code, description, created_at
        FROM departments
        ORDER BY id ASC
        """
    ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/roles", tags=["Master Data"])
def list_roles(
    department_id: int | None = Query(default=None, ge=1),
    db: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, object]]:
    """Return roles with department metadata, optionally filtered by department_id."""
    query = """
        SELECT
            r.id,
            r.department_id,
            d.name AS department_name,
            d.code AS department_code,
            r.name,
            r.os_group,
            r.default_apps,
            r.risk_level,
            r.description,
            r.created_at
        FROM roles r
        JOIN departments d ON d.id = r.department_id
    """
    params: tuple[object, ...] = ()
    if department_id is not None:
        query += " WHERE r.department_id = ?"
        params = (department_id,)
    query += " ORDER BY r.department_id ASC, r.id ASC"

    rows = db.execute(query, params).fetchall()
    result: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        item["default_apps"] = json.loads(item["default_apps"])
        result.append(item)
    return result


@app.get("/api/employees", response_model=list[EmployeeResponse], tags=["Employee Lifecycle"])
def list_employees(
    status_filter: Literal["ACTIVE", "INACTIVE"] | None = Query(default=None, alias="status"),
    department_id: int | None = Query(default=None, ge=1),
    db: sqlite3.Connection = Depends(get_db),
) -> list[EmployeeResponse]:
    """List employees with optional status and department filters."""
    conditions: list[str] = []
    params: list[object] = []

    if status_filter is not None:
        conditions.append("e.status = ?")
        params.append(status_filter)
    if department_id is not None:
        conditions.append("e.department_id = ?")
        params.append(department_id)

    where_clause = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = db.execute(
        f"{EMPLOYEE_SELECT_SQL}{where_clause} ORDER BY e.id DESC",
        tuple(params),
    ).fetchall()
    return [_row_to_employee(row) for row in rows]


@app.get("/api/employees/{employee_id}", response_model=EmployeeResponse, tags=["Employee Lifecycle"])
def get_employee(
    employee_id: int,
    db: sqlite3.Connection = Depends(get_db),
) -> EmployeeResponse:
    """Return a single employee profile by ID."""
    return _fetch_employee_or_404(db, employee_id)


@app.post(
    "/api/employees/onboard",
    response_model=EmployeeLifecycleActionResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Employee Lifecycle"],
)
def onboard_employee(
    payload: EmployeeOnboardRequest,
    db: sqlite3.Connection = Depends(get_db),
) -> EmployeeLifecycleActionResponse:
    """Onboard a new employee, provision OS account/group, and record audit logs."""
    dept, role = _validate_department_and_role(db, payload.department_id, payload.role_id)

    username = _generate_username(db, payload.full_name)
    employee_code = _generate_employee_code(db)
    email = payload.email or f"{username}@{DEFAULT_EMAIL_DOMAIN}"

    if db.execute("SELECT 1 FROM employees WHERE email = ?", (email,)).fetchone():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Email '{email}' is already registered to another employee.",
        )

    os_result = provision_user(
        username=username,
        full_name=payload.full_name,
        group_name=role["os_group"],
    )

    if not os_result.success:
        with db:
            _record_audit_log(
                db,
                employee_id=None,
                action="ONBOARD",
                actor=payload.actor,
                target_username=username,
                details={
                    "employee_code": employee_code,
                    "full_name": payload.full_name,
                    "department": dept["name"],
                    "role": role["name"],
                    "os_group": role["os_group"],
                    "error": os_result.stderr,
                },
                log_status="FAILED",
            )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"OS account provisioning failed: {os_result.stderr}",
        )

    default_apps = json.loads(role["default_apps"])
    guide_result = generate_onboarding_guide(
        full_name=payload.full_name,
        username=username,
        department_name=dept["name"],
        role_name=role["name"],
        os_group=role["os_group"],
        default_apps=default_apps,
    )

    with db:
        cursor = db.execute(
            """
            INSERT INTO employees (
                employee_code, full_name, username, email, department_id, role_id, status, onboarding_guide
            )
            VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE', ?)
            """,
            (
                employee_code,
                payload.full_name,
                username,
                email,
                payload.department_id,
                payload.role_id,
                guide_result.guide_text,
            ),
        )
        new_employee_id = cursor.lastrowid
        _record_audit_log(
            db,
            employee_id=new_employee_id,
            action="ONBOARD",
            actor=payload.actor,
            target_username=username,
            details={
                "employee_code": employee_code,
                "full_name": payload.full_name,
                "email": email,
                "department": dept["name"],
                "role": role["name"],
                "os_group": role["os_group"],
                "onboarding_guide_source": guide_result.source,
                "onboarding_guide_model": guide_result.model,
                "dry_run": os_result.dry_run,
                "stdout": os_result.stdout,
            },
            log_status=os_result.status,
        )

    employee = _fetch_employee_or_404(db, new_employee_id)
    return EmployeeLifecycleActionResponse(
        message=f"Employee '{employee.full_name}' ({employee.employee_code}) onboarded successfully.",
        employee=employee,
        os_execution=[os_result],
    )


@app.patch(
    "/api/employees/{employee_id}/transfer",
    response_model=EmployeeLifecycleActionResponse,
    tags=["Employee Lifecycle"],
)
def transfer_employee(
    employee_id: int,
    payload: EmployeeTransferRequest,
    db: sqlite3.Connection = Depends(get_db),
) -> EmployeeLifecycleActionResponse:
    """Transfer an active employee to a new department/role and sync OS group membership."""
    current = _fetch_employee_or_404(db, employee_id)
    if current.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot transfer employee '{current.username}' because status is '{current.status}'.",
        )

    new_dept, new_role = _validate_department_and_role(db, payload.department_id, payload.role_id)

    if current.department_id == payload.department_id and current.role_id == payload.role_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target department and role are identical to the employee's current assignment.",
        )

    os_results: list[ExecutionResult] = []
    final_status: Literal["SUCCESS", "SIMULATED"] = "SIMULATED" if DRY_RUN else "SUCCESS"

    if current.os_group != new_role["os_group"]:
        revoke_result = deprovision_user(
            username=current.username,
            full_name=current.full_name,
            group_name=current.os_group,
            remove_group_only=True,
        )
        os_results.append(revoke_result)
        if not revoke_result.success:
            with db:
                _record_audit_log(
                    db,
                    employee_id=employee_id,
                    action="TRANSFER",
                    actor=payload.actor,
                    target_username=current.username,
                    details={
                        "step": "revoke_old_group",
                        "old_os_group": current.os_group,
                        "new_os_group": new_role["os_group"],
                        "error": revoke_result.stderr,
                    },
                    log_status="FAILED",
                )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to revoke previous OS group '{current.os_group}': {revoke_result.stderr}",
            )

        assign_result = provision_user(
            username=current.username,
            full_name=current.full_name,
            group_name=new_role["os_group"],
        )
        os_results.append(assign_result)
        if not assign_result.success:
            with db:
                _record_audit_log(
                    db,
                    employee_id=employee_id,
                    action="TRANSFER",
                    actor=payload.actor,
                    target_username=current.username,
                    details={
                        "step": "assign_new_group",
                        "old_os_group": current.os_group,
                        "new_os_group": new_role["os_group"],
                        "error": assign_result.stderr,
                    },
                    log_status="FAILED",
                )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to assign new OS group '{new_role['os_group']}': {assign_result.stderr}",
            )
        final_status = assign_result.status

    with db:
        db.execute(
            """
            UPDATE employees
            SET department_id = ?, role_id = ?, updated_at = datetime('now')
            WHERE id = ?
            """,
            (payload.department_id, payload.role_id, employee_id),
        )
        _record_audit_log(
            db,
            employee_id=employee_id,
            action="TRANSFER",
            actor=payload.actor,
            target_username=current.username,
            details={
                "employee_code": current.employee_code,
                "from_department": current.department_name,
                "from_role": current.role_name,
                "from_os_group": current.os_group,
                "to_department": new_dept["name"],
                "to_role": new_role["name"],
                "to_os_group": new_role["os_group"],
                "reason": payload.reason,
                "os_commands": [r.command_str for r in os_results],
            },
            log_status=final_status,
        )

    updated_employee = _fetch_employee_or_404(db, employee_id)
    return EmployeeLifecycleActionResponse(
        message=(
            f"Employee '{updated_employee.full_name}' transferred to "
            f"{updated_employee.department_name} / {updated_employee.role_name}."
        ),
        employee=updated_employee,
        os_execution=os_results,
    )


@app.post(
    "/api/employees/{employee_id}/offboard",
    response_model=EmployeeLifecycleActionResponse,
    tags=["Employee Lifecycle"],
)
def offboard_employee(
    employee_id: int,
    payload: EmployeeOffboardRequest | None = Body(default=None),
    db: sqlite3.Connection = Depends(get_db),
) -> EmployeeLifecycleActionResponse:
    """Offboard an employee, revoke OS groups, disable account, and log audit trail."""
    request_data = payload or EmployeeOffboardRequest()
    current = _fetch_employee_or_404(db, employee_id)

    if current.status == "INACTIVE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Employee '{current.username}' is already offboarded (INACTIVE).",
        )

    approved_group_rows = db.execute(
        """
        SELECT DISTINCT rr.os_group
        FROM access_requests ar
        JOIN roles rr ON rr.id = ar.requested_role_id
        WHERE ar.employee_id = ? AND ar.status = 'APPROVED'
        """,
        (employee_id,),
    ).fetchall()
    groups_to_revoke = [current.os_group]
    for grp_row in approved_group_rows:
        if grp_row["os_group"] not in groups_to_revoke:
            groups_to_revoke.append(grp_row["os_group"])
    group_csv = ",".join(groups_to_revoke)

    os_result = deprovision_user(
        username=current.username,
        full_name=current.full_name,
        group_name=group_csv,
        remove_group_only=False,
    )

    if not os_result.success:
        with db:
            _record_audit_log(
                db,
                employee_id=employee_id,
                action="OFFBOARD",
                actor=request_data.actor,
                target_username=current.username,
                details={
                    "employee_code": current.employee_code,
                    "os_groups": groups_to_revoke,
                    "reason": request_data.reason,
                    "error": os_result.stderr,
                },
                log_status="FAILED",
            )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"OS account deprovisioning failed: {os_result.stderr}",
        )

    with db:
        db.execute(
            """
            UPDATE employees
            SET status = 'INACTIVE',
                offboarded_at = datetime('now'),
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (employee_id,),
        )
        _record_audit_log(
            db,
            employee_id=employee_id,
            action="OFFBOARD",
            actor=request_data.actor,
            target_username=current.username,
            details={
                "employee_code": current.employee_code,
                "full_name": current.full_name,
                "department": current.department_name,
                "role": current.role_name,
                "revoked_os_groups": groups_to_revoke,
                "reason": request_data.reason,
                "dry_run": os_result.dry_run,
                "stdout": os_result.stdout,
            },
            log_status=os_result.status,
        )

    offboarded_employee = _fetch_employee_or_404(db, employee_id)
    return EmployeeLifecycleActionResponse(
        message=f"Employee '{offboarded_employee.full_name}' ({offboarded_employee.employee_code}) offboarded successfully.",
        employee=offboarded_employee,
        os_execution=[os_result],
    )


def _build_audit_log_filters(
    employee_id: int | None,
    action: str | None,
) -> tuple[str, list[object]]:
    """Build SQL WHERE clause and parameter list for audit log queries."""
    conditions: list[str] = []
    params: list[object] = []

    if employee_id is not None:
        conditions.append("a.employee_id = ?")
        params.append(employee_id)
    if action is not None and action.strip():
        conditions.append("a.action = ?")
        params.append(action.strip().upper())

    where_clause = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    return where_clause, params


def _sanitize_csv_cell(value: object) -> str:
    """Neutralize leading spreadsheet formula characters when exporting CSV cells."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


@app.get("/api/audit-logs", response_model=list[AuditLogResponse], tags=["Audit & Governance"])
def list_audit_logs(
    employee_id: int | None = Query(default=None, ge=1),
    action: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: sqlite3.Connection = Depends(get_db),
) -> list[AuditLogResponse]:
    """Return audit logs ordered from newest to oldest."""
    where_clause, params = _build_audit_log_filters(employee_id, action)
    params.append(limit)

    rows = db.execute(
        f"""
        SELECT a.id, a.employee_id, a.action, a.actor, a.target_username, a.details, a.status, a.created_at
        FROM audit_logs a
        {where_clause}
        ORDER BY a.id DESC
        LIMIT ?
        """,
        tuple(params),
    ).fetchall()
    return [AuditLogResponse(**dict(row)) for row in rows]


@app.get("/api/audit-logs/export", tags=["Audit & Governance"])
def export_audit_logs_csv(
    employee_id: int | None = Query(default=None, ge=1),
    action: str | None = Query(default=None),
    db: sqlite3.Connection = Depends(get_db),
) -> StreamingResponse:
    """Export security audit logs as a downloadable UTF-8 CSV compliance report."""
    where_clause, params = _build_audit_log_filters(employee_id, action)
    rows = db.execute(
        f"""
        SELECT
            a.id,
            a.created_at,
            a.action,
            a.actor,
            a.employee_id,
            e.employee_code,
            e.full_name AS employee_name,
            a.target_username,
            a.status,
            a.details
        FROM audit_logs a
        LEFT JOIN employees e ON e.id = a.employee_id
        {where_clause}
        ORDER BY a.id DESC
        """,
        tuple(params),
    ).fetchall()

    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "ID",
            "Timestamp (UTC)",
            "Action",
            "Actor",
            "Employee ID",
            "Employee Code",
            "Employee Name",
            "Target Username",
            "Status",
            "Details",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                _sanitize_csv_cell(row["id"]),
                _sanitize_csv_cell(row["created_at"]),
                _sanitize_csv_cell(row["action"]),
                _sanitize_csv_cell(row["actor"]),
                _sanitize_csv_cell(row["employee_id"]),
                _sanitize_csv_cell(row["employee_code"]),
                _sanitize_csv_cell(row["employee_name"]),
                _sanitize_csv_cell(row["target_username"]),
                _sanitize_csv_cell(row["status"]),
                _sanitize_csv_cell(row["details"]),
            ]
        )

    buffer.seek(0)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"iam_audit_logs_{timestamp}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post(
    "/api/access-requests",
    response_model=AccessRequestResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Access Governance"],
)
def create_access_request(
    payload: AccessRequestCreate,
    db: sqlite3.Connection = Depends(get_db),
) -> AccessRequestResponse:
    """Submit an additional role request and evaluate least-privilege risk via AI advisor."""
    employee = _fetch_employee_or_404(db, payload.employee_id)
    if employee.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Employee '{employee.username}' is INACTIVE and cannot request additional access.",
        )

    requested_role = db.execute(
        """
        SELECT
            r.id,
            r.department_id,
            d.name AS department_name,
            r.name,
            r.os_group,
            r.default_apps,
            r.risk_level
        FROM roles r
        JOIN departments d ON d.id = r.department_id
        WHERE r.id = ?
        """,
        (payload.requested_role_id,),
    ).fetchone()
    if requested_role is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Role with id={payload.requested_role_id} not found.",
        )

    if employee.role_id == payload.requested_role_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Employee '{employee.username}' already holds role '{requested_role['name']}'.",
        )

    existing_active_req = db.execute(
        """
        SELECT id, status
        FROM access_requests
        WHERE employee_id = ? AND requested_role_id = ? AND status IN ('PENDING', 'APPROVED')
        ORDER BY id DESC
        LIMIT 1
        """,
        (payload.employee_id, payload.requested_role_id),
    ).fetchone()
    if existing_active_req is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"An access request (id={existing_active_req['id']}) for this role already exists "
                f"with status '{existing_active_req['status']}'."
            ),
        )

    requested_apps = json.loads(requested_role["default_apps"])
    assessment = evaluate_access_risk(
        employee_name=employee.full_name,
        current_department=employee.department_name,
        current_role=employee.role_name,
        current_apps=employee.default_apps,
        current_risk_level=employee.risk_level,
        requested_department=requested_role["department_name"],
        requested_role=requested_role["name"],
        requested_apps=requested_apps,
        requested_risk_level=requested_role["risk_level"],
        business_justification=payload.business_justification,
    )

    with db:
        cursor = db.execute(
            """
            INSERT INTO access_requests (
                employee_id,
                requested_role_id,
                business_justification,
                status,
                risk_score,
                risk_level,
                ai_recommendation,
                ai_analysis,
                least_privilege_notes
            )
            VALUES (?, ?, ?, 'PENDING', ?, ?, ?, ?, ?)
            """,
            (
                payload.employee_id,
                payload.requested_role_id,
                payload.business_justification,
                assessment.risk_score,
                assessment.risk_level,
                assessment.recommendation,
                assessment.analysis,
                json.dumps(assessment.least_privilege_notes, ensure_ascii=False),
            ),
        )
        new_request_id = cursor.lastrowid
        _record_audit_log(
            db,
            employee_id=employee.id,
            action="ACCESS_REQUEST_CREATED",
            actor=payload.actor,
            target_username=employee.username,
            details={
                "request_id": new_request_id,
                "requested_role": requested_role["name"],
                "requested_department": requested_role["department_name"],
                "requested_os_group": requested_role["os_group"],
                "cross_department": employee.department_id != requested_role["department_id"],
                "risk_score": assessment.risk_score,
                "risk_level": assessment.risk_level,
                "ai_recommendation": assessment.recommendation,
                "ai_source": assessment.source,
            },
            log_status="SUCCESS",
        )

    return _fetch_access_request_or_404(db, new_request_id)


@app.get(
    "/api/access-requests",
    response_model=list[AccessRequestResponse],
    tags=["Access Governance"],
)
def list_access_requests(
    status_filter: Literal["PENDING", "APPROVED", "REJECTED"] | None = Query(
        default=None, alias="status"
    ),
    employee_id: int | None = Query(default=None, ge=1),
    db: sqlite3.Connection = Depends(get_db),
) -> list[AccessRequestResponse]:
    """List access requests (pending queue and review history) with AI risk details."""
    conditions: list[str] = []
    params: list[object] = []

    if status_filter is not None:
        conditions.append("ar.status = ?")
        params.append(status_filter)
    if employee_id is not None:
        conditions.append("ar.employee_id = ?")
        params.append(employee_id)

    where_clause = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = db.execute(
        f"""
        {ACCESS_REQUEST_SELECT_SQL}
        {where_clause}
        ORDER BY CASE WHEN ar.status = 'PENDING' THEN 0 ELSE 1 END ASC, ar.id DESC
        """,
        tuple(params),
    ).fetchall()
    return [_row_to_access_request(row) for row in rows]


@app.post(
    "/api/access-requests/{request_id}/review",
    response_model=AccessRequestReviewResponse,
    tags=["Access Governance"],
)
def review_access_request(
    request_id: int,
    payload: AccessRequestReview,
    db: sqlite3.Connection = Depends(get_db),
) -> AccessRequestReviewResponse:
    """Approve or reject a pending access request and provision OS group on approval."""
    access_req = _fetch_access_request_or_404(db, request_id)
    if access_req.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Access request id={request_id} has already been reviewed ({access_req.status}).",
        )

    employee = _fetch_employee_or_404(db, access_req.employee_id)
    os_results: list[ExecutionResult] = []

    if payload.decision == "APPROVED":
        if employee.status != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot approve request because employee '{employee.username}' is INACTIVE.",
            )

        os_result = provision_user(
            username=employee.username,
            full_name=employee.full_name,
            group_name=access_req.requested_os_group,
        )
        os_results.append(os_result)

        if not os_result.success:
            with db:
                _record_audit_log(
                    db,
                    employee_id=employee.id,
                    action="ACCESS_REQUEST_APPROVED",
                    actor=payload.reviewed_by,
                    target_username=employee.username,
                    details={
                        "request_id": request_id,
                        "requested_role": access_req.requested_role_name,
                        "requested_os_group": access_req.requested_os_group,
                        "error": os_result.stderr,
                    },
                    log_status="FAILED",
                )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"OS group provisioning failed: {os_result.stderr}",
            )

        audit_action = "ACCESS_REQUEST_APPROVED"
        audit_status = os_result.status
        response_message = (
            f"Access request #{request_id} approved and group '{access_req.requested_os_group}' "
            f"provisioned for '{employee.username}'."
        )
    else:
        audit_action = "ACCESS_REQUEST_REJECTED"
        audit_status = "SUCCESS"
        response_message = f"Access request #{request_id} rejected by {payload.reviewed_by}."

    with db:
        db.execute(
            """
            UPDATE access_requests
            SET status = ?,
                reviewed_by = ?,
                review_notes = ?,
                reviewed_at = datetime('now')
            WHERE id = ?
            """,
            (
                payload.decision,
                payload.reviewed_by,
                payload.review_notes,
                request_id,
            ),
        )
        _record_audit_log(
            db,
            employee_id=employee.id,
            action=audit_action,
            actor=payload.reviewed_by,
            target_username=employee.username,
            details={
                "request_id": request_id,
                "decision": payload.decision,
                "requested_role": access_req.requested_role_name,
                "requested_department": access_req.requested_department_name,
                "requested_os_group": access_req.requested_os_group,
                "risk_score": access_req.risk_score,
                "risk_level": access_req.risk_level,
                "review_notes": payload.review_notes,
                "os_stdout": os_results[0].stdout if os_results else None,
            },
            log_status=audit_status,
        )

    updated_request = _fetch_access_request_or_404(db, request_id)
    return AccessRequestReviewResponse(
        message=response_message,
        access_request=updated_request,
        os_execution=os_results,
    )

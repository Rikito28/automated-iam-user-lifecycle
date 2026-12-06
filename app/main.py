from contextlib import asynccontextmanager
import json
import os
import re
import sqlite3
from typing import Literal
import unicodedata

from dotenv import load_dotenv
from fastapi import Body, Depends, FastAPI, HTTPException, Query, status

from app.database import get_db, initialize_database
from app.schemas import (
    AuditLogResponse,
    EmployeeLifecycleActionResponse,
    EmployeeOffboardRequest,
    EmployeeOnboardRequest,
    EmployeeResponse,
    EmployeeTransferRequest,
)
from app.services.ai_advisor import generate_onboarding_guide
from app.services.os_executor import ExecutionResult, deprovision_user, provision_user

load_dotenv()

DRY_RUN = os.getenv("DRY_RUN", "True").strip().lower() in ("true", "1", "yes")
DEFAULT_EMAIL_DOMAIN = os.getenv("COMPANY_EMAIL_DOMAIN", "corp.local").strip() or "corp.local"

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

    os_result = deprovision_user(
        username=current.username,
        full_name=current.full_name,
        group_name=current.os_group,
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
                    "os_group": current.os_group,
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
                "revoked_os_group": current.os_group,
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


@app.get("/api/audit-logs", response_model=list[AuditLogResponse], tags=["Audit & Governance"])
def list_audit_logs(
    employee_id: int | None = Query(default=None, ge=1),
    action: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: sqlite3.Connection = Depends(get_db),
) -> list[AuditLogResponse]:
    """Return audit logs ordered from newest to oldest."""
    conditions: list[str] = []
    params: list[object] = []

    if employee_id is not None:
        conditions.append("employee_id = ?")
        params.append(employee_id)
    if action is not None and action.strip():
        conditions.append("action = ?")
        params.append(action.strip().upper())

    where_clause = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(limit)

    rows = db.execute(
        f"""
        SELECT id, employee_id, action, actor, target_username, details, status, created_at
        FROM audit_logs
        {where_clause}
        ORDER BY id DESC
        LIMIT ?
        """,
        tuple(params),
    ).fetchall()
    return [AuditLogResponse(**dict(row)) for row in rows]

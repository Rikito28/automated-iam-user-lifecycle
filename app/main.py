from contextlib import asynccontextmanager
import json
import os
import sqlite3

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Query

from app.database import get_db, initialize_database

load_dotenv()

DRY_RUN = os.getenv("DRY_RUN", "True").strip().lower() in ("true", "1", "yes")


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

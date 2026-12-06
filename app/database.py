"""SQLite database initialization, connection helpers, and initial seeding."""

from collections.abc import Generator
import json
import os
from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "iam_portal.db"


def get_db_path() -> Path:
    """Return the configured SQLite database file path."""
    env_path = os.getenv("DATABASE_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with Row factory and foreign key enforcement."""
    target_path = db_path or get_db_path()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def get_db() -> Generator[sqlite3.Connection, None, None]:
    """Yield a managed SQLite connection for FastAPI dependency injection."""
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    code TEXT NOT NULL UNIQUE,
    description TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    department_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    os_group TEXT NOT NULL,
    default_apps TEXT NOT NULL,
    risk_level TEXT NOT NULL CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    description TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE RESTRICT,
    UNIQUE (department_id, name)
);

CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_code TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    username TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    department_id INTEGER NOT NULL,
    role_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'INACTIVE')),
    onboarding_guide TEXT,
    hired_at TEXT NOT NULL DEFAULT (datetime('now')),
    offboarded_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE RESTRICT,
    FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS access_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL,
    requested_role_id INTEGER NOT NULL,
    business_justification TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    risk_score INTEGER CHECK (risk_score IS NULL OR (risk_score >= 0 AND risk_score <= 100)),
    risk_level TEXT CHECK (risk_level IS NULL OR risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    ai_recommendation TEXT CHECK (
        ai_recommendation IS NULL OR ai_recommendation IN ('APPROVE', 'REVIEW_CAREFULLY', 'REJECT')
    ),
    ai_analysis TEXT,
    least_privilege_notes TEXT,
    reviewed_by TEXT,
    review_notes TEXT,
    requested_at TEXT NOT NULL DEFAULT (datetime('now')),
    reviewed_at TEXT,
    FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE,
    FOREIGN KEY (requested_role_id) REFERENCES roles(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'SYSTEM',
    target_username TEXT,
    details TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'SUCCESS' CHECK (status IN ('SUCCESS', 'FAILED', 'SIMULATED')),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_roles_department_id ON roles(department_id);
CREATE INDEX IF NOT EXISTS idx_employees_department_id ON employees(department_id);
CREATE INDEX IF NOT EXISTS idx_employees_role_id ON employees(role_id);
CREATE INDEX IF NOT EXISTS idx_employees_status ON employees(status);
CREATE INDEX IF NOT EXISTS idx_access_requests_status ON access_requests(status);
CREATE INDEX IF NOT EXISTS idx_audit_logs_employee_id ON audit_logs(employee_id);
"""

SEED_DEPARTMENTS: list[dict[str, object]] = [
    {
        "name": "Teknologi Informasi",
        "code": "IT",
        "description": "Pengelolaan infrastruktur sistem, keamanan siber, dan pengembangan perangkat lunak.",
        "roles": [
            {
                "name": "IT Administrator",
                "os_group": "iam-it-admins",
                "default_apps": [
                    "Active Directory",
                    "Microsoft 365 Admin",
                    "AWS Console",
                    "Jira",
                    "VPN",
                ],
                "risk_level": "CRITICAL",
                "description": "Hak akses administratif penuh untuk manajemen identitas dan infrastruktur.",
            },
            {
                "name": "Software Engineer",
                "os_group": "iam-engineering",
                "default_apps": ["GitHub", "Jira", "Docker Hub", "VS Code", "Slack"],
                "risk_level": "MEDIUM",
                "description": "Akses repositori kode sumber, pelacak isu, dan lingkungan pengembangan.",
            },
            {
                "name": "IT Support Specialist",
                "os_group": "iam-it-support",
                "default_apps": ["ServiceNow", "Microsoft 365", "TeamViewer", "Slack"],
                "risk_level": "MEDIUM",
                "description": "Dukungan teknis meja layanan dan pemecahan masalah perangkat pengguna.",
            },
        ],
    },
    {
        "name": "Keuangan",
        "code": "FIN",
        "description": "Pengelolaan anggaran, akuntansi, penggajian, dan pelaporan keuangan perusahaan.",
        "roles": [
            {
                "name": "Finance Manager",
                "os_group": "iam-finance-admins",
                "default_apps": [
                    "SAP ERP",
                    "NetSuite",
                    "Corporate Banking Portal",
                    "Microsoft 365",
                ],
                "risk_level": "HIGH",
                "description": "Persetujuan transaksi keuangan, rekonsiliasi bank, dan kontrol ERP.",
            },
            {
                "name": "Financial Analyst",
                "os_group": "iam-finance",
                "default_apps": ["SAP ERP", "Excel", "Power BI", "Microsoft 365"],
                "risk_level": "MEDIUM",
                "description": "Analisis laporan keuangan, pemodelan anggaran, dan intelijen bisnis.",
            },
            {
                "name": "Payroll Specialist",
                "os_group": "iam-payroll",
                "default_apps": ["Workday Payroll", "SAP ERP", "Microsoft 365"],
                "risk_level": "HIGH",
                "description": "Pemrosesan gaji karyawan dan pengelolaan data kompensasi sensitif.",
            },
        ],
    },
    {
        "name": "Sumber Daya Manusia",
        "code": "HR",
        "description": "Rekrutmen, administrasi kepegawaian, orientasi karyawan, dan hubungan industrial.",
        "roles": [
            {
                "name": "HR Manager",
                "os_group": "iam-hr-admins",
                "default_apps": [
                    "Workday HRIS",
                    "BambooHR",
                    "LinkedIn Recruiter",
                    "Microsoft 365",
                ],
                "risk_level": "HIGH",
                "description": "Akses penuh data personalia karyawan dan persetujuan siklus hidup SDM.",
            },
            {
                "name": "Talent Acquisition Specialist",
                "os_group": "iam-hr-recruiting",
                "default_apps": [
                    "Greenhouse ATS",
                    "LinkedIn Recruiter",
                    "Slack",
                    "Microsoft 365",
                ],
                "risk_level": "LOW",
                "description": "Pengelolaan kandidat rekrutmen dan penjadwalan wawancara.",
            },
            {
                "name": "HR Generalist",
                "os_group": "iam-hr-staff",
                "default_apps": ["BambooHR", "DocuSign", "Slack", "Microsoft 365"],
                "risk_level": "MEDIUM",
                "description": "Operasional harian SDM, kontrak kerja, dan administrasi karyawan.",
            },
        ],
    },
    {
        "name": "Pemasaran",
        "code": "MKT",
        "description": "Strategi merek, kampanye digital, konten kreatif, dan analitik akuisisi pasar.",
        "roles": [
            {
                "name": "Marketing Manager",
                "os_group": "iam-marketing-leads",
                "default_apps": [
                    "HubSpot",
                    "Google Analytics",
                    "Meta Business Suite",
                    "Canva",
                    "Slack",
                ],
                "risk_level": "MEDIUM",
                "description": "Manajemen kampanye lintas kanal, anggaran iklan, dan CRM pemasaran.",
            },
            {
                "name": "Digital Marketing Specialist",
                "os_group": "iam-marketing",
                "default_apps": [
                    "HubSpot",
                    "Google Ads",
                    "Google Analytics",
                    "Canva",
                    "Slack",
                ],
                "risk_level": "LOW",
                "description": "Eksekusi kampanye iklan digital dan pemantauan konversi.",
            },
            {
                "name": "Content Strategist",
                "os_group": "iam-content",
                "default_apps": ["Notion", "Figma", "Canva", "WordPress", "Slack"],
                "risk_level": "LOW",
                "description": "Perencanaan editorial, publikasi konten, dan kolaborasi aset kreatif.",
            },
        ],
    },
]


def init_db(db_path: Path | None = None) -> None:
    """Create all database tables and indexes if they do not already exist."""
    conn = get_connection(db_path)
    try:
        with conn:
            conn.executescript(SCHEMA_SQL)
            # executescript commits implicitly and resets connection state;
            # re-enable foreign_keys on this connection if reused.
            conn.execute("PRAGMA foreign_keys = ON;")
            columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(employees)").fetchall()
            }
            if "employee_code" not in columns:
                conn.execute("ALTER TABLE employees ADD COLUMN employee_code TEXT")
                conn.execute(
                    "UPDATE employees SET employee_code = printf('EMP-%04d', id) WHERE employee_code IS NULL"
                )
                conn.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_employees_employee_code ON employees(employee_code)"
                )
            ar_columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(access_requests)").fetchall()
            }
            if "ai_recommendation" not in ar_columns:
                conn.execute("ALTER TABLE access_requests ADD COLUMN ai_recommendation TEXT")
            if "least_privilege_notes" not in ar_columns:
                conn.execute("ALTER TABLE access_requests ADD COLUMN least_privilege_notes TEXT")
    finally:
        conn.close()


def seed_initial_data(db_path: Path | None = None) -> bool:
    """Populate initial departments and role matrix when the database is empty."""
    conn = get_connection(db_path)
    try:
        dept_count = conn.execute("SELECT COUNT(*) FROM departments").fetchone()[0]
        if dept_count > 0:
            return False

        with conn:
            for dept in SEED_DEPARTMENTS:
                cursor = conn.execute(
                    """
                    INSERT INTO departments (name, code, description)
                    VALUES (?, ?, ?)
                    """,
                    (dept["name"], dept["code"], dept["description"]),
                )
                department_id = cursor.lastrowid
                for role in dept["roles"]:  # type: ignore[index]
                    conn.execute(
                        """
                        INSERT INTO roles (
                            department_id, name, os_group, default_apps, risk_level, description
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            department_id,
                            role["name"],
                            role["os_group"],
                            json.dumps(role["default_apps"]),
                            role["risk_level"],
                            role["description"],
                        ),
                    )
        return True
    finally:
        conn.close()


def initialize_database(db_path: Path | None = None) -> bool:
    """Initialize schema and seed master data if needed. Returns True if seeded."""
    init_db(db_path)
    return seed_initial_data(db_path)

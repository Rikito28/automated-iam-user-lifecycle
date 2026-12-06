"""AI governance advisor powered by Google Gemini API with safe deterministic fallbacks."""

import logging
import os
from typing import Literal

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
PLACEHOLDER_KEYS = {
    "",
    "your_gemini_api_key_here",
    "your-api-key",
    "changeme",
    "none",
}

RiskLevel = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
RecommendationType = Literal["APPROVE", "REVIEW_CAREFULLY", "REJECT"]


class OnboardingGuideSchema(BaseModel):
    """Structured JSON schema expected from Gemini for employee onboarding guides."""

    greeting: str
    role_overview: str
    application_setup: list[str]
    first_week_checklist: list[str]
    security_best_practices: list[str]


class OnboardingGuideResult(BaseModel):
    """Result wrapper containing formatted onboarding text and structured metadata."""

    guide_text: str
    structured: OnboardingGuideSchema
    source: Literal["gemini", "fallback"]
    model: str


class AccessRiskSchema(BaseModel):
    """Structured JSON schema expected from Gemini for least-privilege risk analysis."""

    risk_score: int = Field(..., ge=0, le=100)
    risk_level: RiskLevel
    recommendation: RecommendationType
    analysis: str
    least_privilege_notes: list[str]


class AccessRiskAssessment(BaseModel):
    """Structured access risk evaluation returned to API callers."""

    risk_score: int = Field(..., ge=0, le=100)
    risk_level: RiskLevel
    recommendation: RecommendationType
    analysis: str
    least_privilege_notes: list[str]
    source: Literal["gemini", "fallback"]
    model: str


def _get_configured_api_key() -> str | None:
    """Return a usable GEMINI_API_KEY, or None if missing/placeholder."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if key.lower() in PLACEHOLDER_KEYS:
        return None
    return key


def _get_model_name() -> str:
    """Return configured Gemini model name."""
    return os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL


def format_onboarding_guide(
    structured: OnboardingGuideSchema,
    *,
    full_name: str,
    role_name: str,
    department_name: str,
) -> str:
    """Format structured onboarding sections into clean Markdown text for storage and preview."""
    apps_block = "\n".join(f"- {item}" for item in structured.application_setup)
    steps_block = "\n".join(
        f"{idx}. {step}" for idx, step in enumerate(structured.first_week_checklist, start=1)
    )
    security_block = "\n".join(f"- {tip}" for tip in structured.security_best_practices)

    return (
        f"### Panduan Orientasi Personal: {full_name}\n"
        f"**Jabatan:** {role_name} | **Divisi:** {department_name}\n\n"
        f"{structured.greeting}\n\n"
        f"**Ringkasan Peran**\n{structured.role_overview}\n\n"
        f"**Pengaturan Aplikasi Bawaan**\n{apps_block}\n\n"
        f"**Daftar Tugas Minggu Pertama**\n{steps_block}\n\n"
        f"**Praktik Keamanan Informasi**\n{security_block}"
    )


def _fallback_onboarding_guide(
    *,
    full_name: str,
    username: str,
    department_name: str,
    role_name: str,
    os_group: str,
    default_apps: list[str],
) -> OnboardingGuideSchema:
    """Generate a deterministic personalized onboarding guide when Gemini is unavailable."""
    apps = default_apps or ["Microsoft 365", "Slack"]
    app_steps = [
        f"Masuk dan verifikasi akses awal pada aplikasi **{app}** menggunakan akun `{username}`."
        for app in apps
    ]

    return OnboardingGuideSchema(
        greeting=(
            f"Selamat datang di tim **{department_name}**, {full_name}! "
            f"Akun identitas Anda (`{username}`) telah disiapkan pada grup sistem `{os_group}`."
        ),
        role_overview=(
            f"Sebagai **{role_name}** di divisi **{department_name}**, Anda dibekali hak akses standar "
            f"berbasis prinsip *least privilege* untuk mendukung operasional harian melalui "
            f"{len(apps)} aplikasi bawaan."
        ),
        application_setup=app_steps,
        first_week_checklist=[
            "Aktifkan autentikasi multi-faktor (MFA) pada akun perusahaan di hari pertama.",
            f"Ikuti sesi orientasi divisi {department_name} dan sinkronisasi alur kerja bersama manajer.",
            f"Pastikan seluruh aplikasi utama ({', '.join(apps)}) dapat diakses tanpa kendala.",
            "Laporkan segera ke tim IT Support apabila memerlukan akses tambahan lintas sistem.",
        ],
        security_best_practices=[
            "Jangan pernah membagikan kredensial, token akses, atau kode OTP kepada siapa pun.",
            "Kunci layar perangkat setiap kali meninggalkan meja kerja dan gunakan koneksi VPN saat bekerja jarak jauh.",
            "Gunakan hanya perangkat lunak yang disetujui perusahaan serta ajukan akses tambahan melalui portal persetujuan resmi.",
        ],
    )


def _score_to_risk_level(score: int) -> RiskLevel:
    """Map numeric risk score (0-100) to categorical risk level."""
    if score >= 80:
        return "CRITICAL"
    if score >= 60:
        return "HIGH"
    if score >= 35:
        return "MEDIUM"
    return "LOW"


def _fallback_access_risk(
    *,
    employee_name: str,
    current_department: str,
    current_role: str,
    current_risk_level: str,
    requested_department: str,
    requested_role: str,
    requested_risk_level: str,
    requested_apps: list[str],
    business_justification: str,
) -> AccessRiskSchema:
    """Deterministic least-privilege risk evaluator used when Gemini API is unavailable."""
    base_scores = {"LOW": 15, "MEDIUM": 35, "HIGH": 60, "CRITICAL": 75}
    score = base_scores.get(requested_risk_level.upper(), 40)

    cross_department = current_department.strip().lower() != requested_department.strip().lower()
    notes: list[str] = []

    if cross_department:
        score += 20
        notes.append(
            f"Permintaan bersifat lintas divisi ({current_department} -> {requested_department}), "
            "sehingga berpotensi melanggar batas pemisahan tugas (Segregation of Duties)."
        )
    else:
        notes.append(
            f"Permintaan masih berada di dalam divisi yang sama ({current_department})."
        )

    sensitive_keywords = ("admin", "payroll", "banking", "erp", "aws", "active directory", "hris")
    matched_sensitive = [
        app for app in requested_apps if any(kw in app.lower() for kw in sensitive_keywords)
    ]
    if matched_sensitive:
        score += 10
        notes.append(
            f"Peran tujuan mencakup aplikasi sensitif: {', '.join(matched_sensitive)}."
        )

    justification_clean = business_justification.strip()
    if len(justification_clean) < 15:
        score += 10
        notes.append("Alasan bisnis terlalu singkat dan perlu klarifikasi tambahan sebelum disetujui.")
    else:
        notes.append("Alasan bisnis telah disertakan namun tetap memerlukan verifikasi ruang lingkup dan durasi akses.")

    score = max(0, min(100, score))
    risk_level = _score_to_risk_level(score)

    if risk_level in ("HIGH", "CRITICAL"):
        recommendation: RecommendationType = "REJECT" if cross_department and score >= 80 else "REVIEW_CAREFULLY"
    elif risk_level == "MEDIUM":
        recommendation = "REVIEW_CAREFULLY"
    else:
        recommendation = "APPROVE"

    scope_label = "lintas divisi" if cross_department else "internal divisi"
    analysis = (
        f"Evaluasi prinsip hak akses minimum (fallback): Karyawan {employee_name} "
        f"({current_role} - {current_department}, risiko awal {current_risk_level}) "
        f"mengajukan akses {scope_label} sebagai {requested_role} ({requested_department}, "
        f"risiko peran {requested_risk_level}). Skor risiko dinilai {score}/100 ({risk_level}). "
        + ("Diperlukan peninjauan ketat manajer dan administrator IT serta pembatasan masa berlaku akses."
           if risk_level in ("HIGH", "CRITICAL")
           else "Risiko tergolong terkendali apabila sesuai kebutuhan tugas operasional.")
    )

    return AccessRiskSchema(
        risk_score=score,
        risk_level=risk_level,
        recommendation=recommendation,
        analysis=analysis,
        least_privilege_notes=notes,
    )


def _call_gemini_structured(
    *,
    system_instruction: str,
    prompt: str,
    schema: type[BaseModel],
    model_name: str,
    api_key: str,
) -> BaseModel:
    """Call Google Gemini API and validate structured JSON output against a Pydantic schema."""
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=20000),
    )
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.2,
            response_mime_type="application/json",
            response_schema=schema,
        ),
    )
    if not response.text:
        raise ValueError("Empty response returned from Gemini API.")
    return schema.model_validate_json(response.text)


def generate_onboarding_guide(
    *,
    full_name: str,
    username: str,
    department_name: str,
    role_name: str,
    os_group: str,
    default_apps: list[str],
) -> OnboardingGuideResult:
    """Generate a personalized onboarding guide via Gemini API with safe fallback."""
    model_name = _get_model_name()
    api_key = _get_configured_api_key()

    if api_key:
        system_instruction = (
            "Anda adalah asisten IT Onboarding & Security Governance perusahaan. "
            "Buat panduan orientasi karyawan baru berbahasa Indonesia yang ringkas, praktis, "
            "dan sesuai jabatan, divisi, serta aplikasi bawaan mereka dalam format JSON terstruktur."
        )
        prompt = (
            f"Buat panduan orientasi personal untuk karyawan baru:\n"
            f"- Nama Lengkap: {full_name}\n"
            f"- Username: {username}\n"
            f"- Divisi: {department_name}\n"
            f"- Jabatan/Peran: {role_name}\n"
            f"- Grup OS: {os_group}\n"
            f"- Aplikasi Bawaan: {', '.join(default_apps) if default_apps else 'Standar Perusahaan'}\n\n"
            "Isi setiap bagian secara spesifik terhadap jabatan dan aplikasi tersebut."
        )
        try:
            structured = _call_gemini_structured(
                system_instruction=system_instruction,
                prompt=prompt,
                schema=OnboardingGuideSchema,
                model_name=model_name,
                api_key=api_key,
            )
            assert isinstance(structured, OnboardingGuideSchema)
            guide_text = format_onboarding_guide(
                structured,
                full_name=full_name,
                role_name=role_name,
                department_name=department_name,
            )
            return OnboardingGuideResult(
                guide_text=guide_text,
                structured=structured,
                source="gemini",
                model=model_name,
            )
        except Exception as exc:
            logger.warning("Gemini onboarding guide failed, using fallback: %s", exc)

    structured = _fallback_onboarding_guide(
        full_name=full_name,
        username=username,
        department_name=department_name,
        role_name=role_name,
        os_group=os_group,
        default_apps=default_apps,
    )
    guide_text = format_onboarding_guide(
        structured,
        full_name=full_name,
        role_name=role_name,
        department_name=department_name,
    )
    return OnboardingGuideResult(
        guide_text=guide_text,
        structured=structured,
        source="fallback",
        model="deterministic-fallback",
    )


def evaluate_access_risk(
    *,
    employee_name: str,
    current_department: str,
    current_role: str,
    current_apps: list[str],
    current_risk_level: str,
    requested_department: str,
    requested_role: str,
    requested_apps: list[str],
    requested_risk_level: str,
    business_justification: str,
) -> AccessRiskAssessment:
    """Evaluate least-privilege risk of an access request via Gemini API with safe fallback."""
    model_name = _get_model_name()
    api_key = _get_configured_api_key()

    if api_key:
        system_instruction = (
            "Anda adalah analis keamanan IAM yang mengevaluasi pengajuan hak akses berdasarkan "
            "prinsip least privilege dan Segregation of Duties (SoD). "
            "Berikan penilaian risiko objektif berbahasa Indonesia dalam format JSON terstruktur."
        )
        prompt = (
            "Evaluasi permintaan hak akses berikut:\n"
            f"- Karyawan: {employee_name}\n"
            f"- Divisi Asli: {current_department}\n"
            f"- Peran Asli: {current_role} (tingkat risiko bawaan: {current_risk_level})\n"
            f"- Aplikasi Asli: {', '.join(current_apps) if current_apps else '-'}\n"
            f"- Divisi Diminta: {requested_department}\n"
            f"- Peran Diminta: {requested_role} (tingkat risiko bawaan: {requested_risk_level})\n"
            f"- Aplikasi Peran Diminta: {', '.join(requested_apps) if requested_apps else '-'}\n"
            f"- Alasan Bisnis: {business_justification}\n\n"
            "Tentukan risk_score (0-100), risk_level (LOW/MEDIUM/HIGH/CRITICAL), "
            "recommendation (APPROVE/REVIEW_CAREFULLY/REJECT), analysis (penjelasan objektif), "
            "dan least_privilege_notes (daftar poin kontrol keamanan)."
        )
        try:
            structured = _call_gemini_structured(
                system_instruction=system_instruction,
                prompt=prompt,
                schema=AccessRiskSchema,
                model_name=model_name,
                api_key=api_key,
            )
            assert isinstance(structured, AccessRiskSchema)
            return AccessRiskAssessment(
                risk_score=structured.risk_score,
                risk_level=structured.risk_level,
                recommendation=structured.recommendation,
                analysis=structured.analysis,
                least_privilege_notes=structured.least_privilege_notes,
                source="gemini",
                model=model_name,
            )
        except Exception as exc:
            logger.warning("Gemini access risk evaluation failed, using fallback: %s", exc)

    fallback = _fallback_access_risk(
        employee_name=employee_name,
        current_department=current_department,
        current_role=current_role,
        current_risk_level=current_risk_level,
        requested_department=requested_department,
        requested_role=requested_role,
        requested_risk_level=requested_risk_level,
        requested_apps=requested_apps,
        business_justification=business_justification,
    )
    return AccessRiskAssessment(
        risk_score=fallback.risk_score,
        risk_level=fallback.risk_level,
        recommendation=fallback.recommendation,
        analysis=fallback.analysis,
        least_privilege_notes=fallback.least_privilege_notes,
        source="fallback",
        model="deterministic-fallback",
    )

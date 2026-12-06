import os
from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv()

DRY_RUN = os.getenv("DRY_RUN", "True").strip().lower() in ("true", "1", "yes")

app = FastAPI(
    title="Automated IAM & Zero-Touch User Lifecycle Portal",
    description="Zero-touch employee onboarding, cross-department access governance, and offboarding portal.",
    version="0.1.0",
)


@app.get("/api/health", tags=["Health"])
def health_check() -> dict[str, object]:
    """Return service health status and current dry-run configuration."""
    return {
        "status": "ok",
        "service": "Automated IAM & Zero-Touch User Lifecycle Portal",
        "dry_run": DRY_RUN,
    }

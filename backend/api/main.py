"""FastAPI entrypoint for seeker-com backend services."""

import logging
import os
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.config.logging import configure_logging
from backend.config.settings import get_settings
from backend.core.cv_tailor import CVTailorService

settings = get_settings()
configure_logging(settings.app.log_level)
logger = logging.getLogger(__name__)
tailor_service = CVTailorService(settings=settings)


def _get_allowed_origins() -> list[str]:
    origins = {
        "https://seeker-com.web.app",
        "http://localhost:5000",
        "http://127.0.0.1:5000",
    }

    render_external_url = os.getenv("RENDER_EXTERNAL_URL")
    if render_external_url:
        origins.add(render_external_url.rstrip("/"))

    extra_origins = os.getenv("CORS_ALLOWED_ORIGINS", "")
    for origin in extra_origins.split(","):
        cleaned = origin.strip().rstrip("/")
        if cleaned:
            origins.add(cleaned)

    return sorted(origins)

app = FastAPI(
    title="seeker-com API",
    version="0.1.0-alpha",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


class FinalizeJobRequest(BaseModel):
    user_id: UUID
    job_id: UUID
    tailored_cv: str = Field(min_length=1)


@app.get("/health", tags=["system"])
async def healthcheck() -> dict[str, str]:
    logger.info("healthcheck_requested", extra={"environment": settings.app.environment})
    return {"status": "ok", "environment": settings.app.environment}


@app.post("/finalize", tags=["workflow"])
async def finalize_job(payload: FinalizeJobRequest) -> dict:
    try:
        result = tailor_service.finalize_reviewed_job(
            user_id=payload.user_id,
            job_id=payload.job_id,
            tailored_cv=payload.tailored_cv,
        )
    except Exception as exc:
        logger.exception(
            "finalize_job_failed",
            extra={"user_id": str(payload.user_id), "job_id": str(payload.job_id)},
        )
        raise HTTPException(status_code=500, detail="Could not finalize job.") from exc

    logger.info(
        "finalize_job_completed",
        extra={
            "user_id": str(payload.user_id),
            "job_id": str(payload.job_id),
            "status": result.get("status"),
        },
    )
    return result

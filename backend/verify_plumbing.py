"""Connectivity verification for seeker-com Phase 0 infrastructure plumbing."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import uuid4

from apify_client import ApifyClient

from backend.config.logging import configure_logging
from backend.config.settings import get_settings
from backend.core.exceptions import LLMGenerationError, ScraperExecutionError
from backend.core.llm.gemini import GeminiTailoringEngine
from backend.data.database import ProfileUpsert, SupabaseDatabase


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class VerificationResult:
    name: str
    success: bool
    details: str


def verify_database() -> VerificationResult:
    settings = get_settings()
    database = SupabaseDatabase(settings)
    profile_id = uuid4()
    payload = ProfileUpsert(
        id=profile_id,
        full_name="Phase 0 Connectivity Test",
        user_persona_yaml="personas:\n  - name: test",
        target_buckets=["infrastructure", "verification"],
    )

    try:
        inserted = database.upsert_profile(payload)
        delete_response = (
            database.client.table("profiles")
            .delete()
            .eq("id", str(profile_id))
            .execute()
        )
        deleted_count = len(delete_response.data or [])
        return VerificationResult(
            name="DB Test",
            success=True,
            details=(
                f"Inserted profile {inserted.get('id')} and deleted {deleted_count} test row(s)."
            ),
        )
    except Exception as exc:
        return VerificationResult(
            name="DB Test",
            success=False,
            details=f"Supabase round-trip failed: {exc}",
        )


def verify_gemini() -> VerificationResult:
    settings = get_settings()
    engine = GeminiTailoringEngine(settings.gemini)

    try:
        response = engine.generate("Test Connection")
        preview = response.replace("\n", " ")[:120]
        return VerificationResult(
            name="AI Test",
            success=True,
            details=f"Gemini responded successfully: {preview}",
        )
    except LLMGenerationError as exc:
        return VerificationResult(
            name="AI Test",
            success=False,
            details=str(exc),
        )


def verify_apify() -> VerificationResult:
    settings = get_settings()
    client = ApifyClient(settings.apify.api_token)

    try:
        store_collection = client.key_value_stores().list(limit=1)
        item_count = len(getattr(store_collection, "items", []) or [])
        return VerificationResult(
            name="Scraper Test",
            success=True,
            details=f"Apify token is valid and store listing succeeded with {item_count} item(s).",
        )
    except Exception as exc:
        raise ScraperExecutionError("Apify token verification failed.") from exc


def run_verification() -> list[VerificationResult]:
    results: list[VerificationResult] = []
    results.append(verify_database())
    results.append(verify_gemini())

    try:
        results.append(verify_apify())
    except ScraperExecutionError as exc:
        results.append(
            VerificationResult(
                name="Scraper Test",
                success=False,
                details=str(exc),
            )
        )

    return results


def main() -> int:
    settings = get_settings()
    configure_logging(settings.app.log_level)

    results = run_verification()
    failed = False

    for result in results:
        log_fn = logger.info if result.success else logger.error
        log_fn(
            "plumbing_verification_result",
            extra={
                "check_name": result.name,
                "success": result.success,
                "details": result.details,
            },
        )
        if not result.success:
            failed = True

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

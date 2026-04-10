"""Normalization and persistence helpers for scraped job leads."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from backend.core.exceptions import JobProcessingError
from backend.data.database import JobInsert, MarketInsightInsert, SupabaseDatabase


logger = logging.getLogger(__name__)

LOCAL_REGIONS = ("Erongo", "Khomas", "Otjozondjupa", "Oshana", "Oshikoto", "Kavango")
SALARY_PATTERN = re.compile(
    r"(?P<salary>(?:N\\$|USD\\s?|\\$|EUR\\s?)?\\s?\\d{2,3}(?:[\\s,]\\d{3})*(?:\\.\\d{2})?"
    r"(?:\\s?(?:-|to)\\s?(?:N\\$|USD\\s?|\\$|EUR\\s?)?\\s?\\d{2,3}(?:[\\s,]\\d{3})*(?:\\.\\d{2})?)?"
    r"(?:\\s?(?:per month|monthly|per annum|annually|per year))?)",
    re.IGNORECASE,
)


@dataclass(slots=True)
class ProcessedJob:
    job: JobInsert
    market_insights: list[MarketInsightInsert]


def clean_job_result(raw_job: dict[str, Any], user_id: UUID, source: str) -> ProcessedJob:
    """Normalize a raw Apify job or post record into database models."""

    title = _pick_first_string(raw_job, ("title", "jobTitle", "position", "headline"))
    company = _pick_first_string(raw_job, ("company", "companyName", "organization", "authorName"))
    description = _pick_first_string(raw_job, ("description", "text", "snippet", "content"))

    if not title or not company or not description:
        raise JobProcessingError("Raw job result is missing required title, company, or description fields.")

    location = _pick_first_string(raw_job, ("location", "jobLocation", "formattedLocation"))
    url = _pick_first_string(raw_job, ("url", "applyUrl", "jobUrl", "postUrl"))
    posted_at = _parse_datetime(_pick_first_string(raw_job, ("postedAt", "pubDate", "createdAt", "timestamp")))
    salary_text = _extract_salary_text(description)
    region = _extract_region(location, description)

    job = JobInsert(
        user_id=user_id,
        source=source,
        title=title,
        company=company,
        description=description,
        url=url,
        location=location,
        salary_text=salary_text,
        region=region,
        raw_payload=raw_job,
        posted_at=posted_at,
    )

    insights = _build_market_insights(
        user_id=user_id,
        title=title,
        company=company,
        url=url,
        salary_text=salary_text,
        region=region,
        location=location,
    )
    return ProcessedJob(job=job, market_insights=insights)


def persist_processed_job(database: SupabaseDatabase, processed_job: ProcessedJob) -> dict[str, Any] | None:
    """Insert a normalized job if it is not a recent duplicate, and persist any insights."""

    duplicate = database.find_recent_job_duplicate(
        user_id=processed_job.job.user_id,
        company=processed_job.job.company,
        title=processed_job.job.title,
        url=processed_job.job.url,
        days=7,
    )
    if duplicate is not None:
        logger.info(
            "Duplicates Skipped",
            extra={
                "user_id": str(processed_job.job.user_id),
                "company": processed_job.job.company,
                "title": processed_job.job.title,
                "url": processed_job.job.url,
                "duplicate_job_id": duplicate.get("id"),
            },
        )
        return None

    inserted = database.insert_job(processed_job.job)
    logger.info(
        "Jobs Found",
        extra={
            "user_id": str(processed_job.job.user_id),
            "company": processed_job.job.company,
            "title": processed_job.job.title,
            "source": processed_job.job.source,
            "job_id": inserted.get("id"),
        },
    )

    for insight in processed_job.market_insights:
        database.insert_market_insight(insight)

    return inserted


def _build_market_insights(
    *,
    user_id: UUID,
    title: str,
    company: str,
    url: str | None,
    salary_text: str | None,
    region: str | None,
    location: str | None,
) -> list[MarketInsightInsert]:
    insights: list[MarketInsightInsert] = []

    if salary_text:
        insights.append(
            MarketInsightInsert(
                user_id=user_id,
                insight_type="salary_signal",
                title=f"Salary signal for {title} at {company}",
                content={"salary_text": salary_text, "company": company, "title": title},
                source_job_url=url,
                region=region,
            )
        )

    if region:
        insights.append(
            MarketInsightInsert(
                user_id=user_id,
                insight_type="region_signal",
                title=f"Regional demand in {region}",
                content={"region": region, "location": location, "company": company, "title": title},
                source_job_url=url,
                region=region,
            )
        )

    return insights


def _pick_first_string(payload: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _extract_salary_text(description: str) -> str | None:
    match = SALARY_PATTERN.search(description)
    if not match:
        return None
    return match.group("salary").strip()


def _extract_region(location: str | None, description: str) -> str | None:
    combined = " ".join(filter(None, [location, description]))
    for region in LOCAL_REGIONS:
        if region.lower() in combined.lower():
            return region
    return None

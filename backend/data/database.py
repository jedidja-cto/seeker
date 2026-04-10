"""Supabase data access layer for seeker-com."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from supabase import Client, create_client

from backend.config.settings import Settings, get_settings


class ProfileUpsert(BaseModel):
    """Payload used to create or update a profile row."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    full_name: str
    user_persona_yaml: str
    target_buckets: list[str] = Field(default_factory=list)


class JobInsert(BaseModel):
    """Payload used to insert a user-scoped job lead."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    source: str
    title: str
    company: str
    description: str
    url: str | None = None
    location: str | None = None
    status: str = "new"
    tailored_cv: str | None = None
    salary_text: str | None = None
    region: str | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    posted_at: datetime | None = None


class MarketInsightInsert(BaseModel):
    """Payload used to persist extracted market signals."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    insight_type: str
    title: str
    content: dict[str, Any]
    source_job_url: str | None = None
    region: str | None = None


class PendingJobLead(BaseModel):
    """Read model for queued job leads awaiting tailoring."""

    model_config = ConfigDict(extra="ignore")

    id: UUID
    user_id: UUID
    source: str
    title: str
    company: str
    description: str
    url: str | None = None
    location: str | None = None
    status: str = "new"
    tailored_cv: str | None = None
    salary_text: str | None = None
    region: str | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    posted_at: datetime | None = None
    final_pdf_url: str | None = None


class ReviewJobLead(BaseModel):
    """Read model for dashboard review data."""

    model_config = ConfigDict(extra="ignore")

    id: UUID
    user_id: UUID
    source: str
    title: str
    company: str
    description: str
    url: str | None = None
    location: str | None = None
    status: str
    tailored_cv: str | None = None
    created_at: datetime | None = None
    final_pdf_url: str | None = None


class MarketInsightRecord(BaseModel):
    """Read model for dashboard market intelligence."""

    model_config = ConfigDict(extra="ignore")

    id: UUID
    user_id: UUID
    insight_type: str
    title: str
    content: dict[str, Any] = Field(default_factory=dict)
    source_job_url: str | None = None
    region: str | None = None
    created_at: datetime | None = None


class SupabaseDatabase:
    """Thin wrapper around the Supabase client using the backend service role key."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.client: Client = create_client(
            self.settings.supabase.url,
            self.settings.supabase.service_role_key,
        )

    def upsert_profile(self, profile: ProfileUpsert) -> dict[str, Any]:
        """Upsert a profile row keyed by the profile UUID."""

        payload = profile.model_dump(mode="json")
        response = (
            self.client.table("profiles")
            .upsert(payload, on_conflict="id")
            .execute()
        )
        return self._unwrap_single(response.data, "profiles")

    def insert_job(self, job: JobInsert) -> dict[str, Any]:
        """Insert a job lead associated with a single user_id for data isolation."""

        payload = job.model_dump(mode="json")
        response = self.client.table("job_leads").insert(payload).execute()
        return self._unwrap_single(response.data, "job_leads")

    def get_profile_persona_yaml(self, user_id: UUID) -> str:
        """Fetch the persisted persona YAML for a user."""

        response = (
            self.client.table("profiles")
            .select("user_persona_yaml")
            .eq("id", str(user_id))
            .limit(1)
            .execute()
        )
        record = self._unwrap_single(response.data, "profiles")
        value = record.get("user_persona_yaml")
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"No persona YAML found for user {user_id}.")
        return value

    def find_recent_job_duplicate(
        self,
        *,
        user_id: UUID,
        company: str,
        title: str,
        url: str | None,
        days: int = 7,
    ) -> dict[str, Any] | None:
        """Find a recent job duplicate by URL or company/title combination."""

        since = (datetime.now(UTC) - timedelta(days=days)).isoformat()

        if url:
            url_response = (
                self.client.table("job_leads")
                .select("id,title,company,url,created_at")
                .eq("user_id", str(user_id))
                .eq("url", url)
                .gte("created_at", since)
                .limit(1)
                .execute()
            )
            duplicate = self._unwrap_optional_single(url_response.data)
            if duplicate is not None:
                return duplicate

        title_response = (
            self.client.table("job_leads")
            .select("id,title,company,url,created_at")
            .eq("user_id", str(user_id))
            .eq("company", company)
            .eq("title", title)
            .gte("created_at", since)
            .limit(1)
            .execute()
        )
        return self._unwrap_optional_single(title_response.data)

    def insert_market_insight(self, insight: MarketInsightInsert) -> dict[str, Any]:
        """Persist extracted market intelligence derived from scraped jobs."""

        payload = insight.model_dump(mode="json")
        response = self.client.table("market_insights").insert(payload).execute()
        return self._unwrap_single(response.data, "market_insights")

    def get_pending_jobs(self, user_id: UUID, limit: int = 5) -> list[PendingJobLead]:
        """Fetch up to `limit` new job leads for tailoring."""

        response = (
            self.client.table("job_leads")
            .select(
                "id,user_id,source,title,company,description,url,location,status,"
                "tailored_cv,salary_text,region,raw_payload,posted_at,final_pdf_url"
            )
            .eq("user_id", str(user_id))
            .eq("status", "new")
            .order("created_at", desc=False)
            .limit(limit)
            .execute()
        )
        data = response.data or []
        if not isinstance(data, list):
            raise TypeError(f"Unexpected response type from job_leads: {type(data)!r}")
        return [PendingJobLead.model_validate(item) for item in data]

    def update_job_tailoring(self, job_id: UUID, tailored_cv: str, status: str = "tailored") -> dict[str, Any]:
        """Persist tailored CV text and update job status."""

        response = (
            self.client.table("job_leads")
            .update({"tailored_cv": tailored_cv, "status": status})
            .eq("id", str(job_id))
            .execute()
        )
        return self._unwrap_single(response.data, "job_leads")

    def get_jobs_for_review(self, user_id: UUID) -> list[ReviewJobLead]:
        """Fetch tailored jobs ready for human review."""

        response = (
            self.client.table("job_leads")
            .select(
                "id,user_id,source,title,company,description,url,location,status,tailored_cv,"
                "created_at,final_pdf_url"
            )
            .eq("user_id", str(user_id))
            .eq("status", "tailored")
            .order("created_at", desc=True)
            .execute()
        )
        data = response.data or []
        if not isinstance(data, list):
            raise TypeError(f"Unexpected response type from job_leads: {type(data)!r}")
        return [ReviewJobLead.model_validate(item) for item in data]

    def approve_reviewed_job(self, job_id: UUID, tailored_cv: str) -> dict[str, Any]:
        """Persist editor changes and mark the job as reviewed."""

        response = (
            self.client.table("job_leads")
            .update({"tailored_cv": tailored_cv, "status": "reviewed"})
            .eq("id", str(job_id))
            .execute()
        )
        return self._unwrap_single(response.data, "job_leads")

    def get_job_by_id(self, job_id: UUID) -> PendingJobLead:
        """Fetch a single job lead by its identifier."""

        response = (
            self.client.table("job_leads")
            .select(
                "id,user_id,source,title,company,description,url,location,status,"
                "tailored_cv,salary_text,region,raw_payload,posted_at,final_pdf_url"
            )
            .eq("id", str(job_id))
            .limit(1)
            .execute()
        )
        record = self._unwrap_single(response.data, "job_leads")
        return PendingJobLead.model_validate(record)

    def complete_job_with_pdf(self, job_id: UUID, final_pdf_url: str) -> dict[str, Any]:
        """Set job to completed and persist the signed or storage PDF URL."""

        response = (
            self.client.table("job_leads")
            .update({"status": "completed", "final_pdf_url": final_pdf_url})
            .eq("id", str(job_id))
            .execute()
        )
        return self._unwrap_single(response.data, "job_leads")

    def get_market_insights(self, user_id: UUID | None = None, limit: int = 12) -> list[MarketInsightRecord]:
        """Fetch latest market insights for the dashboard."""

        query = (
            self.client.table("market_insights")
            .select("id,user_id,insight_type,title,content,source_job_url,region,created_at")
            .order("created_at", desc=True)
            .limit(limit)
        )
        if user_id is not None:
            query = query.eq("user_id", str(user_id))

        response = query.execute()
        data = response.data or []
        if not isinstance(data, list):
            raise TypeError(f"Unexpected response type from market_insights: {type(data)!r}")
        return [MarketInsightRecord.model_validate(item) for item in data]

    @staticmethod
    def _unwrap_single(data: Any, table_name: str) -> dict[str, Any]:
        if isinstance(data, list):
            if not data:
                raise ValueError(f"No rows returned from {table_name}.")
            return data[0]
        if isinstance(data, dict):
            return data
        raise TypeError(f"Unexpected response type from {table_name}: {type(data)!r}")

    @staticmethod
    def _unwrap_optional_single(data: Any) -> dict[str, Any] | None:
        if isinstance(data, list):
            return data[0] if data else None
        if isinstance(data, dict):
            return data
        if data is None:
            return None
        raise TypeError(f"Unexpected optional response type: {type(data)!r}")

"""Apify-backed job lead orchestration using persona-specific scraper instructions."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any
from uuid import UUID

import yaml
from apify_client import ApifyClient
from pydantic import BaseModel, ConfigDict, Field

from backend.config.settings import Settings, get_settings
from backend.core.exceptions import JobProcessingError, ScraperExecutionError
from backend.core.job_processor import clean_job_result, persist_processed_job
from backend.data.database import SupabaseDatabase


logger = logging.getLogger(__name__)


class LinkedInFilters(BaseModel):
    model_config = ConfigDict(extra="ignore")

    titles: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    seniority: str = ""


class ScraperInstructions(BaseModel):
    model_config = ConfigDict(extra="ignore")

    linkedin_filters: LinkedInFilters = Field(default_factory=LinkedInFilters)
    facebook_groups: list[str] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)


class ScrapeSummary(BaseModel):
    user_id: UUID
    queries_executed: int
    raw_results_count: int
    inserted_jobs_count: int
    duplicates_skipped: int
    market_insights_count: int


class ScraperOrchestrator:
    """Loads a user's persona YAML and runs Apify actors to fetch leads."""

    def __init__(self, settings: Settings | None = None, database: SupabaseDatabase | None = None) -> None:
        self.settings = settings or get_settings()
        self.database = database or SupabaseDatabase(self.settings)
        self.client = ApifyClient(self.settings.apify.api_token)

    def run_for_user(self, user_id: UUID) -> ScrapeSummary:
        persona_yaml = self.database.get_profile_persona_yaml(user_id)
        instructions = self._load_scraper_instructions(persona_yaml)

        search_queries = instructions.search_queries[:5]
        logger.info(
            "Scrape Started",
            extra={
                "user_id": str(user_id),
                "search_query_count": len(search_queries),
                "facebook_group_count": len(instructions.facebook_groups),
                "linkedin_title_count": len(instructions.linkedin_filters.titles),
            },
        )

        raw_results: list[dict[str, Any]] = []
        raw_results.extend(self._run_linkedin_queries(search_queries, instructions.linkedin_filters))
        raw_results.extend(self._run_facebook_groups(instructions.facebook_groups, search_queries))
        logger.info(
            "Jobs Found",
            extra={
                "user_id": str(user_id),
                "raw_results_count": len(raw_results),
                "sources": ["linkedin", "facebook_groups"],
            },
        )

        inserted_jobs_count = 0
        duplicates_skipped = 0
        market_insights_count = 0

        for raw_job in raw_results:
            source = str(raw_job.get("_source") or "apify")
            try:
                processed = clean_job_result(raw_job, user_id=user_id, source=source)
            except JobProcessingError:
                logger.exception(
                    "job_result_processing_failed",
                    extra={"user_id": str(user_id), "source": source},
                )
                continue

            inserted = persist_processed_job(self.database, processed)
            if inserted is None:
                duplicates_skipped += 1
                continue

            inserted_jobs_count += 1
            market_insights_count += len(processed.market_insights)

        return ScrapeSummary(
            user_id=user_id,
            queries_executed=len(search_queries),
            raw_results_count=len(raw_results),
            inserted_jobs_count=inserted_jobs_count,
            duplicates_skipped=duplicates_skipped,
            market_insights_count=market_insights_count,
        )

    def _run_linkedin_queries(
        self,
        search_queries: list[str],
        linkedin_filters: LinkedInFilters,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        if not search_queries:
            return results

        with ThreadPoolExecutor(max_workers=min(5, len(search_queries))) as executor:
            future_map = {
                executor.submit(self._run_linkedin_actor, query, linkedin_filters): query
                for query in search_queries
            }
            for future in as_completed(future_map):
                query = future_map[future]
                try:
                    results.extend(future.result())
                except Exception as exc:
                    logger.exception(
                        "linkedin_query_scrape_failed",
                        extra={"query": query, "actor_id": self.settings.apify.linkedin_jobs_actor_id},
                    )
        return results

    def _run_linkedin_actor(self, query: str, linkedin_filters: LinkedInFilters) -> list[dict[str, Any]]:
        actor_input = {
            "query": query,
            "title": linkedin_filters.titles,
            "location": linkedin_filters.locations,
            "keywords": linkedin_filters.keywords,
            "seniority": linkedin_filters.seniority,
        }
        dataset_items = self._call_actor(
            actor_id=self.settings.apify.linkedin_jobs_actor_id,
            actor_input=actor_input,
            source_name="linkedin",
        )
        return dataset_items

    def _run_facebook_groups(
        self,
        facebook_groups: list[str],
        search_queries: list[str],
    ) -> list[dict[str, Any]]:
        if not facebook_groups:
            return []

        actor_input = {
            "startUrls": [{"url": group} for group in facebook_groups if group.startswith("http")],
            "groupNames": [group for group in facebook_groups if not group.startswith("http")],
            "searchTerms": search_queries,
        }
        try:
            return self._call_actor(
                actor_id=self.settings.apify.facebook_groups_actor_id,
                actor_input=actor_input,
                source_name="facebook_groups",
            )
        except Exception as exc:
            logger.exception(
                "facebook_group_scrape_failed",
                extra={"actor_id": self.settings.apify.facebook_groups_actor_id},
            )
            return []

    def _call_actor(
        self,
        *,
        actor_id: str,
        actor_input: dict[str, Any],
        source_name: str,
    ) -> list[dict[str, Any]]:
        run = self.client.actor(actor_id).call(
            run_input=actor_input,
            timeout_secs=self.settings.apify.timeout_seconds,
        )
        dataset_id = run.get("defaultDatasetId")
        if not dataset_id:
            return []

        items = list(self.client.dataset(dataset_id).iterate_items())
        for item in items:
            item["_source"] = source_name
        return items

    @staticmethod
    def _load_scraper_instructions(persona_yaml: str) -> ScraperInstructions:
        try:
            payload = yaml.safe_load(persona_yaml) or {}
        except yaml.YAMLError as exc:
            raise ScraperExecutionError("Stored persona YAML is invalid.") from exc

        instructions = payload.get("scraper_instructions")
        if not isinstance(instructions, dict):
            raise ScraperExecutionError("Stored persona YAML is missing scraper_instructions.")

        search_queries = instructions.get("search_queries")
        if not search_queries and isinstance(payload.get("scraper_targets"), dict):
            targets = payload["scraper_targets"]
            keywords = targets.get("keywords") or []
            locations = targets.get("locations") or ["Remote"]
            derived_queries = [
                f"{keyword} jobs in {locations[0]}"
                for keyword in keywords[:5]
                if isinstance(keyword, str) and keyword.strip()
            ]
            instructions = {**instructions, "search_queries": derived_queries}

        return ScraperInstructions.model_validate(instructions)

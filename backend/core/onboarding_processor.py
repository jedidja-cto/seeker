"""Identity Engine for transforming onboarding data into a stored persona YAML."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.config.settings import get_settings
from backend.core.exceptions import LLMGenerationError, OnboardingProcessingError
from backend.core.llm.gemini import GeminiTailoringEngine
from backend.core.persona_logic import BucketMatch, assign_buckets, get_bucket_defaults
from backend.data.database import ProfileUpsert, SupabaseDatabase


logger = logging.getLogger(__name__)
ROOT_DIR = Path(__file__).resolve().parents[2]
SHARED_PERSONAS_PATH = ROOT_DIR / "shared" / "personas.yaml"


class ExtractedSignals(BaseModel):
    """Structured CV insights returned by Gemini."""

    model_config = ConfigDict(extra="ignore")

    technical_skills: list[str] = Field(default_factory=list)
    leadership_achievements: list[str] = Field(default_factory=list)
    recommended_titles: list[str] = Field(default_factory=list)
    focus_summary: str = ""
    exclusion_summary: str = ""


class OnboardingResult(BaseModel):
    """Result payload returned after persona generation and persistence."""

    profile_id: UUID
    primary_bucket: str
    target_buckets: list[str]
    persona_yaml: str
    extracted_skills: list[str]
    leadership_achievements: list[str]
    persisted_profile: dict[str, Any]


def process_new_user(form_data: dict[str, Any], cv_text: str) -> OnboardingResult:
    """Build a rich YAML persona for a new user and persist it in Supabase."""

    settings = get_settings()
    user_id = _extract_user_id(form_data)
    full_name = _require_text(form_data, ("name", "Name", "full_name"))
    location = _optional_text(form_data, ("location", "Location"), default="Remote")
    keywords = _extract_keywords(form_data)

    logger.info(
        "onboarding_processing_started",
        extra={
            "user_id": str(user_id),
            "location": location,
            "keyword_count": len(keywords),
            "cv_length": len(cv_text),
            "gemini_model": settings.gemini.model,
        },
    )

    extracted = _extract_signals_with_gemini(full_name=full_name, cv_text=cv_text, keywords=keywords)
    bucket_match = assign_buckets(
        location,
        " ".join(keywords),
        " ".join(extracted.technical_skills),
        " ".join(extracted.leadership_achievements),
        cv_text,
    )

    logger.info(
        "onboarding_bucket_assignment_completed",
        extra={
            "user_id": str(user_id),
            "primary_bucket": bucket_match.primary_bucket,
            "supporting_buckets": bucket_match.supporting_buckets,
            "bucket_scores": bucket_match.scores,
            "matched_keywords": bucket_match.matched_keywords,
        },
    )

    persona_document = _build_persona_document(
        user_id=user_id,
        full_name=full_name,
        location=location,
        keywords=keywords,
        extracted=extracted,
        bucket_match=bucket_match,
    )
    persona_yaml = yaml.safe_dump(persona_document, sort_keys=False, allow_unicode=False)

    database = SupabaseDatabase(settings)
    persisted_profile = database.upsert_profile(
        ProfileUpsert(
            id=user_id,
            full_name=full_name,
            user_persona_yaml=persona_yaml,
            target_buckets=[bucket_match.primary_bucket, *bucket_match.supporting_buckets],
        )
    )

    logger.info(
        "onboarding_processing_completed",
        extra={
            "user_id": str(user_id),
            "primary_bucket": bucket_match.primary_bucket,
            "persisted_profile_id": persisted_profile.get("id"),
            "target_bucket_count": len([bucket_match.primary_bucket, *bucket_match.supporting_buckets]),
        },
    )

    return OnboardingResult(
        profile_id=user_id,
        primary_bucket=bucket_match.primary_bucket,
        target_buckets=[bucket_match.primary_bucket, *bucket_match.supporting_buckets],
        persona_yaml=persona_yaml,
        extracted_skills=extracted.technical_skills,
        leadership_achievements=extracted.leadership_achievements,
        persisted_profile=persisted_profile,
    )


def _extract_signals_with_gemini(full_name: str, cv_text: str, keywords: list[str]) -> ExtractedSignals:
    settings = get_settings()
    engine = GeminiTailoringEngine(settings.gemini)

    prompt = f"""
You are an expert career identity analyst.
Analyze the CV text and return only valid JSON with this exact schema:
{{
  "technical_skills": ["skill"],
  "leadership_achievements": ["achievement"],
  "recommended_titles": ["title"],
  "focus_summary": "one sentence",
  "exclusion_summary": "one sentence"
}}

Rules:
- Extract concise, specific technical skills that are explicitly supported by the CV.
- Extract leadership achievements as measurable or responsibility-oriented bullets.
- Infer recommended_titles from the CV and provided keywords.
- focus_summary should describe what tailored CVs should emphasize.
- exclusion_summary should describe what irrelevant experience should be de-emphasized.
- No markdown, no code fences, no commentary.

Candidate name: {full_name}
User supplied keywords: {", ".join(keywords) if keywords else "None"}
CV text:
{cv_text}
""".strip()

    logger.info(
        "onboarding_ai_extraction_requested",
        extra={
            "candidate_name": full_name,
            "keyword_count": len(keywords),
            "prompt_length": len(prompt),
        },
    )

    try:
        raw_response = engine.generate(prompt)
    except LLMGenerationError as exc:
        logger.exception(
            "onboarding_ai_extraction_request_failed",
            extra={"candidate_name": full_name, "gemini_model": settings.gemini.model},
        )
        raise OnboardingProcessingError("Gemini extraction request failed.") from exc

    try:
        extracted = ExtractedSignals.model_validate(_load_json_payload(raw_response))
    except (json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
        logger.exception(
            "onboarding_ai_extraction_parse_failed",
            extra={"candidate_name": full_name, "raw_response_preview": raw_response[:300]},
        )
        raise OnboardingProcessingError("Gemini returned an invalid structured extraction.") from exc

    logger.info(
        "onboarding_ai_extraction_completed",
        extra={
            "candidate_name": full_name,
            "technical_skill_count": len(extracted.technical_skills),
            "leadership_achievement_count": len(extracted.leadership_achievements),
            "recommended_title_count": len(extracted.recommended_titles),
        },
    )
    return extracted


def _build_persona_document(
    *,
    user_id: UUID,
    full_name: str,
    location: str,
    keywords: list[str],
    extracted: ExtractedSignals,
    bucket_match: BucketMatch,
) -> dict[str, Any]:
    base_personas = _load_base_personas()
    bucket_defaults = get_bucket_defaults(bucket_match.primary_bucket)
    role_templates = base_personas.get(bucket_match.primary_bucket, {})

    keywords_for_scraping = _dedupe_preserve_order(
        [
            *keywords,
            *extracted.recommended_titles,
            *extracted.technical_skills[:6],
        ]
    )
    target_roles = _dedupe_preserve_order(
        [
            *[str(value) for value in role_templates.get("target_roles", [])],
            *extracted.recommended_titles,
            *[str(value) for value in bucket_defaults["titles"]],
        ]
    )
    cv_summary_template = str(role_templates.get("cv_summary_template") or bucket_defaults["focus"])

    linkedin_locations = _dedupe_preserve_order([location, "Remote"])
    linkedin_filters = {
        "titles": target_roles[:6],
        "locations": linkedin_locations,
        "keywords": keywords_for_scraping[:10],
        "seniority": bucket_defaults["linkedin_seniority"],
    }

    facebook_groups = [str(value) for value in bucket_defaults["facebook_groups"]]
    search_queries = [
        f"{title} jobs in {linkedin_locations[0]}" for title in target_roles[:3]
    ] + [f"{keyword} remote jobs" for keyword in keywords_for_scraping[:3]]

    return {
        "user_meta": {
            "user_id": str(user_id),
            "name": full_name,
            "location": location,
            "primary_bucket": bucket_match.primary_bucket,
            "supporting_buckets": bucket_match.supporting_buckets,
        },
        "persona_profile": {
            "target_roles": target_roles[:8],
            "search_keywords": keywords_for_scraping[:12],
            "technical_skills": extracted.technical_skills,
            "leadership_achievements": extracted.leadership_achievements,
            "cv_summary_template": cv_summary_template,
        },
        "scraper_targets": {
            "keywords": keywords_for_scraping[:12],
            "locations": linkedin_locations,
        },
        "scraper_instructions": {
            "linkedin_filters": linkedin_filters,
            "facebook_groups": facebook_groups,
            "search_queries": _dedupe_preserve_order(search_queries),
        },
        "ai_tailoring_hints": {
            "focus": extracted.focus_summary or str(bucket_defaults["focus"]),
            "exclude": extracted.exclusion_summary or str(bucket_defaults["exclude"]),
        },
        "decision_trace": {
            "bucket_scores": bucket_match.scores,
            "matched_keywords": bucket_match.matched_keywords,
        },
    }


def _load_base_personas() -> dict[str, dict[str, Any]]:
    if not SHARED_PERSONAS_PATH.exists():
        return {}

    with SHARED_PERSONAS_PATH.open("r", encoding="utf-8") as handle:
        content = yaml.safe_load(handle) or {}

    persona_entries = content.get("personas", [])
    persona_map: dict[str, dict[str, Any]] = {}
    for entry in persona_entries:
        if not isinstance(entry, dict):
            continue

        name = str(entry.get("name", "")).strip().lower()
        if name == "technical":
            persona_map["Tech"] = entry
        elif name == "management":
            persona_map["Management"] = entry

    return persona_map


def _load_json_payload(raw_response: str) -> dict[str, Any]:
    cleaned = raw_response.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    return json.loads(cleaned)


def _extract_user_id(form_data: dict[str, Any]) -> UUID:
    raw_user_id = form_data.get("user_id") or form_data.get("id")
    if not raw_user_id:
        raise OnboardingProcessingError("form_data must include 'user_id' or 'id'.")

    try:
        return UUID(str(raw_user_id))
    except ValueError as exc:
        raise OnboardingProcessingError("User identifier must be a valid UUID.") from exc


def _extract_keywords(form_data: dict[str, Any]) -> list[str]:
    raw_keywords = (
        form_data.get("keywords")
        or form_data.get("Keywords")
        or form_data.get("search_keywords")
        or []
    )

    if isinstance(raw_keywords, str):
        values = [part.strip() for part in re.split(r"[,\n]", raw_keywords) if part.strip()]
        return _dedupe_preserve_order(values)
    if isinstance(raw_keywords, list):
        return _dedupe_preserve_order([str(value).strip() for value in raw_keywords if str(value).strip()])
    return []


def _require_text(form_data: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = form_data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    joined = ", ".join(keys)
    raise OnboardingProcessingError(f"form_data must include one of: {joined}.")


def _optional_text(form_data: dict[str, Any], keys: tuple[str, ...], default: str) -> str:
    for key in keys:
        value = form_data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return default


def _dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        normalized = value.strip()
        if not normalized:
            continue
        key = normalized.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(normalized)
    return deduped

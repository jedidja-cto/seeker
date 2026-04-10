"""Tailor Engine for generating CV-ready text from job leads and persona YAML."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field

from backend.config.settings import Settings, get_settings
from backend.core.exceptions import CVTailoringError, LLMGenerationError
from backend.core.llm.gemini import GeminiTailoringEngine
from backend.core.pdf_engine import PDFEngine
from backend.data.storage import CVStorage
from backend.data.database import PendingJobLead, SupabaseDatabase


logger = logging.getLogger(__name__)

MANAGEMENT_TERMS = {
    "leadership",
    "manager",
    "management",
    "operations",
    "program",
    "project manager",
    "stakeholder",
    "supervisor",
    "team lead",
}
TECHNICAL_TERMS = {
    "analyst",
    "automation",
    "data",
    "database",
    "developer",
    "engineer",
    "finance",
    "python",
    "sql",
    "systems",
    "technical",
}


class TailorBatchResult(BaseModel):
    """Summary of a tailoring batch run."""

    processed_jobs: int
    generated_jobs: int
    failed_jobs: int
    job_ids: list[UUID] = Field(default_factory=list)


class PersonaContext(BaseModel):
    """Parsed persona information required for tailoring."""

    model_config = ConfigDict(extra="ignore")

    primary_bucket: str = "Service"
    target_roles: list[str] = Field(default_factory=list)
    technical_skills: list[str] = Field(default_factory=list)
    leadership_achievements: list[str] = Field(default_factory=list)
    cv_summary_template: str = ""
    focus_hint: str = ""
    exclude_hint: str = ""
    user_name: str = ""
    location: str = "Namibia"


@dataclass(slots=True)
class TailoringDecision:
    persona_name: str
    emphasis: str


class CVTailorService:
    """Generates tailored CV text for a user's pending jobs."""

    def __init__(self, settings: Settings | None = None, database: SupabaseDatabase | None = None) -> None:
        self.settings = settings or get_settings()
        self.database = database or SupabaseDatabase(self.settings)
        self.engine = GeminiTailoringEngine(self.settings.gemini)
        self.pdf_engine = PDFEngine()
        self.storage = CVStorage(self.settings)

    def process_pending_jobs(self, user_id: UUID) -> TailorBatchResult:
        persona_yaml = self.database.get_profile_persona_yaml(user_id)
        persona = _load_persona_context(persona_yaml)
        pending_jobs = self.database.get_pending_jobs(user_id, limit=5)

        logger.info(
            "Tailoring Started",
            extra={
                "user_id": str(user_id),
                "pending_job_count": len(pending_jobs),
                "primary_bucket": persona.primary_bucket,
            },
        )

        generated_jobs = 0
        failed_jobs = 0
        updated_ids: list[UUID] = []

        for job in pending_jobs:
            try:
                decision = _choose_persona(job, persona)
                tailored_text = self._generate_tailored_cv(job, persona, decision)
                self.database.update_job_tailoring(job.id, tailored_text, status="tailored")
                generated_jobs += 1
                updated_ids.append(job.id)
                logger.info(
                    "CV Generated",
                    extra={
                        "user_id": str(user_id),
                        "job_id": str(job.id),
                        "company": job.company,
                        "title": job.title,
                        "persona_name": decision.persona_name,
                    },
                )
            except CVTailoringError:
                failed_jobs += 1
                logger.exception(
                    "cv_tailoring_failed",
                    extra={"user_id": str(user_id), "job_id": str(job.id), "title": job.title},
                )

        logger.info(
            "Batch Complete",
            extra={
                "user_id": str(user_id),
                "processed_jobs": len(pending_jobs),
                "generated_jobs": generated_jobs,
                "failed_jobs": failed_jobs,
            },
        )

        return TailorBatchResult(
            processed_jobs=len(pending_jobs),
            generated_jobs=generated_jobs,
            failed_jobs=failed_jobs,
            job_ids=updated_ids,
        )

    def _generate_tailored_cv(
        self,
        job: PendingJobLead,
        persona: PersonaContext,
        decision: TailoringDecision,
    ) -> str:
        prompt = _build_tailoring_prompt(job=job, persona=persona, decision=decision)
        try:
            response = self.engine.generate(prompt)
        except LLMGenerationError as exc:
            raise CVTailoringError("Gemini could not generate tailored CV text.") from exc

        cleaned = response.strip()
        if not cleaned:
            raise CVTailoringError("Gemini returned empty tailored CV text.")
        return cleaned

    def finalize_reviewed_job(self, user_id: UUID, job_id: UUID, tailored_cv: str) -> dict[str, Any]:
        """Persist reviewed text, render a PDF, upload it, and complete the job."""

        logger.info(
            "pdf_finalization_started",
            extra={"user_id": str(user_id), "job_id": str(job_id)},
        )

        self.database.approve_reviewed_job(job_id, tailored_cv)
        job = self.database.get_job_by_id(job_id)
        persona_yaml = self.database.get_profile_persona_yaml(user_id)
        rendered_pdf = self.pdf_engine.render_cv_pdf(user_id=user_id, job=job, persona_yaml=persona_yaml)
        storage_path, signed_url = self.storage.upload_pdf(user_id, job_id, rendered_pdf.pdf_bytes)
        updated = self.database.complete_job_with_pdf(job_id, final_pdf_url=signed_url)

        logger.info(
            "pdf_finalization_completed",
            extra={
                "user_id": str(user_id),
                "job_id": str(job_id),
                "storage_path": storage_path,
            },
        )
        return updated


def _load_persona_context(persona_yaml: str) -> PersonaContext:
    try:
        payload = yaml.safe_load(persona_yaml) or {}
    except yaml.YAMLError as exc:
        raise CVTailoringError("Stored persona YAML is invalid.") from exc

    user_meta = payload.get("user_meta") or {}
    persona_profile = payload.get("persona_profile") or {}
    ai_hints = payload.get("ai_tailoring_hints") or {}

    return PersonaContext(
        primary_bucket=str(user_meta.get("primary_bucket") or "Service"),
        target_roles=[str(item) for item in persona_profile.get("target_roles", []) if str(item).strip()],
        technical_skills=[
            str(item) for item in persona_profile.get("technical_skills", []) if str(item).strip()
        ],
        leadership_achievements=[
            str(item)
            for item in persona_profile.get("leadership_achievements", [])
            if str(item).strip()
        ],
        cv_summary_template=str(persona_profile.get("cv_summary_template") or ""),
        focus_hint=str(ai_hints.get("focus") or ""),
        exclude_hint=str(ai_hints.get("exclude") or ""),
        user_name=str(user_meta.get("name") or ""),
        location=str(user_meta.get("location") or "Namibia"),
    )


def _choose_persona(job: PendingJobLead, persona: PersonaContext) -> TailoringDecision:
    combined = " ".join(filter(None, [job.title, job.description, job.location])).lower()
    management_hits = sum(term in combined for term in MANAGEMENT_TERMS)
    technical_hits = sum(term in combined for term in TECHNICAL_TERMS)

    if management_hits > technical_hits:
        return TailoringDecision(
            persona_name="Management",
            emphasis="Self-Leadership, execution ownership, integrity, and team coordination.",
        )

    if technical_hits > 0 or persona.primary_bucket in {"Tech", "Finance"}:
        return TailoringDecision(
            persona_name="Technical",
            emphasis="Technical Projects, analytical execution, and tool-driven problem solving.",
        )

    if persona.primary_bucket == "Management":
        return TailoringDecision(
            persona_name="Management",
            emphasis="Self-Leadership, reliability, and stakeholder accountability.",
        )

    return TailoringDecision(
        persona_name="Technical" if persona.primary_bucket in {"Tech", "Finance"} else "Management",
        emphasis="Professional directness matched to the job language and user strengths.",
    )


def _build_tailoring_prompt(
    *,
    job: PendingJobLead,
    persona: PersonaContext,
    decision: TailoringDecision,
) -> str:
    return f"""
You are an expert CV tailoring specialist for candidates in Namibia.
Generate clean plain text only. Do not use markdown code fences.

Output format:
Professional Summary:
<4-6 lines of direct, professional text>

Key Achievements:
- <bullet 1>
- <bullet 2>
- <bullet 3>
- <bullet 4>

Rules:
- Match the language, tone, and priorities from the job description.
- The tone must be professional, direct, and credible for the Namibian market.
- Reuse important employer wording when appropriate, especially values like integrity, reliability, ownership, leadership, or quality.
- Use the user's persona DNA and AI tailoring hints.
- If persona_name is Management, focus on Self-Leadership, delivery ownership, people coordination, and stakeholder trust.
- If persona_name is Technical, focus on Technical Projects, systems thinking, analytical execution, automation, and measurable outcomes.
- Do not invent degrees, employers, or certifications that were not provided.
- Avoid mentioning excluded background areas from the AI hints.
- Make the result ready for PDF generation with no preamble or explanation.

User:
- Name: {persona.user_name}
- Location: {persona.location}
- Primary bucket: {persona.primary_bucket}
- Chosen persona: {decision.persona_name}
- Emphasis: {decision.emphasis}
- Target roles: {", ".join(persona.target_roles) if persona.target_roles else "Not specified"}
- Technical skills: {", ".join(persona.technical_skills) if persona.technical_skills else "Not specified"}
- Leadership achievements: {"; ".join(persona.leadership_achievements) if persona.leadership_achievements else "Not specified"}
- Summary template: {persona.cv_summary_template or "Not specified"}
- Focus hint: {persona.focus_hint or "Not specified"}
- Exclude hint: {persona.exclude_hint or "Not specified"}

Job:
- Title: {job.title}
- Company: {job.company}
- Location: {job.location or "Not specified"}
- Salary text: {job.salary_text or "Not specified"}
- Region: {job.region or "Not specified"}
- Description:
{job.description}
""".strip()

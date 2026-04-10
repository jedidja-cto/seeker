"""Deterministic persona bucket assignment logic."""

from __future__ import annotations

from dataclasses import dataclass


BUCKET_KEYWORDS: dict[str, set[str]] = {
    "Tech": {
        "api",
        "automation",
        "backend",
        "cloud",
        "data",
        "database",
        "devops",
        "engineering",
        "etl",
        "fastapi",
        "javascript",
        "machine learning",
        "platform",
        "python",
        "react",
        "software",
        "sql",
        "supabase",
    },
    "Finance": {
        "accounting",
        "audit",
        "banking",
        "budget",
        "compliance",
        "economics",
        "finance",
        "financial analysis",
        "forecasting",
        "investment",
        "payroll",
        "risk",
        "tax",
        "treasury",
    },
    "Management": {
        "agile",
        "coaching",
        "delivery",
        "leadership",
        "management",
        "mentoring",
        "operations",
        "people manager",
        "program",
        "project",
        "roadmap",
        "stakeholder",
        "strategy",
        "transformation",
    },
    "Service": {
        "administration",
        "call center",
        "client service",
        "customer support",
        "front desk",
        "guest relations",
        "hospitality",
        "retail",
        "sales associate",
        "service",
        "support",
        "waiter",
    },
}

BUCKET_DEFAULTS: dict[str, dict[str, list[str] | str]] = {
    "Tech": {
        "titles": ["Software Engineer", "Data Analyst", "Platform Engineer"],
        "facebook_groups": ["Namibia Tech Jobs", "Remote Tech Opportunities Africa"],
        "linkedin_seniority": "Associate, Mid-Senior level",
        "focus": "Highlight technical delivery, automation, and systems impact.",
        "exclude": "Downplay unrelated manual or service-only experience unless it shows leadership.",
    },
    "Finance": {
        "titles": ["Financial Analyst", "Accountant", "Finance Officer"],
        "facebook_groups": ["Namibia Finance Jobs", "Southern Africa Accounting Careers"],
        "linkedin_seniority": "Entry level, Associate, Mid-Senior level",
        "focus": "Emphasize analytical rigor, compliance awareness, and financial reporting accuracy.",
        "exclude": "Avoid over-indexing on unrelated technical implementation details.",
    },
    "Management": {
        "titles": ["Operations Manager", "Engineering Manager", "Program Manager"],
        "facebook_groups": ["Namibia Leadership Careers", "Africa Operations and PM Jobs"],
        "linkedin_seniority": "Manager, Director",
        "focus": "Show team leadership, execution consistency, and stakeholder alignment.",
        "exclude": "Do not let individual contributor detail overshadow people and delivery impact.",
    },
    "Service": {
        "titles": ["Customer Support Specialist", "Administrator", "Service Coordinator"],
        "facebook_groups": ["Namibia Service Jobs", "Hospitality and Admin Careers Namibia"],
        "linkedin_seniority": "Entry level, Associate",
        "focus": "Highlight customer care, reliability, and operational responsiveness.",
        "exclude": "Exclude niche technical jargon that does not support service-oriented roles.",
    },
}


@dataclass(slots=True)
class BucketMatch:
    primary_bucket: str
    supporting_buckets: list[str]
    scores: dict[str, int]
    matched_keywords: dict[str, list[str]]


def assign_buckets(*segments: str) -> BucketMatch:
    """Assign a primary bucket and supporting buckets from free-text inputs."""

    normalized_segments = [segment.lower() for segment in segments if segment]
    scores: dict[str, int] = {bucket: 0 for bucket in BUCKET_KEYWORDS}
    matched_keywords: dict[str, list[str]] = {bucket: [] for bucket in BUCKET_KEYWORDS}

    for bucket, keywords in BUCKET_KEYWORDS.items():
        for keyword in sorted(keywords):
            if any(keyword in segment for segment in normalized_segments):
                scores[bucket] += 1
                matched_keywords[bucket].append(keyword)

    ranked = sorted(
        scores.items(),
        key=lambda item: (item[1], len(matched_keywords[item[0]]), item[0] == "Tech"),
        reverse=True,
    )
    primary_bucket = ranked[0][0] if ranked and ranked[0][1] > 0 else "Service"
    supporting_buckets = [bucket for bucket, score in ranked[1:] if score > 0]

    return BucketMatch(
        primary_bucket=primary_bucket,
        supporting_buckets=supporting_buckets,
        scores=scores,
        matched_keywords=matched_keywords,
    )


def get_bucket_defaults(bucket: str) -> dict[str, list[str] | str]:
    """Return scraper and tailoring defaults for a bucket."""

    return BUCKET_DEFAULTS[bucket]

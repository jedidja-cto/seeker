"""Base contracts for scraper implementations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.core.exceptions import ScraperExecutionError


@dataclass(slots=True)
class ScrapeResult:
    source: str
    records: list[dict[str, Any]]


class BaseScraper:
    source_name: str = "unknown"

    async def run(self, query: str) -> ScrapeResult:
        raise NotImplementedError

    def ensure_records(self, records: list[dict[str, Any]]) -> ScrapeResult:
        if not records:
            raise ScraperExecutionError(f"{self.source_name} returned no records.")
        return ScrapeResult(source=self.source_name, records=records)

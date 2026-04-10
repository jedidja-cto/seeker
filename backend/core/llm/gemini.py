"""Gemini model gateway for tailoring workflows."""

from __future__ import annotations

import google.generativeai as genai

from backend.config.settings import GeminiConfig
from backend.core.exceptions import LLMGenerationError


class GeminiTailoringEngine:
    def __init__(self, config: GeminiConfig) -> None:
        self._config = config
        if config.api_key:
            genai.configure(api_key=config.api_key)

    def generate(self, prompt: str) -> str:
        if not self._config.api_key:
            raise LLMGenerationError("Gemini API key is not configured.")

        try:
            model = genai.GenerativeModel(self._config.model)
            response = model.generate_content(
                prompt,
                generation_config={"temperature": self._config.temperature},
            )
        except Exception as exc:  # pragma: no cover
            raise LLMGenerationError("Gemini request failed.") from exc

        text = getattr(response, "text", "").strip()
        if not text:
            raise LLMGenerationError("Gemini returned an empty response.")
        return text

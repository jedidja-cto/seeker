"""Domain-specific exceptions for backend orchestration."""


class BackendError(Exception):
    """Base exception for seeker-com backend failures."""


class ScraperExecutionError(BackendError):
    """Raised when a scraping workflow fails or returns unusable data."""


class LLMGenerationError(BackendError):
    """Raised when an LLM request fails or cannot be parsed safely."""


class OnboardingProcessingError(BackendError):
    """Raised when onboarding data cannot be transformed into a persisted persona."""


class JobProcessingError(BackendError):
    """Raised when raw scraper results cannot be normalized into job leads."""


class CVTailoringError(BackendError):
    """Raised when a job lead cannot be tailored into CV-ready output."""


class PDFGenerationError(BackendError):
    """Raised when tailored CV content cannot be rendered into PDF output."""


class StorageUploadError(BackendError):
    """Raised when a generated PDF cannot be stored or signed in Supabase Storage."""

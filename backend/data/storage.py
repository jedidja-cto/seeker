"""Supabase Storage helpers for generated CV PDFs."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from backend.config.settings import Settings, get_settings
from backend.core.exceptions import StorageUploadError
from supabase import Client, create_client


CV_BUCKET_NAME = "cv_vault"


class CVStorage:
    """Uploads generated CV PDFs to Supabase Storage and returns signed URLs."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.client: Client = create_client(
            self.settings.supabase.url,
            self.settings.supabase.service_role_key,
        )

    def build_storage_path(self, user_id: UUID, job_id: UUID) -> str:
        return f"{user_id}/{job_id}_tailored_cv.pdf"

    def upload_pdf(self, user_id: UUID, job_id: UUID, pdf_bytes: bytes) -> tuple[str, str]:
        """Upload a PDF and return both the storage path and 60-minute signed URL."""

        storage_path = self.build_storage_path(user_id, job_id)

        try:
            self.client.storage.from_(CV_BUCKET_NAME).upload(
                storage_path,
                pdf_bytes,
                {"content-type": "application/pdf", "upsert": "true"},
            )
            signed_url_response = self.client.storage.from_(CV_BUCKET_NAME).create_signed_url(
                storage_path,
                60 * 60,
            )
        except Exception as exc:
            raise StorageUploadError("Failed to upload or sign PDF in Supabase Storage.") from exc

        signed_url = _extract_signed_url(signed_url_response)
        if not signed_url:
            raise StorageUploadError("Supabase Storage did not return a signed URL.")

        return storage_path, signed_url


def _extract_signed_url(response: Any) -> str | None:
    if isinstance(response, dict):
        value = response.get("signedURL") or response.get("signedUrl")
        if isinstance(value, str):
            return value
        data = response.get("data")
        if isinstance(data, dict):
            nested = data.get("signedURL") or data.get("signedUrl")
            if isinstance(nested, str):
                return nested
    return None

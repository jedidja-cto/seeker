"""Runtime settings loader for YAML and environment-based configuration."""

from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = ROOT_DIR / "config.yaml"


class AppConfig(BaseModel):
    name: str = "seeker-com"
    environment: str = "development"
    log_level: str = "INFO"


class FirebaseConfig(BaseModel):
    project_id: str = "seeker-com"
    hosting_site: str = "seeker-com"
    repo_url: str = "https://github.com/jedidja-cto/seeker.git"


class SupabaseConfig(BaseModel):
    url: str = ""
    publishable_key: str = ""
    service_role_key: str = ""
    schema: str = "public"


class ApifyConfig(BaseModel):
    api_token: str = ""
    timeout_seconds: int = 120
    facebook_groups_actor_id: str = "apify/facebook-groups-scraper"
    linkedin_jobs_actor_id: str = "linkedin-jobs-scraper"


class GeminiConfig(BaseModel):
    api_key: str = ""
    model: str = "gemini-1.5-flash"
    temperature: float = 0.2


class Settings(BaseSettings):
    """Application settings sourced from config.yaml and environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_nested_delimiter="__",
        extra="ignore",
    )

    app: AppConfig = Field(default_factory=AppConfig)
    firebase: FirebaseConfig = Field(default_factory=FirebaseConfig)
    supabase: SupabaseConfig = Field(default_factory=SupabaseConfig)
    apify: ApifyConfig = Field(default_factory=ApifyConfig)
    gemini: GeminiConfig = Field(default_factory=GeminiConfig)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        return (
            init_settings,
            cls._yaml_settings_source,
            cls._flat_env_settings_source,
            env_settings,
            dotenv_settings,
            file_secret_settings,
        )

    @classmethod
    def _yaml_settings_source(cls) -> dict[str, Any]:
        config_path = Path.cwd() / "config.yaml"
        if not config_path.exists():
            config_path = DEFAULT_CONFIG_PATH

        if not config_path.exists():
            return {}

        with config_path.open("r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}

        if not isinstance(data, dict):
            raise ValueError("config.yaml must contain a mapping at the top level.")

        return data

    @classmethod
    def _flat_env_settings_source(cls) -> dict[str, Any]:
        """Support flat env keys used by Supabase CLI and local backend tooling."""

        data: dict[str, Any] = {}

        def set_nested(section: str, key: str, value: str | None) -> None:
            if value is None or value == "":
                return
            data.setdefault(section, {})
            data[section][key] = value

        set_nested("supabase", "url", os.getenv("SUPABASE_URL"))
        set_nested("supabase", "service_role_key", os.getenv("SUPABASE_SERVICE_ROLE_KEY"))
        set_nested("supabase", "publishable_key", os.getenv("SUPABASE_PUBLISHABLE_KEY"))
        set_nested("gemini", "api_key", os.getenv("GEMINI_API_KEY"))
        set_nested("apify", "api_token", os.getenv("APIFY_API_TOKEN"))

        return data


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

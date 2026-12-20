"""Settings from environment variables. No secrets or environment-specific values live in code."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "local"
    database_url: str = "postgresql+psycopg://connectiq:connectiq@localhost:5432/connectiq"
    redis_url: str = "redis://localhost:6379/0"

    # Database pool and per-request statement timeout (web requests only).
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_statement_timeout_ms: int = 15_000

    # Uploads and CSV limits.
    max_upload_mb: int = 20
    # A LinkedIn data archive (ZIP) can be larger than a CSV; it has its own limit and route.
    max_archive_mb: int = 60
    max_rows: int = 100_000
    max_columns: int = 60
    max_request_body_kb: int = 64
    # Canonical fields that must be present as columns (see app/modules/uploads/schema.py).
    # Comma-separated in the environment, e.g. CSV_REQUIRED_COLUMNS=first_name,profile_url
    csv_required_columns: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["first_name", "last_name", "profile_url"]
    )

    # Sessions and login protection.
    session_cookie_name: str = "connectiq_session"
    session_ttl_hours: int = 12
    cookie_secure: bool = False  # set true when served over HTTPS
    allow_registration: bool = True
    login_max_attempts: int = 10
    login_window_seconds: int = 900

    # Processing.
    progress_every_rows: int = 500
    job_stale_seconds: int = 900
    task_max_retries: int = 3
    task_retry_backoff_max_seconds: int = 60
    task_time_limit_seconds: int = 600
    task_soft_time_limit_seconds: int = 540

    max_page_size: int = 200
    export_max_rows: int = 100_000

    # Assistant (chat about results, research a person). Off unless a provider is chosen.
    assist_provider: Literal["off", "groq", "ollama"] = "off"
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    ollama_base_url: str = "http://host.docker.internal:11434/v1"
    ollama_model: str = "qwen3:8b"
    # Models tried in order when the main one fails (quota used up, down, too slow, retired): "provider:model", comma
    # separated. Providers: groq, ollama, openrouter, cerebras, gemini, mistral. One whose key isn't set is skipped.
    assist_fallbacks: str = "groq:openai/gpt-oss-20b,groq:qwen/qwen3.8-27b"
    openrouter_api_key: SecretStr | None = None
    cerebras_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    mistral_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None
    tavily_base_url: str = "https://api.tavily.com"
    assist_timeout_seconds: int = 60
    assist_max_steps: int = 5
    assist_max_rows: int = 20
    assist_questions_per_hour: int = 120
    assist_research_per_day: int = 30
    # Company research: seconds between model calls, to stay inside a free tier's rate limit.
    enrichment_pause_seconds: float = 2.0
    # Public LinkedIn profiles through Bright Data's Web Scraper API (off without a key).
    brightdata_api_key: SecretStr | None = Field(
        None, validation_alias=AliasChoices("BRIGHTDATA_API_KEY", "BRIGHT_DATA_API_KEY")
    )
    brightdata_profiles_dataset: str = "gd_l1viktl72bvl7bjuj0"  # "LinkedIn profiles, collect by URL"
    brightdata_timeout_seconds: float = 60.0
    brightdata_poll_seconds: float = 20.0
    # Your Bright Data price per profile, for the cost shown before a lookup (leave empty to show counts only).
    brightdata_price_per_profile: float | None = None
    # Prices for the usage page's cost estimate (your provider's current prices; leave empty to show counts only).
    llm_price_input_per_mtok: float | None = None
    llm_price_output_per_mtok: float | None = None
    search_price_per_call: float | None = None
    # The read-only MCP connector (python -m app.mcp_server): whose data it reads, and the local time zone that
    # decides "today" and "this week". Off until MCP_OWNER_EMAIL is set.
    mcp_owner_email: str | None = None
    mcp_timezone: str = "UTC"
    mcp_max_rows: int = 50

    @field_validator(
        "llm_price_input_per_mtok",
        "llm_price_output_per_mtok",
        "search_price_per_call",
        "brightdata_price_per_profile",
        mode="before",
    )
    @classmethod
    def _empty_price(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("csv_required_columns", mode="before")
    @classmethod
    def _split(cls, value: object) -> object:
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        return value

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_archive_bytes(self) -> int:
        return self.max_archive_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()

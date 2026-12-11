from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from naijaledger.db.connection import DEFAULT_DATABASE_URL


def load_settings() -> "Settings":
    return Settings()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = DEFAULT_DATABASE_URL
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5173",
            "http://127.0.0.1:5174",
        ]
    )
    api_rate_limit_enabled: bool = True
    # 300/min leaves headroom for SPA primary-nav + React StrictMode double-fetches;
    # 60/min 429'd ordinary Explore→Map→Graph→Stories→Sources browsing (#215).
    api_rate_limit_per_minute: int = Field(default=300, ge=1)
    api_rate_limit_max_keys: int = Field(default=10_000, ge=1)
    api_trust_forwarded_for: bool = False
    api_partner_export_tokens: list[str] = Field(default_factory=list)
    api_partner_export_per_minute: int = Field(default=300, ge=1)
    minio_endpoint: str = "http://localhost:9000"
    minio_access_key: str = "changeme"
    minio_secret_key: str = "changeme"
    minio_bucket: str = "naijaledger-archive"
    minio_retention_days: int = 3650
    fetch_http_timeout: float = 60.0
    scrapling_timeout: float = 60.0
    scrapling_impersonate: str = "chrome"
    scrapling_stealthy_headers: bool = True
    playwright_timeout: float = 90.0
    playwright_headless: bool = True
    playwright_network_idle: bool = True
    playwright_post_wait_ms: int = 1000
    # Hosts whose TLS we deliberately do not verify (founder: NOCOPO expired cert).
    http_insecure_tls_hosts: list[str] = Field(default_factory=lambda: ["nocopo.bpp.gov.ng"])
    catalog_discovery_max_children: int = 50
    catalog_subdir_max: int = 3
    # None = uncapped product default. Optional positive int is a smoke-test cap only.
    normalize_load_max_rows: int | None = None
    budget_pdf_max_bytes: int = 25_000_000
    magika_min_confidence: float = 0.5
    ocr_max_pages: int = 20
    vision_llm_enabled: bool = False
    job_lock_timeout_seconds: int = 1800
    job_max_attempts: int = 3
    # Loader pacing (see naijaledger.finance.loader_pacing). Pacing ≠ row caps.
    # Defaults aim ≤30 min wall-clock for full GovSpend (~5k pages) via concurrency.
    loader_request_delay_s: float = 0.25
    loader_publication_delay_s: float = 0.5
    loader_backoff_base_s: float = 2.0
    loader_backoff_max_s: float = 60.0
    loader_max_retries: int = Field(default=4, ge=1)
    loader_concurrency: int = Field(default=6, ge=1)

    @field_validator("api_cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("api_partner_export_tokens", mode="before")
    @classmethod
    def parse_partner_tokens(cls, value: object) -> object:
        if isinstance(value, str):
            return [token.strip() for token in value.split(",") if token.strip()]
        return value

    @field_validator("http_insecure_tls_hosts", mode="before")
    @classmethod
    def parse_insecure_tls_hosts(cls, value: object) -> object:
        if isinstance(value, str):
            return [host.strip() for host in value.split(",") if host.strip()]
        return value

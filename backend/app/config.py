from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import PostgresDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DENSE_DIMENSION = 384
VISION_DIMENSION = 512
SCHEMA_VERSION = 1
PREPROCESSING_VERSION = "rgb-clipproc-v1"
TEXT_BUILDER_VERSION = "product-text-v1"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    database_url: PostgresDsn = PostgresDsn(
        "postgresql+asyncpg://recallshield:recallshield@localhost:5432/recallshield"
    )
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None
    cpsc_api_base: str = "https://www.saferproducts.gov/RestWebServices/Recall"

    dense_model: str = "BAAI/bge-small-en-v1.5"
    dense_model_revision: str = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
    dense_query_instruction: str = "Represent this sentence for searching relevant passages: "
    vision_model: str = "openai/clip-vit-base-patch32"
    vision_model_revision: str = "3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268"
    sparse_model: str = "Qdrant/bm25"
    sparse_model_revision: str = "22b8d2af71a76161e18dd432d2cee0eefa66e412"
    model_cache_dir: Path = Path("/models")
    encoder_device: str = "cpu"
    encoder_workers: int = 2
    encoder_queue_limit: int = 16

    data_dir: Path = Path("/data")
    artifact_dir: Path = Path("/artifacts")
    collection_suffix: str = "v1"

    hnsw_m: int = 16
    hnsw_ef_construct: int = 100
    hnsw_ef: int = 64
    max_upload_mb: int = 10
    max_image_megapixels: int = 25
    max_query_chars: int = 500
    max_top_k: int = 30
    max_candidates: int = 150
    exact_match_cap: int = 200
    reverse_top_k: int = 100
    reverse_max_candidates: int = 1000
    search_time_budget_ms: int = 3000
    ingest_interval_hours: int = 24
    scheduled_sync_enabled: bool = False
    scheduled_sync_lookback_days: int = 14

    external_connect_timeout_s: float = 5.0
    external_read_timeout_s: float = 30.0
    external_max_retries: int = 4
    cpsc_min_request_interval_s: float = 1.0
    image_max_per_notice: int = 3
    image_download_concurrency: int = 4

    frontend_origin: str = "http://localhost:3000,http://127.0.0.1:3000"
    session_ttl_hours: int = 72
    session_cookie_name: str = "rs_session"
    cookie_secure: bool = False
    demo_mode: bool = True
    demo_user_email: str = "demo@recallshield.local"
    demo_user_password: str | None = None
    demo_second_user_email: str = "other@recallshield.local"
    demo_second_user_password: str | None = None

    rate_limit_search_per_minute: int = 60
    rate_limit_auth_per_minute: int = 10

    job_batch_size: int = 8
    job_lease_seconds: int = 120
    job_max_attempts: int = 5
    worker_poll_seconds: float = 2.0

    @field_validator("encoder_workers")
    @classmethod
    def encoder_workers_positive(cls, value: int) -> int:
        if value < 1:
            raise ValueError("encoder_workers must be at least 1")
        return value

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def manifest_dir(self) -> Path:
        return self.data_dir / "manifests"

    @property
    def image_dir(self) -> Path:
        return self.data_dir / "images"

    @property
    def curated_dir(self) -> Path:
        return self.data_dir / "curated"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def frontend_origins(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.frontend_origin.split(",") if origin.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def collection_name(self, logical: str) -> str:
        return f"{logical}_{self.collection_suffix}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

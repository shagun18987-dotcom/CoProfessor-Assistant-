"""Central configuration. Everything is overridable by environment variable / .env.

Two ready-made profiles:
  * demo  - SQLite, in-process vector index, offline engine. Zero external services.
  * prod  - PostgreSQL, Qdrant, Redis, a hosted LLM. See docker-compose.yml.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "demo"
    data_dir: Path = ROOT / "data"
    database_url: str = ""  # default derived below
    secret_key: str = "dev-secret-change-me-in-production-please"
    access_token_minutes: int = 60 * 12
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000"]

    # --- LLM -------------------------------------------------------------
    llm_provider: str = "offline"  # offline | gemini | openai | anthropic
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""  # OpenAI-compatible: OpenAI, Ollama (http://localhost:11434/v1), vLLM...
    llm_timeout_s: float = 90.0
    llm_cache: bool = True

    # --- embeddings / retrieval -----------------------------------------
    embed_provider: str = "hashing"  # hashing | sentence-transformers | openai | gemini
    embed_model: str = ""
    embed_dim: int = 768
    vector_store: str = "local"  # local | qdrant
    qdrant_url: str = "http://localhost:6333"
    reranker: str = "lexical"  # lexical | cross-encoder | none
    chunk_chars: int = 900
    chunk_overlap: int = 120
    retrieval_k: int = 10

    # --- platform --------------------------------------------------------
    redis_url: str = ""
    embedded_worker: bool = True  # run the job worker inside the API process (demo)
    rate_limit_per_min: int = 240
    llm_rate_limit_per_min: int = 30
    max_upload_mb: int = 50
    min_segment_minutes: int = 2

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'coprof.db').as_posix()}"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    s.upload_dir.mkdir(parents=True, exist_ok=True)
    return s

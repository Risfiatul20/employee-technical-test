"""Typed environment configuration and Gemini endpoint resolution.

All paths are resolved against the ``backend/`` directory so the app behaves the
same whether it is started from the repository root, from ``backend/`` or from a
container working directory.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

load_dotenv(BASE_DIR / ".env")

DEFAULT_JWT_SECRET = "dev-only-secret-change-me-before-deploying"
MAX_REPORT_CHARS = 25_000
MAX_PDF_BYTES = 5 * 1024 * 1024


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _resolve_database_path(raw: str) -> Path:
    path = Path(raw or "./data/app.db")
    return path if path.is_absolute() else (BASE_DIR / path).resolve()


def _cors_origins(raw: str) -> list[str]:
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]


@dataclass
class Settings:
    """Runtime configuration. Mutable so tests can override single fields."""

    llm_mode: str = "auto"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_fallback_model: str = "gemini-3-flash-preview"
    gemini_embedding_model: str = "gemini-embedding-001"
    llm_timeout_seconds: int = 25
    jwt_secret_key: str = DEFAULT_JWT_SECRET
    jwt_ttl_minutes: int = 720
    database_path: Path = field(default_factory=lambda: DATA_DIR / "app.db")
    cors_origins: list[str] = field(default_factory=list)
    max_report_chars: int = MAX_REPORT_CHARS
    max_pdf_bytes: int = MAX_PDF_BYTES

    @property
    def resolved_llm_mode(self) -> str:
        """``mock`` when forced or key-less; ``live`` for auto/live with a key."""
        mode = self.llm_mode.strip().lower()
        if mode == "mock" or not self.gemini_api_key:
            return "mock"
        return "live"

    @property
    def primary_model(self) -> str:
        return self.gemini_model.strip() or "gemini-3.1-flash-lite"

    @property
    def fallback_model(self) -> str:
        return self.gemini_fallback_model.strip() or "gemini-3-flash-preview"


def endpoint_hosts(api_key: str) -> list[str]:
    """Preferred host first, the other host second.

    Prefixes are a hint, not a guarantee: keys issued as ``AQ.`` can be served by
    either AI Studio or Vertex Express, so the client falls back across hosts
    when one answers 403/404 for the key.
    """
    if api_key.startswith("AQ."):
        return ["aiplatform", "generativelanguage"]
    return ["generativelanguage", "aiplatform"]


def gemini_endpoint(model: str, api_key: str, host: str | None = None) -> str:
    host = host or endpoint_hosts(api_key)[0]
    if host == "aiplatform":
        return (
            "https://aiplatform.googleapis.com/v1/publishers/google/models/"
            f"{model}:generateContent?key={api_key}"
        )
    return (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )


def gemini_embed_endpoint(model: str, api_key: str) -> str:
    return (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent"
        f"?key={api_key}"
    )


def build_settings() -> Settings:
    return Settings(
        llm_mode=_env("LLM_MODE", "auto").lower() or "auto",
        gemini_api_key=_env("GEMINI_API_KEY"),
        gemini_model=_env("GEMINI_MODEL", "gemini-3.1-flash-lite"),
        gemini_fallback_model=_env("GEMINI_FALLBACK_MODEL", "gemini-3-flash-preview"),
        gemini_embedding_model=_env("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"),
        llm_timeout_seconds=_env_int("LLM_TIMEOUT_SECONDS", 25),
        jwt_secret_key=_env("JWT_SECRET_KEY", DEFAULT_JWT_SECRET),
        jwt_ttl_minutes=_env_int("JWT_TTL_MINUTES", 720),
        database_path=_resolve_database_path(_env("DATABASE_PATH", "./data/app.db")),
        cors_origins=_cors_origins(_env("CORS_ORIGINS", "")),
        max_report_chars=MAX_REPORT_CHARS,
        max_pdf_bytes=MAX_PDF_BYTES,
    )


settings = build_settings()

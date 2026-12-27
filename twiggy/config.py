"""Runtime settings. Every value can be overridden by an environment variable of the same name."""

import os
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class LLMProvider(BaseModel):
    """One OpenAI-compatible chat endpoint (Gemini, Groq, OpenRouter, Ollama, ...)."""

    base_url: str = ""
    api_key: SecretStr = SecretStr("")
    model: str = ""
    price_in: float = 0.0  # USD per million input tokens, used only for cost reporting
    price_out: float = 0.0  # USD per million output tokens

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = f"sqlite+aiosqlite:///{ROOT / 'twiggy.db'}"
    port: int = 8000
    # Render sets RENDER_EXTERNAL_URL itself, so nothing has to be typed there.
    public_url: str = Field(default="", validate_default=True)
    # Where Genie reaches the MCP server. Defaults to this same process over real HTTP.
    mcp_url: str = ""

    session_ttl_days: int = 30
    confirmation_ttl_seconds: int = Field(default=600, ge=1)
    high_value_threshold: int = 2000

    # Delivery model: ETA = prep + ceil(haversine km * road_factor / speed_kmh * 60)
    road_factor: float = 1.3
    speed_kmh: float = 24.0
    delivery_radius_km: float = 25.0

    # Order simulator. Cooking and travel run at this many real seconds per simulated minute.
    sim_seconds_per_minute: float = 2.0
    sim_accept_after_seconds: float = 20.0
    sim_prepare_after_seconds: float = 60.0
    sim_tick_seconds: float = 1.0

    eval_token_enabled: bool = True
    # Creates the public test logins listed in the README.
    test_logins_enabled: bool = True

    llm_base_url: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    llm_price_in: float = 0.0
    llm_price_out: float = 0.0
    llm_fallback_base_url: str = ""
    llm_fallback_api_key: SecretStr = SecretStr("")
    llm_fallback_model: str = ""
    llm_reasoning_effort: str = ""
    agent_max_steps: int = 8
    chat_rate_per_minute: int = 20
    # One shared limit for the REST commerce calls and the MCP tool calls, per user.
    api_rate_per_minute: int = 60
    llm_timeout_seconds: float = 45.0
    # For all users together. Above this Genie uses its built-in path, so nobody can burn a free quota.
    llm_calls_per_minute: int = 60
    llm_calls_per_day: int = 3000

    @field_validator("public_url")
    @classmethod
    def complete_url(cls, value: str) -> str:
        value = value.strip() or os.environ.get("RENDER_EXTERNAL_URL", "") or "http://localhost:8000"
        return (value if "://" in value else f"https://{value}").rstrip("/")

    @field_validator("database_url")
    @classmethod
    def use_async_driver(cls, value: str) -> str:
        """Hosted Postgres hands out sync URLs with libpq options that asyncpg does not accept."""
        value = value.strip()
        if not value:
            raise ValueError("DATABASE_URL is empty. Paste the Postgres connection string, or remove it.")
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                value = "postgresql+asyncpg://" + value.removeprefix(prefix)
        if value.startswith("postgresql+asyncpg://") and "?" in value:
            base, _, query = value.partition("?")
            value = base + ("?ssl=require" if "sslmode=" in query and "disable" not in query else "")
        return value

    @property
    def mcp_endpoint(self) -> str:
        return self.mcp_url or f"http://127.0.0.1:{self.port}/mcp"

    @property
    def llm_providers(self) -> list[LLMProvider]:
        primary = LLMProvider(
            base_url=self.llm_base_url,
            api_key=self.llm_api_key,
            model=self.llm_model,
            price_in=self.llm_price_in,
            price_out=self.llm_price_out,
        )
        fallback = LLMProvider(
            base_url=self.llm_fallback_base_url,
            api_key=self.llm_fallback_api_key,
            model=self.llm_fallback_model,
        )
        return [p for p in (primary, fallback) if p.configured]


@lru_cache
def get_settings() -> Settings:
    return Settings()

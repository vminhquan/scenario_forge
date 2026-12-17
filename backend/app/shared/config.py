from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    api_prefix: str = "/api/v1"
    database_url: str = "postgresql+asyncpg://scenario:change-me@localhost:5432/scenario_forge"
    jwt_secret: str = Field(default="development-only-change-before-production-123456", min_length=32)
    jwt_access_ttl_minutes: int = 15
    jwt_refresh_ttl_days: int = 7
    worker_service_token: str = Field(default="development-worker-token-change-me", min_length=16)
    embedding_provider: str = "disabled"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 768
    openai_api_key: str | None = None
    embedding_request_timeout_seconds: float = 15.0
    rag_data_source: str = "postgres"
    # Transactional email (sign-up verification, password reset) through Resend. Without a key, development
    # writes the email to the backend log instead; other environments refuse with 503.
    resend_api_key: str | None = None
    # Resend only sends from a verified domain; onboarding@resend.dev reaches the Resend account owner only.
    mail_from: str = "Scenario Forge <onboarding@resend.dev>"
    # "Sign in with Google": OAuth 2.0 Web client ID from Google Cloud Console. Empty hides the button.
    google_client_id: str = ""
    cors_origins: str = "http://localhost:3000"
    max_xosc_size_bytes: int = 10 * 1024 * 1024
    # Scenario-generation Agent (agent/ service). Empty URL disables generation endpoints with 503.
    agent_service_url: str = "http://localhost:8100"
    agent_api_key: str = ""
    # Covers the LLM turns plus, when agent checks scenarios on CARLA, one Bridge run per submission.
    agent_timeout_seconds: float = 600.0
    # Bridges open their own socket to agent for validate.request (CARLA check with a no-brain ego): the URL as the
    # Bridge machine reaches agent (ws://<host>:8100/v1/bridge/ws), and the secret agent verifies tokens with
    # (agent's BRIDGE_AGENT_SECRET). Either empty: bridge.welcome offers no agent channel.
    agent_bridge_ws_url: str = ""
    bridge_agent_secret: str = ""
    agent_bridge_token_ttl_hours: int = 24
    # USD per 1M tokens for the cost report (defaults: gpt-4o-mini list price, check before relying on it).
    llm_price_input_per_mtok: float = 0.15
    llm_price_output_per_mtok: float = 0.60
    max_catalog_upload_bytes: int = 50 * 1024 * 1024
    # Simulator Runner over the Bridge: per test case limit sent in run.assign; a RUNNING case with no result
    # after timeout + 60 s is failed with TIMEOUT.
    bridge_job_timeout_seconds: int = 300
    # Shared CARLA machine (docs/07-bridge-va-chay-kich-ban.md): one machine serves every SHARED project, so each run and
    # each user is capped. Runs per user count every run requested in the last hour.
    # CARLA version of the shared machine: the platform of test cases built on the DEFAULT data.
    shared_carla_version: str = "0.9.15"
    shared_run_max_cases: int = 10
    shared_runs_per_user_per_hour: int = 5
    max_trace_bytes: int = 20 * 1024 * 1024
    # Guest accounts (docs/03-backend.md): "Dùng thử" without signing up. A guest gets one SHARED sandbox
    # project, a few generations on the system's OpenAI key, and is suspended after this many days without a session.
    guest_enabled: bool = True
    guest_llm_quota: int = 5
    guest_retention_days: int = 7
    guest_creations_per_ip_per_hour: int = 3
    # GitHub Actions' OPENAI_ENABLED (docs/03-backend.md): whether the system lends its OpenAI key to generation
    # and RAG embeddings. Unset: on when OPENAI_API_KEY is set. Off: every user must save their own key (Cài đặt AI).
    system_llm_enabled: bool | None = None
    # Encrypts users' OpenAI keys at rest; empty = a key derived from JWT_SECRET.
    llm_key_encryption_secret: str = ""
    # Model the system key generates with (agent's AGENT_MODEL_NAME), shown in Cài đặt AI.
    # AGENT2_MODEL_NAME: the name before the agent2 → agent rename, read until every .env uses the new one.
    agent_model_name: str = Field(default="gpt-4o-mini", validation_alias=AliasChoices("AGENT_MODEL_NAME", "AGENT2_MODEL_NAME"))

    @field_validator("database_url")
    @classmethod
    def _use_asyncpg_driver(cls, value: str) -> str:
        # Hosted Postgres (Render, Heroku, ...) hands out postgres:// or postgresql:// URLs;
        # the app engine needs the asyncpg driver and Alembic strips it again for psycopg.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+asyncpg://" + value[len(prefix):]
        return value

    @model_validator(mode="after")
    def _reject_default_secrets_outside_development(self) -> "Settings":
        if self.app_env not in {"development", "test"}:
            if self.jwt_secret.startswith("development-") or self.worker_service_token.startswith("development-"):
                raise ValueError("JWT_SECRET and WORKER_SERVICE_TOKEN must be set outside development")
        if self.embedding_dim != 768:
            raise ValueError("EMBEDDING_DIM must be 768 to match the vector(768) column created by migrations")
        return self

    @property
    def system_llm_on(self) -> bool:
        if self.system_llm_enabled is not None:
            return self.system_llm_enabled and bool(self.openai_api_key)
        return bool(self.openai_api_key)

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

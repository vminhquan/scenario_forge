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
    # Email giao dịch (xác minh đăng ký, đặt lại mật khẩu) gửi qua Resend. Không có key thì môi trường development
    # ghi email vào log của backend; các môi trường khác từ chối với 503.
    resend_api_key: str | None = None
    # Resend chỉ gửi từ domain đã xác minh; onboarding@resend.dev chỉ tới được chủ tài khoản Resend.
    mail_from: str = "Scenario Forge <onboarding@resend.dev>"
    # "Sign in with Google": OAuth 2.0 Web client ID lấy từ Google Cloud Console. Để trống thì ẩn nút.
    google_client_id: str = ""
    cors_origins: str = "http://localhost:3000"
    max_xosc_size_bytes: int = 10 * 1024 * 1024
    # Agent sinh kịch bản (service agent/). URL trống thì các endpoint sinh kịch bản trả 503.
    agent_service_url: str = "http://localhost:8100"
    agent_api_key: str = ""
    # Bao gồm các lượt LLM, và khi agent kiểm tra kịch bản trên CARLA thì thêm một Bridge run cho mỗi lần nộp.
    agent_timeout_seconds: float = 600.0
    # Bridge tự mở socket tới agent cho validate.request (kiểm tra trên CARLA với ego không tự lái). Cần hai giá trị:
    # URL mà máy Bridge dùng để tới agent (ws://<host>:8100/v1/bridge/ws), và secret agent dùng để xác minh token
    # (BRIDGE_AGENT_SECRET của agent). Một trong hai trống thì bridge.welcome không cung cấp kênh agent.
    agent_bridge_ws_url: str = ""
    bridge_agent_secret: str = ""
    agent_bridge_token_ttl_hours: int = 24
    # USD cho mỗi 1M token, dùng cho báo cáo chi phí (mặc định: giá niêm yết của gpt-4o-mini, kiểm tra lại trước khi dựa vào).
    llm_price_input_per_mtok: float = 0.15
    llm_price_output_per_mtok: float = 0.60
    max_catalog_upload_bytes: int = 50 * 1024 * 1024
    # Simulator Runner qua Bridge: giới hạn cho mỗi test case, gửi trong run.assign. Case đang RUNNING mà chưa có
    # kết quả sau timeout + 60 s thì bị đánh lỗi TIMEOUT.
    bridge_job_timeout_seconds: int = 300
    # Máy CARLA dùng chung (docs/07-bridge-va-chay-kich-ban.md): một máy phục vụ mọi project SHARED, nên mỗi run và
    # mỗi user đều bị giới hạn. Số run của mỗi user tính mọi run đã yêu cầu trong một giờ qua.
    # Phiên bản CARLA của máy dùng chung: nền tảng của các test case dựng trên dữ liệu DEFAULT.
    shared_carla_version: str = "0.9.15"
    shared_run_max_cases: int = 10
    shared_runs_per_user_per_hour: int = 5
    max_trace_bytes: int = 20 * 1024 * 1024
    # Tài khoản khách (docs/03-backend.md): "Dùng thử" không cần đăng ký. Khách có một project sandbox SHARED,
    # vài lượt sinh kịch bản bằng OpenAI key của hệ thống, và bị tạm khóa sau số ngày này không có phiên đăng nhập.
    guest_enabled: bool = True
    guest_llm_quota: int = 5
    guest_retention_days: int = 7
    guest_creations_per_ip_per_hour: int = 3
    # OPENAI_ENABLED của GitHub Actions (docs/03-backend.md): hệ thống có cho dùng OpenAI key của mình để sinh kịch bản
    # và tạo embedding RAG hay không. Không đặt: bật khi có OPENAI_API_KEY. Tắt: mỗi user phải lưu key riêng (Cài đặt AI).
    system_llm_enabled: bool | None = None
    # Mã hóa OpenAI key của user khi lưu; để trống thì dùng key dẫn xuất từ JWT_SECRET.
    llm_key_encryption_secret: str = ""
    # Model mà key hệ thống dùng để sinh kịch bản (AGENT_MODEL_NAME của agent), hiển thị trong Cài đặt AI.
    # AGENT2_MODEL_NAME: tên cũ trước khi đổi agent2 → agent, vẫn đọc cho tới khi mọi .env dùng tên mới.
    agent_model_name: str = Field(default="gpt-4o-mini", validation_alias=AliasChoices("AGENT_MODEL_NAME", "AGENT2_MODEL_NAME"))

    @field_validator("database_url")
    @classmethod
    def _use_asyncpg_driver(cls, value: str) -> str:
        # Postgres hosted (Render, Heroku, ...) cấp URL dạng postgres:// hoặc postgresql://.
        # Engine của app cần driver asyncpg, còn Alembic lại bỏ nó đi để dùng psycopg.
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

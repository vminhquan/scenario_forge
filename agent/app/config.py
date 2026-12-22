from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="OPENAI_API_KEY",
    )
    agent_api_key: SecretStr | None = Field(default=None, validation_alias="AGENT_API_KEY")
    # Base URL của Backend (vd. http://backend:8000) cho các lệnh gọi tool catalog và bước lưu; bắt buộc để sinh scenario.
    backend_url: str | None = Field(default=None, validation_alias="BACKEND_URL")
    model_name: str = Field(
        default="gpt-4o-mini",
        validation_alias="AGENT_MODEL_NAME",
    )
    # Log của lượt chạy (app.logs): INFO ghi mọi lượt, lệnh gọi tool và kết quả; DEBUG thêm system prompt và XOSC.
    log_level: str = Field(default="INFO", validation_alias="AGENT_LOG_LEVEL")
    # Độ dài tối đa của văn bản ghi log cho một giá trị; 0 thì ghi đầy đủ kết quả và tham số của tool.
    log_max_chars: int = Field(default=4000, ge=0, validation_alias="AGENT_LOG_MAX_CHARS")
    # Bridge gọi vào /v1/bridge/ws bằng token do Backend ký với secret này; để trống thì không Bridge nào kết nối được.
    bridge_agent_secret: SecretStr | None = Field(default=None, validation_alias="BRIDGE_AGENT_SECRET")
    # Scenario hợp lệ còn được chạy trên CARLA của Bridge thuộc project, với ego không có "não"; ego này phải va chạm.
    # off: không bao giờ chạy; optional: bỏ qua khi không có verdict trả về (Bridge vắng, CARLA sập);
    # required: khi đó lượt chạy thất bại.
    carla_validation: Literal["off", "optional", "required"] = Field(default="optional", validation_alias="AGENT_CARLA_VALIDATION")
    # Giới hạn thời gian của một lần chạy ScenarioRunner trên Bridge (giây); agent chờ thêm một phút cho hàng đợi và việc tải map.
    carla_validation_timeout_s: float = Field(default=120, gt=0, validation_alias="AGENT_CARLA_VALIDATION_TIMEOUT_S")


@lru_cache
def get_settings() -> Settings:
    return Settings()

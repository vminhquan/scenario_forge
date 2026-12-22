from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.modules.catalog.schemas import CatalogSnapshotResponse
from app.shared.infrastructure.models import DangerLevel, GenerationStatus


class GenerationCreate(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    # DEFAULT = dữ liệu CARLA có sẵn; PROJECT = dữ liệu đồng bộ từ CARLA của người dùng (Worker) hoặc do admin import.
    catalog_source: Literal["DEFAULT", "PROJECT"] = "DEFAULT"
    catalog_snapshot_id: int | None = None
    map_name: str | None = Field(default=None, max_length=120)
    auto_repair: bool = True
    seed: int | None = Field(default=None, ge=0)
    # Form có cấu trúc: form như đã gửi và các ràng buộc nó đặt ra.
    spec: dict[str, Any] | None = None
    constraints: dict[str, Any] | None = None
    # 5 metadata từ /test-cases/new: chọn dữ liệu CARLA của `map_code` và ràng buộc kết quả.
    metadata: "GenerationMetadata | None" = None
    # Dùng lại kết quả của một request giống hệt trước đó thay vì gọi lại LLM.
    use_cache: bool = True


class GenerationMetadata(BaseModel):
    """Map là bắt buộc; ego bắt buộc theo create_generation (Agent không bao giờ chọn ego); các giá trị khác
    là tùy chọn và nếu bỏ trống thì do Agent chọn."""

    map_code: str = Field(min_length=1, max_length=120)
    ego_vehicle_code: str | None = Field(default=None, min_length=1, max_length=255)
    adversary_type: str | None = Field(default=None, min_length=1, max_length=120)
    environment_code: str | None = Field(default=None, min_length=1, max_length=120)


GenerationCreate.model_rebuild()


class SuggestedMetadata(BaseModel):
    map_code: str
    ego_vehicle_code: str
    adversary_type: str
    environment_code: str
    danger_level: DangerLevel
    tag_names: list[str]


class GenerationResponse(BaseModel):
    id: int
    status: GenerationStatus
    prompt: str
    catalog: CatalogSnapshotResponse
    generation_mode: str
    model: str | None
    scenario_ir: dict[str, Any]
    # {"spec", "constraints"} khi sinh từ form có cấu trúc.
    form: dict[str, Any] | None = None
    cache_hit: bool = False
    usage: dict[str, int] = Field(default_factory=dict)
    interpretation: dict[str, Any]
    validation: dict[str, Any]
    threat_score: dict[str, Any]
    grounding: dict[str, Any]
    xosc_validation: dict[str, Any]
    retrieved_regulations: list[str]
    warnings: list[str]
    xosc: str
    xosc_sha256: str
    suggested_metadata: SuggestedMetadata
    accepted_test_case_id: int | None
    created_by: int
    created_at: datetime


class GenerationAccept(BaseModel):
    """Metadata của test case PENDING mà một generation được lưu thành (không version, không bước nháp)."""

    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    map_code: str = Field(min_length=1, max_length=120)
    ego_vehicle_code: str = Field(min_length=1, max_length=255)
    adversary_type: str = Field(min_length=1, max_length=120)
    environment_code: str = Field(min_length=1, max_length=120)
    danger_level: DangerLevel
    tag_names: list[str] = Field(default_factory=list)

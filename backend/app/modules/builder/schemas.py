from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.modules.testcase.schemas import TestCaseResponse
from app.shared.infrastructure.models import BuilderSessionStatus, DangerLevel


class BuilderMapOptions(BaseModel):
    """Một map đã chọn và các giá trị người dùng tick cho map đó. Session mới cần một ego (BuilderSessionCreate);
    danh sách nào khác để trống thì nhóm đó do Agent quyết định."""

    map_code: str = Field(min_length=1, max_length=120)
    # Dữ liệu CARLA mà màn hình dùng để liệt kê lựa chọn, để việc sinh dùng đúng dữ liệu đó (None ở session cũ).
    catalog_snapshot_id: int | None = None
    ego_vehicle_codes: list[str] = Field(default_factory=list, max_length=50)
    adversary_types: list[str] = Field(default_factory=list, max_length=50)
    environment_codes: list[str] = Field(default_factory=list, max_length=50)
    danger_levels: list[DangerLevel] = Field(default_factory=list, max_length=4)


class BuilderSessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=290)
    description: str = Field(min_length=3, max_length=3800)
    catalog_source: Literal["DEFAULT", "PROJECT"] = "DEFAULT"
    # Ego duy nhất của session, chọn ở phía trên các map; nó được chép sang mọi map (BuilderMapOptions giữ dạng danh sách
    # để session cũ có nhiều ego vẫn tải được).
    ego_vehicle_code: str | None = Field(default=None, min_length=1, max_length=255)
    maps: list[BuilderMapOptions] = Field(min_length=1, max_length=20)
    tag_names: list[str] = Field(default_factory=list, max_length=20)
    # Các mức độ khó mà các case được phân bổ (agent đạt từng mức theo t_avail); chép sang mọi map như ego.
    # Số lượng case do agent quyết định: bảng pairwise của những gì mô tả để ngỏ.
    difficulty_levels: list[DangerLevel] = Field(default_factory=lambda: [DangerLevel.HIGH], min_length=1, max_length=4)

    @field_validator("maps")
    @classmethod
    def unique_maps(cls, maps: list[BuilderMapOptions]) -> list[BuilderMapOptions]:
        codes = [item.map_code for item in maps]
        if len(set(codes)) != len(codes):
            raise ValueError("Each map can be picked only once")
        return maps

    @model_validator(mode="after")
    def single_ego(self) -> BuilderSessionCreate:
        # Ego do người dùng cố định, Agent không bao giờ chọn ngẫu nhiên: đúng một xe, giống nhau trên mọi map.
        if self.ego_vehicle_code:
            for item in self.maps:
                item.ego_vehicle_codes = [self.ego_vehicle_code]
        egos = {code for item in self.maps for code in item.ego_vehicle_codes}
        if any(not item.ego_vehicle_codes for item in self.maps) or len(egos) != 1:
            raise ValueError("Pick exactly one ego vehicle for the session")
        self.ego_vehicle_code = egos.pop()
        for item in self.maps:
            item.danger_levels = list(dict.fromkeys(self.difficulty_levels))
        return self


class BuilderError(BaseModel):
    variant_no: int
    map_code: str
    code: str
    message: str


class GeneratedMap(BaseModel):
    map_code: str
    count: int


class BuilderSessionSummary(BaseModel):
    id: int
    title: str
    title_source: str
    prompt: str
    catalog_source: str
    maps: list[BuilderMapOptions]
    # Các map mà case đã rơi vào, được chốt khi sinh xong (rỗng khi đang GENERATING).
    generated_maps: list[GeneratedMap] = []
    tag_names: list[str]
    target_count: int
    status: BuilderSessionStatus
    succeeded_count: int
    failed_count: int
    # Các test case đã lưu còn chờ reviewer (status PENDING).
    pending_count: int = 0
    created_by: int
    created_by_name: str | None = None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None


class SessionCreator(BaseModel):
    id: int
    name: str


class BuilderSessionFacets(BaseModel):
    creators: list[SessionCreator]
    map_codes: list[str]


class BuilderSessionDetail(BuilderSessionSummary):
    errors: list[BuilderError]
    test_cases: list[TestCaseResponse]

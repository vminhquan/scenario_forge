"""Hợp đồng API và state LangGraph của bộ sinh scenario.

Request mang đầy đủ catalog để kiểm tra và xuất XOSC. GraphState giữ cuộc hội thoại với LLM và các kết quả nhỏ;
catalog đến các node qua GraphContext để checkpoint không phải sao chép các mảng waypoint.
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from typing_extensions import NotRequired

from app.catalog.models import SelectedSnapshot, SnapshotRef
from app.scenario.plan import CasePlan
from app.scenario.spec import ScenarioPlan
from pydantic import BaseModel, Field, SecretStr, model_validator

GenerationStatus = Literal["completed", "partial", "failed", "needs_clarification"]


class SaveTarget(BaseModel):
    """Generation được lưu thuộc về ai; Backend đặt giá trị này và node save gửi lại nguyên vẹn."""

    project_id: int = Field(gt=0)
    user_id: int = Field(gt=0)
    prompt: str = Field(min_length=1)
    request_hash: str | None = None


class LLMOverride(BaseModel):
    """OpenAI key và model riêng của người dùng gửi request (Backend: Cài đặt AI). SecretStr giữ key khỏi repr/log."""

    api_key: SecretStr = Field(min_length=20, max_length=512)
    model: str = Field(min_length=1, max_length=100)


class GenerationRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    prompt: str = Field(min_length=3, max_length=4000)
    selected_snapshots: list[SelectedSnapshot] = Field(min_length=1, max_length=20)
    # Mỗi lượt chạy tạo một scenario; Builder của Backend chạy graph một lần cho mỗi variant (10 mỗi phiên).
    target_count: int = Field(default=1, ge=1, le=1)
    seed: int | None = Field(default=None, ge=0)
    # Số lần nộp được kiểm tra mỗi lượt chạy; phản hồi từ mô phỏng thường cần vài vòng.
    max_proposal_attempts: int = Field(default=5, ge=1, le=5)
    ego_blueprint_id: str | None = None
    weather_preset: str | None = None
    weather_conditions: list[str] = Field(default_factory=list)
    lighting: str | None = None
    # Loại phương tiện mà form đã chốt cho đối tượng gây ra sự cố (motorcycle, car, truck, bicycle...).
    actor_type: str | None = None
    # Không đặt: scenario chỉ được trả về, không lưu (test, chạy local).
    save_to: SaveTarget | None = None
    # Bridge của project: scenario hợp lệ chạy trên CARLA của nó (ego không "não") trước khi lưu.
    # None: không kiểm tra CARLA.
    validator_bridge_uid: str | None = Field(default=None, max_length=64)
    # Key và model riêng của người dùng; None: dùng OPENAI_API_KEY / AGENT_MODEL_NAME của service.
    llm: LLMOverride | None = None
    # Case này phải là gì (đầu ra của planner). None: lượt chạy tự lập kế hoạch cho case duy nhất của nó trước.
    case_plan: CasePlan | None = None
    # Mức độ khó mà case phải đạt (app.scenario.check.LEVELS); None: bất kỳ mức nào được giữ.
    difficulty: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None

    @model_validator(mode="after")
    def unique_selected_maps(self) -> GenerationRequest:
        refs = [selected.ref for selected in self.selected_snapshots]
        if len({ref.map_name for ref in refs}) != len(refs):
            raise ValueError("Each map may be selected only once")
        if len({ref.snapshot_id for ref in refs}) != len(refs):
            raise ValueError("Each snapshot may be selected only once")
        return self


class FormChoices(BaseModel):
    """Các giá trị người dùng đã chọn cho một map trên form Builder; danh sách rỗng thì để planner tự chọn."""

    actor_types: list[str] = Field(default_factory=list, max_length=50)
    environment_codes: list[str] = Field(default_factory=list, max_length=50)


class BuilderRunRequest(BaseModel):
    """Một phiên Test Case Builder: các case pairwise của mô tả (app.scenario.coverage). LLM soạn mỗi family một lần,
    rồi mô phỏng tinh chỉnh cho các case còn lại của family."""

    session_id: str = Field(min_length=1, max_length=100)
    prompt: str = Field(min_length=3, max_length=4000)
    selected_snapshots: list[SelectedSnapshot] = Field(min_length=1, max_length=20)
    # Các mức độ khó mà các case trải ra; rỗng: mặc định (HIGH).
    difficulty_levels: list[Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]] = Field(default_factory=list, max_length=4)
    seed: int | None = Field(default=None, ge=0)
    max_proposal_attempts: int = Field(default=5, ge=1, le=5)
    ego_blueprint_id: str | None = None
    # tên map -> những gì người dùng đã chọn cho map đó.
    form: dict[str, FormChoices] = Field(default_factory=dict)
    save_to: SaveTarget | None = None
    validator_bridge_uid: str | None = Field(default=None, max_length=64)
    llm: LLMOverride | None = None

    @model_validator(mode="after")
    def unique_selected_maps(self) -> BuilderRunRequest:
        if len({selected.ref.map_name for selected in self.selected_snapshots}) != len(self.selected_snapshots):
            raise ValueError("Each map may be selected only once")
        return self


class MapFailure(BaseModel):
    snapshot: SnapshotRef
    code: str = Field(min_length=1)
    message: str = Field(min_length=1)


class GeneratedScenario(BaseModel):
    scenario_id: str = Field(min_length=1)
    variant_no: int = Field(ge=1)
    snapshot: SnapshotRef
    # Điểm xuất phát của ego "road:lane:s".
    site_id: str = Field(min_length=1)
    plan: ScenarioPlan
    # Khung của planner cho case này (test scenario + test objective); None với các caller cũ không có plan.
    case_plan: CasePlan | None = None
    xosc: str = Field(min_length=1)
    xosc_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    # Id của dòng ScenarioGeneration trên Backend mà node save đã ghi; None khi request không có save_to.
    generation_id: int | None = None
    # Lần chạy CARLA với ego không "não" (app.bridges.CarlaVerdict.as_metrics); None khi không thử chạy.
    carla_validation: dict[str, Any] | None = None
    # trace.v1 của lần chạy đó (gzip + base64), chỉ gửi tới endpoint save của Backend
    # (không có trong phản hồi API vì có thể rất lớn).
    carla_trace: str | None = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def matches_plan(self) -> GeneratedScenario:
        if self.site_id != self.plan.start_id:
            raise ValueError("Generated site_id does not match the plan")
        return self


class GenerationResponse(BaseModel):
    session_id: str
    status: GenerationStatus
    target_count: int = Field(ge=1)
    seed: int = Field(ge=0)
    model_name: str | None = None
    usage: dict[str, int] = Field(default_factory=dict)
    scenarios: list[GeneratedScenario] = Field(default_factory=list)
    map_failures: list[MapFailure] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def matches_status(self) -> GenerationResponse:
        count = len(self.scenarios)
        if count > self.target_count:
            raise ValueError("Generated more scenarios than requested")
        if self.status == "completed" and count != self.target_count:
            raise ValueError("A completed session must meet target_count")
        if self.status == "partial" and not 0 < count < self.target_count:
            raise ValueError("A partial session must contain fewer than target_count scenarios")
        if self.status in {"failed", "needs_clarification"} and count:
            raise ValueError("A failed session cannot contain generated scenarios")
        if self.status == "needs_clarification" and not self.clarification_questions:
            raise ValueError("Clarification questions are required for needs_clarification")
        return self


class GraphState(TypedDict):
    """State của mỗi lượt chạy. Mỗi node chỉ cập nhật các key do nó tạo ra."""

    session_id: str
    seed: int
    # Các chat message của OpenAI: system, user, rồi các lệnh gọi tool của assistant và kết quả tool tương ứng.
    messages: list[dict[str, Any]]
    llm_turns: int
    usage: dict[str, int]
    submit_attempts: int
    # Lệnh gọi submit_scenario đang chờ build_xosc: {"id": ..., "arguments": "<json>"}.
    pending_submit: NotRequired[dict[str, str] | None]
    scenario: NotRequired[GeneratedScenario | None]
    map_failures: list[MapFailure]
    status: NotRequired[GenerationStatus]


class GraphContext(TypedDict):
    """Dữ liệu chỉ có lúc chạy: node dùng được nhưng không nằm trong checkpoint."""

    selected_snapshots: list[SelectedSnapshot]
    request: GenerationRequest
    llm: Any
    # Các endpoint của Backend (app.llm.tools.CatalogApi): các lệnh đọc catalog phía sau tool, và bước lưu.
    catalog_api: Any
    # Lane graph của từng map được chọn (app.scenario.lanes.LaneGraph), dựng một lần mỗi lượt chạy từ waypoint của map.
    lane_graphs: Any
    # app.bridges.CarlaCheck, hoặc None khi scenario hợp lệ không được chạy trên CARLA.
    carla: Any

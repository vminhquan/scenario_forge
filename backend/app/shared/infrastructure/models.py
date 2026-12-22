from __future__ import annotations

import enum
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSONB}
    # Lấy giá trị mặc định từ server/biểu thức SQL (vd. updated_at onupdate=now()) qua RETURNING. Nếu không,
    # thuộc tính bị expire sau flush, và đọc nó trong response sẽ gây lazy load -> MissingGreenlet.
    __mapper_args__ = {"eager_defaults": True}


class IdTimestampMixin:
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RoleCode(str, enum.Enum):
    ADMIN = "ADMIN"
    MEMBER = "MEMBER"


class ResponsibilityCode(str, enum.Enum):
    TESTCASE_CREATE = "TESTCASE_CREATE"
    TESTCASE_REVIEW = "TESTCASE_REVIEW"
    TESTCASE_SELF_REVIEW = "TESTCASE_SELF_REVIEW"


# Người tạo project bắt đầu với mọi responsibility; admin có thể thu hẹp sau.
OWNER_DEFAULT_RESPONSIBILITIES = frozenset(ResponsibilityCode)


class EmailCodePurpose(str, enum.Enum):
    REGISTER = "REGISTER"
    RESET_PASSWORD = "RESET_PASSWORD"


class AccountStatus(str, enum.Enum):
    PENDING_REGISTRATION = "PENDING_REGISTRATION"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    # "Dùng thử không cần đăng nhập": tài khoản tạm có một project sandbox, tồn tại tới khi đăng ký hoặc hết hạn.
    GUEST = "GUEST"


class ProjectStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    ARCHIVED = "ARCHIVED"


class TestCaseStatus(str, enum.Enum):
    PENDING = "PENDING"      # chờ reviewer (mới, hoặc đã sửa sau lần quyết định gần nhất)
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"    # reviewer đã xem và từ chối
    DISCARDED = "DISCARDED"  # người tạo đã bỏ nó trước khi review (khôi phục được khi chưa khóa)


class TestCaseDecisionValue(str, enum.Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class DangerLevel(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class SuiteRunStatus(str, enum.Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class RunJobStatus(str, enum.Enum):
    QUEUED = "QUEUED"
    CLAIMED = "CLAIMED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class RunVerdict(str, enum.Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    ERROR = "ERROR"
    # Run không kiểm tra được corner case: ego đâm vào thứ khác trước critical actor, hoặc
    # kịch bản kết thúc trước khi sự cố bắt đầu (Bridge runner.judge).
    INVALID = "INVALID"


class ArtifactKind(str, enum.Enum):
    XOSC = "XOSC"
    RUN_LOG = "RUN_LOG"
    SCREENSHOT = "SCREENSHOT"
    REPORT = "REPORT"
    SUITE_EXPORT = "SUITE_EXPORT"
    OTHER = "OTHER"
    TRACE = "TRACE"  # trace.v1 dạng gzip mà Bridge ghi lại khi chạy một test case (Run Replay)


class ResultArtifactRole(str, enum.Enum):
    LOG = "LOG"
    SCREENSHOT = "SCREENSHOT"
    REPORT = "REPORT"
    OTHER = "OTHER"
    TRACE = "TRACE"


class RuntimeMode(str, enum.Enum):
    """Nơi chạy test case của project (docs/07-bridge-va-chay-kich-ban.md). Mỗi lúc project chỉ dùng một nơi."""

    SHARED = "SHARED"  # máy CARLA dùng chung của hệ thống: không cần ghép nối, map do admin sync
    OWN = "OWN"  # CARLA trên máy của user, ghép nối qua Bridge


class CatalogSource(str, enum.Enum):
    DEFAULT = "DEFAULT"  # đi kèm app, mọi project đều thấy
    WORKER = "WORKER"  # Worker sync từ CARLA của user (doc 18)
    IMPORT = "IMPORT"  # admin project tải lên (thay cho WORKER tới khi có Worker)


class GenerationStatus(str, enum.Enum):
    COMPLETED = "COMPLETED"
    ACCEPTED = "ACCEPTED"


class BuilderSessionStatus(str, enum.Enum):
    GENERATING = "GENERATING"
    COMPLETED = "COMPLETED"  # mọi biến thể đã được lưu thành test case
    PARTIAL = "PARTIAL"  # một số biến thể bị lỗi
    FAILED = "FAILED"  # không sinh được biến thể nào (hoặc run bị ngắt)


class EmbeddingStatus(str, enum.Enum):
    PENDING = "PENDING"
    READY = "READY"
    FAILED = "FAILED"


class User(IdTimestampMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(Text)
    display_name: Mapped[str | None] = mapped_column(String(160))
    account_status: Mapped[AccountStatus] = mapped_column(
        Enum(AccountStatus, name="account_status"),
        default=AccountStatus.PENDING_REGISTRATION,
        server_default=AccountStatus.PENDING_REGISTRATION.value,
        index=True,
    )
    project_links: Mapped[list[ProjectUser]] = relationship(
        back_populates="user", cascade="all, delete-orphan", foreign_keys="ProjectUser.user_id"
    )


class EmailCode(IdTimestampMixin, Base):
    """Mã 6 chữ số dùng một lần, gửi qua email để chứng minh địa chỉ là của user (đăng ký) hoặc để đặt lại mật khẩu."""

    __tablename__ = "email_codes"
    __table_args__ = (Index("idx_email_code_lookup", "email", "purpose", "created_at"),)

    email: Mapped[str] = mapped_column(String(320))
    purpose: Mapped[EmailCodePurpose] = mapped_column(Enum(EmailCodePurpose, name="email_code_purpose"))
    # HMAC của mã (khóa là JWT_SECRET): chỉ có bản dump database thì không khôi phục được mã.
    code_hash: Mapped[str] = mapped_column(String(64))
    # REGISTER: {"password_hash", "display_name"}, chỉ áp vào tài khoản khi mã đã được xác nhận.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Gán khi đã dùng, hoặc khi một mã mới hơn cho cùng email và mục đích thay thế nó.
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Project(IdTimestampMixin, TimestampMixin, Base):
    __tablename__ = "projects"

    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(250))
    description: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    status: Mapped[ProjectStatus] = mapped_column(
        Enum(ProjectStatus, name="project_status"),
        default=ProjectStatus.ACTIVE,
        server_default=ProjectStatus.ACTIVE.value,
        index=True,
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Xóa mềm để audit log, kết quả run và artifact vẫn truy vết được.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    deleted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # NULL tới khi được chọn trên trang Start up (lọc giống OWN).
    runtime_mode: Mapped[RuntimeMode | None] = mapped_column(Enum(RuntimeMode, name="runtime_mode"))
    user_links: Mapped[list[ProjectUser]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Role(Base):
    __tablename__ = "roles"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)


class Responsibility(Base):
    __tablename__ = "responsibilities"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    # Responsibility chỉ có nghĩa khi đi kèm một responsibility khác (SELF_REVIEW cần REVIEW).
    requires_code: Mapped[str | None] = mapped_column(ForeignKey("responsibilities.code"))


# Các dòng của `roles` và `responsibilities` do migration baseline tạo sẵn.


class ProjectUser(Base):
    __tablename__ = "project_users"
    __table_args__ = (Index("idx_project_users_user", "user_id"),)

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[RoleCode] = mapped_column(
        "role_code",
        Enum(RoleCode, native_enum=False, length=32),
        ForeignKey("roles.code"),
        index=True,
    )
    added_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    project: Mapped[Project] = relationship(back_populates="user_links")
    user: Mapped[User] = relationship(
        back_populates="project_links", foreign_keys=[user_id]
    )
    responsibility_links: Mapped[list[ProjectUserResponsibility]] = relationship(
        back_populates="member",
        cascade="all, delete-orphan",
        lazy="selectin",
        foreign_keys="[ProjectUserResponsibility.project_id, ProjectUserResponsibility.user_id]",
    )

    @property
    def responsibilities(self) -> frozenset[ResponsibilityCode]:
        return frozenset(link.responsibility for link in self.responsibility_links)

    def set_responsibilities(self, items: set[ResponsibilityCode], assigned_by: int) -> None:
        kept = [link for link in self.responsibility_links if link.responsibility in items]
        existing = {link.responsibility for link in kept}
        self.responsibility_links = kept + [
            ProjectUserResponsibility(
                project_id=self.project_id,
                user_id=self.user_id,
                responsibility=item,
                assigned_by=assigned_by,
            )
            for item in sorted(items - existing, key=lambda value: value.value)
        ]


class ProjectUserResponsibility(Base):
    __tablename__ = "project_user_responsibilities"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "user_id"],
            ["project_users.project_id", "project_users.user_id"],
            ondelete="CASCADE",
        ),
    )

    project_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    responsibility: Mapped[ResponsibilityCode] = mapped_column(
        "responsibility_code",
        Enum(ResponsibilityCode, native_enum=False, length=32),
        ForeignKey("responsibilities.code"),
        primary_key=True,
    )
    assigned_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    member: Mapped[ProjectUser] = relationship(
        back_populates="responsibility_links",
        foreign_keys=[project_id, user_id],
    )


class AuthSession(IdTimestampMixin, Base):
    __tablename__ = "auth_sessions"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    refresh_token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Artifact(IdTimestampMixin, Base):
    __tablename__ = "artifacts"
    __table_args__ = (CheckConstraint("size_bytes >= 0", name="ck_artifact_size_nonnegative"),)

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[ArtifactKind] = mapped_column(Enum(ArtifactKind, name="artifact_kind"))
    original_name: Mapped[str | None] = mapped_column(String(512))
    content_type: Mapped[str | None] = mapped_column(String(255))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, default=dict, server_default="{}"
    )


class TestCase(IdTimestampMixin, TimestampMixin, Base):
    """Một kịch bản: Agent sinh ra một lần (hoặc viết tay), sửa tại chỗ, không có phiên bản.

    Sửa thì nó quay về PENDING. Khi đã đưa vào một simulator run (`locked_at`) thì nó không bao giờ đổi nữa.
    """

    __tablename__ = "test_cases"
    __table_args__ = (
        UniqueConstraint("project_id", "case_key", name="uq_test_case_project_key"),
        Index("idx_test_cases_project_updated", "project_id", "updated_at"),
        Index("idx_test_cases_project_status", "project_id", "status"),
        Index("idx_test_cases_project_map", "project_id", "map_code"),
        Index("idx_test_cases_project_danger", "project_id", "danger_level"),
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    case_key: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[TestCaseStatus] = mapped_column(
        Enum(TestCaseStatus, name="test_case_status"), default=TestCaseStatus.PENDING
    )
    map_code: Mapped[str] = mapped_column(String(120))
    ego_vehicle_code: Mapped[str] = mapped_column(String(255))
    adversary_type: Mapped[str] = mapped_column(String(120))
    environment_code: Mapped[str] = mapped_column(String(120))
    danger_level: Mapped[DangerLevel] = mapped_column(Enum(DangerLevel, name="danger_level"))
    scenario_input: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}"
    )
    xosc_artifact_id: Mapped[int | None] = mapped_column(ForeignKey("artifacts.id"))
    # Bản sao hash của artifact, để danh sách và hash cấu hình không phải tải nội dung XOSC.
    xosc_sha256: Mapped[str | None] = mapped_column(String(64))
    # Dữ liệu CARLA dùng để sinh XOSC (NULL với case viết tay).
    catalog_snapshot_id: Mapped[int | None] = mapped_column(
        ForeignKey("carla_catalog_snapshots.id", name="fk_test_case_catalog_snapshot")
    )
    # Tăng sau mỗi lần sửa; run và quyết định ghi lại revision mà chúng đã thấy.
    revision: Mapped[int] = mapped_column(BigInteger, default=1, server_default="1")
    # sha256 của cấu hình sửa được + XOSC; được quyết định, run và Bridge dùng để so sánh.
    config_sha256: Mapped[str] = mapped_column(String(64), default="", server_default="")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    last_edited_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    last_edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Gán khi case lần đầu được đưa vào simulator run; từ đó nó chỉ đọc.
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Phiên Test Case Builder đã sinh case này (NULL với case tạo theo cách khác).
    builder_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("builder_sessions.id", ondelete="SET NULL"), index=True
    )
    # Vị trí của case trong phiên builder (1..target_count).
    builder_variant_no: Mapped[int | None] = mapped_column(Integer)
    xosc_artifact: Mapped[Artifact | None] = relationship(foreign_keys=[xosc_artifact_id])
    tags: Mapped[list[Tag]] = relationship(secondary="test_case_tags", lazy="selectin")


class TestCaseDecision(IdTimestampMixin, Base):
    """Mỗi lần duyệt/từ chối; case được sửa rồi review lại thì có một dòng cho mỗi quyết định."""

    __tablename__ = "test_case_decisions"
    __table_args__ = (Index("idx_tc_decisions_project_created", "project_id", "created_at"),)

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    test_case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id", ondelete="CASCADE"), index=True)
    decision: Mapped[TestCaseDecisionValue] = mapped_column(Enum(TestCaseDecisionValue, name="test_case_decision"))
    revision: Mapped[int] = mapped_column(BigInteger)
    config_sha256: Mapped[str] = mapped_column(String(64))
    decided_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # Gán khi reviewer bấm "Hoàn tác" ngay sau khi quyết định; case đã quay về PENDING.
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CarlaMapData(IdTimestampMixin, Base):
    """Phần nặng, chỉ thuộc về map, của catalog snapshot (waypoint của lane và OpenDRIVE), nén gzip và lưu một lần
    cho mỗi nội dung: Town04 và Town04_Opt, hoặc hai project sync cùng một CARLA, trỏ tới cùng một dòng."""

    __tablename__ = "carla_map_data"

    data_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # gzip của danh sách waypoint dạng JSON; dùng bytea để database không phải parse hàng MB JSON khi insert.
    waypoints_gz: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    opendrive_gz: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)


class CarlaCatalogSnapshot(IdTimestampMixin, Base):
    """Một tài liệu catalog.v1/v2: map, blueprint, spawn point, waypoint của lane và map fact của một world CARLA."""

    __tablename__ = "carla_catalog_snapshots"
    __table_args__ = (
        Index("idx_catalog_project_map", "project_id", "map_name", "created_at"),
        # Gửi lại dữ liệu giống hệt là idempotent; NULLS NOT DISTINCT để các dòng DEFAULT (project_id NULL) cũng khử trùng lặp.
        UniqueConstraint("project_id", "content_hash", name="uq_catalog_project_hash", postgresql_nulls_not_distinct=True),
    )

    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    source: Mapped[CatalogSource] = mapped_column(Enum(CatalogSource, name="catalog_source"))
    # Tích hợp Worker sẽ điền khi có worker_installations (doc 18); tới lúc đó chưa có FK.
    worker_installation_id: Mapped[int | None] = mapped_column(BigInteger)
    carla_version: Mapped[str] = mapped_column(String(64))
    map_name: Mapped[str] = mapped_column(String(120))
    content_hash: Mapped[str] = mapped_column(String(64))
    spawn_point_count: Mapped[int] = mapped_column(Integer)
    waypoint_count: Mapped[int] = mapped_column(Integer)
    vehicle_count: Mapped[int] = mapped_column(Integer)
    walker_count: Mapped[int] = mapped_column(Integer)
    # JSON catalog không kèm waypoint (xem map_data_id); để deferred cho danh sách nhẹ.
    catalog: Mapped[dict[str, Any]] = mapped_column(JSONB, deferred=True)
    # Snapshot lưu trước khi có carla_map_data giữ OpenDRIVE ở đây và waypoint trong `catalog`.
    opendrive_xml: Mapped[str | None] = mapped_column(Text, deferred=True)
    # Snapshot mới hơn: waypoint và OpenDRIVE nằm trong carla_map_data, còn `catalog` không có key "waypoints".
    map_data_id: Mapped[int | None] = mapped_column(ForeignKey("carla_map_data.id"), index=True)
    label: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    # Những gì map có thể chứa (loại đường, lane...), Agent tính một lần từ dữ liệu lane.
    map_profile: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class OddProfile(TimestampMixin, Base):
    """Operational Design Domain mà project khai báo: phạm vi các test case phải bao phủ."""

    __tablename__ = "odd_profiles"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    # OddDeclaration (app/modules/odd/schemas.py): snapshot/map, loại đường, thời tiết, ánh sáng, actor, ego, khoảng giá trị.
    declaration: Mapped[dict[str, Any]] = mapped_column(JSONB)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class ScenarioGeneration(IdTimestampMixin, Base):
    """Một lần chạy Agent (prompt -> XOSC đã grounding), giữ lại làm nguồn gốc tới khi người tạo lưu nó thành phiên bản."""

    __tablename__ = "scenario_generations"
    __table_args__ = (Index("idx_generation_project_created", "project_id", "created_at"),)

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prompt: Mapped[str] = mapped_column(Text)
    catalog_snapshot_id: Mapped[int] = mapped_column(ForeignKey("carla_catalog_snapshots.id"))
    status: Mapped[GenerationStatus] = mapped_column(Enum(GenerationStatus, name="generation_status"), default=GenerationStatus.COMPLETED)
    generation_mode: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(120))
    # Response của Agent không kèm nội dung XOSC: scenario_ir, grounding, validation, threat_score, warnings...
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    xosc: Mapped[str] = mapped_column(Text, deferred=True)
    xosc_sha256: Mapped[str] = mapped_column(String(64))
    accepted_test_case_id: Mapped[int | None] = mapped_column(ForeignKey("test_cases.id"))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # sha256 của (prompt, hash nội dung catalog, constraints, seed, auto_repair): request giống hệt dùng lại kết quả.
    request_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class BuilderSession(IdTimestampMixin, Base):
    """Một request Test Case Builder: mô tả gửi tới Agent trên các map đã chọn; mỗi biến thể thành một test case."""

    __tablename__ = "builder_sessions"
    __table_args__ = (
        Index("idx_builder_session_project_created", "project_id", "created_at"),
        # Tìm chuỗi con trong danh sách phiên (LIKE '%term%').
        Index("idx_builder_session_search_trgm", "search_text",
              postgresql_using="gin", postgresql_ops={"search_text": "gin_trgm_ops"}),
        # Lọc theo map: generated_maps @> '[{"map_code": "Town10HD_Opt"}]'.
        Index("idx_builder_session_generated_maps", "generated_maps",
              postgresql_using="gin", postgresql_ops={"generated_maps": "jsonb_path_ops"}),
    )

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(300))
    # USER = user tự gõ; AUTO = tóm tắt từ mô tả.
    title_source: Mapped[str] = mapped_column(String(16), default="USER", server_default="USER")
    prompt: Mapped[str] = mapped_column(Text)
    catalog_source: Mapped[str] = mapped_column(String(16), default="DEFAULT", server_default="DEFAULT")
    # [{"map_code", "ego_vehicle_codes", "adversary_types", "environment_codes", "danger_levels"}] theo thứ tự của user.
    maps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    tag_names: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    target_count: Mapped[int] = mapped_column(Integer, default=10, server_default="10")
    status: Mapped[BuilderSessionStatus] = mapped_column(
        Enum(BuilderSessionStatus, name="builder_session_status"), default=BuilderSessionStatus.GENERATING
    )
    succeeded_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failed_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # [{"variant_no", "map_code", "code", "message"}] của các biến thể Agent không sinh được.
    errors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    # Các map mà case đã sinh nằm trên (Agent có thể dời một biến thể khỏi map đã chọn), cố định khi sinh xong:
    # [{"map_code": "Town03", "count": 4}, ...], map nhiều case nhất đứng đầu. Rỗng khi đang GENERATING.
    generated_maps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    # Chuỗi "#id title prompt generated maps tags" đã qua normalize(), để tìm trong danh sách không phân biệt hoa thường và dấu tiếng Việt.
    search_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentCall(IdTimestampMixin, Base):
    """Mọi request tới Agent (PLAN, GENERATE; REFINE ở các dòng cũ), kể cả lỗi và cache hit: dùng cho báo cáo tỷ lệ hợp lệ và chi phí."""

    __tablename__ = "agent_calls"
    __table_args__ = (Index("idx_agent_call_project_created", "project_id", "created_at"),)

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(16))  # REFINE | GENERATE
    # COMPLETED | REJECTED (Agent 422: guardrail, grounding, không phải kịch bản) | FAILED (Agent ngừng / 5xx)
    status: Mapped[str] = mapped_column(String(16))
    error_code: Mapped[str | None] = mapped_column(String(120))
    generation_id: Mapped[int | None] = mapped_column(ForeignKey("scenario_generations.id", ondelete="SET NULL"))
    catalog_snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("carla_catalog_snapshots.id", ondelete="SET NULL"))
    generation_mode: Mapped[str | None] = mapped_column(String(32))
    from_form: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # OpenAI key của ai đã phục vụ lời gọi: "user" (Cài đặt AI) hoặc "system"; NULL với cache hit và dòng cũ.
    llm_source: Mapped[str | None] = mapped_column(String(8))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class Tag(IdTimestampMixin, Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_tag_project_name"),)

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))


test_case_tags = Table(
    "test_case_tags",
    Base.metadata,
    Column(
        "test_case_id",
        BigInteger,
        ForeignKey("test_cases.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "tag_id",
        BigInteger,
        ForeignKey("tags.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class TestSuite(IdTimestampMixin, TimestampMixin, Base):
    __tablename__ = "test_suites"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_suite_project_name"),
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(250))
    description: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    items: Mapped[list[TestSuiteItem]] = relationship(
        back_populates="suite", cascade="all, delete-orphan"
    )


class TestSuiteItem(Base):
    __tablename__ = "test_suite_items"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    suite_id: Mapped[int] = mapped_column(
        ForeignKey("test_suites.id", ondelete="CASCADE"), primary_key=True
    )
    test_case_id: Mapped[int] = mapped_column(
        ForeignKey("test_cases.id"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0)
    added_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    suite: Mapped[TestSuite] = relationship(back_populates="items")
    test_case: Mapped[TestCase] = relationship()


class TestSuiteRun(IdTimestampMixin, Base):
    __tablename__ = "test_suite_runs"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    # NULL với run của Simulator Runner, vì chúng nhận test case đã duyệt bất kỳ thay vì một suite đã lưu.
    suite_id: Mapped[int | None] = mapped_column(ForeignKey("test_suites.id"))
    requested_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[SuiteRunStatus] = mapped_column(
        Enum(SuiteRunStatus, name="suite_run_status"), default=SuiteRunStatus.QUEUED
    )
    # Bridge thực thi run (Simulator Runner); NULL = hàng đợi worker cũ.
    bridge_connection_id: Mapped[int | None] = mapped_column(
        ForeignKey("bridge_connections.id", ondelete="SET NULL"), index=True
    )
    # Lần gần nhất gửi run.assign, và lúc Bridge xác nhận bằng run.accepted.
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    total_jobs: Mapped[int] = mapped_column(Integer, default=0)
    completed_jobs: Mapped[int] = mapped_column(Integer, default=0)
    # ADS lái ego trên Bridge (app.modules.bridge.schemas.ADS_OPTIONS); NULL = run cũ, ego không tự lái.
    ads: Mapped[str | None] = mapped_column(String(32))
    # SHARED: Bridge dùng chung chạy (bridge_id, không có connection), mỗi lúc một run trong hàng đợi toàn cục.
    # OWN: Bridge đã ghép nối với project chạy (bridge_connection_id). NULL = hàng đợi worker cũ.
    target: Mapped[RuntimeMode | None] = mapped_column(Enum(RuntimeMode, name="runtime_mode"))
    bridge_id: Mapped[int | None] = mapped_column(ForeignKey("bridges.id", ondelete="SET NULL"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    jobs: Mapped[list[RunJob]] = relationship(
        back_populates="suite_run", cascade="all, delete-orphan"
    )


class RunJob(IdTimestampMixin, Base):
    __tablename__ = "run_jobs"
    __table_args__ = (
        UniqueConstraint("project_id", "idempotency_key", name="uq_job_project_idempotency"),
        Index("idx_jobs_status_queued", "status", "queued_at"),
    )

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    suite_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("test_suite_runs.id", ondelete="CASCADE")
    )
    test_case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id"))
    status: Mapped[RunJobStatus] = mapped_column(
        Enum(RunJobStatus, name="run_job_status"), default=RunJobStatus.QUEUED
    )
    idempotency_key: Mapped[str] = mapped_column(String(255))
    worker_id: Mapped[str | None] = mapped_column(String(255))
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(120))
    error_message: Mapped[str | None] = mapped_column(Text)
    suite_run: Mapped[TestSuiteRun | None] = relationship(back_populates="jobs")
    test_case: Mapped[TestCase] = relationship()
    result: Mapped[RunResult | None] = relationship(
        back_populates="run_job", uselist=False, cascade="all, delete-orphan"
    )


class RunResult(IdTimestampMixin, Base):
    __tablename__ = "run_results"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    run_job_id: Mapped[int] = mapped_column(
        ForeignKey("run_jobs.id", ondelete="CASCADE"), unique=True
    )
    test_case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id"))
    # Cấu hình run thực sự đã chạy (lúc đó case đã khóa, nên các giá trị này bằng giá trị hiện tại của nó).
    revision: Mapped[int | None] = mapped_column(BigInteger)
    config_sha256: Mapped[str | None] = mapped_column(String(64))
    xosc_sha256: Mapped[str | None] = mapped_column(String(64))
    verdict: Mapped[RunVerdict] = mapped_column(Enum(RunVerdict, name="run_verdict"))
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    scenario_runner_exit_code: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    run_job: Mapped[RunJob] = relationship(back_populates="result")
    artifacts: Mapped[list[RunResultArtifact]] = relationship(
        back_populates="run_result", cascade="all, delete-orphan"
    )


class RunResultArtifact(Base):
    __tablename__ = "run_result_artifacts"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    run_result_id: Mapped[int] = mapped_column(
        ForeignKey("run_results.id", ondelete="CASCADE"), primary_key=True
    )
    artifact_id: Mapped[int] = mapped_column(ForeignKey("artifacts.id"), primary_key=True)
    role: Mapped[ResultArtifactRole] = mapped_column(
        Enum(ResultArtifactRole, name="result_artifact_role")
    )
    run_result: Mapped[RunResult] = relationship(back_populates="artifacts")
    artifact: Mapped[Artifact] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index(
            "idx_audit_project_entity",
            "project_id",
            "entity_type",
            "entity_id",
            "created_at",
        ),
        Index("idx_audit_project_actor", "project_id", "actor_user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(120))
    entity_type: Mapped[str] = mapped_column(String(120))
    entity_id: Mapped[int | None] = mapped_column(BigInteger)
    entity_version_id: Mapped[int | None] = mapped_column(BigInteger)
    request_id: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)
    before_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TestCaseSearchDocument(Base):
    __tablename__ = "test_case_search_documents"
    __table_args__ = (
        # Index láng giềng gần nhất xấp xỉ cho tìm kiếm ngữ nghĩa; chỉ index các embedding đã xong.
        Index(
            "idx_tc_search_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
            postgresql_where=text("embedding_status = 'READY'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    test_case_id: Mapped[int] = mapped_column(
        ForeignKey("test_cases.id", ondelete="CASCADE"), unique=True
    )
    search_text: Mapped[str] = mapped_column(Text)
    embedding_model: Mapped[str | None] = mapped_column(String(255))
    embedding_status: Mapped[EmbeddingStatus] = mapped_column(
        Enum(EmbeddingStatus, name="embedding_status"), default=EmbeddingStatus.PENDING
    )
    content_hash: Mapped[str] = mapped_column(String(64))
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    # Khai báo để Alembic autogenerate thấy nó (nếu không, nó đề xuất xóa cột).
    # Deferred: vector lớn và chỉ tìm kiếm ngữ nghĩa mới đọc.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(768), deferred=True)


class UserLlmCredential(IdTimestampMixin, TimestampMixin, Base):
    """OpenAI key và model riêng của user (Cài đặt AI, docs/03-backend.md). Key được mã hóa Fernet và không bao giờ
    gửi lại cho client; UI chỉ hiển thị `key_hint`."""

    __tablename__ = "user_llm_credentials"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    api_key_encrypted: Mapped[str] = mapped_column(Text)
    key_hint: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(100))
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Bridge(IdTimestampMixin, Base):
    """Một bản cài Scenario Forge Bridge (một máy có CARLA). Xác thực bằng device token dài hạn."""

    __tablename__ = "bridges"

    uid: Mapped[str] = mapped_column(String(32), unique=True)
    # sha256 của device token; bản thân token chỉ hiện cho Bridge một lần, lúc ghép nối đầu tiên.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    hostname: Mapped[str] = mapped_column(String(255), default="", server_default="")
    os: Mapped[str] = mapped_column(String(120), default="", server_default="")
    bridge_version: Mapped[str] = mapped_column(String(32), default="", server_default="")
    carla_host: Mapped[str | None] = mapped_column(String(255))
    carla_port: Mapped[int | None] = mapped_column(Integer)
    # Kết quả dò cổng CARLA gần nhất Bridge báo về (None = chưa báo bao giờ).
    carla_reachable: Mapped[bool | None] = mapped_column(Boolean)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Gán khi một process backend giữ socket của Bridge; cùng last_seen_at, nó cho mọi process biết Bridge đang online.
    online_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Máy CARLA dùng chung của hệ thống (đăng ký bằng `python -m app.register_shared_bridge`): không ghép nối với
    # project nào; catalog nó tải lên thành snapshot DEFAULT và nó chạy mọi run của các project SHARED.
    is_shared: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class BridgeConnection(IdTimestampMixin, Base):
    """Liên kết giữa một Bridge và một project. `uid` là connection id dùng chung giữa Bridge, Backend và Frontend.

    Mỗi project có tối đa một connection đang hoạt động (một CARLA server); một Bridge có thể phục vụ nhiều project."""

    __tablename__ = "bridge_connections"
    __table_args__ = (
        UniqueConstraint("bridge_id", "project_id", name="uq_bridge_connection_bridge_project"),
        Index("uq_bridge_connection_project_active", "project_id", unique=True, postgresql_where=text("revoked_at IS NULL")),
    )

    uid: Mapped[str] = mapped_column(String(32), unique=True)
    bridge_id: Mapped[int] = mapped_column(ForeignKey("bridges.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    paired_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    paired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    bridge: Mapped[Bridge] = relationship(lazy="joined")


class BridgePairCode(IdTimestampMixin, Base):
    """OTP 6 chữ số dùng một lần, hiện trên trang Start up; Bridge dùng nó bằng lệnh `pair <code>`."""

    __tablename__ = "bridge_pair_codes"
    __table_args__ = (Index("idx_bridge_pair_code_hash_active", "code_hash", "expires_at"),)

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # HMAC-SHA256 của mã; mã gốc không bao giờ được lưu.
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("bridge_connections.id", ondelete="SET NULL"))

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from storey_api.ids import uuid7


class Base(DeclarativeBase):
    pass


class Role(StrEnum):
    OWNER = "owner"
    EDITOR = "editor"
    STEWARD = "steward"
    VIEWER = "viewer"


class TimestampedId:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(TimestampedId, Base):
    __tablename__ = "user_account"

    oidc_sub: Mapped[str] = mapped_column(String(255), unique=True)
    email: Mapped[str | None] = mapped_column(String(320))
    display_name: Mapped[str | None] = mapped_column(String(200))


class Workspace(TimestampedId, Base):
    __tablename__ = "workspace"

    name: Mapped[str] = mapped_column(String(80))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"))
    max_upload_mb: Mapped[int] = mapped_column(Integer, server_default="200")


class Membership(Base):
    __tablename__ = "membership"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspace.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[Role] = mapped_column(
        Enum(Role, name="role", values_callable=lambda e: [m.value for m in e])
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditEvent(Base):
    """Append-only (AUTH-5). A database trigger rejects UPDATE and DELETE.

    Foreign keys are deliberately absent so audit rows outlive what they describe.
    """

    __tablename__ = "audit_event"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    action: Mapped[str] = mapped_column(String(100))
    target_type: Mapped[str | None] = mapped_column(String(50))
    target_id: Mapped[str | None] = mapped_column(String(100))
    request_id: Mapped[uuid.UUID | None]
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class UploadStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    BUILDING = "building"
    READY = "ready"
    FAILED = "failed"


class Upload(TimestampedId, Base):
    __tablename__ = "upload"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspace.id", ondelete="CASCADE"), index=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"))
    filename: Mapped[str] = mapped_column(String(255))
    extension: Mapped[str] = mapped_column(String(10))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    format: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(30), default=UploadStatus.PENDING)
    error: Mapped[str | None] = mapped_column(Text)
    proposal: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    confirmation: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("dataset.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Dataset(TimestampedId, Base):
    __tablename__ = "dataset"
    __table_args__ = (
        Index("uq_dataset_workspace_name", "workspace_id", func.lower("name"), unique=True),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspace.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"))
    current_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("snapshot.id", use_alter=True, name="fk_dataset_current_snapshot")
    )
    pinned_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("snapshot.id", use_alter=True, name="fk_dataset_pinned_snapshot")
    )


class Snapshot(TimestampedId, Base):
    """Immutable Parquet snapshot of a dataset (ING-2)."""

    __tablename__ = "snapshot"

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset.id", ondelete="CASCADE"), index=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspace.id", ondelete="CASCADE"), index=True
    )
    upload_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("upload.id", ondelete="SET NULL")
    )
    path: Mapped[str] = mapped_column(Text)
    source_sha256: Mapped[str] = mapped_column(String(64))
    row_count: Mapped[int] = mapped_column(BigInteger)


class SnapshotColumn(Base):
    __tablename__ = "snapshot_column"

    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("snapshot.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(63))
    original_name: Mapped[str] = mapped_column(String(255))
    type: Mapped[str] = mapped_column(String(20))


class DatasetColumn(Base):
    """Governance per dataset column (ING-5). Survives new snapshots; user choices win."""

    __tablename__ = "dataset_column"
    __table_args__ = (
        Index("uq_dataset_column_name", "dataset_id", func.lower("name"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(63))
    type: Mapped[str] = mapped_column(String(20))
    classification: Mapped[str] = mapped_column(String(20))
    pii_type: Mapped[str | None] = mapped_column(String(30))
    quasi_identifier: Mapped[bool] = mapped_column(default=False)
    detected_classification: Mapped[str] = mapped_column(String(20))
    detected_pii_type: Mapped[str | None] = mapped_column(String(30))
    source: Mapped[str] = mapped_column(String(10), default="detected")  # detected | user
    reviewed: Mapped[bool] = mapped_column(default=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("user_account.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CalculatedField(TimestampedId, Base):
    """Row-level formula column of a dataset (FRM-2)."""

    __tablename__ = "calculated_field"

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(63))
    formula: Mapped[str] = mapped_column(String(2000))
    type: Mapped[str] = mapped_column(String(20))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Measure(TimestampedId, Base):
    """Aggregate formula (SEM-2). `version` and `certified` are ready for SEM-5/6 (M3)."""

    __tablename__ = "measure"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspace.id", ondelete="CASCADE"), index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(63))
    description: Mapped[str] = mapped_column(String(500), default="")
    formula: Mapped[str] = mapped_column(String(2000))
    format: Mapped[str] = mapped_column(String(10), default="number")
    decimals: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str | None] = mapped_column(String(3))
    version: Mapped[int] = mapped_column(Integer, default=1)
    certified: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Relationship(TimestampedId, Base):
    __tablename__ = "relationship"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspace.id", ondelete="CASCADE"), index=True
    )
    from_dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset.id", ondelete="CASCADE"))
    from_column: Mapped[str] = mapped_column(String(63))
    to_dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset.id", ondelete="CASCADE"))
    to_column: Mapped[str] = mapped_column(String(63))
    cardinality: Mapped[str] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(Text)  # new data broke it; never joined


class Dashboard(TimestampedId, Base):
    """Draft dashboard (DSH-1, DSH-7). `revision` guards concurrent autosaves."""

    __tablename__ = "dashboard"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspace.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DashboardVersion(TimestampedId, Base):
    """Immutable saved version of a dashboard (DSH-7)."""

    __tablename__ = "dashboard_version"

    dashboard_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dashboard.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int] = mapped_column(Integer)
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"))


class Publication(TimestampedId, Base):
    """A published dashboard: frozen spec plus pre-aggregated extract (PUB-1, ADR 0016)."""

    __tablename__ = "publication"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspace.id", ondelete="CASCADE"), index=True
    )
    dashboard_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dashboard.id", ondelete="CASCADE"), unique=True
    )
    slug: Mapped[str] = mapped_column(String(32), unique=True)
    visibility: Mapped[str] = mapped_column(String(10))  # private | invited | public
    status: Mapped[str] = mapped_column(String(12))  # building | live | failed | unpublished
    k_threshold: Mapped[int] = mapped_column(Integer, default=5)
    chat_enabled: Mapped[bool] = mapped_column(default=True)
    monthly_token_budget: Mapped[int] = mapped_column(Integer, default=100_000)
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB)
    extract_path: Mapped[str | None] = mapped_column(Text)
    # The publish whose build may go live; older builds and unpublish clear it.
    build_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    extract_sha256: Mapped[str | None] = mapped_column(String(64))
    suppressed_rows: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    published_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"))
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PublicationGrant(Base):
    __tablename__ = "publication_grant"

    publication_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publication.id", ondelete="CASCADE"), primary_key=True
    )
    email: Mapped[str] = mapped_column(String(320), primary_key=True)  # stored lower-case

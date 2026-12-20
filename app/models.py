"""SQLAlchemy 2.x models of the appeal entity and its append-only history."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

STATUSES = (
    "new", "returned", "assigned", "awaiting_approval", "awaiting_confirmation",
    "in_progress", "completed", "rejected", "cancelled", "expired",
)
_STATUS_SQL = ", ".join(f"'{s}'" for s in STATUSES)


class Base(DeclarativeBase):
    pass


class Appeal(Base):
    __tablename__ = "appeals"
    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUS_SQL})", name="ck_appeals_status"),
        CheckConstraint("priority IN ('normal', 'urgent')", name="ck_appeals_priority"),
        CheckConstraint("estimate IS NULL OR estimate > 0", name="ck_appeals_estimate_positive"),
        Index("ix_appeals_status", "status"),
        Index("ix_appeals_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # Domain fields of the appeal
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    master: Mapped[str | None] = mapped_column(String(128))
    contractor: Mapped[str | None] = mapped_column(String(128))
    # Results of the parallel branches (master inspection, contractor confirmation)
    inspection_result: Mapped[str | None] = mapped_column(Text)
    estimate: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    contractor_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    visit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    history: Mapped[list["HistoryEntry"]] = relationship(
        back_populates="appeal", order_by="HistoryEntry.id"
    )


class HistoryEntry(Base):
    __tablename__ = "appeal_history"
    __table_args__ = (Index("ix_appeal_history_appeal_id", "appeal_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    appeal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appeals.id"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32))  # NULL for the creation event
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    appeal: Mapped[Appeal] = relationship(back_populates="history")

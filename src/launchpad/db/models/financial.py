"""Financial schema models — cost tracking and BI."""

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, Numeric, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from launchpad.db.models.base import Base


class CostEntry(Base):
    """Every cost event from all sources."""

    __tablename__ = "cost_entries"
    __table_args__ = (
        Index("idx_cost_billing_time", "billing_code", "timestamp"),
        Index("idx_cost_source", "source", "timestamp"),
        Index("idx_cost_task", "linear_task_id", postgresql_where="linear_task_id IS NOT NULL"),
        Index("idx_cost_agent", "agent_identity_id", postgresql_where="agent_identity_id IS NOT NULL"),
        {"schema": "financial"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    billing_code: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    amount_usd: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False)
    quantity: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    unit: Mapped[str | None] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # Attribution
    agent_identity_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    linear_task_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    environment: Mapped[str | None] = mapped_column(Text, nullable=True)
    cluster: Mapped[str | None] = mapped_column(Text, nullable=True)

    metadata_: Mapped[dict | None] = mapped_column("metadata", JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

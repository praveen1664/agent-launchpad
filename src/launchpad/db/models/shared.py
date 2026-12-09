"""Shared schema models — cross-cutting tables used by all schemas."""

from datetime import datetime

from sqlalchemy import ARRAY, DateTime, Index, Integer, Numeric, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from launchpad.db.models.base import Base


class Project(Base):
    """Master project registry."""

    __tablename__ = "projects"
    __table_args__ = {"schema": "shared"}

    billing_code: Mapped[str] = mapped_column(Text, primary_key=True)
    business_unit: Mapped[str] = mapped_column(Text, nullable=False)
    project_name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, default="active")
    sponsor_email: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    project_yaml: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSONB, nullable=True)


class Budget(Base):
    """Budget allocations per project."""

    __tablename__ = "budgets"
    __table_args__ = {"schema": "shared"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    billing_code: Mapped[str] = mapped_column(Text, nullable=False)
    budget_type: Mapped[str] = mapped_column(Text, nullable=False)
    period: Mapped[str] = mapped_column(Text, nullable=False)
    amount_usd: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    approved_by: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AgentIdentity(Base):
    """Machine identity registry for agents."""

    __tablename__ = "agent_identities"
    __table_args__ = {"schema": "shared"}

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    billing_code: Mapped[str] = mapped_column(Text, nullable=False)
    agent_type: Mapped[str] = mapped_column(Text, nullable=False)
    sponsor_email: Mapped[str] = mapped_column(Text, nullable=False)
    model_default: Mapped[str] = mapped_column(Text, nullable=False)
    litellm_team_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    litellm_key_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    budget_monthly_usd: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    mcp_servers: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    status: Mapped[str] = mapped_column(Text, default="active")
    ttl_days: Mapped[int] = mapped_column(Integer, default=90)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSONB, nullable=True)


class RbacRole(Base):
    """Role definitions with MCP access mappings."""

    __tablename__ = "rbac_roles"
    __table_args__ = {"schema": "shared"}

    role_id: Mapped[str] = mapped_column(Text, primary_key=True)
    role_type: Mapped[str] = mapped_column(Text, nullable=False)
    billing_code: Mapped[str] = mapped_column(Text, nullable=False)
    mcp_access: Mapped[dict] = mapped_column(JSONB, nullable=False)
    model_access: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class McpRegistry(Base):
    """MCP server inventory and configuration."""

    __tablename__ = "mcp_registry"
    __table_args__ = {"schema": "shared"}

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    transport: Mapped[str] = mapped_column(Text, default="sse")
    auth_method: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, default="active")
    capabilities: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    """Audit trail for all agent and human actions."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("idx_audit_billing", "billing_code", "timestamp"),
        Index("idx_audit_actor", "actor_id", "timestamp"),
        Index("idx_audit_trace", "trace_id", "timestamp", postgresql_where=text("trace_id IS NOT NULL")),
        Index("idx_audit_correlation", "correlation_id", postgresql_where=text("correlation_id IS NOT NULL")),
        Index("idx_audit_parent", "parent_action_id", postgresql_where=text("parent_action_id IS NOT NULL")),
        {"schema": "shared"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor_id: Mapped[str] = mapped_column(Text, nullable=False)
    actor_type: Mapped[str] = mapped_column(Text, nullable=False)
    billing_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    target_system: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_resource: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_action_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    trace_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[str] = mapped_column(Text, default="success")

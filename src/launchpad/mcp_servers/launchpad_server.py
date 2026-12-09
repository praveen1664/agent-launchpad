"""Launchpad MCP Server -- agent self-service tools.

Provides 5 tools for agents to query their identity, check budgets,
record costs, get project configuration, and provision LiteLLM keys.

Uses FastMCP 2.14.5 for MCP protocol handling.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import structlog
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from sqlalchemy import func, select

from launchpad.db.models.financial import CostEntry
from launchpad.db.models.shared import AgentIdentity, Budget, Project
from launchpad.litellm.team_manager import calculate_budget_status

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()

mcp = FastMCP(
    name="Launchpad",
    instructions="Agent self-service: identity, budget, configuration, key provisioning",
)


# ---------------------------------------------------------------------------
# Session factory -- module-level for easy patching in tests
# ---------------------------------------------------------------------------
async def _get_session() -> AsyncSession:
    """Obtain an async database session from the singleton factory.

    This function is separated to allow easy mocking in tests.
    Import ``get_session_factory`` lazily to avoid import-time DB coupling.
    """
    from launchpad.db.session import get_session_factory

    factory = get_session_factory()
    return factory()


# ---------------------------------------------------------------------------
# Tool 1: identity.whoami
# ---------------------------------------------------------------------------
@mcp.tool(
    name="identity.whoami",
    annotations={"readOnlyHint": True},
)
async def identity_whoami(agent_id: str) -> dict[str, Any]:
    """Look up the agent's identity record.

    Returns agent metadata including billing code, type, model, budget,
    MCP server access list, and status.
    """
    session = await _get_session()
    async with session:
        result = await session.execute(
            select(AgentIdentity).where(AgentIdentity.id == agent_id)
        )
        agent = result.scalar_one_or_none()

    if agent is None:
        raise ToolError(f"Agent not found: {agent_id}")

    logger.info("identity_whoami", agent_id=agent_id)
    return {
        "agent_id": agent.id,
        "billing_code": agent.billing_code,
        "agent_type": agent.agent_type,
        "model": agent.model_default,
        "budget_monthly_usd": float(agent.budget_monthly_usd),
        "mcp_servers": agent.mcp_servers,
        "status": agent.status,
        "created_at": agent.created_at.isoformat() if agent.created_at else None,
    }


# ---------------------------------------------------------------------------
# Tool 2: budget.check
# ---------------------------------------------------------------------------
@mcp.tool(
    name="budget.check",
    annotations={"readOnlyHint": True},
)
async def budget_check(
    billing_code: str,
    agent_id: str | None = None,
) -> dict[str, Any]:
    """Return budget limit, spent, remaining, and percentage consumed.

    Optionally filter cost entries by agent_id for agent-specific spend.
    """
    session = await _get_session()
    async with session:
        # Get budget allocation
        budget_result = await session.execute(
            select(Budget).where(
                Budget.billing_code == billing_code,
                Budget.budget_type == "ai_tokens",
            )
        )
        budget = budget_result.scalar_one_or_none()

        if budget is None:
            raise ToolError(f"No ai_tokens budget found for billing code: {billing_code}")

        # Calculate total spent
        cost_query = select(func.coalesce(func.sum(CostEntry.amount_usd), 0)).where(
            CostEntry.billing_code == billing_code,
        )
        if agent_id is not None:
            cost_query = cost_query.where(CostEntry.agent_identity_id == agent_id)

        cost_result = await session.execute(cost_query)
        spent_usd = float(cost_result.scalar_one())

    limit_usd = float(budget.amount_usd)
    status = calculate_budget_status(limit_usd, spent_usd)

    logger.info("budget_check", billing_code=billing_code, agent_id=agent_id, pct=status.pct_consumed)
    return {
        "billing_code": billing_code,
        "limit_usd": status.limit_usd,
        "spent_usd": status.spent_usd,
        "remaining_usd": status.remaining_usd,
        "pct_consumed": status.pct_consumed,
    }


# ---------------------------------------------------------------------------
# Tool 3: budget.record_cost
# ---------------------------------------------------------------------------
@mcp.tool(
    name="budget.record_cost",
    annotations={"readOnlyHint": False},
)
async def budget_record_cost(
    billing_code: str,
    agent_id: str,
    amount_usd: float,
    source: str = "agent_self_report",
    category: str = "llm_completion",
    model_name: str | None = None,
    linear_task_id: str | None = None,
) -> dict[str, Any]:
    """Record a cost entry for an agent's resource consumption.

    Creates a new cost_entries record in the financial schema.
    """
    now = datetime.now(UTC)
    session = await _get_session()
    async with session:
        entry = CostEntry(
            billing_code=billing_code,
            source=source,
            category=category,
            amount_usd=amount_usd,
            timestamp=now,
            agent_identity_id=agent_id,
            model_name=model_name,
            linear_task_id=linear_task_id,
        )
        session.add(entry)
        await session.commit()
        await session.refresh(entry)
        entry_id = entry.id

    logger.info(
        "budget_record_cost",
        billing_code=billing_code,
        agent_id=agent_id,
        amount_usd=amount_usd,
    )
    return {
        "id": entry_id,
        "billing_code": billing_code,
        "amount_usd": amount_usd,
        "timestamp": now.isoformat(),
    }


# ---------------------------------------------------------------------------
# Tool 4: project.get_config
# ---------------------------------------------------------------------------
@mcp.tool(
    name="project.get_config",
    annotations={"readOnlyHint": True},
)
async def project_get_config(billing_code: str) -> dict[str, Any]:
    """Return the stored project manifest JSONB for a billing code.

    This is the full project.yaml content stored during provisioning.
    """
    session = await _get_session()
    async with session:
        result = await session.execute(
            select(Project).where(Project.billing_code == billing_code)
        )
        project = result.scalar_one_or_none()

    if project is None:
        raise ToolError(f"Project not found: {billing_code}")

    logger.info("project_get_config", billing_code=billing_code)
    return project.project_yaml or {}


# ---------------------------------------------------------------------------
# Tool 5: identity.provision_litellm_key
# ---------------------------------------------------------------------------
@mcp.tool(
    name="identity.provision_litellm_key",
    annotations={"readOnlyHint": False},
)
async def identity_provision_litellm_key(
    agent_id: str,
    model: str | None = None,
) -> dict[str, Any]:
    """Provision a LiteLLM virtual key for an agent.

    Idempotent: if the agent already has a key, returns existing key info
    without creating a duplicate.
    """
    from launchpad.litellm.key_manager import KeyProvisionRequest, provision_key

    session = await _get_session()
    async with session:
        result = await session.execute(
            select(AgentIdentity).where(AgentIdentity.id == agent_id)
        )
        agent = result.scalar_one_or_none()

        if agent is None:
            raise ToolError(f"Agent not found: {agent_id}")

        # Idempotent: if key already exists, return info without provisioning
        if agent.litellm_key_id:
            logger.info(
                "provision_key_exists",
                agent_id=agent_id,
                key_id=agent.litellm_key_id,
            )
            return {
                "agent_id": agent_id,
                "key_provisioned": False,
                "key_alias": agent.id,
                "existing_key_id": agent.litellm_key_id,
            }

        # Provision a new key
        model_access = [model] if model else [agent.model_default]
        request = KeyProvisionRequest(
            role_id=agent.id,
            team_id=agent.billing_code,
            model_access=model_access,
            budget_monthly_usd=float(agent.budget_monthly_usd),
        )
        key_result = await provision_key(request)

        # Update agent record with key ID
        agent.litellm_key_id = key_result.get("key", agent.id)
        await session.commit()

    logger.info("provision_key_created", agent_id=agent_id)
    return {
        "agent_id": agent_id,
        "key_provisioned": True,
        "key_alias": agent.id,
    }


# ---------------------------------------------------------------------------
# Server entry point
# ---------------------------------------------------------------------------
def run_server(host: str = "0.0.0.0", port: int = 8100) -> None:  # noqa: S104
    """Start the Launchpad MCP server with SSE transport."""
    mcp.run(transport="sse", host=host, port=port)

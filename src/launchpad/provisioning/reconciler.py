"""Idempotency check functions for provisioning steps.

Each function takes a ``ProvisioningContext`` and returns ``True`` if
the corresponding resource already exists (skip creation).  When a
resource is found, it is stored in ``ctx.created_resources`` so
compensation can reference it later.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog
from sqlalchemy import select

from launchpad.db.models.shared import AgentIdentity, Budget, Project, RbacRole

if TYPE_CHECKING:
    from launchpad.provisioning.state import ProvisioningContext

logger = structlog.get_logger()


async def check_project_exists(ctx: ProvisioningContext) -> bool:
    """Return True if a Project row with this billing_code already exists."""
    if ctx.session_factory is None:
        return False
    async with ctx.session_factory() as session:
        result = await session.execute(
            select(Project).where(Project.billing_code == ctx.billing_code)
        )
        project = result.scalar_one_or_none()

    if project is not None:
        ctx.created_resources["project"] = project.billing_code
        logger.info("reconciler_found_project", billing_code=ctx.billing_code)
        return True
    return False


async def check_budgets_exist(ctx: ProvisioningContext) -> bool:
    """Return True if Budget rows for this billing_code already exist."""
    if ctx.session_factory is None:
        return False
    async with ctx.session_factory() as session:
        result = await session.execute(
            select(Budget).where(Budget.billing_code == ctx.billing_code)
        )
        budgets = result.scalars().all()

    if budgets:
        ctx.created_resources["budgets"] = [b.id for b in budgets]
        logger.info("reconciler_found_budgets", billing_code=ctx.billing_code, count=len(budgets))
        return True
    return False


async def check_team_exists(ctx: ProvisioningContext) -> bool:
    """Return True if the Project already has a litellm_team_id in metadata."""
    if ctx.session_factory is None:
        return False
    async with ctx.session_factory() as session:
        result = await session.execute(
            select(Project).where(Project.billing_code == ctx.billing_code)
        )
        project = result.scalar_one_or_none()

    if project is not None and project.metadata_ and project.metadata_.get("litellm_team_id"):
        team_id = project.metadata_["litellm_team_id"]
        ctx.created_resources["litellm_team_id"] = team_id
        logger.info("reconciler_found_team", billing_code=ctx.billing_code, team_id=team_id)
        return True
    return False


async def check_agents_exist(ctx: ProvisioningContext) -> bool:
    """Return True if AgentIdentity rows for this billing_code match the manifest roles."""
    if ctx.session_factory is None:
        return False
    async with ctx.session_factory() as session:
        result = await session.execute(
            select(AgentIdentity).where(AgentIdentity.billing_code == ctx.billing_code)
        )
        agents = result.scalars().all()

    manifest_roles = {r.name for r in ctx.manifest.agents.roles}
    existing_types = {a.agent_type for a in agents}

    if manifest_roles and manifest_roles <= existing_types:
        ctx.created_resources["agent_ids"] = [a.id for a in agents]
        logger.info("reconciler_found_agents", billing_code=ctx.billing_code, count=len(agents))
        return True
    return False


async def check_rbac_exists(ctx: ProvisioningContext) -> bool:
    """Return True if RbacRole rows for this billing_code already exist."""
    if ctx.session_factory is None:
        return False
    async with ctx.session_factory() as session:
        result = await session.execute(
            select(RbacRole).where(RbacRole.billing_code == ctx.billing_code)
        )
        roles = result.scalars().all()

    if roles:
        ctx.created_resources["rbac_role_ids"] = [r.role_id for r in roles]
        logger.info("reconciler_found_rbac", billing_code=ctx.billing_code, count=len(roles))
        return True
    return False


async def check_graph_exists(ctx: ProvisioningContext) -> bool:
    """Always return False -- graph upsert uses MERGE which is inherently idempotent."""
    return False

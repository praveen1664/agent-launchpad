"""Individual provisioning step functions with execute and compensate pairs.

Each step is an async function ``step_xxx(ctx: ProvisioningContext) -> None``
that mutates ``ctx.created_resources`` on success.  Compensate functions
undo the step's effects for rollback.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import structlog
from sqlalchemy import delete, select

from launchpad.db.models.shared import AgentIdentity, Budget, Project
from launchpad.litellm.key_manager import KeyProvisionRequest, _call_litellm, provision_key
from launchpad.litellm.team_manager import TeamConfig, build_create_team_payload
from launchpad.naming.convention import role_id
from launchpad.spec.validator import validate_manifest

if TYPE_CHECKING:
    from launchpad.provisioning.state import ProvisioningContext

logger = structlog.get_logger()


# ---------------------------------------------------------------------------
# Step 1: Validate manifest
# ---------------------------------------------------------------------------


async def step_validate(ctx: ProvisioningContext) -> None:
    """Validate the project manifest. Raises on errors."""
    errors = validate_manifest(ctx.manifest)
    if errors:
        msg = f"Manifest validation failed: {'; '.join(errors)}"
        raise ValueError(msg)
    logger.info("step_completed", step="validate", billing_code=ctx.billing_code)


# No compensation needed for validation.


# ---------------------------------------------------------------------------
# Step 2: Create project
# ---------------------------------------------------------------------------


async def step_create_project(ctx: ProvisioningContext) -> None:
    """Insert or upsert a Project row into shared.projects."""
    if ctx.session_factory is None:
        msg = "session_factory is required for step_create_project"
        raise RuntimeError(msg)

    project = Project(
        billing_code=ctx.billing_code,
        business_unit=ctx.manifest.project.business_unit,
        project_name=ctx.manifest.project.name,
        status="active",
        sponsor_email=ctx.manifest.project.sponsor,
        project_yaml=ctx.manifest.model_dump(),
        metadata_={},
    )

    async with ctx.session_factory() as session:
        await session.merge(project)
        await session.commit()

    ctx.created_resources["project"] = ctx.billing_code
    logger.info("step_completed", step="create_project", billing_code=ctx.billing_code)


async def compensate_create_project(ctx: ProvisioningContext) -> None:
    """Delete the Project row created by step_create_project."""
    if ctx.session_factory is None:
        return
    async with ctx.session_factory() as session:
        await session.execute(
            delete(Project).where(Project.billing_code == ctx.billing_code)
        )
        await session.commit()
    logger.info("compensate_completed", step="create_project", billing_code=ctx.billing_code)


# ---------------------------------------------------------------------------
# Step 3: Create budgets
# ---------------------------------------------------------------------------


async def step_create_budgets(ctx: ProvisioningContext) -> None:
    """Insert Budget rows for ai_tokens and infrastructure."""
    if ctx.session_factory is None:
        msg = "session_factory is required for step_create_budgets"
        raise RuntimeError(msg)

    now = datetime.now(tz=UTC)
    budget_entries = [
        Budget(
            billing_code=ctx.billing_code,
            budget_type="ai_tokens",
            period="monthly",
            amount_usd=ctx.manifest.budget.monthly.ai_tokens_usd,
            effective_from=now,
            approved_by=ctx.manifest.project.sponsor,
        ),
        Budget(
            billing_code=ctx.billing_code,
            budget_type="infrastructure",
            period="monthly",
            amount_usd=ctx.manifest.budget.monthly.infrastructure_usd,
            effective_from=now,
            approved_by=ctx.manifest.project.sponsor,
        ),
    ]

    async with ctx.session_factory() as session:
        for entry in budget_entries:
            session.add(entry)
        await session.commit()

    ctx.created_resources["budgets"] = True
    logger.info("step_completed", step="create_budgets", billing_code=ctx.billing_code)


async def compensate_create_budgets(ctx: ProvisioningContext) -> None:
    """Delete Budget rows by billing_code."""
    if ctx.session_factory is None:
        return
    async with ctx.session_factory() as session:
        await session.execute(
            delete(Budget).where(Budget.billing_code == ctx.billing_code)
        )
        await session.commit()
    logger.info("compensate_completed", step="create_budgets", billing_code=ctx.billing_code)


# ---------------------------------------------------------------------------
# Step 4: Create LiteLLM team
# ---------------------------------------------------------------------------


async def step_create_team(ctx: ProvisioningContext) -> None:
    """Create a LiteLLM team via the /team/new API."""
    from launchpad.settings import get_settings

    settings = get_settings()

    # Collect all unique models from manifest agent roles
    all_models = list({role.model for role in ctx.manifest.agents.roles})

    config = TeamConfig(
        team_id=ctx.billing_code,
        team_alias=ctx.billing_code,
        budget_monthly_usd=ctx.manifest.budget.monthly.ai_tokens_usd,
        models=all_models,
        metadata={"billing_code": ctx.billing_code, "sponsor": ctx.manifest.project.sponsor},
    )
    payload = build_create_team_payload(config)
    headers = {"Authorization": f"Bearer {settings.litellm_master_key}"}

    result = await _call_litellm(f"{settings.litellm_url}/team/new", payload, headers)

    # LiteLLM returns a generated team_id (UUID), not the billing_code
    team_id = result.get("team_id", ctx.billing_code)
    ctx.created_resources["litellm_team_id"] = team_id

    # Store the team_id in the Project metadata
    if ctx.session_factory is not None:
        async with ctx.session_factory() as session:
            proj_result = await session.execute(
                select(Project).where(Project.billing_code == ctx.billing_code)
            )
            project = proj_result.scalar_one_or_none()
            if project is not None:
                metadata = dict(project.metadata_ or {})
                metadata["litellm_team_id"] = team_id
                project.metadata_ = metadata
                await session.merge(project)
                await session.commit()

    logger.info("step_completed", step="create_team", billing_code=ctx.billing_code, team_id=team_id)


async def compensate_create_team(ctx: ProvisioningContext) -> None:
    """Delete the LiteLLM team."""
    from launchpad.settings import get_settings

    team_id = ctx.created_resources.get("litellm_team_id")
    if not team_id:
        return

    settings = get_settings()
    headers = {"Authorization": f"Bearer {settings.litellm_master_key}"}
    try:
        await _call_litellm(
            f"{settings.litellm_url}/team/delete",
            {"team_ids": [team_id]},
            headers,
        )
    except Exception:
        logger.warning("compensate_team_delete_failed", team_id=team_id)
    logger.info("compensate_completed", step="create_team", team_id=team_id)


# ---------------------------------------------------------------------------
# Step 5: Create agent identities
# ---------------------------------------------------------------------------


async def step_create_agents(ctx: ProvisioningContext) -> None:
    """Create AgentIdentity rows for each agent role in the manifest."""
    if ctx.session_factory is None:
        msg = "session_factory is required for step_create_agents"
        raise RuntimeError(msg)

    team_id = ctx.created_resources.get("litellm_team_id")
    agent_ids: list[str] = []

    async with ctx.session_factory() as session:
        for role_spec in ctx.manifest.agents.roles:
            rid = role_id(ctx.billing_code, role_spec.name)
            agent = AgentIdentity(
                id=rid,
                billing_code=ctx.billing_code,
                agent_type=role_spec.name,
                sponsor_email=ctx.manifest.project.sponsor,
                model_default=role_spec.model,
                litellm_team_id=team_id,
                budget_monthly_usd=role_spec.budget_monthly_usd,
                mcp_servers=role_spec.mcp_servers,
                status="active",
            )
            await session.merge(agent)
            agent_ids.append(rid)
        await session.commit()

    ctx.created_resources["agent_ids"] = agent_ids
    logger.info("step_completed", step="create_agents", billing_code=ctx.billing_code, count=len(agent_ids))


async def compensate_create_agents(ctx: ProvisioningContext) -> None:
    """Delete AgentIdentity rows by billing_code."""
    if ctx.session_factory is None:
        return
    async with ctx.session_factory() as session:
        await session.execute(
            delete(AgentIdentity).where(AgentIdentity.billing_code == ctx.billing_code)
        )
        await session.commit()
    logger.info("compensate_completed", step="create_agents", billing_code=ctx.billing_code)


# ---------------------------------------------------------------------------
# Step 6: Create LiteLLM keys (placeholder -- completed in Task 3)
# ---------------------------------------------------------------------------


async def step_create_keys(ctx: ProvisioningContext) -> None:
    """Provision LiteLLM virtual keys for each agent."""
    team_id = ctx.created_resources.get("litellm_team_id")
    key_infos: list[dict[str, Any]] = []

    for role_spec in ctx.manifest.agents.roles:
        rid = role_id(ctx.billing_code, role_spec.name)
        request = KeyProvisionRequest(
            role_id=rid,
            team_id=team_id or ctx.billing_code,
            model_access=[role_spec.model],
            budget_monthly_usd=role_spec.budget_monthly_usd,
        )
        result = await provision_key(request)
        key_id = result.get("key")
        key_infos.append({"role_id": rid, "key_id": key_id})

        # Update agent identity with key ID
        if ctx.session_factory is not None and key_id:
            async with ctx.session_factory() as session:
                agent_result = await session.execute(
                    select(AgentIdentity).where(AgentIdentity.id == rid)
                )
                agent = agent_result.scalar_one_or_none()
                if agent is not None:
                    agent.litellm_key_id = key_id
                    await session.merge(agent)
                    await session.commit()

    ctx.created_resources["key_infos"] = key_infos
    logger.info("step_completed", step="create_keys", billing_code=ctx.billing_code, count=len(key_infos))


async def compensate_create_keys(ctx: ProvisioningContext) -> None:
    """Block (not delete) LiteLLM keys to preserve audit trail."""
    from launchpad.settings import get_settings

    key_infos = ctx.created_resources.get("key_infos", [])
    if not key_infos:
        return

    settings = get_settings()
    headers = {"Authorization": f"Bearer {settings.litellm_master_key}"}

    for info in key_infos:
        key_id = info.get("key_id")
        if key_id:
            try:
                await _call_litellm(
                    f"{settings.litellm_url}/key/block",
                    {"key": key_id},
                    headers,
                )
            except Exception:
                logger.warning("compensate_key_block_failed", key_id=key_id)

    logger.info("compensate_completed", step="create_keys", billing_code=ctx.billing_code)


# ---------------------------------------------------------------------------
# Step 7: Create RBAC roles
# ---------------------------------------------------------------------------


async def step_create_rbac(ctx: ProvisioningContext) -> None:
    """Provision RBAC roles for each agent using RbacManager."""
    if ctx.session_factory is None:
        msg = "session_factory is required for step_create_rbac"
        raise RuntimeError(msg)

    from launchpad.rbac.manager import RbacManager

    manager = RbacManager(session_factory=ctx.session_factory)
    role_ids: list[str] = []

    for role_spec in ctx.manifest.agents.roles:
        role = await manager.provision_agent(
            billing_code=ctx.billing_code,
            agent_type=role_spec.name,
            model=role_spec.model,
            budget=role_spec.budget_monthly_usd,
            mcp_servers=role_spec.mcp_servers,
            sponsor=ctx.manifest.project.sponsor,
        )
        role_ids.append(role.role_id)

    ctx.created_resources["rbac_role_ids"] = role_ids
    logger.info("step_completed", step="create_rbac", billing_code=ctx.billing_code, count=len(role_ids))


async def compensate_create_rbac(ctx: ProvisioningContext) -> None:
    """Delete RBAC roles created during provisioning."""
    if ctx.session_factory is None:
        return

    from launchpad.rbac.manager import RbacManager

    manager = RbacManager(session_factory=ctx.session_factory)
    role_ids = ctx.created_resources.get("rbac_role_ids", [])

    for rid in role_ids:
        try:
            await manager.delete_role(rid)
        except Exception:
            logger.warning("compensate_rbac_delete_failed", role_id=rid)

    logger.info("compensate_completed", step="create_rbac", billing_code=ctx.billing_code)


# ---------------------------------------------------------------------------
# Step 8: Create graph entries
# ---------------------------------------------------------------------------


async def step_create_graph(ctx: ProvisioningContext) -> None:
    """Create Project and Agent vertices in the knowledge graph.

    Uses AgeClient.upsert_vertex (MERGE) for idempotency, then create_edge
    for Project-EMPLOYS->Agent relationships.
    """
    from launchpad.graphdb.client import AgeClient

    async with AgeClient() as client:
        # Project vertex
        await client.upsert_vertex(
            label="Project",
            match_key="billing_code",
            match_value=ctx.billing_code,
            properties={
                "billing_code": ctx.billing_code,
                "name": ctx.manifest.project.name,
                "business_unit": ctx.manifest.project.business_unit,
                "sponsor": ctx.manifest.project.sponsor,
                "status": "active",
            },
        )

        # Agent vertices + edges
        for role_spec in ctx.manifest.agents.roles:
            rid = role_id(ctx.billing_code, role_spec.name)
            await client.upsert_vertex(
                label="Agent",
                match_key="agent_id",
                match_value=rid,
                properties={
                    "agent_id": rid,
                    "agent_type": role_spec.name,
                    "billing_code": ctx.billing_code,
                    "model": role_spec.model,
                    "status": "active",
                },
            )
            await client.create_edge(
                from_label="Project",
                from_key="billing_code",
                from_value=ctx.billing_code,
                to_label="Agent",
                to_key="agent_id",
                to_value=rid,
                edge_label="EMPLOYS",
            )

    ctx.created_resources["graph_created"] = True
    logger.info("step_completed", step="create_graph", billing_code=ctx.billing_code)


async def compensate_create_graph(ctx: ProvisioningContext) -> None:
    """Delete graph nodes for this project."""
    from launchpad.graphdb.client import AgeClient

    try:
        async with AgeClient() as client:
            # Delete edges first, then agents, then project
            await client.execute_cypher(
                f"MATCH (p:Project {{billing_code: '{ctx.billing_code}'}})-[r:EMPLOYS]->(a:Agent) DELETE r"
            )
            await client.execute_cypher(
                f"MATCH (a:Agent {{billing_code: '{ctx.billing_code}'}}) DELETE a"
            )
            await client.execute_cypher(
                f"MATCH (p:Project {{billing_code: '{ctx.billing_code}'}}) DELETE p"
            )
    except Exception:
        logger.warning("compensate_graph_delete_failed", billing_code=ctx.billing_code)

    logger.info("compensate_completed", step="create_graph", billing_code=ctx.billing_code)


# ---------------------------------------------------------------------------
# Step 9: Generate scaffold
# ---------------------------------------------------------------------------


async def step_generate_scaffold(ctx: ProvisioningContext) -> None:
    """Generate project scaffold.

    Scaffold generation will be built in plan 02-02. For now, log a skip.
    """
    logger.info("step_skipped_placeholder", step="generate_scaffold", billing_code=ctx.billing_code)


async def compensate_generate_scaffold(ctx: ProvisioningContext) -> None:
    """Remove scaffold output directory (no-op until scaffold generator is built)."""
    logger.info("compensate_skipped_placeholder", step="generate_scaffold", billing_code=ctx.billing_code)


# ---------------------------------------------------------------------------
# Step 10: Register MCP servers
# ---------------------------------------------------------------------------


async def step_register_mcp(ctx: ProvisioningContext) -> None:
    """Update MCP registry entries if the manifest references new servers.

    Currently validates that all referenced servers are already known.
    Future: auto-register custom MCP server entries.
    """
    from launchpad.mcp_servers.registry import get_known_servers

    known = get_known_servers()
    all_servers: set[str] = set()
    for role_spec in ctx.manifest.agents.roles:
        all_servers.update(role_spec.mcp_servers)

    unknown = all_servers - known
    if unknown:
        logger.warning("mcp_servers_not_in_registry", unknown=sorted(unknown), billing_code=ctx.billing_code)

    logger.info("step_completed", step="register_mcp", billing_code=ctx.billing_code)


async def compensate_register_mcp(ctx: ProvisioningContext) -> None:
    """Revert MCP registry changes (no-op -- validation only currently)."""
    logger.info("compensate_skipped", step="register_mcp", billing_code=ctx.billing_code)

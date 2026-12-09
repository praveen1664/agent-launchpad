"""Provisioning orchestrator -- state machine that sequences all provisioning steps.

The orchestrator drives the ``launchpad create`` lifecycle:
1. Iterate steps in order
2. Check idempotency (skip if resource exists)
3. Execute step (or log "would execute" in dry-run)
4. On failure, roll back completed steps via compensation functions in reverse order
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import structlog

from launchpad.provisioning.reconciler import (
    check_agents_exist,
    check_budgets_exist,
    check_graph_exists,
    check_project_exists,
    check_rbac_exists,
    check_team_exists,
)
from launchpad.provisioning.state import ProvisioningContext, ProvisioningState, ProvisioningStep
from launchpad.provisioning.steps import (
    compensate_create_agents,
    compensate_create_budgets,
    compensate_create_graph,
    compensate_create_keys,
    compensate_create_project,
    compensate_create_rbac,
    compensate_create_team,
    compensate_generate_scaffold,
    compensate_register_mcp,
    step_create_agents,
    step_create_budgets,
    step_create_graph,
    step_create_keys,
    step_create_project,
    step_create_rbac,
    step_create_team,
    step_generate_scaffold,
    step_register_mcp,
    step_validate,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = structlog.get_logger()


class ProvisioningOrchestrator:
    """State machine that sequences provisioning steps with rollback and dry-run support."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        litellm_client: Any = None,
        age_client: Any = None,
    ) -> None:
        self._session_factory = session_factory
        self._litellm_client = litellm_client
        self._age_client = age_client
        self._steps = self._build_steps()
        self._steps_by_name: dict[str, ProvisioningStep] = {s.name: s for s in self._steps}

    def _build_steps(self) -> list[ProvisioningStep]:
        """Return the ordered list of provisioning steps."""
        return [
            ProvisioningStep(
                name="validate",
                state=ProvisioningState.VALIDATING,
                execute=step_validate,
                compensate=None,
                check_exists=None,
            ),
            ProvisioningStep(
                name="create_project",
                state=ProvisioningState.CREATING_PROJECT,
                execute=step_create_project,
                compensate=compensate_create_project,
                check_exists=check_project_exists,
            ),
            ProvisioningStep(
                name="create_budgets",
                state=ProvisioningState.CREATING_BUDGETS,
                execute=step_create_budgets,
                compensate=compensate_create_budgets,
                check_exists=check_budgets_exist,
            ),
            ProvisioningStep(
                name="create_team",
                state=ProvisioningState.CREATING_TEAM,
                execute=step_create_team,
                compensate=compensate_create_team,
                check_exists=check_team_exists,
            ),
            ProvisioningStep(
                name="create_agents",
                state=ProvisioningState.CREATING_AGENTS,
                execute=step_create_agents,
                compensate=compensate_create_agents,
                check_exists=check_agents_exist,
            ),
            ProvisioningStep(
                name="create_keys",
                state=ProvisioningState.CREATING_KEYS,
                execute=step_create_keys,
                compensate=compensate_create_keys,
                check_exists=None,
            ),
            ProvisioningStep(
                name="create_rbac",
                state=ProvisioningState.CREATING_RBAC,
                execute=step_create_rbac,
                compensate=compensate_create_rbac,
                check_exists=check_rbac_exists,
            ),
            ProvisioningStep(
                name="create_graph",
                state=ProvisioningState.CREATING_GRAPH,
                execute=step_create_graph,
                compensate=compensate_create_graph,
                check_exists=check_graph_exists,
            ),
            ProvisioningStep(
                name="generate_scaffold",
                state=ProvisioningState.GENERATING_SCAFFOLD,
                execute=step_generate_scaffold,
                compensate=compensate_generate_scaffold,
                check_exists=None,
            ),
            ProvisioningStep(
                name="register_mcp",
                state=ProvisioningState.REGISTERING_MCP,
                execute=step_register_mcp,
                compensate=compensate_register_mcp,
                check_exists=None,
            ),
        ]

    async def provision(self, ctx: ProvisioningContext) -> ProvisioningContext:
        """Execute all provisioning steps in order.

        - Checks idempotency before each step (skip if resource exists).
        - In dry-run mode, logs each step as "would execute" without running.
        - On failure, triggers compensation (rollback) in reverse order.

        Returns the (mutated) context with final state.
        """
        ctx.session_factory = self._session_factory

        for step in self._steps:
            ctx.state = step.state
            logger.info("step_starting", step=step.name, state=step.state.value, billing_code=ctx.billing_code)

            # Dry-run mode: log but do not execute
            if ctx.dry_run:
                logger.info("step_dry_run", step=step.name, action="would_execute")
                ctx.completed_steps.append(step.name)
                continue

            # Idempotency check: skip if resource already exists
            if step.check_exists is not None:
                try:
                    exists = await step.check_exists(ctx)
                except Exception:
                    logger.warning("check_exists_error", step=step.name, exc_info=True)
                    exists = False

                if exists:
                    logger.info("step_skipped", step=step.name, reason="resource_exists")
                    ctx.completed_steps.append(step.name)
                    continue

            # Execute the step
            try:
                await step.execute(ctx)
                ctx.completed_steps.append(step.name)
                logger.info("step_succeeded", step=step.name)
            except Exception as exc:
                error_msg = f"Step {step.name} failed: {exc}"
                ctx.errors.append(error_msg)
                logger.error("step_failed", step=step.name, error=str(exc))
                ctx.state = ProvisioningState.FAILED

                # Trigger rollback
                await self._rollback(ctx)
                return ctx

        ctx.state = ProvisioningState.COMPLETED
        logger.info("provisioning_completed", billing_code=ctx.billing_code)
        return ctx

    async def _rollback(self, ctx: ProvisioningContext) -> None:
        """Run compensation functions in reverse order for completed steps.

        Best-effort: logs errors but continues with remaining compensations.
        """
        ctx.state = ProvisioningState.ROLLING_BACK
        logger.info("rollback_starting", completed_steps=ctx.completed_steps)

        for step_name in reversed(ctx.completed_steps):
            step = self._steps_by_name.get(step_name)
            if step is None or step.compensate is None:
                continue

            try:
                await step.compensate(ctx)
                logger.info("compensation_succeeded", step=step_name)
            except Exception as exc:
                logger.error("compensation_failed", step=step_name, error=str(exc))

        ctx.state = ProvisioningState.FAILED
        logger.info("rollback_completed", billing_code=ctx.billing_code)

"""Provisioning state types -- enum, context, and step definitions."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from launchpad.spec.schema import ProjectManifest


class ProvisioningState(Enum):
    """Lifecycle states for a provisioning run."""

    PENDING = "pending"
    VALIDATING = "validating"
    CREATING_PROJECT = "creating_project"
    CREATING_BUDGETS = "creating_budgets"
    CREATING_TEAM = "creating_team"
    CREATING_AGENTS = "creating_agents"
    CREATING_KEYS = "creating_keys"
    CREATING_RBAC = "creating_rbac"
    CREATING_GRAPH = "creating_graph"
    GENERATING_SCAFFOLD = "generating_scaffold"
    REGISTERING_MCP = "registering_mcp"
    COMPLETED = "completed"
    FAILED = "failed"
    ROLLING_BACK = "rolling_back"


# Type alias for async step functions: (ctx) -> None
StepFn = Callable[["ProvisioningContext"], Coroutine[Any, Any, None]]
# Type alias for async check functions: (ctx) -> bool
CheckFn = Callable[["ProvisioningContext"], Coroutine[Any, Any, bool]]


@dataclass
class ProvisioningContext:
    """Shared mutable context passed through every provisioning step."""

    manifest: ProjectManifest
    billing_code: str
    dry_run: bool = False
    state: ProvisioningState = ProvisioningState.PENDING
    completed_steps: list[str] = field(default_factory=list)
    created_resources: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    session_factory: async_sessionmaker[AsyncSession] | None = None


@dataclass
class ProvisioningStep:
    """A single provisioning step with its execute, compensate, and idempotency check."""

    name: str
    state: ProvisioningState
    execute: StepFn
    compensate: StepFn | None = None
    check_exists: CheckFn | None = None

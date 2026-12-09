"""LiteLLM team and virtual key management — payload builders and budget calculations."""

from dataclasses import dataclass
from typing import Any


@dataclass
class TeamConfig:
    """Configuration for a LiteLLM team."""

    team_id: str  # billing_code
    team_alias: str  # human-readable name
    budget_monthly_usd: float
    models: list[str]
    metadata: dict[str, Any]


@dataclass
class VirtualKeyConfig:
    """Configuration for a LiteLLM virtual key."""

    key_alias: str  # role_id
    team_id: str  # billing_code
    models: list[str]
    budget_monthly_usd: float
    metadata: dict[str, Any]


def build_create_team_payload(config: TeamConfig) -> dict[str, Any]:
    """Build the API payload for creating a LiteLLM team."""
    return {
        "team_id": config.team_id,
        "team_alias": config.team_alias,
        "max_budget": config.budget_monthly_usd,
        "budget_duration": "1mo",
        "models": config.models,
        "metadata": config.metadata,
    }


def build_create_key_payload(config: VirtualKeyConfig) -> dict[str, Any]:
    """Build the API payload for creating a LiteLLM virtual key."""
    return {
        "key_alias": config.key_alias,
        "team_id": config.team_id,
        "models": config.models,
        "max_budget": config.budget_monthly_usd,
        "budget_duration": "1mo",
        "metadata": config.metadata,
    }


@dataclass
class BudgetStatus:
    """Budget status for a team or key."""

    limit_usd: float
    spent_usd: float
    remaining_usd: float
    pct_consumed: float


def calculate_budget_status(limit_usd: float, spent_usd: float) -> BudgetStatus:
    """Calculate budget status from limit and spent amounts."""
    remaining = max(0.0, limit_usd - spent_usd)
    pct = (spent_usd / limit_usd * 100) if limit_usd > 0 else 0.0
    return BudgetStatus(
        limit_usd=limit_usd,
        spent_usd=spent_usd,
        remaining_usd=remaining,
        pct_consumed=round(pct, 1),
    )

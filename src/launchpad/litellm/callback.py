"""LiteLLM callback handler — extracts cost entries from completion responses."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class CostEntryData:
    """Data class representing a cost entry extracted from a LiteLLM completion."""

    billing_code: str
    source: str = "litellm"
    category: str = "ai_tokens"
    amount_usd: float = 0.0
    quantity: float = 0.0  # total tokens
    unit: str = "tokens"
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    agent_identity_id: str | None = None
    linear_task_id: str | None = None
    model_name: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


def extract_cost_entry(kwargs: dict[str, Any], response: dict[str, Any]) -> CostEntryData | None:
    """Extract a CostEntryData from LiteLLM completion kwargs and response.

    Args:
        kwargs: The completion kwargs (contains metadata, model, etc.)
        response: The completion response (contains usage, cost, etc.)

    Returns:
        CostEntryData if billing_code found, None otherwise.
    """
    metadata = kwargs.get("metadata", {}) or {}
    litellm_params = kwargs.get("litellm_params", {}) or {}

    billing_code = metadata.get("billing_code")
    if not billing_code:
        return None

    # Extract usage
    usage = response.get("usage", {}) or {}
    total_tokens = usage.get("total_tokens", 0)

    # Extract cost — LiteLLM may place it in _hidden_params or top-level kwargs
    cost = response.get("_hidden_params", {}).get("response_cost") or kwargs.get("response_cost", 0.0)

    # Extract model
    model_name = kwargs.get("model") or litellm_params.get("model")

    return CostEntryData(
        billing_code=billing_code,
        amount_usd=float(cost) if cost else 0.0,
        quantity=float(total_tokens),
        model_name=model_name,
        agent_identity_id=metadata.get("agent_identity_id"),
        linear_task_id=metadata.get("linear_task_id"),
        metadata={
            k: v for k, v in metadata.items() if k not in ("billing_code", "agent_identity_id", "linear_task_id")
        },
    )

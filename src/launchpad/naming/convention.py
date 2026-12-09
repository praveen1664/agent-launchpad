"""Naming convention functions for the agent launchpad.

All resource names derive from the billing code: <business_unit>_<project_name>.
Only lowercase alphanumeric characters and underscores are allowed.
"""

import re

VALID_AGENT_TYPES = frozenset({"orchestrator", "coder", "reviewer", "sre", "infra", "analyst"})

_BILLING_PART_RE = re.compile(r"^[a-z][a-z0-9]*$")
_BILLING_CODE_RE = re.compile(r"^[a-z][a-z0-9]*(_[a-z][a-z0-9]*)+$")


def validate_billing_code(code: str) -> bool:
    """Validate that a billing code matches the required format.

    Format: <bu>_<project> — lowercase alphanumeric segments separated by underscores.
    Must have at least two segments (one underscore minimum).
    """
    if not code:
        return False
    return _BILLING_CODE_RE.fullmatch(code) is not None


def billing_code(business_unit: str, project_name: str) -> str:
    """Create a billing code from business unit and project name.

    Returns ``{business_unit}_{project_name}``.
    Raises ValueError if either part contains uppercase, spaces, or special characters.
    """
    for label, value in [("business_unit", business_unit), ("project_name", project_name)]:
        if not value or not _BILLING_PART_RE.fullmatch(value):
            msg = f"{label} must be non-empty lowercase alphanumeric (got {value!r})"
            raise ValueError(msg)
    return f"{business_unit}_{project_name}"


def k8s_namespace(code: str) -> str:
    """Convert a billing code to a Kubernetes namespace (underscores become hyphens)."""
    return code.replace("_", "-")


def role_id(code: str, agent_type: str) -> str:
    """Build a role identifier: ``role_<billing_code>_agent_<agent_type>``."""
    if agent_type not in VALID_AGENT_TYPES:
        msg = f"agent_type must be one of {sorted(VALID_AGENT_TYPES)}, got {agent_type!r}"
        raise ValueError(msg)
    return f"role_{code}_agent_{agent_type}"


def slack_channel(code: str) -> str:
    """Derive a Slack channel name: ``#<billing_code>-agents``."""
    return f"#{code}-agents"


def grafana_folder(code: str) -> str:
    """Derive a Grafana folder name (same as billing code)."""
    return code

"""Cypher query building utilities."""

from __future__ import annotations

import re
from typing import Any

_CYPHER_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _escape_cypher_string(value: str) -> str:
    """Escape a string for safe inclusion in a Cypher string literal.

    Escapes backslashes FIRST to avoid double-escaping, then other special chars.
    Strips null bytes entirely (PostgreSQL TEXT does not support them).
    """
    value = value.replace("\\", "\\\\")  # 1. Backslashes first
    value = value.replace("'", "\\'")  # 2. Single quotes
    value = value.replace('"', '\\"')  # 3. Double quotes
    value = value.replace("\n", "\\n")  # 4. Newlines
    value = value.replace("\r", "\\r")  # 5. Carriage returns
    value = value.replace("\t", "\\t")  # 6. Tabs
    value = value.replace("\0", "")  # 7. Null bytes (strip)
    return value


def validate_cypher_identifier(name: str) -> str:
    """Validate a Cypher identifier (label or property name).

    Raises ValueError if the name contains invalid characters.
    Returns the validated name unchanged.
    """
    if not _CYPHER_IDENTIFIER_RE.match(name):
        msg = f"Invalid Cypher identifier: {name!r}"
        raise ValueError(msg)
    return name


def match_node(label: str, alias: str = "n", **properties: Any) -> str:
    """Build a MATCH clause for a node.

    >>> match_node("Project", "p", billing_code="fintech_payment_gateway")
    "MATCH (p:Project {billing_code: 'fintech_payment_gateway'})"
    """
    validate_cypher_identifier(label)
    props = _build_props(properties)
    return f"MATCH ({alias}:{label} {props})" if props else f"MATCH ({alias}:{label})"


def match_edge(
    from_label: str,
    edge_label: str,
    to_label: str,
    from_alias: str = "a",
    edge_alias: str = "r",
    to_alias: str = "b",
) -> str:
    """Build a MATCH clause for an edge pattern."""
    validate_cypher_identifier(from_label)
    validate_cypher_identifier(edge_label)
    validate_cypher_identifier(to_label)
    return f"MATCH ({from_alias}:{from_label})-[{edge_alias}:{edge_label}]->({to_alias}:{to_label})"


def create_node(label: str, alias: str = "n", **properties: Any) -> str:
    """Build a CREATE clause for a node."""
    validate_cypher_identifier(label)
    props = _build_props(properties)
    return f"CREATE ({alias}:{label} {props})"


def return_clause(*aliases: str) -> str:
    """Build a RETURN clause."""
    return f"RETURN {', '.join(aliases)}"


def _build_props(properties: dict[str, Any]) -> str:
    """Build a Cypher property map from keyword arguments."""
    if not properties:
        return ""
    pairs = []
    for key, value in properties.items():
        validate_cypher_identifier(key)
        if isinstance(value, str):
            escaped = _escape_cypher_string(value)
            pairs.append(f"{key}: '{escaped}'")
        elif isinstance(value, bool):
            pairs.append(f"{key}: {'true' if value else 'false'}")
        elif value is None:
            pairs.append(f"{key}: null")
        else:
            pairs.append(f"{key}: {value}")
    return "{" + ", ".join(pairs) + "}"

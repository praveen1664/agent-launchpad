"""Guardrail protocols — abstractions for platform-portable key management.

KeyProvider decouples budget enforcement and identity lifecycle from any
specific auth backend (LiteLLM today, platform auth tomorrow).
"""

from __future__ import annotations

from typing import Protocol


class KeyProvider(Protocol):
    """Abstract key management — LiteLLM today, platform auth tomorrow."""

    async def block_key(self, key_id: str, reason: str) -> None:
        """Block a key, preventing further API calls."""
        ...

    async def unblock_key(self, key_id: str) -> None:
        """Unblock a previously blocked key."""
        ...

    async def rotate_key(self, key_id: str) -> str:
        """Rotate a key, returning the new key identifier."""
        ...

    async def set_budget_limit(
        self, key_id: str, max_budget: float, duration: str
    ) -> None:
        """Set a hard budget cap on a key."""
        ...

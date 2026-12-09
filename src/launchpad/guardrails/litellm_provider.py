"""LiteLLM implementation of KeyProvider protocol.

Wraps LiteLLM Proxy HTTP endpoints (/key/block, /key/unblock,
/key/regenerate, /key/update) behind the KeyProvider interface.
"""

from __future__ import annotations

import logging as stdlib_logging

import httpx
import structlog
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

logger = structlog.get_logger()
_tenacity_logger = stdlib_logging.getLogger(__name__)


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in {429, 502, 503, 504}
    return isinstance(exc, (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.ConnectError))


class LiteLLMKeyProvider:
    """KeyProvider backed by LiteLLM Proxy HTTP API."""

    def __init__(self, litellm_url: str, master_key: str) -> None:
        self._url = litellm_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {master_key}"}

    @retry(
        retry=retry_if_exception(_is_retryable),
        stop=stop_after_attempt(4),
        wait=wait_exponential_jitter(initial=1, max=30, jitter=2),
        before_sleep=before_sleep_log(_tenacity_logger, stdlib_logging.WARNING),
        reraise=True,
    )
    async def _post(self, path: str, payload: dict) -> dict:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
            resp = await client.post(
                f"{self._url}{path}", json=payload, headers=self._headers
            )
            resp.raise_for_status()
            return resp.json()

    async def block_key(self, key_id: str, reason: str) -> None:
        await self._post("/key/block", {"key": key_id})
        logger.info("key_blocked", key_id=key_id, reason=reason)

    async def unblock_key(self, key_id: str) -> None:
        await self._post("/key/unblock", {"key": key_id})
        logger.info("key_unblocked", key_id=key_id)

    async def rotate_key(self, key_id: str) -> str:
        resp = await self._post(f"/key/{key_id}/regenerate", {})
        new_key = resp.get("key") or resp.get("token") or key_id
        logger.info("key_rotated", old_key_id=key_id, new_key_id=new_key)
        return new_key

    async def set_budget_limit(
        self, key_id: str, max_budget: float, duration: str
    ) -> None:
        await self._post(
            "/key/update",
            {"key": key_id, "max_budget": max_budget, "budget_duration": duration},
        )
        logger.info(
            "budget_limit_set",
            key_id=key_id,
            max_budget=max_budget,
            duration=duration,
        )

"""LiteLLM virtual key provisioning -- async client for key/generate API."""

import logging as stdlib_logging
from dataclasses import dataclass
from typing import Any

import httpx
import structlog
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from launchpad.settings import get_settings

logger = structlog.get_logger()

# Tenacity's before_sleep_log requires a stdlib logger.
# The root handler's ProcessorFormatter captures these in JSON format automatically.
_tenacity_logger = stdlib_logging.getLogger(__name__)


@dataclass
class KeyProvisionRequest:
    """Request to provision a virtual key for an agent."""

    role_id: str
    team_id: str  # billing_code
    model_access: list[str]
    budget_monthly_usd: float


def _is_retryable_http_error(exc: BaseException) -> bool:
    """Return True for transient HTTP errors that are safe to retry.

    Retries on:
    - 429 Too Many Requests
    - 502 Bad Gateway
    - 503 Service Unavailable
    - 504 Gateway Timeout
    - Connection timeouts and errors
    """
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in {429, 502, 503, 504}
    return isinstance(exc, (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.ConnectError))


@retry(
    retry=retry_if_exception(_is_retryable_http_error),
    stop=stop_after_attempt(4),
    wait=wait_exponential_jitter(initial=1, max=30, jitter=2),
    before_sleep=before_sleep_log(_tenacity_logger, stdlib_logging.WARNING),
    reraise=True,
)
async def _call_litellm(url: str, payload: dict, headers: dict) -> dict[str, Any]:
    """Execute a POST request to LiteLLM with retry on transient errors."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()


async def provision_key(request: KeyProvisionRequest) -> dict[str, Any]:
    """Provision a LiteLLM virtual key for an agent.

    Returns the API response containing the key details.
    Retries on transient 5xx/429 errors with exponential backoff + jitter.
    Does NOT retry on 4xx client errors (400, 401, 403, 404).
    """
    settings = get_settings()
    payload = {
        "key_alias": request.role_id,
        "team_id": request.team_id,
        "models": request.model_access,
        "max_budget": request.budget_monthly_usd,
        "budget_duration": "1mo",
        "metadata": {
            "role_id": request.role_id,
            "billing_code": request.team_id,
        },
    }
    headers = {"Authorization": f"Bearer {settings.litellm_master_key}"}

    result = await _call_litellm(
        f"{settings.litellm_url}/key/generate",
        payload,
        headers,
    )
    logger.info("litellm_key_provisioned", role_id=request.role_id, team_id=request.team_id)
    return result

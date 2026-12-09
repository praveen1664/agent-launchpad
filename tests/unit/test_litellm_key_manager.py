"""Tests for LiteLLM key provisioning with retry resilience."""

from unittest.mock import patch

import httpx
import pytest
import respx
from tenacity import wait_none

from launchpad.litellm.key_manager import (
    KeyProvisionRequest,
    _call_litellm,
    _is_retryable_http_error,
    provision_key,
)


@pytest.fixture(autouse=True)
def _fast_retries():
    """Disable retry wait times for fast tests."""
    original_wait = _call_litellm.retry.wait
    _call_litellm.retry.wait = wait_none()
    yield
    _call_litellm.retry.wait = original_wait


@pytest.fixture()
def _mock_settings():
    """Mock get_settings to return test values."""
    with patch("launchpad.litellm.key_manager.get_settings") as mock:
        settings = mock.return_value
        settings.litellm_url = "https://litellm.test"
        settings.litellm_master_key = "sk-test-key"
        yield settings


@pytest.fixture()
def sample_request():
    """Create a sample key provision request."""
    return KeyProvisionRequest(
        role_id="agent-alpha",
        team_id="team-fintech",
        model_access=["gpt-4o"],
        budget_monthly_usd=10.0,
    )


# --- _is_retryable_http_error tests ---


class TestIsRetryableHttpError:
    def test_retryable_503(self):
        response = httpx.Response(503, request=httpx.Request("POST", "https://test"))
        exc = httpx.HTTPStatusError("Server error", request=response.request, response=response)
        assert _is_retryable_http_error(exc) is True

    def test_retryable_429(self):
        response = httpx.Response(429, request=httpx.Request("POST", "https://test"))
        exc = httpx.HTTPStatusError("Rate limited", request=response.request, response=response)
        assert _is_retryable_http_error(exc) is True

    def test_retryable_502(self):
        response = httpx.Response(502, request=httpx.Request("POST", "https://test"))
        exc = httpx.HTTPStatusError("Bad gateway", request=response.request, response=response)
        assert _is_retryable_http_error(exc) is True

    def test_retryable_504(self):
        response = httpx.Response(504, request=httpx.Request("POST", "https://test"))
        exc = httpx.HTTPStatusError("Gateway timeout", request=response.request, response=response)
        assert _is_retryable_http_error(exc) is True

    def test_retryable_connect_timeout(self):
        exc = httpx.ConnectTimeout("Connection timed out")
        assert _is_retryable_http_error(exc) is True

    def test_retryable_read_timeout(self):
        exc = httpx.ReadTimeout("Read timed out")
        assert _is_retryable_http_error(exc) is True

    def test_retryable_connect_error(self):
        exc = httpx.ConnectError("Connection refused")
        assert _is_retryable_http_error(exc) is True

    def test_not_retryable_400(self):
        response = httpx.Response(400, request=httpx.Request("POST", "https://test"))
        exc = httpx.HTTPStatusError("Bad request", request=response.request, response=response)
        assert _is_retryable_http_error(exc) is False

    def test_not_retryable_401(self):
        response = httpx.Response(401, request=httpx.Request("POST", "https://test"))
        exc = httpx.HTTPStatusError("Unauthorized", request=response.request, response=response)
        assert _is_retryable_http_error(exc) is False

    def test_not_retryable_404(self):
        response = httpx.Response(404, request=httpx.Request("POST", "https://test"))
        exc = httpx.HTTPStatusError("Not found", request=response.request, response=response)
        assert _is_retryable_http_error(exc) is False

    def test_not_retryable_generic_exception(self):
        exc = ValueError("some other error")
        assert _is_retryable_http_error(exc) is False


# --- provision_key integration tests ---


@respx.mock
@pytest.mark.usefixtures("_mock_settings")
async def test_provision_key_success(sample_request):
    """Successful provisioning returns parsed JSON."""
    expected = {"key": "sk-generated", "key_alias": "agent-alpha"}
    respx.post("https://litellm.test/key/generate").mock(
        return_value=httpx.Response(200, json=expected)
    )

    result = await provision_key(sample_request)
    assert result == expected


@respx.mock
@pytest.mark.usefixtures("_mock_settings")
async def test_provision_retries_on_503(sample_request):
    """503 errors trigger retry; succeeds on third attempt."""
    expected = {"key": "sk-generated"}
    route = respx.post("https://litellm.test/key/generate")
    route.side_effect = [
        httpx.Response(503, request=httpx.Request("POST", "https://litellm.test/key/generate")),
        httpx.Response(503, request=httpx.Request("POST", "https://litellm.test/key/generate")),
        httpx.Response(200, json=expected),
    ]

    result = await provision_key(sample_request)
    assert result == expected
    assert route.call_count == 3


@respx.mock
@pytest.mark.usefixtures("_mock_settings")
async def test_provision_retries_on_429(sample_request):
    """429 rate limit triggers retry; succeeds on second attempt."""
    expected = {"key": "sk-generated"}
    route = respx.post("https://litellm.test/key/generate")
    route.side_effect = [
        httpx.Response(429, request=httpx.Request("POST", "https://litellm.test/key/generate")),
        httpx.Response(200, json=expected),
    ]

    result = await provision_key(sample_request)
    assert result == expected
    assert route.call_count == 2


@respx.mock
@pytest.mark.usefixtures("_mock_settings")
async def test_provision_retries_on_connect_timeout(sample_request):
    """ConnectTimeout triggers retry; succeeds on second attempt."""
    expected = {"key": "sk-generated"}
    route = respx.post("https://litellm.test/key/generate")
    route.side_effect = [
        httpx.ConnectTimeout("Connection timed out"),
        httpx.Response(200, json=expected),
    ]

    result = await provision_key(sample_request)
    assert result == expected
    assert route.call_count == 2


@respx.mock
@pytest.mark.usefixtures("_mock_settings")
async def test_provision_no_retry_on_400(sample_request):
    """400 Bad Request raises immediately without retry."""
    route = respx.post("https://litellm.test/key/generate")
    route.mock(return_value=httpx.Response(400, request=httpx.Request("POST", "https://litellm.test/key/generate")))

    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await provision_key(sample_request)
    assert exc_info.value.response.status_code == 400
    assert route.call_count == 1


@respx.mock
@pytest.mark.usefixtures("_mock_settings")
async def test_provision_no_retry_on_401(sample_request):
    """401 Unauthorized raises immediately without retry."""
    route = respx.post("https://litellm.test/key/generate")
    route.mock(return_value=httpx.Response(401, request=httpx.Request("POST", "https://litellm.test/key/generate")))

    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await provision_key(sample_request)
    assert exc_info.value.response.status_code == 401
    assert route.call_count == 1


@respx.mock
@pytest.mark.usefixtures("_mock_settings")
async def test_provision_gives_up_after_max_retries(sample_request):
    """Gives up after 4 attempts (initial + 3 retries) on persistent 503."""
    route = respx.post("https://litellm.test/key/generate")
    route.side_effect = [
        httpx.Response(503, request=httpx.Request("POST", "https://litellm.test/key/generate")),
        httpx.Response(503, request=httpx.Request("POST", "https://litellm.test/key/generate")),
        httpx.Response(503, request=httpx.Request("POST", "https://litellm.test/key/generate")),
        httpx.Response(503, request=httpx.Request("POST", "https://litellm.test/key/generate")),
    ]

    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await provision_key(sample_request)
    assert exc_info.value.response.status_code == 503
    assert route.call_count == 4

"""Tests for launchpad.litellm.callback — cost entry extraction from LiteLLM completions."""

from datetime import UTC, datetime

from launchpad.litellm.callback import extract_cost_entry


class TestExtractBillingCode:
    def test_callback_extracts_billing_code_from_metadata(self):
        kwargs = {
            "metadata": {"billing_code": "fintech_payment_gateway"},
            "model": "gpt-4o",
        }
        response = {"usage": {"total_tokens": 100}}
        entry = extract_cost_entry(kwargs, response)
        assert entry is not None
        assert entry.billing_code == "fintech_payment_gateway"

    def test_callback_handles_missing_metadata_gracefully(self):
        kwargs = {"model": "gpt-4o"}
        response = {"usage": {"total_tokens": 50}}
        entry = extract_cost_entry(kwargs, response)
        assert entry is None

    def test_callback_handles_empty_metadata_gracefully(self):
        kwargs = {"metadata": {}, "model": "gpt-4o"}
        response = {"usage": {"total_tokens": 50}}
        entry = extract_cost_entry(kwargs, response)
        assert entry is None

    def test_callback_handles_none_metadata_gracefully(self):
        kwargs = {"metadata": None, "model": "gpt-4o"}
        response = {"usage": {"total_tokens": 50}}
        entry = extract_cost_entry(kwargs, response)
        assert entry is None


class TestCreateCostEntryDict:
    def test_callback_creates_cost_entry_dict(self):
        kwargs = {
            "metadata": {"billing_code": "data_pipeline"},
            "model": "claude-sonnet-4-5-20250929",
            "response_cost": 0.0042,
        }
        response = {
            "usage": {"prompt_tokens": 200, "completion_tokens": 50, "total_tokens": 250},
        }
        entry = extract_cost_entry(kwargs, response)
        assert entry is not None
        assert entry.source == "litellm"
        assert entry.category == "ai_tokens"
        assert entry.amount_usd == 0.0042
        assert entry.unit == "tokens"
        assert isinstance(entry.timestamp, datetime)
        assert entry.timestamp.tzinfo == UTC

    def test_callback_cost_from_hidden_params(self):
        kwargs = {
            "metadata": {"billing_code": "data_pipeline"},
            "model": "gpt-4o",
        }
        response = {
            "usage": {"total_tokens": 100},
            "_hidden_params": {"response_cost": 0.015},
        }
        entry = extract_cost_entry(kwargs, response)
        assert entry is not None
        assert entry.amount_usd == 0.015

    def test_callback_defaults_cost_to_zero(self):
        kwargs = {
            "metadata": {"billing_code": "data_pipeline"},
            "model": "gpt-4o",
        }
        response = {"usage": {"total_tokens": 100}}
        entry = extract_cost_entry(kwargs, response)
        assert entry is not None
        assert entry.amount_usd == 0.0


class TestModelAndTokens:
    def test_callback_records_model_name_and_tokens(self):
        kwargs = {
            "metadata": {"billing_code": "infra_launchpad"},
            "model": "claude-opus-4-6",
        }
        response = {
            "usage": {"prompt_tokens": 500, "completion_tokens": 200, "total_tokens": 700},
        }
        entry = extract_cost_entry(kwargs, response)
        assert entry is not None
        assert entry.model_name == "claude-opus-4-6"
        assert entry.quantity == 700.0

    def test_callback_model_from_litellm_params(self):
        kwargs = {
            "metadata": {"billing_code": "infra_launchpad"},
            "litellm_params": {"model": "azure/gpt-4o"},
        }
        response = {"usage": {"total_tokens": 300}}
        entry = extract_cost_entry(kwargs, response)
        assert entry is not None
        assert entry.model_name == "azure/gpt-4o"

    def test_callback_extracts_optional_identity_fields(self):
        kwargs = {
            "metadata": {
                "billing_code": "infra_launchpad",
                "agent_identity_id": "agent-123",
                "linear_task_id": "TASK-456",
                "extra_field": "value",
            },
            "model": "gpt-4o",
        }
        response = {"usage": {"total_tokens": 100}}
        entry = extract_cost_entry(kwargs, response)
        assert entry is not None
        assert entry.agent_identity_id == "agent-123"
        assert entry.linear_task_id == "TASK-456"
        assert entry.metadata == {"extra_field": "value"}

    def test_callback_handles_missing_usage(self):
        kwargs = {
            "metadata": {"billing_code": "infra_launchpad"},
            "model": "gpt-4o",
        }
        response = {}
        entry = extract_cost_entry(kwargs, response)
        assert entry is not None
        assert entry.quantity == 0.0

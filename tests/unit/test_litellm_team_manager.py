"""Tests for launchpad.litellm.team_manager — team and key payload builders + budget check."""

from launchpad.litellm.team_manager import (
    BudgetStatus,
    TeamConfig,
    VirtualKeyConfig,
    build_create_key_payload,
    build_create_team_payload,
    calculate_budget_status,
)


class TestCreateTeamPayload:
    def test_create_team_payload(self):
        config = TeamConfig(
            team_id="fintech_payment_gateway",
            team_alias="Fintech Payment Gateway",
            budget_monthly_usd=800.0,
            models=["claude-opus-4-6", "claude-sonnet-4-5-20250929"],
            metadata={"business_unit": "fintech", "sponsor": "advancetechie@company.com"},
        )
        payload = build_create_team_payload(config)

        assert payload["team_id"] == "fintech_payment_gateway"
        assert payload["team_alias"] == "Fintech Payment Gateway"
        assert payload["max_budget"] == 800.0
        assert payload["budget_duration"] == "1mo"
        assert payload["models"] == ["claude-opus-4-6", "claude-sonnet-4-5-20250929"]
        assert payload["metadata"]["business_unit"] == "fintech"

    def test_create_team_payload_empty_models(self):
        config = TeamConfig(
            team_id="data_pipeline",
            team_alias="Data Pipeline",
            budget_monthly_usd=200.0,
            models=[],
            metadata={},
        )
        payload = build_create_team_payload(config)
        assert payload["models"] == []
        assert payload["metadata"] == {}


class TestCreateVirtualKeyPayload:
    def test_create_virtual_key_payload(self):
        config = VirtualKeyConfig(
            key_alias="role_fintech_payment_gateway_agent_coder",
            team_id="fintech_payment_gateway",
            models=["claude-sonnet-4-5-20250929"],
            budget_monthly_usd=200.0,
            metadata={"role": "coder"},
        )
        payload = build_create_key_payload(config)

        assert payload["key_alias"] == "role_fintech_payment_gateway_agent_coder"
        assert payload["team_id"] == "fintech_payment_gateway"
        assert payload["models"] == ["claude-sonnet-4-5-20250929"]
        assert payload["max_budget"] == 200.0
        assert payload["budget_duration"] == "1mo"
        assert payload["metadata"]["role"] == "coder"

    def test_create_virtual_key_payload_multiple_models(self):
        config = VirtualKeyConfig(
            key_alias="role_data_pipeline_agent_orchestrator",
            team_id="data_pipeline",
            models=["claude-opus-4-6", "claude-haiku-4-5-20251001"],
            budget_monthly_usd=150.0,
            metadata={},
        )
        payload = build_create_key_payload(config)
        assert len(payload["models"]) == 2


class TestBudgetCheck:
    def test_budget_check_structure(self):
        status = calculate_budget_status(limit_usd=800.0, spent_usd=320.0)
        assert isinstance(status, BudgetStatus)
        assert status.limit_usd == 800.0
        assert status.spent_usd == 320.0
        assert status.remaining_usd == 480.0
        assert status.pct_consumed == 40.0

    def test_budget_check_zero_spent(self):
        status = calculate_budget_status(limit_usd=500.0, spent_usd=0.0)
        assert status.remaining_usd == 500.0
        assert status.pct_consumed == 0.0

    def test_budget_check_fully_consumed(self):
        status = calculate_budget_status(limit_usd=100.0, spent_usd=100.0)
        assert status.remaining_usd == 0.0
        assert status.pct_consumed == 100.0

    def test_budget_check_overspent_clamps_remaining(self):
        status = calculate_budget_status(limit_usd=100.0, spent_usd=120.0)
        assert status.remaining_usd == 0.0
        assert status.pct_consumed == 120.0

    def test_budget_check_zero_limit(self):
        status = calculate_budget_status(limit_usd=0.0, spent_usd=0.0)
        assert status.remaining_usd == 0.0
        assert status.pct_consumed == 0.0

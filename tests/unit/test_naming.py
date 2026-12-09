"""Tests for launchpad.naming.convention — naming convention functions."""

import pytest

from launchpad.naming.convention import (
    billing_code,
    grafana_folder,
    k8s_namespace,
    role_id,
    slack_channel,
    validate_billing_code,
)


class TestBillingCode:
    def test_simple_billing_code(self):
        assert billing_code("infra", "launchpad") == "infra_launchpad"

    def test_billing_code_lowercase(self):
        assert billing_code("data", "pipeline") == "data_pipeline"

    def test_billing_code_with_numbers(self):
        assert billing_code("team1", "proj2") == "team1_proj2"

    def test_rejects_uppercase_bu(self):
        with pytest.raises(ValueError, match="lowercase"):
            billing_code("Infra", "launchpad")

    def test_rejects_uppercase_project(self):
        with pytest.raises(ValueError, match="lowercase"):
            billing_code("infra", "Launchpad")

    def test_rejects_spaces_in_bu(self):
        with pytest.raises(ValueError, match="lowercase"):
            billing_code("my team", "project")

    def test_rejects_spaces_in_project(self):
        with pytest.raises(ValueError, match="lowercase"):
            billing_code("team", "my project")

    def test_rejects_special_chars_in_bu(self):
        with pytest.raises(ValueError, match="lowercase"):
            billing_code("infra!", "launchpad")

    def test_rejects_special_chars_in_project(self):
        with pytest.raises(ValueError, match="lowercase"):
            billing_code("infra", "launch-pad")

    def test_rejects_empty_bu(self):
        with pytest.raises(ValueError):
            billing_code("", "launchpad")

    def test_rejects_empty_project(self):
        with pytest.raises(ValueError):
            billing_code("infra", "")


class TestValidateBillingCode:
    def test_valid_code(self):
        assert validate_billing_code("infra_launchpad") is True

    def test_valid_with_numbers(self):
        assert validate_billing_code("team1_proj2") is True

    def test_rejects_uppercase(self):
        assert validate_billing_code("Infra_launchpad") is False

    def test_rejects_hyphens(self):
        assert validate_billing_code("infra-launchpad") is False

    def test_rejects_spaces(self):
        assert validate_billing_code("infra launchpad") is False

    def test_rejects_no_underscore(self):
        assert validate_billing_code("infralaunchpad") is False

    def test_rejects_empty(self):
        assert validate_billing_code("") is False

    def test_rejects_leading_underscore(self):
        assert validate_billing_code("_infra_launchpad") is False

    def test_rejects_trailing_underscore(self):
        assert validate_billing_code("infra_launchpad_") is False

    def test_multiple_underscores_valid(self):
        assert validate_billing_code("bu_sub_project") is True


class TestK8sNamespace:
    def test_converts_underscores_to_hyphens(self):
        assert k8s_namespace("infra_launchpad") == "infra-launchpad"

    def test_multiple_underscores(self):
        assert k8s_namespace("bu_sub_project") == "bu-sub-project"

    def test_no_underscores(self):
        assert k8s_namespace("simple") == "simple"


class TestRoleId:
    def test_orchestrator_role(self):
        assert role_id("infra_launchpad", "orchestrator") == "role_infra_launchpad_agent_orchestrator"

    def test_coder_role(self):
        assert role_id("data_pipeline", "coder") == "role_data_pipeline_agent_coder"

    def test_reviewer_role(self):
        assert role_id("infra_launchpad", "reviewer") == "role_infra_launchpad_agent_reviewer"

    def test_sre_role(self):
        assert role_id("infra_launchpad", "sre") == "role_infra_launchpad_agent_sre"

    def test_infra_role(self):
        assert role_id("infra_launchpad", "infra") == "role_infra_launchpad_agent_infra"

    def test_analyst_role(self):
        assert role_id("infra_launchpad", "analyst") == "role_infra_launchpad_agent_analyst"

    def test_rejects_invalid_agent_type(self):
        with pytest.raises(ValueError, match="agent_type"):
            role_id("infra_launchpad", "hacker")


class TestSlackChannel:
    def test_slack_channel(self):
        assert slack_channel("infra_launchpad") == "#infra_launchpad-agents"

    def test_slack_channel_other_project(self):
        assert slack_channel("data_pipeline") == "#data_pipeline-agents"


class TestGrafanaFolder:
    def test_grafana_folder_returns_billing_code(self):
        assert grafana_folder("infra_launchpad") == "infra_launchpad"

    def test_grafana_folder_other_project(self):
        assert grafana_folder("data_pipeline") == "data_pipeline"

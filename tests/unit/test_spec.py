"""Tests for project.yaml specification loading and validation."""

import copy

import pytest

from launchpad.spec.loader import load_manifest_from_dict
from launchpad.spec.schema import ProjectManifest
from launchpad.spec.validator import validate_manifest


@pytest.fixture
def full_manifest_dict(sample_project_yaml: dict) -> dict:
    return copy.deepcopy(sample_project_yaml)


@pytest.fixture
def minimal_manifest_dict() -> dict:
    return {
        "project": {
            "billing_code": "eng_demo",
            "business_unit": "eng",
            "name": "demo",
            "sponsor": "dev@example.com",
        }
    }


class TestSpecLoading:
    def test_valid_manifest_loads(self, full_manifest_dict: dict):
        manifest = load_manifest_from_dict(full_manifest_dict)
        assert isinstance(manifest, ProjectManifest)
        assert manifest.project.billing_code == "fintech_payment_gateway"
        assert manifest.project.sponsor == "advancetechie@company.com"
        assert len(manifest.agents.roles) == 5

    def test_billing_code_derived_from_project(self, full_manifest_dict: dict):
        manifest = load_manifest_from_dict(full_manifest_dict)
        expected = f"{manifest.project.business_unit}_{manifest.project.name}"
        assert manifest.project.billing_code == expected

    def test_budget_monthly_must_cover_agent_sum(self, full_manifest_dict: dict):
        # Make agent budgets exceed the monthly limit
        full_manifest_dict["budget"]["monthly"]["ai_tokens_usd"] = 10
        manifest = load_manifest_from_dict(full_manifest_dict)
        errors = validate_manifest(manifest)
        assert any("budget" in e.lower() for e in errors)

    def test_invalid_mcp_server_rejected(self, full_manifest_dict: dict):
        full_manifest_dict["agents"]["roles"][0]["mcp_servers"] = ["totally_unknown_server"]
        manifest = load_manifest_from_dict(full_manifest_dict)
        errors = validate_manifest(manifest)
        assert any("mcp" in e.lower() for e in errors)

    def test_agent_role_rbac_auto_generated(self, full_manifest_dict: dict):
        # Remove explicit rbac from a role
        full_manifest_dict["agents"]["roles"][0].pop("rbac", None)
        manifest = load_manifest_from_dict(full_manifest_dict)
        role = manifest.agents.roles[0]
        expected = f"role_{manifest.project.billing_code}_agent_{role.name}"
        assert role.rbac == expected

    def test_minimal_manifest_fills_defaults(self, minimal_manifest_dict: dict):
        manifest = load_manifest_from_dict(minimal_manifest_dict)
        assert manifest.hosting.target == "eks-dev"
        assert manifest.hosting.initial_resources.cpu == "1"
        assert manifest.hosting.initial_resources.memory == "2Gi"
        assert manifest.budget.monthly.ai_tokens_usd == 500
        assert manifest.budget.monthly.infrastructure_usd == 1000
        assert manifest.budget.alerts.warn_at_pct == 80
        assert manifest.quality_gates.min_test_coverage == 80
        # Namespace derived from billing_code
        assert manifest.hosting.namespace == "eng-demo"
        # Slack channel derived
        assert manifest.integrations.slack.channel == "#eng_demo-agents"
        # Grafana folder derived
        assert manifest.integrations.grafana.folder == "eng_demo"

    def test_json_schema_generated(self):
        schema = ProjectManifest.model_json_schema()
        assert isinstance(schema, dict)
        assert "properties" in schema
        assert "project" in schema["properties"]


class TestIntegrationsExtras:
    def test_extras_empty_by_default(self, minimal_manifest_dict: dict):
        manifest = load_manifest_from_dict(minimal_manifest_dict)
        assert manifest.integrations.extras == {}

    def test_extras_integration_accepted(self, minimal_manifest_dict: dict):
        minimal_manifest_dict["integrations"] = {
            "extras": {
                "notion": {"workspace_id": "abc123", "sync_pages": True},
                "pagerduty": {"service_key": "pd-key-456"},
            }
        }
        manifest = load_manifest_from_dict(minimal_manifest_dict)
        assert "notion" in manifest.integrations.extras
        assert manifest.integrations.extras["notion"]["workspace_id"] == "abc123"
        assert "pagerduty" in manifest.integrations.extras
        assert manifest.integrations.extras["pagerduty"]["service_key"] == "pd-key-456"

    def test_extras_coexists_with_typed_integrations(self, full_manifest_dict: dict):
        full_manifest_dict["integrations"]["extras"] = {
            "datadog": {"api_key": "dd-key"},
        }
        manifest = load_manifest_from_dict(full_manifest_dict)
        # Typed integrations still work
        assert manifest.integrations.linear.team_key == "FPG"
        assert manifest.integrations.slack.channel == "#fintech_payment_gateway-agents"
        # Extras also present
        assert manifest.integrations.extras["datadog"]["api_key"] == "dd-key"


class TestValidatorRules:
    def test_valid_manifest_passes_validation(self, full_manifest_dict: dict):
        manifest = load_manifest_from_dict(full_manifest_dict)
        errors = validate_manifest(manifest)
        assert errors == []

    def test_billing_code_format_invalid(self, full_manifest_dict: dict):
        full_manifest_dict["project"]["billing_code"] = "BAD-FORMAT!"
        manifest = load_manifest_from_dict(full_manifest_dict)
        errors = validate_manifest(manifest)
        assert any("billing_code" in e.lower() for e in errors)

    def test_billing_code_format_valid(self, minimal_manifest_dict: dict):
        manifest = load_manifest_from_dict(minimal_manifest_dict)
        errors = validate_manifest(manifest)
        assert not any("billing_code" in e.lower() for e in errors)

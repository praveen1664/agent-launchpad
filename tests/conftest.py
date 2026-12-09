"""Shared test configuration and fixtures."""

import pytest


@pytest.fixture
def sample_billing_code() -> str:
    return "fintech_payment_gateway"


@pytest.fixture
def sample_project_yaml() -> dict:
    return {
        "project": {
            "billing_code": "fintech_payment_gateway",
            "business_unit": "fintech",
            "name": "payment_gateway",
            "sponsor": "advancetechie@company.com",
            "description": "Real-time payment processing gateway",
        },
        "hosting": {
            "target": "eks-prod",
            "namespace": "fintech-payment-gateway",
            "helm_chart": "standard-api",
            "initial_resources": {
                "cpu": "2",
                "memory": "4Gi",
                "replicas": 2,
            },
        },
        "agents": {
            "orchestration": {
                "model": "claude-opus-4-6",
                "pattern": "lead_subagent",
            },
            "roles": [
                {
                    "name": "orchestrator",
                    "rbac": "role_fintech_payment_gateway_agent_orchestrator",
                    "model": "claude-opus-4-6",
                    "budget_monthly_usd": 150,
                    "mcp_servers": ["launchpad", "linear", "notion", "slack", "knowledge_graph", "financial_dw"],
                },
                {
                    "name": "coder",
                    "rbac": "role_fintech_payment_gateway_agent_coder",
                    "model": "claude-sonnet-4-5-20250929",
                    "instances": 2,
                    "budget_monthly_usd": 200,
                    "mcp_servers": ["github", "linear", "launchpad", "knowledge_graph", "infisical"],
                },
                {
                    "name": "reviewer",
                    "rbac": "role_fintech_payment_gateway_agent_reviewer",
                    "model": "claude-opus-4-6",
                    "budget_monthly_usd": 100,
                    "mcp_servers": ["github", "linear", "notion", "knowledge_graph"],
                },
                {
                    "name": "sre",
                    "rbac": "role_fintech_payment_gateway_agent_sre",
                    "model": "claude-sonnet-4-5-20250929",
                    "budget_monthly_usd": 80,
                    "mcp_servers": [
                        "observability",
                        "k8s_events_eks",
                        "argocd",
                        "github",
                        "knowledge_graph",
                        "launchpad",
                    ],
                },
                {
                    "name": "analyst",
                    "rbac": "role_fintech_payment_gateway_agent_analyst",
                    "model": "claude-haiku-4-5-20251001",
                    "budget_monthly_usd": 30,
                    "mcp_servers": ["financial_dw", "knowledge_graph", "launchpad", "linear"],
                },
            ],
        },
        "budget": {
            "monthly": {
                "ai_tokens_usd": 800,
                "infrastructure_usd": 2000,
                "total_usd": 3500,
            },
            "alerts": {
                "warn_at_pct": 80,
                "critical_at_pct": 95,
                "notify": ["#fintech_payment_gateway-agents", "advancetechie@company.com"],
            },
        },
        "quality_gates": {
            "min_test_coverage": 80,
            "max_file_size_lines": 500,
            "required_docs_update": True,
            "custom_linters": True,
            "architectural_constraints": "docs/architecture/constraints.md",
        },
        "integrations": {
            "linear": {"team_key": "FPG", "auto_sync_specs": True},
            "slack": {"channel": "#fintech_payment_gateway-agents", "mode": "webhooks"},
            "grafana": {
                "folder": "fintech_payment_gateway",
                "dashboards": ["api-health", "resource-utilization", "error-rates"],
            },
        },
    }

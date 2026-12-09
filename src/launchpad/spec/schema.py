"""Pydantic v2 models for the project.yaml manifest specification."""

from typing import Any

from pydantic import BaseModel


class ProjectSpec(BaseModel):
    billing_code: str
    business_unit: str
    name: str
    sponsor: str  # email
    description: str = ""


class ResourceSpec(BaseModel):
    cpu: str = "1"
    memory: str = "2Gi"
    replicas: int = 1


class HostingSpec(BaseModel):
    target: str = "eks-dev"
    namespace: str = ""  # derived from billing_code if empty
    helm_chart: str = "standard-api"
    initial_resources: ResourceSpec = ResourceSpec()


class AgentRoleSpec(BaseModel):
    name: str  # orchestrator, coder, reviewer, sre, infra, analyst
    rbac: str = ""  # auto-generated if empty
    model: str = "claude-sonnet-4-5-20250929"
    instances: int = 1
    budget_monthly_usd: float
    mcp_servers: list[str]


class OrchestrationSpec(BaseModel):
    model: str = "claude-opus-4-6"
    pattern: str = "lead_subagent"


class AgentsSpec(BaseModel):
    orchestration: OrchestrationSpec = OrchestrationSpec()
    roles: list[AgentRoleSpec] = []


class MonthlyBudgetSpec(BaseModel):
    ai_tokens_usd: float = 500
    infrastructure_usd: float = 1000
    total_usd: float = 2000


class AlertsSpec(BaseModel):
    warn_at_pct: int = 80
    critical_at_pct: int = 95
    notify: list[str] = []


class BudgetSpec(BaseModel):
    monthly: MonthlyBudgetSpec = MonthlyBudgetSpec()
    alerts: AlertsSpec = AlertsSpec()


class QualityGatesSpec(BaseModel):
    min_test_coverage: int = 80
    max_file_size_lines: int = 500
    required_docs_update: bool = True
    custom_linters: bool = False
    architectural_constraints: str = "docs/architecture/constraints.md"


class LinearIntegration(BaseModel):
    team_key: str = ""
    auto_sync_specs: bool = False


class SlackIntegration(BaseModel):
    channel: str = ""  # derived from billing_code
    mode: str = "webhooks"


class GrafanaIntegration(BaseModel):
    folder: str = ""  # derived from billing_code
    dashboards: list[str] = ["api-health", "resource-utilization"]


class IntegrationsSpec(BaseModel):
    linear: LinearIntegration = LinearIntegration()
    slack: SlackIntegration = SlackIntegration()
    grafana: GrafanaIntegration = GrafanaIntegration()
    extras: dict[str, dict[str, Any]] = {}


class ProjectManifest(BaseModel):
    project: ProjectSpec
    hosting: HostingSpec = HostingSpec()
    agents: AgentsSpec = AgentsSpec()
    budget: BudgetSpec = BudgetSpec()
    quality_gates: QualityGatesSpec = QualityGatesSpec()
    integrations: IntegrationsSpec = IntegrationsSpec()

    def model_post_init(self, __context: object) -> None:
        billing_code = self.project.billing_code

        # 1. Auto-derive hosting.namespace from billing_code if empty
        if not self.hosting.namespace:
            self.hosting.namespace = billing_code.replace("_", "-")

        # 2. Auto-derive agent role rbac if empty
        for role in self.agents.roles:
            if not role.rbac:
                role.rbac = f"role_{billing_code}_agent_{role.name}"

        # 3. Auto-derive slack.channel if empty
        if not self.integrations.slack.channel:
            self.integrations.slack.channel = f"#{billing_code}-agents"

        # 4. Auto-derive grafana.folder if empty
        if not self.integrations.grafana.folder:
            self.integrations.grafana.folder = billing_code

# Agent-First Project Incubation Launchpad — v4 (Final)

## Architecture & Infrastructure Blueprint

> **Guiding principle (from OpenAI's Harness Engineering):** The engineer's job is no longer to write code — it's to design environments, specify intent, and build feedback loops. The constraints are what allow speed without architectural drift. Agents work in human environments, but much more efficiently.

> **Core architectural decisions:**
> - **MCP is the universal interaction layer.** Every system agents touch exposes via MCP. LiteLLM Proxy serves as both the AI gateway and MCP Hub.
> - **Multi-agent orchestration** via Claude Code Agent Teams (Phase 1), evolving to Claude Agent SDK / Google ADK (Phase 2+).
> - **One RBAC spine** for humans and agents. Agents are a role level: `role_<bu>_<project>_agent_<type>`.
> - **One PostgreSQL instance** with separate schemas for the Knowledge Graph, Financial DW, and shared cross-cutting tables.
> - **Centralized infra repos** for Helm charts, Terragrunt, and ArgoCD. Project repos carry only value overrides.
> - **Self-hosted models** on the roadmap. LiteLLM Proxy routes between self-hosted (cost-sensitive) and frontier API (reasoning-intensive) models.

---

## 1. Resolved Architectural Decisions

| Decision | Resolution | Rationale |
|----------|-----------|-----------|
| MCP server hosting | LiteLLM Proxy MCP Hub | Single control plane for AI + MCP. No separate infra to manage. |
| MCP server auth | LiteLLM Proxy token-based | Agents authenticate once. LiteLLM brokers access to models AND MCP servers with same identity + budget. |
| Agent runtime | Claude Code Agent Teams (start) → Claude Agent SDK → Google ADK | Pragmatic: Agent Teams works today. SDK/ADK when more control needed. MCP/KG/DW are runtime-agnostic. |
| Cloud cost ingestion | Direct AWS Cost Explorer + OVH billing APIs → DW | Skip Vantage entirely. Direct integration, no middleman. |
| Multi-cluster K8s MCP | One MCP server per cluster | Cleaner isolation, smaller blast radius. Knowledge Graph ties clusters together at data layer. |
| Retroactive adoption | Deferred | Evaluate once launchpad matures. Focus on new projects first. |
| PostgreSQL topology | One instance, separate schemas, shared cross-cutting tables | Simpler ops, unified backups, easy cross-schema joins for BI. |
| RBAC model | `role_<bu>_<project>_agent_<type>` — same spine as humans | One convention, no parallel systems. Agents are a role level. |
| Infra repos | Centralized helm-charts, terragrunt-live, argocd-apps repos | Project repos carry only `deploy/values-{env}.yaml`. |
| Self-hosted models | Future. LiteLLM routes self-hosted vs API based on task type + cost. | Financial DW tracks cost delta to inform hosting decisions. |

---

## 2. System Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        LAUNCHPAD CLI                                    │
│                  "launchpad create <bu>_<project>"                       │
│                                                                         │
│  Reads project.yaml → provisions everything → agents start working      │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │
┌────────────────────────────────────▼────────────────────────────────────┐
│                     LiteLLM PROXY (Central Hub)                         │
│                                                                         │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐                  │
│  │  AI Gateway   │  │   MCP Hub    │  │ Auth & RBAC  │                  │
│  │              │  │              │  │              │                  │
│  │ Model routing │  │ MCP server   │  │ Agent tokens │                  │
│  │ Self-hosted + │  │ registry     │  │ Budget limits│                  │
│  │ API models   │  │ Tool routing  │  │ Role scoping │                  │
│  │ Token budget  │  │ Per-role ACL │  │ Audit trail  │                  │
│  └──────────────┘  └──────────────┘  └──────────────┘                  │
└──────┬──────────────────┬──────────────────┬───────────────────────────┘
       │                  │                  │
  ┌────▼────┐     ┌───────▼───────┐    ┌────▼─────────────────────────┐
  │ Models  │     │  MCP Servers  │    │  Agent Teams (Claude Code)   │
  │         │     │               │    │                              │
  │ Opus    │     │ GitHub        │    │  Orchestrator (lead)         │
  │ Sonnet  │     │ Linear        │    │    ├── Coder ×N              │
  │ Haiku   │     │ Notion        │    │    ├── Reviewer              │
  │ Self-   │     │ Slack         │    │    ├── SRE                   │
  │ hosted  │     │ Observability │    │    ├── Infra                 │
  │ (future)│     │ K8s Events    │    │    └── Analyst               │
  └─────────┘     │ ArgoCD        │    │                              │
                  │ Infisical     │    │  Each: own context window,   │
                  │ Launchpad     │    │  shared task list,           │
                  │ Knowledge     │    │  peer-to-peer messaging      │
                  │   Graph       │    └──────────────────────────────┘
                  │ Financial DW  │
                  └───────┬───────┘
                          │
              ┌───────────▼───────────┐
              │  PostgreSQL Instance  │
              │                       │
              │  ┌─ shared ────────┐  │
              │  │ projects        │  │
              │  │ budgets         │  │
              │  │ agent_identities│  │
              │  │ rbac_roles      │  │
              │  │ mcp_registry    │  │
              │  └─────────────────┘  │
              │                       │
              │  ┌─ knowledge_graph ┐  │
              │  │ Apache AGE ext   │  │
              │  │ Nodes & Edges    │  │
              │  └─────────────────┘  │
              │                       │
              │  ┌─ financial ──────┐  │
              │  │ cost_entries     │  │
              │  │ materialized     │  │
              │  │   views          │  │
              │  └─────────────────┘  │
              └───────────────────────┘
```

---

## 3. Naming, Billing & RBAC

### 3.1 Project Naming

```
Format:  <business_unit>_<project_name>
Example: fintech_payment_gateway
Example: media_content_cms
Example: platform_launchpad
```

Used universally across: GitHub repos, k8s namespaces, Infisical projects, Linear teams, Grafana folders, LiteLLM teams, PostgreSQL schemas, ArgoCD apps, Knowledge Graph nodes, Slack channels.

### 3.2 Billing Codes

```
billing_code = <business_unit>_<project_name>
```

Primary key in `shared.projects` table. Universal join key across all cost sources. Every system that generates costs tags them with this code.

### 3.3 Role-Based Access — One Spine

```
HUMAN ROLES (existing, unchanged):
  role_<bu>_<project>_devops
  role_<bu>_<project>_admin
  role_<bu>_<project>_developer
  role_<bu>_<project>_intern

  role_<bu>_devops                    (shared, less critical)
  role_<bu>_admin
  role_<bu>_developer
  role_<bu>_intern

AGENT ROLES (new, same convention):
  role_<bu>_<project>_agent_orchestrator
  role_<bu>_<project>_agent_coder
  role_<bu>_<project>_agent_reviewer
  role_<bu>_<project>_agent_sre
  role_<bu>_<project>_agent_infra
  role_<bu>_<project>_agent_analyst

  role_<bu>_agent_coder               (shared, less critical)
  role_<bu>_agent_sre
```

**Provisioning paths (different, same destination):**
- Humans: Rippling → Google Workspace groups → Okta → Apps
- Agents: `project.yaml` → Launchpad CLI → `shared.agent_identities` → LiteLLM Proxy (tokens + MCP access)

---

## 4. LiteLLM Proxy — The Unified Control Plane

LiteLLM Proxy is the single gateway through which all agent activity flows. It handles three concerns:

### 4.1 AI Gateway (Existing)

- Routes model calls to appropriate backends (API providers now, self-hosted later)
- Per-project team budgets (token + USD limits)
- Per-agent virtual keys (self-provisioned within team budget)
- Model routing rules per task type
- Circuit breaker: agent burning >X% daily budget in <Y minutes → auto-pause + alert

**Model routing strategy:**

```yaml
routing:
  code_generation: "claude-sonnet-4-5-20250929"    # fast, efficient
  architecture_review: "claude-opus-4-6"            # deep reasoning
  code_review: "claude-opus-4-6"                    # catches subtle issues
  orchestration: "claude-opus-4-6"                  # complex coordination
  data_queries: "claude-haiku-4-5-20251001"         # efficient for structured tasks
  classification: "claude-haiku-4-5-20251001"       # triage, routing
  
  # Future: self-hosted models for cost-sensitive tasks
  bulk_formatting: "self-hosted/llama-70b"
  log_analysis: "self-hosted/llama-70b"
  test_generation: "self-hosted/codestral"
```

### 4.2 MCP Hub (New)

LiteLLM Proxy becomes the registry and router for all MCP servers:

```yaml
mcp_hub:
  servers:
    # Official / community MCP servers
    github:
      type: "sse"
      url: "https://github-mcp.internal/sse"
      auth: "github_app_token"
    linear:
      type: "sse"
      url: "https://linear-mcp.internal/sse"
      auth: "linear_api_token"
    notion:
      type: "sse"
      url: "https://notion-mcp.internal/sse"
      auth: "notion_api_token"
    slack:
      type: "sse"
      url: "https://slack-mcp.internal/sse"
      auth: "slack_bot_token"
    
    # Custom MCP servers (built by us)
    launchpad:
      type: "sse"
      url: "https://launchpad-mcp.internal/sse"
      auth: "internal_token"
    observability:
      type: "sse"
      url: "https://observability-mcp.internal/sse"
      auth: "internal_token"
    k8s_events_eks:
      type: "sse"
      url: "https://k8s-mcp-eks.internal/sse"
      auth: "internal_token"
    k8s_events_rke2:
      type: "sse"
      url: "https://k8s-mcp-rke2.internal/sse"
      auth: "internal_token"
    argocd:
      type: "sse"
      url: "https://argocd-mcp.internal/sse"
      auth: "internal_token"
    infisical:
      type: "sse"
      url: "https://infisical-mcp.internal/sse"
      auth: "internal_token"
    knowledge_graph:
      type: "sse"
      url: "https://kg-mcp.internal/sse"
      auth: "internal_token"
    financial_dw:
      type: "sse"
      url: "https://finance-mcp.internal/sse"
      auth: "internal_token"
```

### 4.3 Auth & RBAC Enforcement (New)

When an agent connects to LiteLLM Proxy, it authenticates with its virtual key. LiteLLM knows:
- Which project (billing_code) the key belongs to
- Which agent role the key maps to
- Which MCP servers that role can access (and which tools within them)
- What budget remains

```
Agent authenticates with LiteLLM virtual key
  → LiteLLM looks up: role_fintech_payment_gateway_agent_coder
  → Allowed MCP servers: github, linear, launchpad, knowledge_graph, infisical
  → Allowed tools per server (e.g., github: contents_write, pr_write, actions_read)
  → Budget: $200/month, $142 remaining
  → Model access: sonnet (default), haiku (allowed), opus (denied — over role budget)
  
Agent calls MCP tool:
  → LiteLLM validates: does this role have access to this server + tool?
  → If yes: proxies request to MCP server
  → If no: returns 403 with explanation
  → Logs: agent_id, mcp_server, tool, billing_code, timestamp
```

This means **every agent interaction — both model calls and MCP tool calls — flows through LiteLLM Proxy.** One auth layer, one audit trail, one budget enforcement point, one place to rate-limit.

---

## 5. Multi-Agent Orchestration

### 5.1 Runtime Evolution

```
PHASE 1 (Now): Claude Code Agent Teams
  ├── Enable: CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1
  ├── Orchestrator = lead agent in Claude Code
  ├── Subagents = independent Claude Code sessions
  ├── Coordination: shared task list, peer-to-peer messaging
  ├── Each agent configured with its own MCP servers via LiteLLM
  ├── Human can take over any subagent via Shift+Up/Down or tmux
  └── Limitation: no session resumption, no nested teams (yet)

PHASE 2 (When more control needed): Claude Agent SDK
  ├── Programmatic control over agent lifecycle
  ├── Custom coordination logic beyond shared task lists
  ├── Better handling of long-running tasks and state persistence
  ├── Integration with your own queuing/scheduling systems
  └── Still uses same MCP servers, RBAC, and LiteLLM Proxy

PHASE 3 (Multi-model): Google ADK or custom orchestration
  ├── Route different agent roles to different model providers
  ├── Self-hosted models for cost-sensitive roles
  ├── Mix: Opus for orchestration, self-hosted for bulk coding
  └── LiteLLM Proxy handles routing transparently
```

**Key principle:** The MCP servers, Knowledge Graph, Financial DW, RBAC, and `project.yaml` spec are all runtime-agnostic. Switching from Claude Code to the SDK to ADK requires zero changes to infrastructure — only changes to how agents are launched and coordinated.

### 5.2 Agent Roles

```
ORCHESTRATOR (Lead Agent)
  Model:    claude-opus-4-6 (best reasoning for coordination)
  Budget:   $150/month
  MCP:      launchpad, linear, notion, slack, knowledge_graph, financial_dw
  Purpose:  Decompose specs → assign tasks → coordinate → report → escalate

CODER (Subagent, multiple instances)
  Model:    claude-sonnet-4-5-20250929 (fast, efficient)
  Budget:   $200/month per instance
  MCP:      github, linear, launchpad, knowledge_graph, infisical
  Purpose:  Implement features, write tests, self-review, open PRs, iterate on CI

REVIEWER (Subagent)
  Model:    claude-opus-4-6 (catches subtle issues)
  Budget:   $100/month
  MCP:      github, linear, notion, knowledge_graph
  Purpose:  Review PRs, check arch compliance, validate spec adherence

SRE (Subagent)
  Model:    claude-sonnet-4-5-20250929
  Budget:   $80/month
  MCP:      observability, k8s_events_{cluster}, argocd, github, knowledge_graph, launchpad
  Purpose:  Monitor, triage incidents, follow runbooks, draft remediation PRs

INFRA (Subagent)
  Model:    claude-sonnet-4-5-20250929
  Budget:   $60/month
  MCP:      github (central repos), argocd, launchpad, knowledge_graph
  Purpose:  Manage Terragrunt/Helm changes, handle scaling, provision compute (future)

ANALYST (Subagent)
  Model:    claude-haiku-4-5-20251001 (efficient for data queries)
  Budget:   $30/month
  MCP:      financial_dw, knowledge_graph, launchpad, linear
  Purpose:  Cost reports, budget tracking, forecasts, anomaly alerts
```

Not every project activates all roles. Defined in `project.yaml`.

### 5.3 Coordination Patterns

**Parallel Implementation:**
```
Orchestrator reads spec from docs/specs/ →
  Decomposes into: frontend task, backend task, API contract, tests →
  Assigns to Coder-1 (frontend), Coder-2 (backend) →
  Both work against shared API contract in repo →
  Reviewer reviews both PRs against the contract →
  Orchestrator coordinates merge order →
  Posts status to Slack
```

**Continuous Quality Loop:**
```
Coder opens PR → CI runs (structured output) →
  If CI fails: Coder reads annotations, fixes, pushes →
  If CI passes: Reviewer auto-reviews against arch constraints →
  If issues: feedback to Coder via shared task list → iterate →
  If clean: Reviewer approves →
  Orchestrator merges (or flags for human at configured trust level)
```

**Incident Response:**
```
K8s Events MCP detects anomaly →
  SRE gathers context via Observability MCP (metrics, logs) →
  SRE queries ArgoCD MCP (recent deployments) →
  SRE queries Knowledge Graph (related PRs, tasks) →
  SRE correlates, triages, follows runbook from docs/runbooks/ →
  SRE drafts remediation PR (or posts finding to Slack) →
  Orchestrator escalates to human for approval →
  Human approves → SRE's PR merged → ArgoCD deploys
```

**Budget Self-Management:**
```
Any agent → Launchpad MCP → budget.check(billing_code, category) →
  If within budget: continue →
  If approaching limit: Analyst generates forecast, Orchestrator alerts human →
  If exceeded: agent pauses, Orchestrator posts to Slack with options
```

---

## 6. PostgreSQL — One Instance, Three Schemas

### 6.1 Schema Layout

```
launchpad_db/
├── shared (cross-cutting tables used by all schemas)
│   ├── projects                 # Master project registry
│   ├── budgets                  # Budget allocations per project
│   ├── agent_identities         # Machine identity registry
│   ├── rbac_roles               # Role definitions + MCP mappings
│   ├── mcp_registry             # MCP server inventory + config
│   └── audit_log                # Cross-system audit trail
│
├── knowledge_graph (Apache AGE extension)
│   │   Uses: shared.projects, shared.agent_identities
│   ├── Project nodes
│   ├── Agent nodes
│   ├── Service, Task, PR, Deployment, Incident, etc.
│   └── All relationship edges
│
└── financial (cost tracking + BI)
    │   Uses: shared.projects, shared.budgets
    ├── cost_entries             # Every cost event, from all sources
    ├── project_spend_daily      # Materialized view
    ├── project_budget_status    # Materialized view
    ├── cost_per_feature         # View joining on linear_task_id
    └── agent_efficiency         # View: cost per task, per PR
```

### 6.2 Shared Schema

```sql
-- shared schema: cross-cutting tables

CREATE SCHEMA shared;

CREATE TABLE shared.projects (
    billing_code        TEXT PRIMARY KEY,           -- <bu>_<project>
    business_unit       TEXT NOT NULL,
    project_name        TEXT NOT NULL,
    status              TEXT DEFAULT 'active',      -- active, paused, archived
    sponsor_email       TEXT NOT NULL,
    created_at          TIMESTAMPTZ DEFAULT now(),
    project_yaml        JSONB,                      -- full manifest snapshot
    metadata            JSONB
);

CREATE TABLE shared.budgets (
    id                  SERIAL PRIMARY KEY,
    billing_code        TEXT REFERENCES shared.projects(billing_code),
    budget_type         TEXT NOT NULL,              -- ai_tokens, infrastructure, total
    period              TEXT NOT NULL,              -- monthly, quarterly, project_lifetime
    amount_usd          NUMERIC(12,2) NOT NULL,
    effective_from      DATE NOT NULL,
    effective_to        DATE,
    approved_by         TEXT NOT NULL,
    created_at          TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE shared.agent_identities (
    id                  TEXT PRIMARY KEY,           -- role_<bu>_<proj>_agent_<type>
    billing_code        TEXT REFERENCES shared.projects(billing_code),
    agent_type          TEXT NOT NULL,              -- orchestrator, coder, reviewer, sre, infra, analyst
    sponsor_email       TEXT NOT NULL,
    model_default       TEXT NOT NULL,              -- claude-opus-4-6, claude-sonnet-4-5-20250929, etc.
    litellm_team_id     TEXT,
    litellm_key_id      TEXT,                       -- self-provisioned virtual key
    budget_monthly_usd  NUMERIC(10,2) NOT NULL,
    mcp_servers         TEXT[] NOT NULL,            -- allowed MCP server names
    status              TEXT DEFAULT 'active',
    ttl_days            INT DEFAULT 90,
    created_at          TIMESTAMPTZ DEFAULT now(),
    expires_at          TIMESTAMPTZ,
    metadata            JSONB
);

CREATE TABLE shared.rbac_roles (
    role_id             TEXT PRIMARY KEY,           -- role_<bu>_<proj>_agent_<type>
    role_type           TEXT NOT NULL,              -- human or agent
    billing_code        TEXT REFERENCES shared.projects(billing_code),
    mcp_access          JSONB NOT NULL,            -- {server: [allowed_tools]}
    model_access        TEXT[],                    -- allowed model IDs
    created_at          TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE shared.mcp_registry (
    name                TEXT PRIMARY KEY,           -- github, linear, observability, etc.
    type                TEXT NOT NULL,              -- official, community, custom
    url                 TEXT NOT NULL,
    transport           TEXT DEFAULT 'sse',         -- sse, stdio, webmcp (future)
    auth_method         TEXT NOT NULL,              -- litellm_proxy, token, mtls
    status              TEXT DEFAULT 'active',
    capabilities        JSONB,                     -- available tools + schemas
    created_at          TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE shared.audit_log (
    id                  BIGSERIAL PRIMARY KEY,
    timestamp           TIMESTAMPTZ DEFAULT now(),
    actor_id            TEXT NOT NULL,              -- agent role_id or human email
    actor_type          TEXT NOT NULL,              -- agent or human
    billing_code        TEXT,
    action              TEXT NOT NULL,              -- mcp_call, model_call, provision, etc.
    target_system       TEXT,                       -- github, linear, k8s, etc.
    target_resource     TEXT,                       -- repo name, task ID, namespace, etc.
    details             JSONB,
    cost_usd            NUMERIC(10,4)
);

CREATE INDEX idx_audit_billing ON shared.audit_log(billing_code, timestamp);
CREATE INDEX idx_audit_actor ON shared.audit_log(actor_id, timestamp);
```

### 6.3 Knowledge Graph Schema (Apache AGE)

```sql
CREATE SCHEMA knowledge_graph;

-- Enable Apache AGE extension
CREATE EXTENSION IF NOT EXISTS age;
LOAD 'age';
SET search_path = ag_catalog, "$user", public;

-- Create the graph
SELECT create_graph('launchpad');

-- Vertex labels (node types)
-- Each vertex references shared.projects via billing_code property

-- Project: {billing_code, bu, name, status, created}
-- Agent: {role_id, agent_type, project, sponsor, model, budget}
-- Human: {email, role, bu}
-- Repository: {url, project, language, created}
-- Service: {name, project, namespace, cluster, health_status}
-- Task: {linear_id, project, status, title, assignee, cost_usd}
-- PullRequest: {url, repo, task_id, author, status, lines_changed}
-- Deployment: {argocd_app, environment, version, timestamp, status}
-- Spec: {notion_id, project, title, status, author}
-- Incident: {id, project, severity, status, started, resolved, mttr_minutes}
-- Runbook: {repo_path, project, trigger_condition, last_executed}
-- Pattern: {name, type, description}
-- MCPServer: {name, url, type}
-- CostEntry: {id, billing_code, source, amount, timestamp}

-- Edge labels (relationship types)
-- OWNS, HAS_ROLE, WORKS_ON, ASSIGNED_TO, AUTHORED, CONSUMED
-- SPONSORS, MEMBER_OF, IMPLEMENTED_BY, SPECIFIED_BY, GENERATED
-- DEPLOYED_AS, DEPENDS_ON, USES, AFFECTS, RESOLVED_BY, TRIAGED_BY
-- TRIGGERED, USES_PATTERN, DERIVED_FROM, CONNECTS_TO
```

### 6.4 Financial Schema

```sql
CREATE SCHEMA financial;

CREATE TABLE financial.cost_entries (
    id                  BIGSERIAL PRIMARY KEY,
    billing_code        TEXT REFERENCES shared.projects(billing_code),
    source              TEXT NOT NULL,              -- litellm, aws, ovh, jfrog, human_hours, saas
    category            TEXT NOT NULL,              -- ai_tokens, compute, storage, network, licensing, labor
    amount_usd          NUMERIC(12,4) NOT NULL,
    quantity            NUMERIC,                    -- tokens, hours, GB, requests, etc.
    unit                TEXT,                       -- tokens, hours, gb, requests
    timestamp           TIMESTAMPTZ NOT NULL,
    
    -- Attribution
    agent_identity_id   TEXT,                       -- which agent (null for infra/human costs)
    linear_task_id      TEXT,                       -- which task (null for overhead)
    model_name          TEXT,                       -- which AI model (for litellm costs)
    environment         TEXT,                       -- dev, staging, prod
    cluster             TEXT,                       -- eks, rke2 (for infra costs)
    
    metadata            JSONB,
    created_at          TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_cost_billing_time ON financial.cost_entries(billing_code, timestamp);
CREATE INDEX idx_cost_source ON financial.cost_entries(source, timestamp);
CREATE INDEX idx_cost_task ON financial.cost_entries(linear_task_id) WHERE linear_task_id IS NOT NULL;
CREATE INDEX idx_cost_agent ON financial.cost_entries(agent_identity_id) WHERE agent_identity_id IS NOT NULL;

-- Materialized views for dashboards

CREATE MATERIALIZED VIEW financial.project_spend_daily AS
SELECT
    billing_code,
    source,
    category,
    date_trunc('day', timestamp) AS day,
    SUM(amount_usd) AS total_usd,
    SUM(quantity) AS total_quantity,
    unit
FROM financial.cost_entries
GROUP BY billing_code, source, category, date_trunc('day', timestamp), unit;

CREATE MATERIALIZED VIEW financial.project_budget_status AS
SELECT
    p.billing_code,
    p.project_name,
    b.budget_type,
    b.amount_usd AS budget_usd,
    COALESCE(spent.total, 0) AS spent_usd,
    b.amount_usd - COALESCE(spent.total, 0) AS remaining_usd,
    ROUND(COALESCE(spent.total, 0) / NULLIF(b.amount_usd, 0) * 100, 1) AS pct_consumed
FROM shared.projects p
JOIN shared.budgets b ON p.billing_code = b.billing_code
    AND b.effective_from <= CURRENT_DATE
    AND (b.effective_to IS NULL OR b.effective_to >= CURRENT_DATE)
LEFT JOIN LATERAL (
    SELECT SUM(c.amount_usd) AS total
    FROM financial.cost_entries c
    WHERE c.billing_code = p.billing_code
      AND c.timestamp >= date_trunc('month', CURRENT_DATE)
      AND (
          (b.budget_type = 'ai_tokens' AND c.category = 'ai_tokens')
          OR (b.budget_type = 'infrastructure' AND c.category IN ('compute', 'storage', 'network'))
          OR (b.budget_type = 'total')
      )
) spent ON true
GROUP BY p.billing_code, p.project_name, b.budget_type, b.amount_usd, spent.total;

-- Feature-level cost tracking
CREATE VIEW financial.cost_per_feature AS
SELECT
    c.billing_code,
    c.linear_task_id,
    SUM(c.amount_usd) AS total_cost_usd,
    SUM(CASE WHEN c.source = 'litellm' THEN c.amount_usd ELSE 0 END) AS ai_cost_usd,
    SUM(CASE WHEN c.source IN ('aws', 'ovh') THEN c.amount_usd ELSE 0 END) AS infra_cost_usd,
    SUM(CASE WHEN c.source = 'human_hours' THEN c.amount_usd ELSE 0 END) AS human_cost_usd,
    COUNT(DISTINCT c.agent_identity_id) AS agents_involved,
    MIN(c.timestamp) AS started,
    MAX(c.timestamp) AS completed
FROM financial.cost_entries c
WHERE c.linear_task_id IS NOT NULL
GROUP BY c.billing_code, c.linear_task_id;

-- Agent efficiency tracking
CREATE VIEW financial.agent_efficiency AS
SELECT
    c.agent_identity_id,
    ai.agent_type,
    ai.billing_code,
    date_trunc('week', c.timestamp) AS week,
    SUM(c.amount_usd) AS total_spend_usd,
    COUNT(DISTINCT c.linear_task_id) AS tasks_touched,
    SUM(c.amount_usd) / NULLIF(COUNT(DISTINCT c.linear_task_id), 0) AS cost_per_task_usd
FROM financial.cost_entries c
JOIN shared.agent_identities ai ON c.agent_identity_id = ai.id
GROUP BY c.agent_identity_id, ai.agent_type, ai.billing_code, date_trunc('week', c.timestamp);
```

### 6.5 Data Ingestion Pipeline

```
Source                  Method                           Frequency     Target
──────────────────────  ──────────────────────────────   ──────────    ──────
LiteLLM Proxy           Built-in callback/webhook        Real-time     financial.cost_entries
                        (every completion + MCP call)
                        
AWS Cost Explorer       Direct API integration → DW      Daily         financial.cost_entries
                        (tagged by billing_code)
                        
OVH Billing API         Direct API integration → DW      Daily         financial.cost_entries

JFrog                   API polling                      Daily         financial.cost_entries

Human hours             Linear time tracking → DW        Daily         financial.cost_entries

Agent activity          LiteLLM audit log → DW           Real-time     shared.audit_log +
                                                                       financial.cost_entries

GitHub webhooks         → Knowledge Graph ingester       Real-time     knowledge_graph
Linear webhooks         → Knowledge Graph ingester       Real-time     knowledge_graph
ArgoCD notifications    → Knowledge Graph ingester       Real-time     knowledge_graph
K8s events              → Knowledge Graph ingester       Real-time     knowledge_graph
```

---

## 7. MCP Server Inventory

All registered in LiteLLM Proxy MCP Hub. Built incrementally.

### 7.1 Official / Community MCP Servers (Use As-Is)

| Server | Source | Agent Roles | Key Tools |
|--------|--------|-------------|-----------|
| **GitHub** | Community (official quality) | coder, reviewer, sre, infra | `create_pr`, `list_files`, `trigger_ci`, `review_pr`, `merge_pr` |
| **Linear** | Official | orchestrator, coder, reviewer, analyst | `get_tasks`, `update_status`, `create_task`, `get_project` |
| **Notion** | Official | orchestrator, reviewer | `search`, `get_page`, `get_database` (read-only) |
| **Slack** | Official | orchestrator (read), all (webhook write) | `read_channel`, `post_message` |

### 7.2 Custom MCP Servers (Build)

**Priority 0 — Foundation (Phase 1):**

**Launchpad MCP Server**
```
Tools:
  project.get_config(billing_code) → project manifest (project.yaml contents)
  identity.whoami() → current agent identity, role, capabilities, budget
  identity.provision_litellm_key(team_id, metadata) → self-provisioned virtual key
  budget.check(billing_code, category) → remaining budget by category
  budget.record_cost(billing_code, amount, category, metadata) → log cost entry
  
Resources:
  launchpad://project/{billing_code} → project overview
  launchpad://identity/{role_id} → agent identity details
```

**Financial DW MCP Server**
```
Tools:
  costs.project_status(billing_code) → spend vs budget by category
  costs.by_task(linear_task_id) → total cost to build a feature
  costs.by_agent(role_id, period) → agent consumption
  costs.record(billing_code, source, amount, category, metadata) → log cost
  budget.remaining(billing_code, category) → how much is left
  budget.forecast(billing_code) → projected month-end based on burn rate
  report.monthly(billing_code) → comprehensive monthly summary
  report.efficiency(billing_code) → tasks/$, PRs/$, cost trends
```

**Knowledge Graph MCP Server**
```
Tools:
  graph.query(cypher) → Cypher query results
  graph.get_project(billing_code) → full project subgraph
  graph.get_dependencies(service_name) → upstream/downstream services
  graph.get_recent_changes(billing_code, hours) → what changed recently
  graph.get_incident_context(incident_id) → incident + deployments + PRs
  graph.record_event(event_type, nodes, edges) → create/update graph
  graph.find_patterns(project_type) → applicable patterns from other projects
  graph.get_agent_activity(role_id, period) → what this agent has done
```

**Priority 1 — Observability (Phase 2):**

**Observability MCP Server** (unified Prometheus/Loki/Tempo)
```
Tools:
  metrics.query(promql, time_range) → structured metric results
  logs.query(logql, time_range, limit) → structured log entries
  traces.get(trace_id) → trace spans
  alerts.list(namespace, severity) → active alerts
  health.check(service_name) → composite health status
```

**K8s Events MCP Server** (one per cluster: eks, rke2)
```
Tools:
  events.recent(namespace, minutes, type_filter) → recent events
  events.stream(namespace, severity_filter) → event stream subscription
  pods.status(namespace) → pod health summary
  deployments.status(namespace) → rollout status
  resources.usage(namespace) → CPU/memory utilization
```

**ArgoCD MCP Server**
```
Tools:
  apps.status(app_name) → sync status, health, last sync time
  apps.history(app_name, limit) → deployment history
  apps.diff(app_name) → pending changes vs live state
  apps.resources(app_name) → managed resources and health
```

**Infisical MCP Server**
```
Tools:
  secrets.get(project, environment, key) → secret value (scoped by role)
  secrets.list(project, environment) → available secret keys (names only)
  audit.recent(project) → recent access log
```

### 7.3 Future: WebMCP Integration

As WebMCP adoption grows (Chrome 146+ early preview now), evaluate replacing custom MCP servers with WebMCP connections to web UIs for lower-priority tools. Custom MCP servers remain for high-frequency, latency-sensitive interactions. WebMCP for long-tail tools where building a custom server isn't justified.

---

## 8. Infrastructure — Centralized Repos

### 8.1 Repository Structure

```
helm-charts/                         # Shared Helm chart library
├── charts/
│   ├── standard-api/                # API service template
│   │   ├── Chart.yaml
│   │   ├── values.yaml              # Sensible defaults
│   │   └── templates/
│   ├── standard-worker/             # Background worker
│   ├── standard-frontend/           # SPA / frontend
│   └── standard-cronjob/            # Scheduled jobs
└── README.md

terragrunt-live/                     # All Terraform/Terragrunt
├── _envcommon/                      # Shared module configs
├── aws/
│   ├── dev/<bu>_<project>/          # Per-project TG config
│   ├── staging/<bu>_<project>/
│   └── prod/<bu>_<project>/
└── ovh/
    ├── dev/<bu>_<project>/
    ├── staging/<bu>_<project>/
    └── prod/<bu>_<project>/

argocd-apps/                         # All ArgoCD Application manifests
├── dev/<bu>_<project>.yaml
├── staging/<bu>_<project>.yaml
└── prod/<bu>_<project>.yaml
```

### 8.2 Project Repo (Lightweight)

```
deploy/
├── values-dev.yaml                  # Overrides referencing central chart
├── values-staging.yaml
└── values-prod.yaml
```

### 8.3 Agent Interaction

All through Git (GitHub MCP Server). Agents never touch clusters directly.

```
Infra agent → GitHub MCP → PR to terragrunt-live/ or argocd-apps/
  → Human reviews (or auto-merge at configured trust level)
  → ArgoCD syncs → deployed

SRE agent → ArgoCD MCP → read-only status checks
SRE agent → K8s Events MCP (per cluster) → real-time monitoring
```

---

## 9. Observability Evolution

### Phase 1 — Agent Reads

- Observability MCP Server: agents query PromQL, LogQL, Tempo
- K8s Events MCP Server: one per cluster, namespace-scoped
- Per-project Grafana dashboards auto-provisioned by launchpad
- All read-only, all through LiteLLM Proxy MCP Hub

### Phase 2 — Agent Triages

- SRE agent monitors K8s events stream for its namespace
- On anomaly: gathers metrics + logs + recent deploys + related PRs from Knowledge Graph
- Correlates, drafts incident summary, posts to Slack
- Follows runbook from `docs/runbooks/` (diagnosis steps only)
- Human reviews, approves next action

### Phase 3 — Agent Executes Runbooks

- SRE agent executes safe runbook steps:
  - Rollback (PR to argocd-apps/ → fast-track merge)
  - Scale up (PR to values.yaml, within budget)
- Dangerous actions require human approval via Slack interactive buttons
- Full causal chain logged in Knowledge Graph

---

## 10. Communication — Slack

### Phase 1: Read + Structured Webhooks

Per-project channel: `#<bu>_<project>-agents`

Agent posts (via webhook):
```
🔵 [TASK-123] @coder: Implementing payment validation — ETA: 2h
🟡 [TASK-123] @coder: PR #42 opened — awaiting review
✅ [TASK-123] @reviewer: PR #42 approved
🟢 [TASK-123] @orchestrator: Complete. Coverage: 87% (+3%)
⚠️ @analyst: Project at 80% monthly AI token budget ($640/$800)
🆘 [TASK-456] @orchestrator: Blocked — arch decision needed. @advancetechie
```

Agents read channel via Slack MCP (context from human conversations).

### Phase 2: Interactive Buttons

```
🔴 [INCIDENT-78] @sre recommends rollback of deploy v2.3.1
   [Approve Rollback] [Investigate More] [Page On-Call]

💰 @infra requests $50 compute for build acceleration
   [Approve] [Deny] [Adjust Budget]

🔑 @coder needs prod secret access for migration (1h TTL)
   [Grant Access] [Deny] [Ask for Details]
```

Button → webhook → Launchpad API → agent receives decision via Launchpad MCP.

---

## 11. Project Scaffold

### 11.1 What `launchpad create <bu>_<project>` Provisions

**Project Repository (GitHub):**
```
<bu>_<project>/
├── .github/
│   ├── workflows/ci.yml                # Structured annotations for agents
│   ├── workflows/deploy-staging.yml
│   ├── workflows/deploy-prod.yml
│   ├── CODEOWNERS
│   └── pull_request_template.md
├── AGENTS.md                            # ~100 lines, table of contents only
├── docs/
│   ├── architecture/
│   │   ├── OVERVIEW.md
│   │   ├── decisions/                   # ADRs
│   │   └── constraints.md
│   ├── specs/                           # Synced from Notion
│   ├── quality/QUALITY.md
│   └── runbooks/TEMPLATE.md
├── deploy/
│   ├── values-dev.yaml
│   ├── values-staging.yaml
│   └── values-prod.yaml
├── src/
├── tests/
├── scripts/lint-agent.sh               # Custom linters, agent-readable errors
├── Dockerfile
└── project.yaml
```

**Central Infra Repos (PRs auto-created):**
- `terragrunt-live/<provider>/<env>/<bu>_<project>/` from template
- `argocd-apps/<env>/<bu>_<project>.yaml` from template

**External Systems:**

| System | Created | Named |
|--------|---------|-------|
| GitHub | Repo + team | `<bu>_<project>` |
| Linear | Project / team | `<bu>_<project>` |
| Infisical | Project + envs | `<bu>_<project>` |
| Slack | Channel | `#<bu>_<project>-agents` |
| Grafana | Folder + dashboards | `<bu>_<project>` |
| LiteLLM | Team + budget | `<bu>_<project>` |
| PostgreSQL (shared) | Project + budget rows | `billing_code` |
| PostgreSQL (KG) | Project node + subgraph | `billing_code` vertex |
| RBAC roles | `role_<bu>_<proj>_agent_*` | Per active role |
| MCP access | Per-role tokens via LiteLLM | Per role definition |

### 11.2 Project Manifest (`project.yaml`)

```yaml
project:
  billing_code: "fintech_payment_gateway"
  business_unit: "fintech"
  name: "payment_gateway"
  sponsor: "advancetechie@company.com"
  description: "Real-time payment processing gateway"

hosting:
  target: "eks-prod"                          # eks-{env} or rke2-{env}
  namespace: "fintech-payment-gateway"
  helm_chart: "standard-api"                  # from central helm-charts repo
  initial_resources:
    cpu: "2"
    memory: "4Gi"
    replicas: 2

agents:
  orchestration:
    model: "claude-opus-4-6"
    pattern: "lead_subagent"                  # Claude Agent Teams
    
  roles:
    - name: "orchestrator"
      rbac: "role_fintech_payment_gateway_agent_orchestrator"
      model: "claude-opus-4-6"
      budget_monthly_usd: 150
      mcp_servers: [launchpad, linear, notion, slack, knowledge_graph, financial_dw]
      
    - name: "coder"
      rbac: "role_fintech_payment_gateway_agent_coder"
      model: "claude-sonnet-4-5-20250929"
      instances: 2                             # parallel coder agents
      budget_monthly_usd: 200                  # per instance
      mcp_servers: [github, linear, launchpad, knowledge_graph, infisical]
      
    - name: "reviewer"
      rbac: "role_fintech_payment_gateway_agent_reviewer"
      model: "claude-opus-4-6"
      budget_monthly_usd: 100
      mcp_servers: [github, linear, notion, knowledge_graph]
      
    - name: "sre"
      rbac: "role_fintech_payment_gateway_agent_sre"
      model: "claude-sonnet-4-5-20250929"
      budget_monthly_usd: 80
      mcp_servers: [observability, k8s_events_eks, argocd, github, knowledge_graph, launchpad]
      
    - name: "analyst"
      rbac: "role_fintech_payment_gateway_agent_analyst"
      model: "claude-haiku-4-5-20251001"
      budget_monthly_usd: 30
      mcp_servers: [financial_dw, knowledge_graph, launchpad, linear]

budget:
  monthly:
    ai_tokens_usd: 800                        # total across all roles
    infrastructure_usd: 2000
    total_usd: 3500
  alerts:
    warn_at_pct: 80
    critical_at_pct: 95
    notify: ["#fintech_payment_gateway-agents", "advancetechie@company.com"]
  future:
    agent_compute_purchasing: true
    max_single_purchase_usd: 50

quality_gates:
  min_test_coverage: 80
  max_file_size_lines: 500
  required_docs_update: true
  custom_linters: true
  architectural_constraints: "docs/architecture/constraints.md"

integrations:
  linear:
    team_key: "FPG"
    auto_sync_specs: true
  notion:
    knowledge_base_id: "abc-123"
    spec_sync_pages: ["page-id-1", "page-id-2"]
  slack:
    channel: "#fintech_payment_gateway-agents"
    mode: "webhooks"                           # read_only | webhooks | interactive
  grafana:
    folder: "fintech_payment_gateway"
    dashboards: ["api-health", "resource-utilization", "error-rates"]
  observability:
    k8s_events_cluster: "eks"                  # which cluster MCP to connect to
    auto_triage: true
    runbook_execution: false                   # Phase 3
```

---

## 12. Implementation Roadmap

### Phase 1 — Foundation (Weeks 1-6)

| # | What | Details | Priority |
|---|------|---------|----------|
| 1 | **Naming + billing enforcement** | `<bu>_<project>` everywhere. Tag all existing resources. | P0 |
| 2 | **PostgreSQL instance + schemas** | Deploy `shared`, `knowledge_graph` (AGE), `financial` schemas. | P0 |
| 3 | **RBAC convention** | Define `role_<bu>_<proj>_agent_<type>`. Populate `shared.rbac_roles` and `shared.agent_identities`. | P0 |
| 4 | **LiteLLM Proxy as MCP Hub** | Configure MCP server registry. Set up per-project teams, budget enforcement, agent self-provisioning. | P0 |
| 5 | **Project scaffold templates** | GitHub template repos (per stack). Central Helm chart library. ArgoCD app template. | P0 |
| 6 | **Agent-readable CI** | Refactor GitHub Actions: structured annotations, remediation instructions in error messages. | P0 |
| 7 | **Launchpad MCP Server** | Identity, budget, config, LiteLLM key self-provisioning. | P0 |
| 8 | **Financial DW ingestion** | LiteLLM callback → `financial.cost_entries` (real-time). AWS Cost Explorer + OVH billing API → daily. | P1 |
| 9 | **`project.yaml` spec + validation** | JSON schema, CLI validation, example manifests. | P1 |

### Phase 2 — Knowledge + MCP Layer (Weeks 6-12)

| # | What | Details | Priority |
|---|------|---------|----------|
| 10 | **Launchpad CLI** | Reads `project.yaml` → provisions everything listed in Section 11.1. | P0 |
| 11 | **Knowledge Graph MCP Server** | Cypher queries, project subgraph, dependency traversal, event recording. | P0 |
| 12 | **Financial DW MCP Server** | Budget status, cost-per-feature, agent efficiency, forecasts. | P0 |
| 13 | **KG ingestion pipeline** | GitHub + Linear + ArgoCD webhooks → Knowledge Graph nodes/edges. | P1 |
| 14 | **Observability MCP Server** | Unified PromQL/LogQL/Tempo interface. | P1 |
| 15 | **K8s Events MCP Servers** | One for EKS, one for RKE2. Namespace-scoped. | P1 |
| 16 | **Notion → repo spec sync** | Standardized spec template. Automated sync to `docs/specs/`. | P1 |
| 17 | **Linear ↔ GitHub automation** | Task → agent picks up → PR → merge → task done (bidirectional). | P1 |
| 18 | **Financial Grafana dashboards** | Live spend by project, source, feature. Budget status. Agent efficiency. | P1 |
| 19 | **ArgoCD MCP Server** | Deployment status, history, diff. | P2 |
| 20 | **Infisical MCP Server** | Scoped secret access. | P2 |

### Phase 3 — Multi-Agent + Observability (Weeks 12-20)

| # | What | Details | Priority |
|---|------|---------|----------|
| 21 | **Agent Teams deployment** | Configure orchestrator + subagent patterns per project via Claude Code. | P0 |
| 22 | **SRE agent triaging** | Incident correlation via Observability + K8s Events + Knowledge Graph MCP. | P1 |
| 23 | **Runbook framework** | Standardized format in `docs/runbooks/`. Agents read and follow diagnosis. | P1 |
| 24 | **Slack interactive buttons** | Approval flows: merge, budget, secrets, runbook execution. | P1 |
| 25 | **Trust levels** | Per-project config: human-reviews-all → auto-merge-small → full-autonomy-with-audit. | P2 |

### Phase 4 — Autonomy + Self-Hosted Models (Weeks 20+)

| # | What | Details | Priority |
|---|------|---------|----------|
| 26 | **Self-hosted model deployment** | Deploy models on EKS/RKE2. LiteLLM routes self-hosted vs API. | P1 |
| 27 | **Agent compute purchasing** | x402 integration. Budget-controlled via Launchpad MCP. | P1 |
| 28 | **Runbook execution** | SRE agents execute safe remediations (rollback, scale-up). | P1 |
| 29 | **Pattern library** | Auto-extracted from Knowledge Graph. Offered to new projects. | P2 |
| 30 | **Entropy detection** | Automated drift, dead code, stale docs detection. Agents file cleanup tasks. | P2 |
| 31 | **BI agent** | Queries Financial DW + Knowledge Graph. Reports, forecasts, anomalies. | P2 |
| 32 | **WebMCP evaluation** | Assess which custom MCP servers can be replaced by WebMCP. | P3 |
| 33 | **Cross-project insights** | Knowledge Graph powered recommendations for new projects. | P3 |

---

## 13. Access Control Matrix (Final)

| System | Agent Roles | MCP Server | Via LiteLLM Hub | Self-Provision |
|--------|-------------|------------|-----------------|----------------|
| GitHub | coder, reviewer, sre, infra | github | ✅ | No |
| Linear | orchestrator, coder, reviewer, analyst | linear | ✅ | No |
| Notion | orchestrator, reviewer | notion (read-only) | ✅ | No |
| Slack | orchestrator (read + webhook) | slack | ✅ | No |
| Infisical | coder (dev/staging; prod needs approval) | infisical (custom) | ✅ | No |
| LiteLLM (models) | All roles | — (direct) | — | **Yes** (virtual keys) |
| Grafana/Prometheus/Loki | sre | observability (custom) | ✅ | No |
| K8s Events (EKS) | sre | k8s_events_eks (custom) | ✅ | No |
| K8s Events (RKE2) | sre | k8s_events_rke2 (custom) | ✅ | No |
| ArgoCD | sre, infra (read-only) | argocd (custom) | ✅ | No |
| Knowledge Graph | All (read); orchestrator, sre, analyst (write) | knowledge_graph (custom) | ✅ | No |
| Financial DW | analyst (full); all (budget check) | financial_dw (custom) | ✅ | No |
| Launchpad | All roles | launchpad (custom) | ✅ | **Yes** (LiteLLM keys) |
| Terraform (Git) | infra (via PR to central repos) | github | ✅ | No |
| Kubernetes | **None. Never.** | — | — | — |
| Compute (x402) | infra (within budget) | launchpad (future) | ✅ | **Yes** (future) |
| Google Drive | orchestrator (optional, read) | google_drive | ✅ | No |
| Xero | None (Phase 2+) | — | — | — |
| Ashby | None | — | — | — |
| Telegram/Discord | None (Phase 1) | — | — | — |

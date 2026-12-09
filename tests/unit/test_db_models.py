"""Tests for database models — field definitions, schema assignments."""

from launchpad.db.models import AgentIdentity, AuditLog, Base, Budget, CostEntry, McpRegistry, Project, RbacRole


class TestSharedModels:
    def test_project_table_name(self):
        assert Project.__tablename__ == "projects"
        assert Project.__table_args__["schema"] == "shared"

    def test_project_primary_key(self):
        pk_cols = [c.name for c in Project.__table__.primary_key.columns]
        assert pk_cols == ["billing_code"]

    def test_budget_table_name(self):
        assert Budget.__tablename__ == "budgets"
        assert Budget.__table_args__["schema"] == "shared"

    def test_agent_identity_table_name(self):
        assert AgentIdentity.__tablename__ == "agent_identities"
        assert AgentIdentity.__table_args__["schema"] == "shared"

    def test_agent_identity_has_mcp_servers_array(self):
        col = AgentIdentity.__table__.c.mcp_servers
        assert col is not None

    def test_rbac_role_table_name(self):
        assert RbacRole.__tablename__ == "rbac_roles"
        assert RbacRole.__table_args__["schema"] == "shared"

    def test_rbac_role_has_mcp_access_jsonb(self):
        col = RbacRole.__table__.c.mcp_access
        assert col is not None

    def test_mcp_registry_table_name(self):
        assert McpRegistry.__tablename__ == "mcp_registry"
        assert McpRegistry.__table_args__["schema"] == "shared"

    def test_audit_log_table_name(self):
        assert AuditLog.__tablename__ == "audit_log"

    def test_audit_log_has_indexes(self):
        index_names = {idx.name for idx in AuditLog.__table__.indexes}
        assert "idx_audit_billing" in index_names
        assert "idx_audit_actor" in index_names


class TestFinancialModels:
    def test_cost_entry_table_name(self):
        assert CostEntry.__tablename__ == "cost_entries"

    def test_cost_entry_schema(self):
        # Find schema from table_args tuple
        for arg in CostEntry.__table_args__:
            if isinstance(arg, dict) and "schema" in arg:
                assert arg["schema"] == "financial"
                break

    def test_cost_entry_has_indexes(self):
        index_names = {idx.name for idx in CostEntry.__table__.indexes}
        assert "idx_cost_billing_time" in index_names
        assert "idx_cost_source" in index_names
        assert "idx_cost_task" in index_names
        assert "idx_cost_agent" in index_names

    def test_cost_entry_attribution_fields(self):
        cols = {c.name for c in CostEntry.__table__.columns}
        assert "agent_identity_id" in cols
        assert "linear_task_id" in cols
        assert "model_name" in cols
        assert "environment" in cols
        assert "cluster" in cols


class TestBase:
    def test_all_models_registered(self):
        table_names = {t.name for t in Base.metadata.tables.values()}
        assert "projects" in table_names
        assert "budgets" in table_names
        assert "agent_identities" in table_names
        assert "rbac_roles" in table_names
        assert "mcp_registry" in table_names
        assert "audit_log" in table_names
        assert "cost_entries" in table_names

"""Tests for project structure — importability, module paths."""

import importlib
from pathlib import Path

# Root of the project
PROJECT_ROOT = Path(__file__).parent.parent.parent


class TestProjectStructure:
    def test_launchpad_importable(self):
        mod = importlib.import_module("launchpad")
        assert hasattr(mod, "__version__")

    def test_settings_importable(self):
        mod = importlib.import_module("launchpad.settings")
        assert hasattr(mod, "Settings")
        assert hasattr(mod, "get_settings")

    def test_db_models_importable(self):
        mod = importlib.import_module("launchpad.db.models")
        assert hasattr(mod, "Project")
        assert hasattr(mod, "Budget")
        assert hasattr(mod, "AgentIdentity")
        assert hasattr(mod, "RbacRole")
        assert hasattr(mod, "McpRegistry")
        assert hasattr(mod, "AuditLog")
        assert hasattr(mod, "CostEntry")
        assert hasattr(mod, "Base")

    def test_db_session_importable(self):
        mod = importlib.import_module("launchpad.db.session")
        assert hasattr(mod, "init_engine")
        assert hasattr(mod, "dispose_engine")
        assert hasattr(mod, "get_engine")
        assert hasattr(mod, "get_session_factory")
        assert hasattr(mod, "get_session")

    def test_graphdb_client_importable(self):
        mod = importlib.import_module("launchpad.graphdb.client")
        assert hasattr(mod, "AgeClient")

    def test_graphdb_cypher_utils_importable(self):
        mod = importlib.import_module("launchpad.graphdb.cypher_utils")
        assert hasattr(mod, "match_node")
        assert hasattr(mod, "match_edge")
        assert hasattr(mod, "create_node")

    def test_all_packages_importable(self):
        packages = [
            "launchpad.rbac",
            "launchpad.naming",
            "launchpad.spec",
            "launchpad.cli",
            "launchpad.scaffold",
            "launchpad.ingestion",
            "launchpad.quality",
            "launchpad.knowledge",
            "launchpad.litellm",
            "launchpad.orchestration",
            "launchpad.mcp_servers",
        ]
        for pkg in packages:
            importlib.import_module(pkg)

    def test_pyproject_toml_exists(self):
        assert (PROJECT_ROOT / "pyproject.toml").exists()

    def test_dockerfile_exists(self):
        assert (PROJECT_ROOT / "Dockerfile").exists()

    def test_docker_compose_exists(self):
        assert (PROJECT_ROOT / "docker-compose.yml").exists()

    def test_makefile_exists(self):
        assert (PROJECT_ROOT / "Makefile").exists()

    def test_ci_workflow_exists(self):
        assert (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").exists()

    def test_alembic_ini_exists(self):
        assert (PROJECT_ROOT / "alembic.ini").exists()

    def test_migrations_env_exists(self):
        assert (PROJECT_ROOT / "migrations" / "env.py").exists()

    def test_postgres_dockerfile_exists(self):
        assert (PROJECT_ROOT / "services" / "postgres" / "Dockerfile").exists()

    def test_init_sql_exists(self):
        assert (PROJECT_ROOT / "services" / "postgres" / "init.sql").exists()

"""Tests for the ScaffoldGenerator -- Jinja2 template rendering."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

from launchpad.scaffold.generator import ScaffoldGenerator
from launchpad.spec.loader import load_manifest_from_dict


@pytest.fixture
def sample_manifest(sample_project_yaml: dict):
    """Build a ProjectManifest from the shared sample fixture."""
    return load_manifest_from_dict(sample_project_yaml)


@pytest.fixture
def generator() -> ScaffoldGenerator:
    """Default scaffold generator using bundled templates."""
    return ScaffoldGenerator()


class TestScaffoldRender:
    """Tests for ScaffoldGenerator.render()."""

    def test_render_creates_files(
        self, generator: ScaffoldGenerator, sample_manifest, tmp_path: Path
    ) -> None:
        """Render should create all expected files in the output directory."""
        created = generator.render(sample_manifest, tmp_path)

        assert len(created) == 4

        # Check expected file paths exist
        expected_files = [
            tmp_path / "github" / ".github" / "workflows" / "ci.yml",
            tmp_path / "github" / "README.md",
            tmp_path / "helm" / "values.yaml",
            tmp_path / "argocd" / "application.yaml",
        ]
        for expected in expected_files:
            assert expected.exists(), f"Expected file not found: {expected}"

    def test_render_template_context(
        self, generator: ScaffoldGenerator, sample_manifest
    ) -> None:
        """Template context should contain all expected keys."""
        context = generator._build_context(sample_manifest)

        expected_keys = {
            "project",
            "hosting",
            "agents",
            "orchestration",
            "budget",
            "integrations",
            "quality_gates",
            "billing_code",
            "namespace",
            "environments",
        }
        assert expected_keys == set(context.keys())

        assert context["billing_code"] == "fintech_payment_gateway"
        assert context["namespace"] == "fintech-payment-gateway"
        assert context["environments"] == ["dev", "staging", "prod"]
        assert len(context["agents"]) == 5

    def test_render_helm_values_content(
        self, generator: ScaffoldGenerator, sample_manifest, tmp_path: Path
    ) -> None:
        """Rendered Helm values should contain correct billing_code and resource limits."""
        generator.render(sample_manifest, tmp_path)

        helm_values = (tmp_path / "helm" / "values.yaml").read_text()

        assert 'LAUNCHPAD_BILLING_CODE: "fintech_payment_gateway"' in helm_values
        assert "replicaCount: 2" in helm_values
        assert 'cpu: "2"' in helm_values
        assert "memory: 4Gi" in helm_values

    def test_render_argocd_app_content(
        self, generator: ScaffoldGenerator, sample_manifest, tmp_path: Path
    ) -> None:
        """Rendered ArgoCD app should have correct namespace and billing_code."""
        generator.render(sample_manifest, tmp_path)

        argocd_app = (tmp_path / "argocd" / "application.yaml").read_text()

        assert "name: fintech-payment-gateway" in argocd_app
        assert "namespace: fintech-payment-gateway" in argocd_app
        assert "prune: true" in argocd_app
        assert "selfHeal: true" in argocd_app

    def test_render_with_custom_output_dir(
        self, generator: ScaffoldGenerator, sample_manifest, tmp_path: Path
    ) -> None:
        """Render should write to the specified custom output directory."""
        custom_dir = tmp_path / "custom" / "output"
        created = generator.render(sample_manifest, custom_dir)

        assert len(created) == 4
        assert all(str(f).startswith(str(custom_dir)) for f in created)

        # Verify at least one file has content
        readme = custom_dir / "github" / "README.md"
        assert readme.exists()
        content = readme.read_text()
        assert "payment_gateway" in content

    def test_render_ci_workflow_content(
        self, generator: ScaffoldGenerator, sample_manifest, tmp_path: Path
    ) -> None:
        """Rendered CI workflow should contain billing_code and project name."""
        generator.render(sample_manifest, tmp_path)

        ci_yml = (tmp_path / "github" / ".github" / "workflows" / "ci.yml").read_text()

        assert "fintech_payment_gateway" in ci_yml
        assert "payment_gateway" in ci_yml
        assert "uv run ruff check" in ci_yml
        assert "uv run pytest" in ci_yml

    def test_render_readme_agent_table(
        self, generator: ScaffoldGenerator, sample_manifest, tmp_path: Path
    ) -> None:
        """Rendered README should contain agent role table with all roles."""
        generator.render(sample_manifest, tmp_path)

        readme = (tmp_path / "github" / "README.md").read_text()

        assert "orchestrator" in readme
        assert "coder" in readme
        assert "reviewer" in readme
        assert "sre" in readme
        assert "analyst" in readme
        assert "$150" in readme or "150" in readme

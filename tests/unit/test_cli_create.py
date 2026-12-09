"""Tests for launchpad CLI commands (create and validate)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from click.testing import CliRunner

from launchpad.cli import cli
from launchpad.cli.create import create
from launchpad.cli.validate import validate


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture
def example_manifest_path() -> Path:
    return Path(__file__).resolve().parents[2] / "examples" / "project.yaml.example"


@pytest.fixture
def tmp_manifest(tmp_path: Path, sample_project_yaml: dict) -> Path:
    """Write a temporary valid manifest file."""
    import yaml

    manifest_file = tmp_path / "project.yaml"
    manifest_file.write_text(yaml.dump(sample_project_yaml))
    return manifest_file


@pytest.fixture
def tmp_invalid_manifest(tmp_path: Path) -> Path:
    """Write a temporary invalid manifest (missing required fields)."""
    import yaml

    manifest_file = tmp_path / "bad.yaml"
    manifest_file.write_text(yaml.dump({"project": {"name": "test"}}))
    return manifest_file


class TestCreateCommand:
    """Tests for `launchpad create`."""

    def test_create_dry_run(self, runner: CliRunner, tmp_manifest: Path) -> None:
        """Dry-run should provision without creating resources and exit 0."""
        mock_orchestrator = MagicMock()

        # Simulate successful dry-run provisioning
        async def mock_provision(ctx):
            from launchpad.provisioning.state import ProvisioningState

            ctx.completed_steps = ["validate", "create_project", "create_budgets"]
            ctx.state = ProvisioningState.COMPLETED
            return ctx

        mock_orchestrator.return_value.provision = AsyncMock(side_effect=mock_provision)

        with (
            patch("launchpad.provisioning.orchestrator.ProvisioningOrchestrator", mock_orchestrator),
            patch("launchpad.db.session.init_engine"),
            patch("launchpad.db.session.dispose_engine", new_callable=AsyncMock),
            patch("launchpad.db.session.get_session_factory", return_value=MagicMock()),
        ):
            result = runner.invoke(
                create,
                ["fintech_payment_gateway", "--manifest", str(tmp_manifest), "--dry-run"],
            )

        assert result.exit_code == 0, f"Output: {result.output}"
        assert "completed" in result.output.lower() or "Provisioning Result" in result.output

    def test_create_invalid_billing_code(self, runner: CliRunner, tmp_manifest: Path) -> None:
        """Invalid billing code format should show error and exit 1."""
        result = runner.invoke(
            create,
            ["INVALID!", "--manifest", str(tmp_manifest)],
        )
        # billing_code doesn't match manifest so that error fires first
        assert result.exit_code == 1
        assert "error" in result.output.lower()

    def test_create_billing_code_mismatch(self, runner: CliRunner, tmp_manifest: Path) -> None:
        """Billing code not matching manifest should show mismatch error and exit 1."""
        result = runner.invoke(
            create,
            ["other_project", "--manifest", str(tmp_manifest)],
        )
        assert result.exit_code == 1
        assert "does not match" in result.output

    def test_create_manifest_not_found(self, runner: CliRunner) -> None:
        """Non-existent manifest path should produce an error."""
        result = runner.invoke(
            create,
            ["fintech_payment_gateway", "--manifest", "/nonexistent/project.yaml"],
        )
        # Click will catch the bad path
        assert result.exit_code != 0

    def test_create_provisioning_failure(self, runner: CliRunner, tmp_manifest: Path) -> None:
        """Failed provisioning should display errors and exit 1."""
        mock_orchestrator = MagicMock()

        async def mock_provision(ctx):
            from launchpad.provisioning.state import ProvisioningState

            ctx.errors.append("Step create_team failed: connection refused")
            ctx.state = ProvisioningState.FAILED
            return ctx

        mock_orchestrator.return_value.provision = AsyncMock(side_effect=mock_provision)

        with (
            patch("launchpad.provisioning.orchestrator.ProvisioningOrchestrator", mock_orchestrator),
            patch("launchpad.db.session.init_engine"),
            patch("launchpad.db.session.dispose_engine", new_callable=AsyncMock),
            patch("launchpad.db.session.get_session_factory", return_value=MagicMock()),
        ):
            result = runner.invoke(
                create,
                ["fintech_payment_gateway", "--manifest", str(tmp_manifest)],
            )

        assert result.exit_code == 1
        assert "error" in result.output.lower() or "failed" in result.output.lower()


class TestValidateCommand:
    """Tests for `launchpad validate`."""

    def test_validate_valid_manifest(self, runner: CliRunner, tmp_manifest: Path) -> None:
        """Valid manifest should succeed and exit 0."""
        result = runner.invoke(
            validate,
            ["--manifest", str(tmp_manifest)],
        )
        assert result.exit_code == 0, f"Output: {result.output}"
        assert "valid" in result.output.lower()

    def test_validate_invalid_manifest(self, runner: CliRunner, tmp_invalid_manifest: Path) -> None:
        """Invalid manifest should show errors and exit 1."""
        result = runner.invoke(
            validate,
            ["--manifest", str(tmp_invalid_manifest)],
        )
        assert result.exit_code == 1
        assert "error" in result.output.lower()


class TestCliGroup:
    """Tests for the CLI group and help text."""

    def test_cli_help(self, runner: CliRunner) -> None:
        """CLI group should show help text."""
        result = runner.invoke(cli, ["--help"])
        assert result.exit_code == 0
        assert "Launchpad" in result.output
        assert "create" in result.output
        assert "validate" in result.output

    def test_create_help(self, runner: CliRunner) -> None:
        """Create command should show help with expected options."""
        result = runner.invoke(cli, ["create", "--help"])
        assert result.exit_code == 0
        assert "billing_code" in result.output.lower()
        assert "--manifest" in result.output
        assert "--dry-run" in result.output
        assert "--output-dir" in result.output

    def test_validate_help(self, runner: CliRunner) -> None:
        """Validate command should show help with --manifest option."""
        result = runner.invoke(cli, ["validate", "--help"])
        assert result.exit_code == 0
        assert "--manifest" in result.output

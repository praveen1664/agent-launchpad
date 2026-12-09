"""Tests for launchpad.provisioning.orchestrator — provisioning state machine."""

from unittest.mock import AsyncMock

from launchpad.provisioning.orchestrator import ProvisioningOrchestrator
from launchpad.provisioning.state import ProvisioningContext, ProvisioningState, ProvisioningStep
from launchpad.spec.loader import load_manifest_from_dict


def _make_manifest_dict() -> dict:
    """Minimal valid manifest for testing."""
    return {
        "project": {
            "billing_code": "fintech_gateway",
            "business_unit": "fintech",
            "name": "gateway",
            "sponsor": "alice@example.com",
        },
        "agents": {
            "roles": [
                {
                    "name": "orchestrator",
                    "model": "claude-opus-4-6",
                    "budget_monthly_usd": 150,
                    "mcp_servers": ["launchpad", "linear"],
                },
                {
                    "name": "coder",
                    "model": "claude-sonnet-4-5-20250929",
                    "budget_monthly_usd": 200,
                    "mcp_servers": ["github", "linear"],
                },
            ],
        },
        "budget": {
            "monthly": {
                "ai_tokens_usd": 500,
                "infrastructure_usd": 1000,
                "total_usd": 2000,
            },
        },
    }


def _make_context(dry_run: bool = False) -> ProvisioningContext:
    """Create a ProvisioningContext from a test manifest."""
    manifest = load_manifest_from_dict(_make_manifest_dict())
    return ProvisioningContext(
        manifest=manifest,
        billing_code=manifest.project.billing_code,
        dry_run=dry_run,
    )


def _make_noop_step(name: str, state: ProvisioningState) -> ProvisioningStep:
    """Create a no-op step for testing."""
    return ProvisioningStep(
        name=name,
        state=state,
        execute=AsyncMock(),
        compensate=AsyncMock(),
        check_exists=None,
    )


class TestProvisionHappyPath:
    async def test_provision_happy_path(self):
        """All steps succeed -- state is COMPLETED, all step names in completed_steps."""
        orchestrator = ProvisioningOrchestrator()

        # Replace all steps with mocked no-op steps
        mock_steps = [
            _make_noop_step("step_a", ProvisioningState.VALIDATING),
            _make_noop_step("step_b", ProvisioningState.CREATING_PROJECT),
            _make_noop_step("step_c", ProvisioningState.CREATING_BUDGETS),
        ]
        orchestrator._steps = mock_steps
        orchestrator._steps_by_name = {s.name: s for s in mock_steps}

        ctx = _make_context()
        result = await orchestrator.provision(ctx)

        assert result.state == ProvisioningState.COMPLETED
        assert result.completed_steps == ["step_a", "step_b", "step_c"]
        assert len(result.errors) == 0

        # Verify each step was called
        for step in mock_steps:
            step.execute.assert_awaited_once()


class TestProvisionRollback:
    async def test_provision_rollback_on_failure(self):
        """Step 3 raises -- orchestrator runs compensate on steps 2 and 1, state is FAILED."""
        orchestrator = ProvisioningOrchestrator()

        step_a = _make_noop_step("step_a", ProvisioningState.VALIDATING)
        step_a.compensate = None  # validate has no compensation

        step_b = _make_noop_step("step_b", ProvisioningState.CREATING_PROJECT)

        step_c = _make_noop_step("step_c", ProvisioningState.CREATING_BUDGETS)
        step_c.execute = AsyncMock(side_effect=RuntimeError("DB connection failed"))

        mock_steps = [step_a, step_b, step_c]
        orchestrator._steps = mock_steps
        orchestrator._steps_by_name = {s.name: s for s in mock_steps}

        ctx = _make_context()
        result = await orchestrator.provision(ctx)

        assert result.state == ProvisioningState.FAILED
        assert "step_a" in result.completed_steps
        assert "step_b" in result.completed_steps
        assert "step_c" not in result.completed_steps
        assert len(result.errors) == 1
        assert "DB connection failed" in result.errors[0]

        # step_b compensation should have been called (reverse order)
        step_b.compensate.assert_awaited_once()


class TestProvisionIdempotency:
    async def test_provision_idempotency_skip(self):
        """check_exists returns True for steps 1-3 -- they are skipped, remaining steps execute."""
        orchestrator = ProvisioningOrchestrator()

        # Steps 1-3: check_exists returns True (already exist)
        step_a = _make_noop_step("step_a", ProvisioningState.CREATING_PROJECT)
        step_a.check_exists = AsyncMock(return_value=True)

        step_b = _make_noop_step("step_b", ProvisioningState.CREATING_BUDGETS)
        step_b.check_exists = AsyncMock(return_value=True)

        step_c = _make_noop_step("step_c", ProvisioningState.CREATING_TEAM)
        step_c.check_exists = AsyncMock(return_value=True)

        # Steps 4-5: no check_exists (execute normally)
        step_d = _make_noop_step("step_d", ProvisioningState.CREATING_AGENTS)
        step_e = _make_noop_step("step_e", ProvisioningState.CREATING_KEYS)

        mock_steps = [step_a, step_b, step_c, step_d, step_e]
        orchestrator._steps = mock_steps
        orchestrator._steps_by_name = {s.name: s for s in mock_steps}

        ctx = _make_context()
        result = await orchestrator.provision(ctx)

        assert result.state == ProvisioningState.COMPLETED
        assert result.completed_steps == ["step_a", "step_b", "step_c", "step_d", "step_e"]

        # Skipped steps: execute NOT called
        step_a.execute.assert_not_awaited()
        step_b.execute.assert_not_awaited()
        step_c.execute.assert_not_awaited()

        # Remaining steps: execute IS called
        step_d.execute.assert_awaited_once()
        step_e.execute.assert_awaited_once()


class TestProvisionDryRun:
    async def test_provision_dry_run(self):
        """dry_run=True -- no execute/compensate called, all steps in completed_steps."""
        orchestrator = ProvisioningOrchestrator()

        mock_steps = [
            _make_noop_step("step_a", ProvisioningState.VALIDATING),
            _make_noop_step("step_b", ProvisioningState.CREATING_PROJECT),
            _make_noop_step("step_c", ProvisioningState.CREATING_BUDGETS),
        ]
        orchestrator._steps = mock_steps
        orchestrator._steps_by_name = {s.name: s for s in mock_steps}

        ctx = _make_context(dry_run=True)
        result = await orchestrator.provision(ctx)

        assert result.state == ProvisioningState.COMPLETED
        assert result.completed_steps == ["step_a", "step_b", "step_c"]

        # No execute or compensate should have been called
        for step in mock_steps:
            step.execute.assert_not_awaited()
            step.compensate.assert_not_awaited()


class TestRollbackCompensationError:
    async def test_rollback_continues_on_compensation_error(self):
        """One compensate raises -- rollback still attempts remaining compensations."""
        orchestrator = ProvisioningOrchestrator()

        step_a = _make_noop_step("step_a", ProvisioningState.VALIDATING)
        step_b = _make_noop_step("step_b", ProvisioningState.CREATING_PROJECT)
        step_b.compensate = AsyncMock(side_effect=RuntimeError("compensation explosion"))
        step_c = _make_noop_step("step_c", ProvisioningState.CREATING_BUDGETS)

        # step_d fails, triggering rollback
        step_d = _make_noop_step("step_d", ProvisioningState.CREATING_TEAM)
        step_d.execute = AsyncMock(side_effect=RuntimeError("team API down"))

        mock_steps = [step_a, step_b, step_c, step_d]
        orchestrator._steps = mock_steps
        orchestrator._steps_by_name = {s.name: s for s in mock_steps}

        ctx = _make_context()
        result = await orchestrator.provision(ctx)

        assert result.state == ProvisioningState.FAILED
        assert "step_d" not in result.completed_steps

        # step_c compensate should have been called (even though step_b compensate fails)
        step_c.compensate.assert_awaited_once()
        # step_b compensate was attempted (and failed)
        step_b.compensate.assert_awaited_once()
        # step_a compensate should have been called
        step_a.compensate.assert_awaited_once()

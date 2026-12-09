"""Tests for launchpad.guardrails.identity_lifecycle — TTL, rotation, deprovisioning."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from launchpad.guardrails.identity_lifecycle import IdentityLifecycleManager


def _make_identity(
    agent_id="agent-1",
    billing_code="infra_launchpad",
    agent_type="coder",
    status="active",
    litellm_key_id="key-abc",
    expires_at=None,
):
    """Create a mock AgentIdentity row."""
    identity = MagicMock()
    identity.id = agent_id
    identity.billing_code = billing_code
    identity.agent_type = agent_type
    identity.status = status
    identity.litellm_key_id = litellm_key_id
    identity.expires_at = expires_at or (datetime.now(UTC) - timedelta(hours=2))
    return identity


def _make_session_factory(query_results=None):
    """Create a mock session factory.

    query_results: list of values to return from scalar_one_or_none() /
    scalars().all() calls in sequence.
    """
    session = AsyncMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)

    # Track execute calls and return appropriate results.
    execute_results = []
    for result in (query_results or []):
        mock_result = MagicMock()
        if isinstance(result, list):
            mock_result.scalars.return_value.all.return_value = result
        else:
            mock_result.scalar_one_or_none.return_value = result
            mock_result.scalar_one.return_value = result
        execute_results.append(mock_result)

    if execute_results:
        session.execute = AsyncMock(side_effect=execute_results)
    else:
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=mock_result)

    session.merge = AsyncMock()
    session.commit = AsyncMock()

    factory = MagicMock(return_value=session)
    return factory, session


def _make_key_provider():
    """Create a mock KeyProvider."""
    provider = AsyncMock()
    provider.block_key = AsyncMock()
    provider.rotate_key = AsyncMock(return_value="new-key-xyz")
    return provider


class TestCheckExpiredIdentities:
    async def test_finds_expired_active_identities(self):
        """Expired active identity gets marked as 'expiring'."""
        identity = _make_identity(status="active")
        factory, session = _make_session_factory([
            [identity],  # check_expired_identities query
        ])
        provider = _make_key_provider()

        # Mock _mark_expiring internal session usage.
        mark_session = AsyncMock()
        mark_session.__aenter__ = AsyncMock(return_value=mark_session)
        mark_session.__aexit__ = AsyncMock(return_value=False)
        mark_result = MagicMock()
        mark_result.scalar_one.return_value = identity
        mark_session.execute = AsyncMock(return_value=mark_result)
        mark_session.merge = AsyncMock()
        mark_session.commit = AsyncMock()

        # Factory returns different sessions per call.
        factory.side_effect = [session, mark_session]

        mgr = IdentityLifecycleManager(
            session_factory=factory,
            key_provider=provider,
        )

        deprovisioned = await mgr.check_expired_identities()

        assert deprovisioned == []  # Not deprovisioned, just marked expiring.
        mark_session.merge.assert_awaited_once()

    async def test_deprovisions_past_grace_period(self):
        """Expiring identity past grace period gets deprovisioned."""
        identity = _make_identity(
            status="expiring",
            expires_at=datetime.now(UTC) - timedelta(hours=3),
        )
        factory, session = _make_session_factory([
            [identity],   # check_expired query
            identity,     # deprovision lookup
        ])
        provider = _make_key_provider()

        # Additional sessions for deprovision cascade.
        mark_session = AsyncMock()
        mark_session.__aenter__ = AsyncMock(return_value=mark_session)
        mark_session.__aexit__ = AsyncMock(return_value=False)
        mark_result = MagicMock()
        mark_result.scalar_one.return_value = identity
        mark_session.execute = AsyncMock(return_value=mark_result)
        mark_session.merge = AsyncMock()
        mark_session.commit = AsyncMock()

        factory.side_effect = [session, session, mark_session]

        mgr = IdentityLifecycleManager(
            session_factory=factory,
            key_provider=provider,
            grace_period_hours=1,
        )

        with patch("launchpad.rbac.manager.RbacManager") as mock_rbac_cls:
            mock_rbac = AsyncMock()
            mock_rbac.delete_role = AsyncMock(return_value=True)
            mock_rbac_cls.return_value = mock_rbac

            deprovisioned = await mgr.check_expired_identities()

        assert identity.id in deprovisioned
        provider.block_key.assert_awaited_once()

    async def test_ignores_already_deprovisioned(self):
        """Deprovisioned identities are not returned by the query."""
        # The query filters on status in ("active", "expiring") so
        # deprovisioned identities are never returned.
        factory, _session = _make_session_factory([[]])
        provider = _make_key_provider()

        mgr = IdentityLifecycleManager(
            session_factory=factory,
            key_provider=provider,
        )

        deprovisioned = await mgr.check_expired_identities()
        assert deprovisioned == []


class TestDeprovision:
    async def test_cascade_blocks_key(self):
        """Deprovision blocks the LiteLLM key via KeyProvider."""
        identity = _make_identity(litellm_key_id="key-123")

        # Sessions: 1) lookup, 2) _mark_deprovisioned lookup, 3) _mark_deprovisioned
        mark_identity = _make_identity(litellm_key_id="key-123")
        factory, session = _make_session_factory([identity])

        mark_session = AsyncMock()
        mark_session.__aenter__ = AsyncMock(return_value=mark_session)
        mark_session.__aexit__ = AsyncMock(return_value=False)
        mark_result = MagicMock()
        mark_result.scalar_one.return_value = mark_identity
        mark_session.execute = AsyncMock(return_value=mark_result)
        mark_session.merge = AsyncMock()
        mark_session.commit = AsyncMock()

        factory.side_effect = [session, mark_session]

        provider = _make_key_provider()

        mgr = IdentityLifecycleManager(
            session_factory=factory,
            key_provider=provider,
        )

        with patch("launchpad.rbac.manager.RbacManager") as mock_rbac_cls:
            mock_rbac = AsyncMock()
            mock_rbac.delete_role = AsyncMock(return_value=True)
            mock_rbac_cls.return_value = mock_rbac

            await mgr.deprovision("agent-1")

        provider.block_key.assert_awaited_once_with("key-123", "deprovisioned")

    async def test_cascade_deletes_rbac_role(self):
        """Deprovision deletes the RBAC role via RbacManager."""
        identity = _make_identity(
            billing_code="infra_launchpad",
            agent_type="coder",
        )
        mark_identity = _make_identity()
        factory, session = _make_session_factory([identity])

        mark_session = AsyncMock()
        mark_session.__aenter__ = AsyncMock(return_value=mark_session)
        mark_session.__aexit__ = AsyncMock(return_value=False)
        mark_result = MagicMock()
        mark_result.scalar_one.return_value = mark_identity
        mark_session.execute = AsyncMock(return_value=mark_result)
        mark_session.merge = AsyncMock()
        mark_session.commit = AsyncMock()

        factory.side_effect = [session, mark_session]
        provider = _make_key_provider()

        mgr = IdentityLifecycleManager(
            session_factory=factory,
            key_provider=provider,
        )

        with patch("launchpad.rbac.manager.RbacManager") as mock_rbac_cls:
            mock_rbac = AsyncMock()
            mock_rbac.delete_role = AsyncMock(return_value=True)
            mock_rbac_cls.return_value = mock_rbac

            await mgr.deprovision("agent-1")

        mock_rbac.delete_role.assert_awaited_once_with("role_infra_launchpad_agent_coder")

    async def test_cascade_marks_deprovisioned(self):
        """Deprovision marks identity status as 'deprovisioned'."""
        identity = _make_identity()
        mark_identity = _make_identity()
        factory, session = _make_session_factory([identity])

        mark_session = AsyncMock()
        mark_session.__aenter__ = AsyncMock(return_value=mark_session)
        mark_session.__aexit__ = AsyncMock(return_value=False)
        mark_result = MagicMock()
        mark_result.scalar_one.return_value = mark_identity
        mark_session.execute = AsyncMock(return_value=mark_result)
        mark_session.merge = AsyncMock()
        mark_session.commit = AsyncMock()

        factory.side_effect = [session, mark_session]
        provider = _make_key_provider()

        mgr = IdentityLifecycleManager(
            session_factory=factory,
            key_provider=provider,
        )

        with patch("launchpad.rbac.manager.RbacManager") as mock_rbac_cls:
            mock_rbac = AsyncMock()
            mock_rbac.delete_role = AsyncMock(return_value=True)
            mock_rbac_cls.return_value = mock_rbac

            await mgr.deprovision("agent-1")

        assert mark_identity.status == "deprovisioned"

    async def test_cascade_continues_on_partial_failure(self):
        """If block_key fails, RBAC deletion and status update still happen."""
        identity = _make_identity(litellm_key_id="key-fail")
        mark_identity = _make_identity()
        factory, session = _make_session_factory([identity])

        mark_session = AsyncMock()
        mark_session.__aenter__ = AsyncMock(return_value=mark_session)
        mark_session.__aexit__ = AsyncMock(return_value=False)
        mark_result = MagicMock()
        mark_result.scalar_one.return_value = mark_identity
        mark_session.execute = AsyncMock(return_value=mark_result)
        mark_session.merge = AsyncMock()
        mark_session.commit = AsyncMock()

        factory.side_effect = [session, mark_session]
        provider = _make_key_provider()
        provider.block_key = AsyncMock(side_effect=RuntimeError("LiteLLM down"))

        mgr = IdentityLifecycleManager(
            session_factory=factory,
            key_provider=provider,
        )

        with patch("launchpad.rbac.manager.RbacManager") as mock_rbac_cls:
            mock_rbac = AsyncMock()
            mock_rbac.delete_role = AsyncMock(return_value=True)
            mock_rbac_cls.return_value = mock_rbac

            # Should not raise despite block_key failure.
            await mgr.deprovision("agent-1")

        # RBAC deletion and status update still happened.
        mock_rbac.delete_role.assert_awaited_once()
        assert mark_identity.status == "deprovisioned"

    async def test_deprovision_nonexistent_agent(self):
        """Deprovisioning a non-existent agent returns without error."""
        factory, _session = _make_session_factory([None])
        provider = _make_key_provider()

        mgr = IdentityLifecycleManager(
            session_factory=factory,
            key_provider=provider,
        )

        # Should not raise.
        await mgr.deprovision("nonexistent-agent")
        provider.block_key.assert_not_awaited()


class TestRotateKey:
    async def test_rotate_key_calls_provider(self):
        """Key rotation delegates to KeyProvider.rotate_key."""
        identity = _make_identity(litellm_key_id="key-old")
        # Sessions: 1) lookup, 2) update lookup, 3) update
        update_identity = _make_identity(litellm_key_id="key-old")
        factory, session = _make_session_factory([identity])

        update_session = AsyncMock()
        update_session.__aenter__ = AsyncMock(return_value=update_session)
        update_session.__aexit__ = AsyncMock(return_value=False)
        update_result = MagicMock()
        update_result.scalar_one.return_value = update_identity
        update_session.execute = AsyncMock(return_value=update_result)
        update_session.merge = AsyncMock()
        update_session.commit = AsyncMock()

        factory.side_effect = [session, update_session]
        provider = _make_key_provider()

        mgr = IdentityLifecycleManager(
            session_factory=factory,
            key_provider=provider,
        )

        new_key = await mgr.rotate_key("agent-1")

        provider.rotate_key.assert_awaited_once_with("key-old")
        assert new_key == "new-key-xyz"

    async def test_rotate_key_updates_identity(self):
        """Key rotation updates the identity's litellm_key_id in DB."""
        identity = _make_identity(litellm_key_id="key-old")
        update_identity = _make_identity(litellm_key_id="key-old")
        factory, session = _make_session_factory([identity])

        update_session = AsyncMock()
        update_session.__aenter__ = AsyncMock(return_value=update_session)
        update_session.__aexit__ = AsyncMock(return_value=False)
        update_result = MagicMock()
        update_result.scalar_one.return_value = update_identity
        update_session.execute = AsyncMock(return_value=update_result)
        update_session.merge = AsyncMock()
        update_session.commit = AsyncMock()

        factory.side_effect = [session, update_session]
        provider = _make_key_provider()

        mgr = IdentityLifecycleManager(
            session_factory=factory,
            key_provider=provider,
        )

        await mgr.rotate_key("agent-1")

        assert update_identity.litellm_key_id == "new-key-xyz"
        update_session.commit.assert_awaited_once()

    async def test_rotate_key_no_key_raises(self):
        """Agent with no litellm_key_id raises ValueError."""
        identity = _make_identity(litellm_key_id=None)
        factory, _session = _make_session_factory([identity])
        provider = _make_key_provider()

        mgr = IdentityLifecycleManager(
            session_factory=factory,
            key_provider=provider,
        )

        with pytest.raises(ValueError, match="has no litellm_key_id"):
            await mgr.rotate_key("agent-1")

"""Provisioning orchestrator -- sequences resource creation for agent projects.

This package provides the state machine that drives ``launchpad create``:
step validation, idempotency checks, compensation-based rollback, and
dry-run mode.
"""

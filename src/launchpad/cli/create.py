"""CLI command: launchpad create -- provision an agent team from a project manifest."""

from __future__ import annotations

import asyncio
import sys

import click

from launchpad.cli.utils import console, display_errors, display_provision_result


@click.command()
@click.argument("billing_code")
@click.option(
    "--manifest",
    "-m",
    type=click.Path(exists=True),
    default="project.yaml",
    help="Path to project.yaml manifest",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Validate and check reachability without creating resources",
)
@click.option(
    "--output-dir",
    "-o",
    type=click.Path(),
    default=None,
    help="Scaffold output directory (default: ./output/<billing_code>/)",
)
def create(billing_code: str, manifest: str, dry_run: bool, output_dir: str | None) -> None:
    """Provision a complete agent team from a project manifest."""
    from launchpad.logging import configure_logging
    from launchpad.naming.convention import validate_billing_code
    from launchpad.spec.loader import load_manifest

    configure_logging(json_output=False)

    # Load and validate manifest
    try:
        manifest_obj = load_manifest(manifest)
    except Exception as exc:
        console.print(f"[bold red]Error loading manifest:[/bold red] {exc}")
        sys.exit(1)

    # Validate billing_code matches manifest
    if billing_code != manifest_obj.project.billing_code:
        console.print(
            f"[bold red]Error:[/bold red] billing_code argument '{billing_code}' "
            f"does not match manifest billing_code '{manifest_obj.project.billing_code}'"
        )
        sys.exit(1)

    # Validate billing_code format
    if not validate_billing_code(billing_code):
        console.print(
            f"[bold red]Error:[/bold red] billing_code '{billing_code}' is invalid. "
            "Must be lowercase underscore-separated with at least two segments (e.g. 'fintech_gateway')."
        )
        sys.exit(1)

    # Run async provisioning
    try:
        asyncio.run(_create_async(manifest_obj, billing_code, dry_run, output_dir))
    except Exception as exc:
        console.print(f"[bold red]Unexpected error:[/bold red] {exc}")
        sys.exit(1)


async def _create_async(
    manifest: object,
    billing_code: str,
    dry_run: bool,
    output_dir: str | None,
) -> None:
    """Async provisioning logic bridged from Click command."""
    from pathlib import Path

    from rich.status import Status

    from launchpad.db.session import dispose_engine, get_session_factory, init_engine
    from launchpad.provisioning.orchestrator import ProvisioningOrchestrator
    from launchpad.provisioning.state import ProvisioningContext, ProvisioningState

    try:
        init_engine()
        session_factory = get_session_factory()

        ctx = ProvisioningContext(
            manifest=manifest,  # type: ignore[arg-type]
            billing_code=billing_code,
            dry_run=dry_run,
            session_factory=session_factory,
        )

        orchestrator = ProvisioningOrchestrator(session_factory=session_factory)

        with Status("[bold cyan]Provisioning agent team...[/bold cyan]", console=console):
            ctx = await orchestrator.provision(ctx)

        # Display result
        display_provision_result(ctx)

        # Generate scaffold on success (not dry-run)
        if ctx.state == ProvisioningState.COMPLETED and not dry_run:
            from launchpad.scaffold.generator import ScaffoldGenerator

            out_path = Path(output_dir) if output_dir else Path("output") / billing_code
            generator = ScaffoldGenerator()
            created_files = generator.render(manifest, out_path)  # type: ignore[arg-type]
            console.print(f"\n[bold green]Scaffold generated:[/bold green] {len(created_files)} files in {out_path}")
            for f in created_files:
                console.print(f"  [dim]{f}[/dim]")

        if ctx.state == ProvisioningState.FAILED:
            display_errors(ctx.errors)
            sys.exit(1)

    finally:
        await dispose_engine()

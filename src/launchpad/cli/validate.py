"""CLI command: launchpad validate -- validate a project manifest."""

from __future__ import annotations

import sys

import click

from launchpad.cli.utils import console, display_errors


@click.command()
@click.option(
    "--manifest",
    "-m",
    type=click.Path(exists=True),
    default="project.yaml",
    help="Path to project.yaml manifest",
)
def validate(manifest: str) -> None:
    """Validate a project manifest without provisioning."""
    from launchpad.spec.loader import load_manifest
    from launchpad.spec.validator import validate_manifest

    # Load manifest
    try:
        manifest_obj = load_manifest(manifest)
    except Exception as exc:
        console.print(f"[bold red]Error loading manifest:[/bold red] {exc}")
        sys.exit(1)

    # Validate
    errors = validate_manifest(manifest_obj)

    if errors:
        display_errors(errors)
        sys.exit(1)

    console.print("[bold green]Manifest is valid.[/bold green]")
    console.print(f"  Project: [cyan]{manifest_obj.project.name}[/cyan]")
    console.print(f"  Billing code: [cyan]{manifest_obj.project.billing_code}[/cyan]")
    console.print(f"  Agent roles: [cyan]{len(manifest_obj.agents.roles)}[/cyan]")

"""Shared CLI utilities -- Rich console, error display, progress formatting."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.console import Console
from rich.table import Table

if TYPE_CHECKING:
    from launchpad.provisioning.state import ProvisioningContext

console = Console()


def display_errors(errors: list[str]) -> None:
    """Print a list of errors in red with bullet points using Rich."""
    console.print("[bold red]Errors:[/bold red]")
    for error in errors:
        console.print(f"  [red]* {error}[/red]")


def display_step_progress(step_name: str, status: str) -> None:
    """Format and print step progress output."""
    color = "green" if status == "done" else "yellow" if status == "running" else "red"
    console.print(f"  [{color}]{status:>8}[/{color}]  {step_name}")


def display_provision_result(ctx: ProvisioningContext) -> None:
    """Display a Rich table showing provisioning outcome."""
    table = Table(title="Provisioning Result")
    table.add_column("Step", style="cyan")
    table.add_column("Status", style="bold")

    for step_name in ctx.completed_steps:
        table.add_row(step_name, "[green]completed[/green]")

    if ctx.errors:
        for error in ctx.errors:
            table.add_row("ERROR", f"[red]{error}[/red]")

    console.print(table)
    console.print()

    state_color = "green" if ctx.state.value == "completed" else "red"
    console.print(f"Final state: [{state_color}]{ctx.state.value}[/{state_color}]")
    console.print(f"Billing code: [cyan]{ctx.billing_code}[/cyan]")

    if ctx.dry_run:
        console.print("[yellow]Dry-run mode -- no resources were created.[/yellow]")

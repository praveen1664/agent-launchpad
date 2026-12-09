"""Launchpad CLI -- Click group with create and validate commands."""

import click

from launchpad.cli.create import create
from launchpad.cli.validate import validate


@click.group()
@click.option("--debug/--no-debug", default=False, help="Enable debug output")
def cli(debug: bool) -> None:
    """Launchpad: Agent team provisioning platform."""
    if debug:
        from launchpad.logging import configure_logging

        configure_logging(log_level="DEBUG", json_output=False)


cli.add_command(create)
cli.add_command(validate)

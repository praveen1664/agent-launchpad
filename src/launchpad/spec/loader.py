"""Load project.yaml manifests from YAML files or dicts."""

from pathlib import Path

import yaml

from launchpad.spec.schema import ProjectManifest


def load_manifest(path: str | Path) -> ProjectManifest:
    """Load a YAML file and parse it into a ProjectManifest."""
    path = Path(path)
    with path.open() as f:
        data = yaml.safe_load(f)
    return load_manifest_from_dict(data)


def load_manifest_from_dict(data: dict) -> ProjectManifest:
    """Parse a dict into a ProjectManifest."""
    return ProjectManifest.model_validate(data)

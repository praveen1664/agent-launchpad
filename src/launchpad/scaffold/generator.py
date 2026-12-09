"""Scaffold generator -- render Jinja2 templates with project manifest context.

Produces GitHub repository structure, Helm value overrides, and ArgoCD application
manifests from .j2 templates using data from a ProjectManifest.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import structlog
from jinja2 import Environment, FileSystemLoader, StrictUndefined

if TYPE_CHECKING:
    from launchpad.spec.schema import ProjectManifest

logger = structlog.get_logger()


class ScaffoldGenerator:
    """Render Jinja2 scaffold templates into an output directory.

    Parameters
    ----------
    template_dir:
        Root directory containing .j2 templates.
        Defaults to the ``templates/`` directory next to this file.
    """

    def __init__(self, template_dir: Path | None = None) -> None:
        self._template_dir = template_dir or (Path(__file__).parent / "templates")
        self._env = Environment(  # noqa: S701 -- YAML/Markdown templates, not HTML
            loader=FileSystemLoader(str(self._template_dir)),
            undefined=StrictUndefined,
            keep_trailing_newline=True,
            trim_blocks=True,
            lstrip_blocks=True,
        )

    def render(self, manifest: ProjectManifest, output_dir: Path) -> list[Path]:
        """Render all ``.j2`` templates to *output_dir*.

        Directory structure is preserved: e.g.
        ``github/.github/workflows/ci.yml.j2`` becomes
        ``<output_dir>/github/.github/workflows/ci.yml``.

        Returns the list of created file paths.
        """
        context = self._build_context(manifest)
        created: list[Path] = []

        for template_name in sorted(self._env.list_templates()):
            if not template_name.endswith(".j2"):
                continue

            template = self._env.get_template(template_name)
            rendered = template.render(**context)

            # Strip .j2 suffix for output path
            output_path = output_dir / template_name.removesuffix(".j2")
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(rendered)
            created.append(output_path)

            logger.debug("scaffold_rendered", template=template_name, output=str(output_path))

        logger.info("scaffold_complete", files=len(created), output_dir=str(output_dir))
        return created

    def _build_context(self, manifest: ProjectManifest) -> dict[str, Any]:
        """Build template context from manifest.

        Flattens the manifest into template-friendly variables:
        - ``project`` -- ProjectSpec fields
        - ``hosting`` -- HostingSpec fields
        - ``agents`` -- list of AgentRoleSpec dicts
        - ``budget`` -- BudgetSpec fields
        - ``integrations`` -- IntegrationsSpec fields
        - ``billing_code`` -- convenience alias
        - ``namespace`` -- Kubernetes namespace from billing_code
        - ``environments`` -- list of deployment environments
        """
        return {
            "project": manifest.project,
            "hosting": manifest.hosting,
            "agents": [role.model_dump() for role in manifest.agents.roles],
            "orchestration": manifest.agents.orchestration,
            "budget": manifest.budget,
            "integrations": manifest.integrations,
            "quality_gates": manifest.quality_gates,
            "billing_code": manifest.project.billing_code,
            "namespace": manifest.hosting.namespace or manifest.project.billing_code.replace("_", "-"),
            "environments": ["dev", "staging", "prod"],
        }

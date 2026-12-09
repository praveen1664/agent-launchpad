"""GitHub Actions annotation parser and formatter.

This module serves two purposes:

1. **Agent-side parser:** Agents use ``parse_annotations()`` and the tool-specific
   adapters (``parse_ruff_output``, ``parse_pytest_output``) to parse CI log output
   after failures, extracting structured ``Annotation`` objects for remediation.

2. **Python library:** Other Python code (e.g., local dev tooling, future CI helpers)
   can use ``format_annotation()`` and ``format_annotations_batch()`` to produce
   GitHub-compatible annotation strings programmatically.

The CI workflow template generates annotations natively via bash -- this module
reads that output, it does NOT get called by the workflow.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# GitHub Actions annotation limits
ANNOTATIONS_PER_STEP = 10
ANNOTATIONS_PER_JOB = 50

# Pattern for GitHub Actions annotation commands
# Matches: ::level param1=v1,param2=v2::message
_ANNOTATION_RE = re.compile(
    r"::(?P<level>error|warning|notice)\s*(?P<params>[^:]*?)::(?P<message>.*)"
)

# Pattern for ruff default text output
# Matches: file:line:col: CODE message
_RUFF_RE = re.compile(
    r"^(?P<file>[^:]+):(?P<line>\d+):(?P<col>\d+):\s+(?P<message>.+)$",
    re.MULTILINE,
)

# Pattern for pytest FAILED lines
# Matches: FAILED tests/unit/test_foo.py::test_bar - AssertionError: ...
_PYTEST_RE = re.compile(
    r"^FAILED\s+(?P<file>[^:]+)::(?P<test>[^\s]+)\s+-\s+(?P<message>.+)$",
    re.MULTILINE,
)


@dataclass
class Annotation:
    """A structured CI annotation with location and severity information."""

    level: str  # "error", "warning", "notice"
    message: str
    file: str | None = None
    line: int | None = None
    col: int | None = None
    end_line: int | None = None
    end_col: int | None = None
    title: str | None = None  # short title for the annotation


def format_annotation(annotation: Annotation) -> str:
    """Format an Annotation into a GitHub Actions workflow command string.

    This is a Python library function for programmatic annotation generation.
    The CI workflow itself generates annotations natively via bash -- this
    function is for other Python code that needs to produce the same format.

    Format: ``::level file=F,line=L,col=C,endLine=EL,endColumn=EC,title=T::message``

    Only fields that are not ``None`` are included in the parameter list.
    """
    params: list[str] = []
    if annotation.file is not None:
        params.append(f"file={annotation.file}")
    if annotation.line is not None:
        params.append(f"line={annotation.line}")
    if annotation.col is not None:
        params.append(f"col={annotation.col}")
    if annotation.end_line is not None:
        params.append(f"endLine={annotation.end_line}")
    if annotation.end_col is not None:
        params.append(f"endColumn={annotation.end_col}")
    if annotation.title is not None:
        params.append(f"title={annotation.title}")

    param_str = " " + ",".join(params) if params else ""
    return f"::{annotation.level}{param_str}::{annotation.message}"


def parse_annotations(log_output: str) -> list[Annotation]:
    """Parse GitHub Actions annotation commands from CI log output.

    This is the primary agent-side function. After a CI failure, agents
    fetch the workflow log and pass it through this parser to get structured
    Annotation objects describing each error/warning with file, line, and message.

    Extracts lines matching ``::error``, ``::warning``, ``::notice`` patterns.
    Returns structured ``Annotation`` objects for agent consumption.
    """
    annotations: list[Annotation] = []
    for line in log_output.splitlines():
        match = _ANNOTATION_RE.search(line)
        if match:
            level = match.group("level")
            params_str = match.group("params").strip()
            message = match.group("message")

            # Parse params as comma-separated key=value pairs
            params: dict[str, str] = {}
            if params_str:
                for param in params_str.split(","):
                    if "=" in param:
                        key, value = param.split("=", 1)
                        params[key.strip()] = value.strip()

            annotations.append(
                Annotation(
                    level=level,
                    message=message,
                    file=params.get("file"),
                    line=int(params["line"]) if "line" in params else None,
                    col=int(params["col"]) if "col" in params else None,
                    end_line=int(params["endLine"]) if "endLine" in params else None,
                    end_col=(
                        int(params["endColumn"]) if "endColumn" in params else None
                    ),
                    title=params.get("title"),
                )
            )

    return annotations


def format_annotations_batch(
    annotations: list[Annotation],
    limit: int = ANNOTATIONS_PER_JOB,
) -> list[str]:
    """Format a batch of annotations, respecting GitHub's annotation limits.

    GitHub Actions limits: 10 annotations per step, 50 per job.
    Truncates at *limit*, adding a summary annotation if truncated.
    """
    if len(annotations) <= limit:
        return [format_annotation(a) for a in annotations]

    # Take first (limit - 1) and add a summary for the rest
    truncated_count = len(annotations) - limit + 1
    result = [format_annotation(a) for a in annotations[: limit - 1]]
    result.append(
        f"::warning::Truncated {truncated_count} additional annotations. "
        "Run locally for full output."
    )
    return result


def parse_ruff_output(ruff_output: str) -> list[Annotation]:
    """Parse ruff linter output into Annotation objects.

    Agents use this when CI logs contain raw ruff output (in addition to
    or instead of GitHub annotations). Parses ruff's default text format.

    Ruff default output format: ``file:line:col: CODE message``

    Example::

        src/foo.py:42:5: E501 Line too long (120 > 88 characters)
    """
    annotations: list[Annotation] = []
    for match in _RUFF_RE.finditer(ruff_output):
        annotations.append(
            Annotation(
                level="error",
                message=match.group("message"),
                file=match.group("file"),
                line=int(match.group("line")),
                col=int(match.group("col")),
            )
        )
    return annotations


def parse_pytest_output(pytest_output: str) -> list[Annotation]:
    """Parse pytest failure output into Annotation objects.

    Agents use this when CI logs contain raw pytest output. Extracts
    file and line information from FAILED lines.

    Example::

        FAILED tests/unit/test_foo.py::test_bar - AssertionError: expected 1, got 2
    """
    annotations: list[Annotation] = []
    for match in _PYTEST_RE.finditer(pytest_output):
        annotations.append(
            Annotation(
                level="error",
                message=f"Test failed: {match.group('test')} - {match.group('message')}",
                file=match.group("file"),
            )
        )
    return annotations

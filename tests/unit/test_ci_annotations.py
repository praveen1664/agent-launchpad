"""Tests for CI annotation parsing, formatting, and tool-specific adapters."""

from __future__ import annotations

from launchpad.ci.annotations import (
    ANNOTATIONS_PER_JOB,
    Annotation,
    format_annotation,
    format_annotations_batch,
    parse_annotations,
    parse_pytest_output,
    parse_ruff_output,
)


class TestFormatAnnotation:
    """Tests for format_annotation()."""

    def test_format_annotation_full(self) -> None:
        """All fields set produces correct format string."""
        ann = Annotation(
            level="error",
            message="Type error: expected str, got int.",
            file="src/api/handler.py",
            line=42,
            col=5,
            end_line=42,
            end_col=20,
            title="TypeError",
        )
        result = format_annotation(ann)
        assert result == (
            "::error file=src/api/handler.py,line=42,col=5,"
            "endLine=42,endColumn=20,title=TypeError"
            "::Type error: expected str, got int."
        )

    def test_format_annotation_minimal(self) -> None:
        """Only level and message, no file/line fields."""
        ann = Annotation(level="warning", message="Deprecated API usage")
        result = format_annotation(ann)
        assert result == "::warning::Deprecated API usage"


class TestParseAnnotations:
    """Tests for parse_annotations()."""

    def test_parse_annotations_from_log(self) -> None:
        """Parse multi-line log with mixed annotations and non-annotation lines."""
        log = (
            "Running lint checks...\n"
            "::error file=src/foo.py,line=10,col=3::E501 Line too long\n"
            "Some other output here\n"
            "::warning file=src/bar.py,line=5::Unused import\n"
            "::notice::Build completed with warnings\n"
            "Done.\n"
        )
        annotations = parse_annotations(log)
        assert len(annotations) == 3

        assert annotations[0].level == "error"
        assert annotations[0].file == "src/foo.py"
        assert annotations[0].line == 10
        assert annotations[0].col == 3
        assert annotations[0].message == "E501 Line too long"

        assert annotations[1].level == "warning"
        assert annotations[1].file == "src/bar.py"
        assert annotations[1].line == 5
        assert annotations[1].col is None
        assert annotations[1].message == "Unused import"

        assert annotations[2].level == "notice"
        assert annotations[2].file is None
        assert annotations[2].message == "Build completed with warnings"

    def test_parse_annotations_empty_log(self) -> None:
        """No annotations in log returns empty list."""
        log = "Building project...\nAll checks passed.\nDone.\n"
        annotations = parse_annotations(log)
        assert annotations == []


class TestRoundtrip:
    """Tests for format -> parse roundtrip."""

    def test_roundtrip_format_parse(self) -> None:
        """Format then parse produces identical Annotation fields."""
        original = Annotation(
            level="error",
            message="Null pointer dereference",
            file="src/core/engine.py",
            line=99,
            col=12,
            end_line=101,
            end_col=5,
            title="NullError",
        )
        formatted = format_annotation(original)
        parsed = parse_annotations(formatted)
        assert len(parsed) == 1

        result = parsed[0]
        assert result.level == original.level
        assert result.message == original.message
        assert result.file == original.file
        assert result.line == original.line
        assert result.col == original.col
        assert result.end_line == original.end_line
        assert result.end_col == original.end_col
        assert result.title == original.title


class TestBatchLimit:
    """Tests for format_annotations_batch()."""

    def test_batch_limit_enforcement(self) -> None:
        """60 annotations truncated to 50 with summary."""
        annotations = [
            Annotation(level="error", message=f"Error {i}", file=f"file{i}.py", line=i)
            for i in range(60)
        ]
        result = format_annotations_batch(annotations, limit=ANNOTATIONS_PER_JOB)
        assert len(result) == ANNOTATIONS_PER_JOB

        # Last entry should be the truncation summary
        assert result[-1].startswith("::warning::")
        assert "Truncated 11 additional annotations" in result[-1]
        assert "Run locally for full output" in result[-1]

        # First 49 should be real annotations
        for i in range(49):
            assert f"Error {i}" in result[i]


class TestRuffAdapter:
    """Tests for parse_ruff_output()."""

    def test_parse_ruff_output(self) -> None:
        """Sample ruff output parsed to Annotations with correct file/line/message."""
        ruff_output = (
            "src/foo.py:42:5: E501 Line too long (120 > 88 characters)\n"
            "src/bar.py:10:1: F401 `os` imported but unused\n"
            "Found 2 errors.\n"
        )
        annotations = parse_ruff_output(ruff_output)
        assert len(annotations) == 2

        assert annotations[0].level == "error"
        assert annotations[0].file == "src/foo.py"
        assert annotations[0].line == 42
        assert annotations[0].col == 5
        assert annotations[0].message == "E501 Line too long (120 > 88 characters)"

        assert annotations[1].file == "src/bar.py"
        assert annotations[1].line == 10
        assert annotations[1].col == 1
        assert annotations[1].message == "F401 `os` imported but unused"


class TestPytestAdapter:
    """Tests for parse_pytest_output()."""

    def test_parse_pytest_output(self) -> None:
        """Sample pytest failure parsed to Annotations."""
        pytest_output = (
            "====== short test summary info ======\n"
            "FAILED tests/unit/test_foo.py::test_bar - AssertionError: expected 1, got 2\n"
            "FAILED tests/unit/test_baz.py::test_qux - TypeError: unsupported operand\n"
            "====== 2 failed, 10 passed in 3.2s ======\n"
        )
        annotations = parse_pytest_output(pytest_output)
        assert len(annotations) == 2

        assert annotations[0].level == "error"
        assert annotations[0].file == "tests/unit/test_foo.py"
        assert annotations[0].message == "Test failed: test_bar - AssertionError: expected 1, got 2"

        assert annotations[1].file == "tests/unit/test_baz.py"
        assert annotations[1].message == "Test failed: test_qux - TypeError: unsupported operand"
